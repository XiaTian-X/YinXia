"""品牌展示卡：设计仓库首页的头图卡片（标志 + 朱色短线 + 标语），由 ./logo latest 生成到 <slug>/latest/。

- 配置在设计仓库 repository.toml 的 [readme.card.<项目短名>]：版式、各行标语的字体、浅色 / 深色主题的色名；
  尺寸、字号、间距与窄屏断点由版式固定。
- 内容只来自记录：当前发布的主版（原件嵌入）、发布登记的标语（按登记文字转曲），[readme.hero] 选了动态标志时
  另出一套动态卡（原件嵌入，不播放动画时显示完整标志）。
- 每个品牌：宽版 / 窄版 × 浅色 /（可选）深色，动态版再各一张；文件名 <slug>-card[-narrow][-dark][-motion]-latest.svg。
- 检查不依赖字体与本机排版环境：从卡片里取出已转曲的标语路径，核对其转曲记录（字体、文字、字号）后，
  按当前的发布、选定成品与配置重新拼装，须与卡片逐字节一致；对不上就是过期或被手改，用 ./logo latest 重新生成。
"""
from __future__ import annotations

import html
import re
from pathlib import Path

import logo

FORMAT = 1
LAYOUTS = {"center": "居中：标志、朱色短线、标语逐行居中"}
THEMES = {"light": "浅色", "dark": "深色"}
NARROW_MAX = 640  # 首页 <picture> 的窄屏断点（px）
# 版式固定参数：画布宽、标志最大框、上边距、标志到短线、短线尺寸、圆角、各行（字号, 基线距短线顶部）、末行基线下的留白
SIZES = {
    "wide": {"width": 1280, "box": (860, 300), "top": 64, "gap": 40, "rule": (48, 4), "radius": 32,
             "lines": ((54, 92), (28, 146), (24, 186)), "bottom": 47},
    "narrow": {"width": 720, "box": (640, 260), "top": 64, "gap": 44, "rule": (44, 4), "radius": 28,
               "lines": ((64, 100), (38, 168), (32, 224)), "bottom": 80},
}
SIZE_LIMITS = {False: 100_000, True: 400_000}  # 静态卡 / 动态卡的体积提醒线（字节）
OUTLINE_SIZE = 100.0  # 标语按 100 转曲，再用 scale 缩放到各行字号
EMBED_MARK = "<!-- 嵌入："
LINE_RE = re.compile(r'(<!-- outline: [^>]*-->)\n<g transform="[^"]*" fill="#[0-9A-F]{6}"><path d="([^"]*)"/></g>')
PATH_D_RE = re.compile(r"^[MmLlHhVvCcSsQqTtAaZz0-9 .,eE+-]*$")
BBOX_RE = re.compile(r" bbox=(-?[\d.]+),(-?[\d.]+),(-?[\d.]+),(-?[\d.]+) ")


