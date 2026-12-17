"""首页展示卡：选定为首页头图的封面（宣传资料），由 ./logo latest 复制到 <slug>/latest/。

- 展示卡是封面的一种平台：readme（宽屏）与 readme-narrow（窄屏），另可有深色稿 <画幅>.dark.svg。
  设计、预览与上线都按封面流程（tools/covers.py）；标志与标语只能来自发布与生效的标语图（Logo / 标语分组）。
- 设为首页头图只记一处：./logo cover select <slug> <编号> --readme --decision <编号>（写入 cover.toml）。
- latest/ 中的展示卡 = 设计稿去掉参考线层（按文本切除，其余逐字保留），文件名 <slug>-card[-narrow][-dark]-latest.svg，
  check 逐字节核对。展示卡是宣传资料，仅供展示，不是标志或标志组合版式。
- 起稿版式（标志、朱色短线、标语图按原有行内布局等比缩放）沿用原展示卡；repository.toml 的 [readme.card] 已废弃。
"""
from __future__ import annotations

import html
import re
import tomllib
import xml.etree.ElementTree as ET
from pathlib import Path

import logo

NARROW_MAX = 640  # 首页 <picture> 的窄屏断点（px）
# 起稿版式参数：画布宽、标志最大框、上边距、标志到短线、短线尺寸、圆角、首行字号（注音组为汉字字号）、
# 短线顶到标语上缘、标语下缘以下的留白
SIZES = {
    "wide": {"width": 1280, "box": (860, 300), "top": 64, "gap": 40, "rule": (48, 4), "radius": 32,
             "main": 54, "tag_gap": 47, "bottom": 42},
    "narrow": {"width": 720, "box": (640, 260), "top": 64, "gap": 44, "rule": (44, 4), "radius": 28,
               "main": 64, "tag_gap": 47, "bottom": 74},
}
NARROW_BOOST = 1.15  # 窄版里注音组以外的次要行（英文等）再放大，手机上好读
SIZE_LIMIT = 100_000  # 展示卡的体积提醒线（字节）
PROMO_NOTE = "宣传资料，仅供展示，不可当作标志或标志组合使用"
OUTLINE_SIZE_RE = re.compile(r"<!--\s*outline:[^>]*?\bsize=([\d.]+)")
OUTLINE_BBOX_RE = re.compile(r"<!--\s*outline:[^>]*?\bbbox=(-?[\d.]+),(-?[\d.]+),(-?[\d.]+),(-?[\d.]+)")
DEPRECATED = ("repository.toml [readme.card] 已废弃：展示卡改由封面管理（宣传资料）。迁移：为品牌建 readme 封面"
              "（./logo cover new <项目> readme --platforms readme,readme-narrow，起稿即原展示卡版式），"
              "预览给用户看、上线后 ./logo cover select <项目> <编号> --readme --decision <编号>，再删掉 [readme.card]")


def reject_config(cfg: dict | None) -> None:
    """[readme.card] 已废弃：仍有配置时报错并给出迁移方法。"""
    if cfg and "card" in cfg:
        raise logo.LogoError(DEPRECATED)


def card_name(slug: str, size: str, dark: bool) -> str:
    return f"{slug}-card{'-narrow' if size == 'narrow' else ''}{'-dark' if dark else ''}-latest.svg"


def is_card(slug: str, name: str) -> bool:
    return bool(re.fullmatch(rf"{re.escape(slug)}-card(?:-narrow)?(?:-dark)?(?:-motion)?-latest\.svg", name))


def default_read(f: Path) -> bytes | None:
    return f.read_bytes() if f.exists() else None


# ---------------------------------------------------------------------------
# 选定的首页头图封面
# ---------------------------------------------------------------------------
def selected(p: "logo.Project", read=None) -> list[tuple[Path, dict]]:
    """设为首页头图的封面 [(封面目录, cover.toml)]（正常只有一个）。read(path) 返回字节或 None（提交检查读暂存区）。"""
    import covers  # 延迟导入：covers.py 依赖 logo
    read = read or default_read
    out = []
    for cdir in covers.project_covers(p):
        data = read(cdir / "cover.toml")
        if data is None:
            continue
        try:
            cfg = tomllib.loads(data.decode("utf-8"))
        except (UnicodeError, tomllib.TOMLDecodeError):
            continue  # 格式问题由封面检查报告
        if cfg.get("state", {}).get("readme"):
            out.append((cdir, cfg))
    return out