# ---------------------------------------------------------------------------
# 配置
# ---------------------------------------------------------------------------
def configs(cfg: dict | None, slugs: set[str] | None = None) -> dict[str, dict]:
    """[readme.card] 的结构校验，返回 {项目短名: 配置}；slugs 给出时，键必须是本仓库的项目短名。"""
    if not cfg:
        return {}
    table = cfg.get("card", {})
    where = "repository.toml [readme.card]"
    if not isinstance(table, dict):
        raise logo.LogoError(f"{where} 需要以项目短名为键的表，如 [readme.card.demo]")
    out = {}
    for slug, conf in table.items():
        field = f"repository.toml [readme.card.{slug}]"
        if slugs is not None and slug not in slugs:
            raise logo.LogoError(f"{field} 不是本仓库的项目短名")
        if not isinstance(conf, dict):
            raise logo.LogoError(f"{field} 须为表")
        unknown = set(conf) - {"layout", "fonts", *THEMES}
        if unknown:
            raise logo.LogoError(f"{field} 不认识的键：{', '.join(sorted(unknown))}（可用 layout、fonts、light、dark）")
        if conf.get("layout", "center") not in LAYOUTS:
            raise logo.LogoError(f"{field} layout 可选：{', '.join(LAYOUTS)}")
        fonts = conf.get("fonts")
        if not isinstance(fonts, dict) or not fonts or not all(
                k in logo.SLOGAN_FIELDS and isinstance(v, str) and v for k, v in fonts.items()):
            raise logo.LogoError(f"{field} fonts 须为 {{ 中文 = \"字体 id\", 英文 = …, 拼音 = … }}，键只能是"
                                 f"{'、'.join(logo.SLOGAN_FIELDS)}")
        if "light" not in conf:
            raise logo.LogoError(f"{field} 缺少 light 主题（dark 可选）")
        for theme in THEMES:
            if theme not in conf:
                continue
            t = conf[theme]
            tf = f"{field}.{theme}"
            if not isinstance(t, dict) or set(t) - {"background", "rule", "text", "logo"}:
                raise logo.LogoError(f"{tf} 须为 {{ background = 色名, rule = 色名（可省略）, text = [色名, …], "
                                     "logo = 配色（默认 color） }}")
            if not isinstance(t.get("background"), str) or not isinstance(t.get("rule", ""), str):
                raise logo.LogoError(f"{tf} background / rule 须为色板中的色名")
            text = t.get("text")
            if not isinstance(text, list) or not 1 <= len(text) <= 3 or not all(isinstance(x, str) for x in text):
                raise logo.LogoError(f"{tf} text 须为 1～3 个色名，依次用于各行标语（不足时沿用最后一个）")
            if not isinstance(t.get("logo", "color"), str):
                raise logo.LogoError(f"{tf} logo 须为配色模式名，如 color、reversed")
        out[slug] = {"layout": "center", **conf}
    return out


def project_config(p: "logo.Project") -> dict | None:
    """本项目的展示卡配置（只校验本项目这一项：别的品牌写错不影响这里）；没有配置时为 None。"""
    table = (logo.readme_config() or {}).get("card", {})
    if not isinstance(table, dict) or p.slug not in table:
        return None
    return configs({"card": {p.slug: table[p.slug]}}).get(p.slug)


def card_name(slug: str, size: str, theme: str, motion: bool) -> str:
    return (f"{slug}-card{'-narrow' if size == 'narrow' else ''}{'-dark' if theme == 'dark' else ''}"
            f"{'-motion' if motion else ''}-latest.svg")


def is_card(slug: str, name: str) -> bool:
    return bool(re.fullmatch(rf"{re.escape(slug)}-card(?:-narrow)?(?:-dark)?(?:-motion)?-latest\.svg", name))


# ---------------------------------------------------------------------------
# 拼装
# ---------------------------------------------------------------------------
def plan(p: "logo.Project", ldir: Path, primary: dict[str, bytes], read) -> list[dict]:
    """当前配置下应有的展示卡（不含标语路径）。primary：{配色: 主版内容}；read(path) 返回文件内容或 None。
    项目没有配置展示卡时为空。"""
    conf = project_config(p)
    if conf is None:
        return []
    where = f"repository.toml [readme.card.{p.slug}]"
    pal = p.palette
    modes = p.cfg.get("color_modes", {}).get("modes", ["color"])

    def color(name: str, field: str) -> str:
        if name not in pal:
            raise logo.LogoError(f"{where} {field} 的 {name} 不在 {p.slug} 的色板中")
        return pal[name]

    text_of = lambda f: (read(f) or b"").decode("utf-8")  # noqa: E731
    slogan = logo.read_release_slogan(ldir.parent, text_of)
    if not slogan:
        raise logo.LogoError(f"{where}: 当前发布 {ldir.parent.name} 没有登记标语，展示卡至少需要一行标语")
    fonts = conf["fonts"]
    for field in slogan:
        if field not in fonts:
            raise logo.LogoError(f"{where} fonts 缺少{field}标语所用的字体")
        logo.find_font(fonts[field])
    rcfg = logo.readme_config() or {}
    table = rcfg.get("hero", {})
    hero = None  # [readme.hero] 选了动态标志时另出动态卡
    if isinstance(table, dict) and p.slug in table:
        number = logo.readme_hero({"hero": {p.slug: table[p.slug]}}, {p.slug})[p.slug]
        hero = logo.hero_motion(p, number, lambda f: read(f) is not None)[1] / "motion.svg"
    cards = []
    for theme in THEMES:
        if theme not in conf:
            continue
        t = conf[theme]
        mode = t.get("logo", "color")
        if mode not in modes:
            raise logo.LogoError(f"{where}.{theme} logo 配色 {mode} 不在 [color_modes] modes 中")
        colors = [color(c, "text") for c in t["text"]]
        lines = [{"field": f, "text": v, "font": fonts[f], "color": colors[min(i, len(colors) - 1)]}
                 for i, (f, v) in enumerate(slogan.items())]
        static_src = ldir / (f"primary.{mode}.svg" if read(ldir / f"primary.{mode}.svg") is not None
                             and mode != "color" else "primary.svg")
        variants = [(False, primary[mode].decode("utf-8"), static_src)]
        if hero is not None:
            text = (read(hero) or b"").decode("utf-8")
            variants.append((True, text if mode == "color" else logo.recolor_text(text, p.mode_map(mode)), hero))
        for motion, logo_text, src in variants:
            for size in SIZES:
                cards.append({"name": card_name(p.slug, size, theme, motion), "size": size, "theme": theme,
                              "motion": motion, "logo": logo_text, "source": src.relative_to(logo.PROJECTS).as_posix(),
                              "background": color(t["background"], "background"),
                              "rule": color(t["rule"], "rule") if t.get("rule") else None,
                              "lines": lines, "label": label(p, ldir.parent, slogan)})
    return cards