def the_cover(p: "logo.Project", read=None) -> tuple[Path, dict] | None:
    hits = selected(p, read)
    if len(hits) > 1:
        raise logo.LogoError(f"{p.slug} 有 {len(hits)} 个封面设为首页头图（{'、'.join(c.name for c, _ in hits)}），"
                             f"只能有一个；用 ./logo cover select 重新选定")
    return hits[0] if hits else None


def designs(cfg: dict) -> list[tuple[str, bool, str]]:
    """选定封面应输出的展示卡 [(宽窄, 是否深色, 设计稿文件名)]：目标平台中的首页头图画幅，深色稿有则输出。"""
    import covers  # 延迟导入：covers.py 依赖 logo
    plats = covers.readme_platforms()
    targets = cfg.get("cover", {}).get("platforms", [])
    return [(size, dark, f"{plats[size]['ratio']}{covers.DARK_SUFFIX if dark else ''}.svg")
            for size in covers.README_SIZES if size in plats and plats[size]["id"] in targets for dark in (False, True)]


def strip_guides(text: str) -> str:
    """去掉参考线层（按文本切除整行，其余逐字保留）。"""
    import covers  # 延迟导入：covers.py 依赖 logo
    try:
        g0, g1 = covers.group_span(text, "guides")
    except logo.LogoError:
        return text
    start = text.rfind("\n", 0, g0) + 1
    if not text[start:g0].strip() and text[g1:g1 + 1] == "\n":
        return text[:start] + text[g1 + 1:]
    return text[:g0] + text[g1:]


def files(p: "logo.Project", read=None) -> dict[str, bytes]:
    """latest/ 中应有的展示卡 {文件名: 内容}：选定封面的首页头图设计稿去掉参考线。没有选定时为空。"""
    read = read or default_read
    hit = the_cover(p, read)
    if not hit:
        return {}
    cdir, cfg = hit
    out = {}
    for size, dark, name in designs(cfg):
        data = read(cdir / name)
        if data is None:
            if not dark:
                raise logo.LogoError(f"{logo.rel(cdir / name)} 不存在，首页头图需要它")
            continue
        out[card_name(p.slug, size, dark)] = strip_guides(logo.decode_utf8(data, cdir / name)).encode("utf-8")
    return out


def card_fonts(p: "logo.Project", read=None) -> list[str]:
    """首页头图封面里转曲文字所用的字体（首页“标志所用字体”一并列出）。"""
    read = read or default_read
    hit = the_cover(p, read)
    if not hit:
        return []
    found: dict[str, None] = {}
    for _, _, name in designs(hit[1]):
        data = read(hit[0] / name)
        for fid in logo.OUTLINE_FONT_RE.findall(data.decode("utf-8", errors="ignore") if data else ""):
            found[fid] = None
    return list(found)


# ---------------------------------------------------------------------------
# 检查
# ---------------------------------------------------------------------------
def selection_problems(p: "logo.Project", cdir: Path, cfg: dict, read=None) -> list[str]:
    """封面能否作为首页头图：目标含宽屏首页头图平台并已上线、Logo 与标语来自当前发布。"""
    import covers  # 延迟导入：covers.py 依赖 logo
    read = read or default_read
    where = logo.rel(cdir)
    plats = covers.readme_platforms()
    wide = plats.get("wide", {}).get("id")
    c, st = cfg.get("cover", {}), cfg.get("state", {})
    out = []
    if not wide or wide not in c.get("platforms", []):
        return [f"{where}: 目标平台没有首页头图 {wide or 'readme'}（./logo cover retarget 加入，起稿后给用户看）"]
    if st.get("status") != "live" or wide not in st.get("live_on", []):
        out.append(f"{where}: 首页头图须已上线：给用户看过后 ./logo cover status {p.slug} {cdir.name[:3]} live；"
                   f"不再用作首页头图时 ./logo cover select {p.slug} --readme --clear --decision <编号>")
    cur = p.cfg.get("state", {}).get("current_release")
    if c.get("release") != cur:
        out.append(f"{where}: 首页头图的 Logo 来自 {c.get('release')}，不是当前发布 {cur}；"
                   f"./logo cover sync-logo {p.slug} {cdir.name[:3]} 后给用户看")
    elif cur:
        want = covers.effective_source(p, cur)
        for _, _, name in designs(cfg):
            data = read(cdir / name)
            m = re.search(r'<g\b[^>]*\bid="tagline"[^>]*>', data.decode("utf-8", errors="ignore")) if data else None
            src = re.search(r'\bdata-source="([^"]*)"', m.group(0)) if m else None
            if src and src.group(1) != want:
                out.append(f"{where}/{name}: 标语分组用的是 {src.group(1)}，当前生效的标语图是 {want or '（没有）'}；"
                           f"./logo cover sync-logo {p.slug} {cdir.name[:3]} 后给用户看")
    return out