def label(p: "logo.Project", rdir: Path, slogan: dict[str, str] | None = None) -> str:
    """卡片的替代文字：首页显示名 · 首行标语。"""
    names = (logo.readme_config() or {}).get("names", {})
    name = logo.readme_label(p.cfg.get("project", {}).get("name", p.slug),
                             str(names.get(p.slug, "")) if isinstance(names, dict) else "")
    slogan = logo.read_release_slogan(rdir) if slogan is None else slogan
    return " · ".join([name, *list(slogan.values())[:1]])


def expected_comment(line: dict) -> tuple[str, str]:
    """一行标语转曲记录中可核对的部分：(开头, 中段)；排版引擎版本与字形边界随环境而定，不核对。"""
    feats = ",".join(f"{k}={int(v)}" for k, v in sorted(logo.DEFAULT_FEATURES.items()))
    return (f"<!-- outline: font={line['font']} size={OUTLINE_SIZE} tracking=0.0 shaper=",
            f" features={feats} lang=auto text=\"{line['text'].replace('--', '‐‐')}\" bbox=")


def fragments(data: bytes | None, card: dict) -> list[tuple[str, str]] | None:
    """从已有卡片取出各行标语的 (转曲记录, 路径)，与当前登记的文字、字体对得上时才可复用。"""
    if not data:
        return None
    text = data.decode("utf-8", errors="replace").split(EMBED_MARK, 1)[0]
    found = LINE_RE.findall(text)
    if len(found) != len(card["lines"]):
        return None
    for (comment, d), line in zip(found, card["lines"]):
        head, mid = expected_comment(line)
        if not comment.startswith(head) or mid not in comment or not BBOX_RE.search(comment) \
                or not PATH_D_RE.fullmatch(d):
            return None
    return found


def outline(card: dict) -> list[tuple[str, str]]:
    out = []
    for line in card["lines"]:
        try:
            comment, d, _bounds, _adv = logo.outline_text(line["font"], line["text"], OUTLINE_SIZE, 0.0,
                                                          dict(logo.DEFAULT_FEATURES))
        except logo.LogoError as e:
            raise logo.LogoError(f"展示卡{line['field']}标语转曲失败：{e}")
        out.append((comment, d))
    return out


def embed(src_text: str, label: str, x: float, y: float, w: float, h: float) -> str:
    """把整份 SVG 原样放进嵌套 <svg>：只在根元素上加位置与尺寸，内容逐字保留。"""
    m = re.search(r"<svg\b([^>]*?)(/?)>", src_text)
    if not m or m.group(2):
        raise logo.LogoError(f"{label}: 找不到可嵌入的 <svg> 根元素")
    lead = re.sub(r"<\?xml[^>]*\?>|<!DOCTYPE[^>]*>", "", src_text[:m.start()]).strip()
    end = src_text.rfind("</svg>")
    body = src_text[m.end():end]
    f = logo.fmt_num
    return (f"{EMBED_MARK}{label.replace('--', '‐‐')} -->\n" + (lead + "\n" if lead else "")
            + f'<svg x="{f(x)}" y="{f(y)}" width="{f(w)}" height="{f(h)}"{m.group(1)}>{body}</svg>')


def view_box(src_text: str, label: str) -> tuple[float, float]:
    m = re.search(r"<svg\b[^>]*?\bviewBox=\"([^\"]+)\"", src_text)
    try:
        _x, _y, w, h = (float(v) for v in re.split(r"[\s,]+", m.group(1).strip())) if m else (0, 0, 0, 0)
    except ValueError:
        w = h = 0
    if w <= 0 or h <= 0:
        raise logo.LogoError(f"{label}: 缺少有效的 viewBox，无法放进展示卡")
    return w, h


def compose(card: dict, frags: list[tuple[str, str]]) -> bytes:
    """按版式拼装一张卡片；同样的输入总是得到同样的字节。"""
    s = SIZES[card["size"]]
    f = logo.fmt_num
    W = s["width"]
    vw, vh = view_box(card["logo"], card["source"])
    k = min(s["box"][0] / vw, s["box"][1] / vh)
    lw, lh = vw * k, vh * k
    ly = s["top"]
    y0 = ly + lh + s["gap"]
    H = round(y0 + s["lines"][len(card["lines"]) - 1][1] + s["bottom"])
    label = html.escape(card["label"], quote=True)
    out = [f'<svg xmlns="{logo.SVG_NS}" viewBox="0 0 {W} {H}" role="img" aria-label="{label}">',
           f"<title>{label}</title>",
           f"<!-- card: format={FORMAT} layout=center size={card['size']} theme={card['theme']} "
           f"logo={card['source'].replace('--', '‐‐')}；由 ./logo latest 生成，请勿手改 -->",
           f'<rect width="{W}" height="{H}" rx="{s["radius"]}" fill="{card["background"]}"/>']
    if card["rule"]:
        rw, rh = s["rule"]
        out.append(f'<rect x="{f(W / 2 - rw / 2)}" y="{f(y0)}" width="{rw}" height="{rh}" rx="{f(rh / 2)}" '
                   f'fill="{card["rule"]}"/>')
    for (comment, d), line, (size, delta) in zip(frags, card["lines"], s["lines"]):
        x0, _y0, x1, _y1 = (float(v) for v in BBOX_RE.search(comment).groups())
        scale = size / OUTLINE_SIZE
        x = W / 2 - (x0 + x1) / 2 * scale  # 按字形边界居中
        out += [comment, f'<g transform="translate({f(x)} {f(y0 + delta)}) scale({f(scale)})" '
                         f'fill="{line["color"]}"><path d="{d}"/></g>']
    out.append(embed(card["logo"], card["source"], (W - lw) / 2, ly, lw, lh))
    return ("\n".join(out) + "\n</svg>\n").encode("utf-8")


def files(p: "logo.Project", ldir: Path, primary: dict[str, bytes], read, fresh: bool = False) -> dict[str, bytes | None]:
    """latest/ 中应有的展示卡 {文件名: 内容}。已有卡片的标语路径与登记一致时复用（不需要字体）；
    对不上时 fresh=True 重新转曲（./logo latest），否则内容为 None，表示需要重新生成。"""
    out: dict[str, bytes | None] = {}
    for card in plan(p, ldir, primary, read):
        frags = fragments(read(p.dir / "latest" / card["name"]), card)
        if frags is None and fresh:
            frags = outline(card)
        out[card["name"]] = compose(card, frags) if frags is not None else None
    return out


def card_fonts(p: "logo.Project") -> list[str]:
    conf = project_config(p)
    return list(dict.fromkeys(conf["fonts"].values())) if conf else []


# ---------------------------------------------------------------------------
# 检查与首页
# ---------------------------------------------------------------------------
def check_cards(p: "logo.Project", errors: list[str], warnings: list[str], staged: bool) -> None:
    """latest/ 中的展示卡：SVG 规范（颜色限色板及所用配色，动画只在动态卡里）与体积。是否过期由 check_latest 核对。"""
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
        motion = f.name.endswith("-motion-latest.svg")
        logo.check_svg(f, allowed | ({"#000000", "#FFFFFF"} if motion else set()), errors, warnings, staged,
                       animated=motion)
        if len(data) > SIZE_LIMITS[motion]:
            warnings.append(f"{logo.rel(f)}: 展示卡 {len(data) // 1000} KB，超过{'动态' if motion else '静态'}卡的建议上限 "
                            f"{SIZE_LIMITS[motion] // 1000} KB，首页加载会变慢；可精简嵌入的"
                            f"{'动态标志' if motion else '主版'}，或不在首页用动态卡")