def check_cards(p: "logo.Project", errors: list[str], warnings: list[str], staged: bool) -> None:
    """首页头图的选定（只能一个、须引用决策记录、与 [readme.hero] 不能并存）与 latest/ 中展示卡的规范和体积。
    latest/ 是否与封面一致由 check_latest 核对。"""
    read = logo.staged_bytes if staged else default_read
    hits = selected(p, read)
    if len(hits) > 1:
        errors.append(f"{logo.rel(p.dir / 'covers')}: 只能有一个封面设为首页头图，现在有 "
                      f"{'、'.join(c.name for c, _ in hits)}；用 ./logo cover select 重新选定")
    for cdir, cfg in hits:
        ref = cfg["state"]["readme"]
        if not re.fullmatch(r"decisions/\d{3}-[^/]+\.md", ref) or not logo.present(p.dir / ref, staged):
            errors.append(f"{logo.rel(cdir)}/cover.toml: 首页头图引用的决策记录 {ref} 不存在" + ("（或未暂存）" if staged else ""))
        errors.extend(selection_problems(p, cdir, cfg, read))
    try:
        rcfg = logo.readme_config() or {}
    except logo.LogoError:
        rcfg = {}
    hero = rcfg.get("hero", {})
    if hits and isinstance(hero, dict) and p.slug in hero:
        errors.append(f"repository.toml [readme.hero] {p.slug} 与首页头图封面 {hits[0][0].name} 冲突：头图只记一处，"
                      f"删掉 [readme.hero] 中的 {p.slug}，或 ./logo cover select {p.slug} --readme --clear --decision <编号>")
    d = p.dir / "latest"
    if not d.is_dir():
        return
    allowed = set(p.palette.values())
    for mode in p.cfg.get("color_modes", {}).get("modes", ["color"]):
        try:
            allowed |= set(p.mode_map(mode).values())
        except logo.LogoError:
            pass
    for f in sorted(d.glob("*-latest.svg")):
        if not is_card(p.slug, f.name):
            continue
        data = logo.staged_bytes(f) if staged else f.read_bytes()
        if data is None:
            continue
        logo.check_svg(f, allowed, errors, warnings, staged)
        if len(data) > SIZE_LIMIT:
            warnings.append(f"{logo.rel(f)}: 展示卡 {len(data) // 1000} KB，超过建议上限 {SIZE_LIMIT // 1000} KB，"
                            f"首页加载会变慢；可精简封面设计稿")


# ---------------------------------------------------------------------------
# 首页与引用片段
# ---------------------------------------------------------------------------
def promo_alt(p: "logo.Project") -> str:
    """展示卡的替代文字：首页显示名 + “宣传图”。"""
    try:
        names = (logo.readme_config() or {}).get("names", {})
    except logo.LogoError:
        names = {}
    name = logo.readme_label(p.cfg.get("project", {}).get("name", p.slug),
                             str(names.get(p.slug, "")) if isinstance(names, dict) else "")
    return f"{name} 宣传图"


def readme_picture(p: "logo.Project", alt: str, exists) -> list[str]:
    """首页头图的 <picture>：窄屏深色 → 窄屏 → 深色 → 默认宽版浅色，第一个匹配的生效。卡片须已由 ./logo latest 生成。"""
    path = lambda size, dark: p.dir / "latest" / card_name(p.slug, size, dark)  # noqa: E731
    src = lambda size, dark: path(size, dark).relative_to(logo.PROJECTS).as_posix()  # noqa: E731
    if not exists(path("wide", False)):
        raise logo.LogoError(f"{p.slug} 设了首页头图封面，但 latest/ 缺少 {card_name(p.slug, 'wide', False)}；"
                             f"先运行 {logo.cli_prefix()} latest {p.slug}")
    narrow = f"(max-width: {NARROW_MAX}px)"
    out = ["<picture>"]
    if exists(path("narrow", True)):
        out.append(f'  <source media="{narrow} and (prefers-color-scheme: dark)" srcset="{src("narrow", True)}">')
    if exists(path("narrow", False)):
        out.append(f'  <source media="{narrow}" srcset="{src("narrow", False)}">')
    if exists(path("wide", True)):
        out.append(f'  <source media="(prefers-color-scheme: dark)" srcset="{src("wide", True)}">')
    out += [f'  <img src="{src("wide", False)}" alt="{html.escape(alt, quote=True)}" width="100%">', "</picture>"]
    return out


def snippet(p: "logo.Project", names: set[str], base: str) -> list[str]:
    """供其他项目 README 引用的展示卡片段（绝对地址时用 base 前缀）；没有展示卡时为空。"""
    if card_name(p.slug, "wide", False) not in names:
        return []
    lines = readme_picture(p, promo_alt(p), lambda f: f.name in names)
    return [f"<!-- {PROMO_NOTE} -->"] + [ln.replace(f'="{p.slug}/latest/', f'="{base}{p.slug}/latest/') for ln in lines]


# ---------------------------------------------------------------------------
# 起稿：原展示卡版式（标志居中、朱色短线、标语逐行居中）
# ---------------------------------------------------------------------------
SCALE_RE = re.compile(r"scale\(\s*([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)\s*\)")


def place_of(transform: str, where: str) -> tuple[float, float, float]:
    """translate(x y) scale(k) → (x, y, k)；只认平移与等比缩放。"""
    import covers  # 延迟导入：covers.py 依赖 logo
    if not covers.PLACE_RE.fullmatch(transform or ""):
        raise logo.LogoError(f"{where}: transform 只能是 translate / scale，收到 {transform!r}")
    t, k = covers.TRANSLATE_RE.search(transform or ""), SCALE_RE.search(transform or "")
    return (float(t.group(1)) if t else 0.0, float(t.group(2) or 0) if t else 0.0, float(k.group(1)) if k else 1.0)


def line_geometry(line: dict, where: str, i: int) -> dict:
    """一行标语在行内坐标下的字形边界、首条转曲记录的字号，以及是否为注音组（一行里有多条转曲记录）。
    边界由转曲记录的 bbox 叠加行内各级 translate / scale 精确算出，不渲染。"""
    xml = f'<g xmlns="{logo.SVG_NS}">' + "".join(line["comments"]) + line["inner"] + "</g>"
    root = ET.fromstring(xml, ET.XMLParser(target=ET.TreeBuilder(insert_comments=True)))
    boxes, sizes = [], []

    def walk(el: ET.Element, a: float, b: float, k: float) -> None:
        pending = None
        for ch in el:
            if ch.tag is ET.Comment:
                text = f"<!--{ch.text}-->"
                box, size = OUTLINE_BBOX_RE.search(text), OUTLINE_SIZE_RE.search(text)
                if box and size:
                    pending = ([float(v) for v in box.groups()], float(size.group(1)))
                continue
            tag = ch.tag.split("}")[-1]
            if tag == "g":
                x, y, s = place_of(ch.get("transform", ""), f"{where} 第 {i} 行")
                walk(ch, a + k * x, b + k * y, k * s)
            elif tag == "path" and pending:
                (x0, y0, x1, y1), size = pending
                boxes.append((a + k * x0, b + k * y0, a + k * x1, b + k * y1))
                sizes.append(size * k)
                pending = None
            else:
                raise logo.LogoError(f"{where}: 第 {i} 行有不带转曲记录的 <{tag}>，无法算出边界按展示卡版式起稿；"
                                     f"请用常规版式手动排")
    walk(root, 0.0, 0.0, 1.0)
    if not boxes:
        raise logo.LogoError(f"{where}: 第 {i} 行没有转曲记录，无法按展示卡版式起稿")
    return {"bounds": (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes),
                       max(b[3] for b in boxes)), "size": sizes[0], "ruby": len(boxes) > 1}


def tagline_places(lines: list[dict], where: str, size: str, center: float, top: float) -> tuple[list, float, str | None]:
    """把标语图按原有行内布局放进展示卡：首行（注音组为汉字）字号等于版式的 main，整体等比缩放，
    行距与水平相对位置照标语图；窄版的次要行（非注音组）另放大 NARROW_BOOST；宽度不超过标志框。
    返回 ([(x, y, 缩放)], 标语总高, 说明)。"""
    s = SIZES[size]
    geos = [line_geometry(ln, where, i) for i, ln in enumerate(lines, 1)]
    marks = [place_of(ln["transform"], f"{where} 第 {i} 行") for i, ln in enumerate(lines, 1)]
    blocks = [(tx + k * g["bounds"][0], ty + k * g["bounds"][1], tx + k * g["bounds"][2], ty + k * g["bounds"][3])
              for (tx, ty, k), g in zip(marks, geos)]
    boost = [NARROW_BOOST if size == "narrow" and i and not g["ruby"] else 1.0 for i, g in enumerate(geos)]
    S = s["main"] / (geos[0]["size"] * marks[0][2])
    widest = max((b[2] - b[0]) * f for b, f in zip(blocks, boost)) * S
    note = None
    if widest > s["box"][0]:
        S *= s["box"][0] / widest
        note = f"标语按展示卡版式宽 {round(widest)}，超出 {s['box'][0]}，已整体缩小"
    mid = (min(b[0] for b in blocks) + max(b[2] for b in blocks)) / 2
    places, y = [], top
    for i, ((tx, ty, k), g, b, f) in enumerate(zip(marks, geos, blocks, boost)):
        if i:
            y += (b[1] - blocks[i - 1][3]) * S  # 行距照标语图
        K = k * S * f
        cx = center + ((b[0] + b[2]) / 2 - mid) * S
        x0, y0, x1, _ = g["bounds"]
        places.append((cx - K * (x0 + x1) / 2, y - K * y0, K))
        y += (b[3] - b[1]) * S * f
    return places, y - top, note