def readme_picture(p: "logo.Project", alt: str, exists, motion: bool) -> list[str]:
    """首页头图的 <picture>：窄屏深色 → 窄屏 → 深色 → 默认宽版浅色，第一个匹配的生效。卡片须已由 ./logo latest 生成。"""
    conf = project_config(p) or {}
    dark = "dark" in conf
    src = lambda size, theme: f"{p.slug}/latest/{card_name(p.slug, size, theme, motion)}"  # noqa: E731
    need = [(s, t) for t in THEMES if t in conf for s in SIZES]
    missing = [card_name(p.slug, s, t, motion) for s, t in need if not exists(p.dir / "latest" / card_name(p.slug, s, t, motion))]
    if missing:
        raise logo.LogoError(f"{p.slug} 配置了展示卡，但 latest/ 缺少 {', '.join(missing)}；"
                             f"先运行 {logo.cli_prefix()} latest {p.slug}")
    narrow = f"(max-width: {NARROW_MAX}px)"
    out = ["<picture>"]
    if dark:
        out.append(f'  <source media="{narrow} and (prefers-color-scheme: dark)" srcset="{src("narrow", "dark")}">')
    out.append(f'  <source media="{narrow}" srcset="{src("narrow", "light")}">')
    if dark:
        out.append(f'  <source media="(prefers-color-scheme: dark)" srcset="{src("wide", "dark")}">')
    out += [f'  <img src="{src("wide", "light")}" alt="{html.escape(alt, quote=True)}" width="100%">', "</picture>"]
    return out


def snippet(p: "logo.Project", names: set[str], base: str, alt: str) -> list[str]:
    """供其他项目 README 引用的展示卡片段（静态卡，绝对地址时用 base 前缀）；没有展示卡时为空。"""
    if card_name(p.slug, "wide", "light", False) not in names:
        return []
    lines = readme_picture(p, alt, lambda f: f.name in names, False)
    return [ln.replace(f'="{p.slug}/latest/', f'="{base}{p.slug}/latest/') for ln in lines]


def cmd_preview(a) -> None:
    """渲染展示卡（不写 latest/）：按当前配置拼装，标语对不上时重新转曲，PNG 放在 .cache/<slug>/cards/。"""
    p = logo.Project(a.slug)
    rid, ldir, _ = logo.export_release(p, None)
    if project_config(p) is None:
        raise logo.LogoError(f"repository.toml 没有 [readme.card.{p.slug}]，先按 README 的“展示卡”配置")
    read = lambda f: f.read_bytes() if f.exists() else None  # noqa: E731
    primary = {mode: logo.layout_mode_text(p, ldir, "primary", mode).encode("utf-8")
               for mode in p.cfg.get("color_modes", {}).get("modes", ["color"])}
    out = logo.CACHE / p.slug / "cards"
    out.mkdir(parents=True, exist_ok=True)
    made = []
    for name, data in files(p, ldir, primary, read, fresh=True).items():
        png = out / name.replace("-latest.svg", ".png")
        logo.render_text(data.decode("utf-8"), png, width=1280 if "-narrow" not in name else 720)
        made.append(png)
    print(f"展示卡预览（{rid}，不写 latest/）：")
    for png in made:
        print(f"  {logo.rel(png)}")
    print("请把图发给用户看；确认后运行 ./logo latest " + p.slug + " 写入 latest/，再 ./logo index 更新首页")


def register(sub) -> None:
    s = sub.add_parser("card", help="品牌展示卡（首页头图，配置在 repository.toml [readme.card]，由 ./logo latest 生成）")
    ss = s.add_subparsers(dest="card_cmd", required=True)
    c = ss.add_parser("preview", help="按当前配置渲染展示卡 PNG 到 .cache/（不写 latest/）")
    c.add_argument("slug")
    c.set_defaults(fn=cmd_preview)