def starter(p: "logo.Project", ldir: Path, rid: str, size: str, on_ratio: list[dict], canvas: dict, theme: dict,
            dark: bool) -> tuple[str, str | None]:
    """首页头图画幅的起稿：沿用原展示卡版式。有 slogan.svg 时标志分组用它（不再放标语分组与短线），
    否则主版 + 短线 + 生效标语图（按标语图的行内布局等比缩放，见 tagline_places）。画布高度固定，内容整体垂直居中。
    theme：background / rule 色值、logo 配色。"""
    import covers  # 延迟导入：covers.py 依赖 logo
    s = SIZES[size]
    W, H = canvas["width"], canvas["height"]
    if W != s["width"]:
        raise logo.LogoError(f"首页头图画幅宽 {W} 与起稿版式 {s['width']} 不一致，请核对 config/cover-platforms.toml")
    f = logo.fmt_num
    layout = "slogan" if (ldir / "slogan.svg").exists() else "primary"
    mode = theme.get("logo", "color")
    vb = [float(v) for v in re.split(r"[\s,]+", ET.fromstring(logo.layout_mode_text(p, ldir, layout, mode))
                                     .get("viewBox").strip())]
    k = min(s["box"][0] / vb[2], s["box"][1] / vb[3])
    lw, lh = vb[2] * k, vb[3] * k
    source = covers.effective_source(p, rid) if layout == "primary" else None
    lines = []
    if source:
        tf = covers.tagline_file(p, source, dark)
        if not tf.exists():
            raise logo.LogoError(f"{logo.rel(tf)} 不存在：深色稿需要标语图的深色版（./logo tagline dark 生成）")
        lines = covers.tagline_lines(logo.read_utf8(tf), logo.rel(tf))
    places, tag_h, note = tagline_places(lines, logo.rel(tf), size, W / 2, 0.0) if lines else ([], 0.0, None)
    natural = s["top"] + lh + (s["gap"] + s["tag_gap"] + tag_h + s["bottom"] if lines else s["top"])
    dy = (H - round(natural)) / 2
    if round(natural) > H:
        note = "；".join(filter(None, [note, f"按展示卡版式内容高 {round(natural)}，超出画布 {H}，请调整标志或标语的大小"]))
    y0 = dy + s["top"] + lh + s["gap"]
    alt = html.escape(promo_alt(p), quote=True)
    out = [f'<svg xmlns="{logo.SVG_NS}" xmlns:xlink="{logo.XLINK_NS}" viewBox="0 0 {W} {H}" role="img" aria-label="{alt}">',
           f"  <title>{alt}</title>",
           f'  <rect id="background" width="{W}" height="{H}" rx="{s["radius"]}" fill="{theme["background"]}"/>',
           '  <g id="content">']
    if lines and theme.get("rule"):
        rw, rh = s["rule"]
        out.append(f'    <rect x="{f(W / 2 - rw / 2)}" y="{f(y0)}" width="{rw}" height="{rh}" rx="{f(rh / 2)}" '
                   f'fill="{theme["rule"]}"/>')
    out.append("  </g>")
    if lines:
        places = [(x, y + y0 + s["tag_gap"], k) for x, y, k in places]
        out.append("  " + covers.tagline_group(p, source, dark, places).replace("\n", "\n  "))
    out.append("  " + covers.logo_group(p, ldir, rid, layout, mode, (W - lw) / 2, dy + s["top"], lh, box=(lw, lh)))
    out += ["  " + covers.guides_xml(on_ratio, canvas), "</svg>", ""]
    return "\n".join(out), note
