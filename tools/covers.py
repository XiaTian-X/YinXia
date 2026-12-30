"""封面模块：封面是含 Logo 的品牌物料（构图、文案、图像），与 Logo 资产分开管理。

平台与画幅登记在 config/cover-platforms.toml；封面项目在 <设计仓库>/<slug>/covers/NNN-名称/。
公共函数（TOML 读取、版式换色、规格依据检查等）复用 logo.py。
"""
from __future__ import annotations

import base64
import functools
import hashlib
import json
import re
import shutil
import subprocess
import tempfile
import tomllib
import unicodedata
import xml.etree.ElementTree as ET
from pathlib import Path

import logo

PLATFORMS_TOML = logo.CONFIG / "cover-platforms.toml"
PLATFORM_ID_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


def load_config() -> dict:
    return logo.load_toml(PLATFORMS_TOML)


def pad(text: str, width: int) -> str:
    """按终端显示宽度补空格（中文等全角字符占两列）。"""
    shown = sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in text)
    return text + " " * max(width - shown, 1)


def crop_ratio(platform: dict, canvas: dict) -> float:
    """从画幅画布“铺满后居中裁切”到平台比例时，被裁掉的画布比例（0 表示比例完全一致）。"""
    rp = platform["width"] / platform["height"]
    rc = canvas["width"] / canvas["height"]
    return 1 - min(rp / rc, rc / rp)


def box_inside(box, width: int, height: int) -> bool:
    x, y, w, h = box
    return w > 0 and h > 0 and x >= 0 and y >= 0 and x + w <= width and y + h <= height


def check_platforms(errors: list[str], warnings: list[str]) -> None:
    """校验封面平台登记：结构错误报错，规格依据问题提醒。"""
    try:
        cfg = load_config()
    except logo.LogoError as e:
        errors.append(str(e))
        return
    where = logo.rel(PLATFORMS_TOML)
    ratios = cfg.get("ratios", {})
    for key, r in ratios.items():
        if not (isinstance(r.get("width"), int) and isinstance(r.get("height"), int)
                and r["width"] > 0 and r["height"] > 0):
            errors.append(f"{where} 画幅 {key}: width/height 须为正整数")
    seen = set()
    for p in cfg.get("platform", []):
        pid = p.get("id", "?")
        tag = f"{where} 平台 {pid}"
        if not PLATFORM_ID_RE.match(str(pid)):
            errors.append(f"{tag}: id 须为小写字母、数字与短横线")
        if pid in seen:
            errors.append(f"{tag}: id 重复")
        seen.add(pid)
        if not p.get("name"):
            errors.append(f"{tag}: 缺少 name")
        if p.get("ratio") not in ratios:
            errors.append(f"{tag}: 画幅 {p.get('ratio')!r} 未在 [ratios] 中定义")
        w, h = p.get("width"), p.get("height")
        if not (isinstance(w, int) and isinstance(h, int) and w > 0 and h > 0):
            errors.append(f"{tag}: width/height 须为正整数")
            continue
        boxes = ([("safe", p["safe"])] if "safe" in p else []) + [("occlusions", b) for b in p.get("occlusions", [])]
        for name, box in boxes:
            if len(box) != 4 or not box_inside(box, w, h):
                errors.append(f"{tag}: {name} {box} 须为 [x, y, 宽, 高] 且落在 {w}x{h} 以内")
        if "readme" in p:  # 首页头图：平台尺寸即画布，输出为 latest/ 中的 SVG
            r = ratios.get(p.get("ratio"), {})
            if p["readme"] not in README_SIZES:
                errors.append(f"{tag}: readme 只能是 {' / '.join(README_SIZES)}")
            elif (w, h) != (r.get("width"), r.get("height")):
                errors.append(f"{tag}: 首页头图平台的尺寸须等于画幅 {p.get('ratio')} 的画布")
            elif [q["id"] for q in cfg.get("platform", []) if q.get("readme") == p["readme"]] != [pid]:
                errors.append(f"{tag}: readme = {p['readme']!r} 只能登记一个平台")
        warnings.extend(logo.spec_warnings(f"cover.{pid}", p))
    for k, v in cfg.get("rules", {}).items():
        if k not in RULE_DEFAULTS:
            errors.append(f"{where} [rules]: 未知规则 {k}（可选：{', '.join(RULE_DEFAULTS)}）")
        elif not (isinstance(v, int) and v > 0):
            errors.append(f"{where} [rules]: {k} 须为正整数")


def cmd_platforms(a) -> None:
    cfg = load_config()
    ratios = cfg.get("ratios", {})
    platforms = [p for p in cfg.get("platform", []) if not a.ratio or p["ratio"] == a.ratio]
    if a.ratio and a.ratio not in ratios:
        raise logo.LogoError(f"未知画幅：{a.ratio}（可选：{', '.join(ratios)}）")
    order = list(ratios)
    platforms.sort(key=lambda p: (order.index(p["ratio"]) if p["ratio"] in order else len(order), p["id"]))
    cols = (18, 24, 8, 12, 6, 10)
    print("".join(pad(h, w) for h, w in zip(("平台", "名称", "画幅", "尺寸", "裁切", "依据"), cols)) + "复核")
    for p in platforms:
        crop = crop_ratio(p, ratios[p["ratio"]]) if p["ratio"] in ratios else 0
        row = (p["id"], p["name"], p["ratio"], f"{p['width']}x{p['height']}", f"{crop:.0%}", p.get("basis", "official"))
        print("".join(pad(v, w) for v, w in zip(row, cols)) + p.get("verified_on", "—"))
    print(f"\n画幅：" + "；".join(f"{k} {r['width']}x{r['height']}（{r.get('label', '')}）" for k, r in ratios.items()))


# ---------------------------------------------------------------------------
# 封面项目：<设计仓库>/<slug>/covers/NNN-名称/{cover.toml, cover.md, <画幅>.svg, assets/}
# ---------------------------------------------------------------------------
COVER_DIR_RE = re.compile(r"^\d{3}-[a-z0-9-]+$")
COVER_STATUSES = ("draft", "live", "archived")
ASSET_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp"}
IMAGE_TYPES = {"png": "image/png", "jpg": "image/jpeg", "webp": "image/webp"}  # 图片内容的实际格式 → 写进 SVG 时的类型
JPEG_MARK = re.compile(rb"\xff[^\x00\xd0-\xd7\xff]")  # JPG 的分段标记；FF00 与 FFD0–FFD7 属于画面数据
MAGICK_NOTE = re.compile(r"\S+: (.+) @ (warning|error|fatal)/.*")  # 解码器的提示：原话与级别
# 只是写法不规范，渲染器和浏览器照样能完整画出的提示。其余一律按残缺处理，例如 PNG 透明信息失效也只给警告，画面却会变。
HARMLESS_NOTE = re.compile(r"Warning: unknown JFIF revision number [\d.]+"
                           r"|IDAT: (?:Too much image data|Extra compressed data)|IEND: (?:CRC error|invalid)"
                           r"|PLTE: (?:invalid|out of place|ignored in grayscale PNG)|tRNS: invalid with alpha channel")
SOS_NOTE = "Invalid SOS parameters for sequential JPEG"
EXTRA_NOTE = re.compile(r"Corrupt JPEG data: \d+ extraneous bytes before marker 0xd9")  # D9 是画面结束标记
EXTRA_BYTES = "照片末尾有多余字节，画面可能完整，也可能有残缺，请打开原图核对"
LOGO_FREE_ATTRS = {"x", "y", "width", "height", "preserveAspectRatio"}  # 嵌入 Logo 时允许改动的根属性
LOGO_GROUP_ATTRS = {"id", "data-project", "data-release", "data-layout", "data-mode", "transform"}  # Logo 分组允许的属性
_NUM = r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?"
PLACE_RE = re.compile(rf"\s*(?:translate\(\s*{_NUM}(?:\s*[\s,]\s*{_NUM})?\s*\))?\s*(?:scale\(\s*({_NUM})\s*\))?\s*")
ISOLATE_PREFIX = "yx-"  # 嵌入 Logo 的内部 id / class 前缀；不以 logo 开头，免得被当成 Logo 分组
URL_REF_RE = re.compile(r"""(url\(\s*['"]?#)([^'")\s]+)(['"]?\s*\))""", re.I)
CSS_RULE_RE = re.compile(r"([^{}]*)\{([^{}]*)\}")
CSS_NAME_RE = re.compile(r"([.#])(-?[A-Za-z_][\w-]*)")


def platforms_by_id() -> dict[str, dict]:
    return {p["id"]: p for p in load_config().get("platform", [])}


README_SIZES = ("wide", "narrow")  # 首页头图：宽屏 / 窄屏（cards.py 按它生成 latest/ 中的展示卡）
DARK_SUFFIX = ".dark"  # 首页头图画幅的深色稿：<画幅>.dark.svg（首页在深色模式下显示）


def readme_platforms() -> dict[str, dict]:
    """首页头图平台 {wide|narrow: 平台}。"""
    return {p["readme"]: p for p in load_config().get("platform", []) if p.get("readme") in README_SIZES}


def readme_ratios() -> set[str]:
    return {p["ratio"] for p in readme_platforms().values()}


def design_ratio(svg: Path) -> tuple[str, bool]:
    """设计稿文件 → (画幅, 是否深色稿)。"""
    stem = svg.stem
    return (stem[:-len(DARK_SUFFIX)], True) if stem.endswith(DARK_SUFFIX) else (stem, False)


def design_files(cdir: Path) -> list[Path]:
    """封面目录中已登记画幅的设计稿（含首页头图画幅的深色稿），按文件名排序。"""
    ratios, dark_ok = load_config()["ratios"], readme_ratios()
    out = []
    for svg in sorted(cdir.glob("*.svg")):
        ratio, dark = design_ratio(svg)
        if ratio in ratios and (not dark or ratio in dark_ok):
            out.append(svg)
    return out


def needed_ratios(platform_ids: list[str]) -> list[str]:
    """目标平台需要的画幅（按 [ratios] 中的顺序）。"""
    plats = platforms_by_id()
    wanted = {plats[i]["ratio"] for i in platform_ids}
    return [k for k in load_config()["ratios"] if k in wanted]


class Family:
    """家族封面的归属方：系列（封面在 <设计仓库>/_series/<系列>/covers/，同时展示多个成员的 Logo）。
    与 logo.Project 一样提供 slug（写作 series:<系列名>）与 dir，封面命令据此对两者一视同仁。"""

    def __init__(self, sid: str):
        import series  # 延迟导入：series.py 依赖 logo
        series.load_series(sid)
        self.sid, self.slug, self.dir = sid, f"series:{sid}", series.SERIES_DIR / sid


def owner_of(ref: str) -> "logo.Project | Family":
    """封面命令的归属方参数：项目短名，或 series:<系列名>（家族封面）。"""
    return Family(ref.split(":", 1)[1]) if ref.startswith("series:") else logo.Project(ref)


def is_family(owner) -> bool:
    return isinstance(owner, Family)


def project_covers(p: "logo.Project") -> list[Path]:
    return logo.project_subdirs(p.dir / "covers", COVER_DIR_RE)


def cover_files(d: Path, staged: bool, suffix: str = "") -> list[Path]:
    """检查设计稿和素材时，只枚举本次检查所依据的目录。"""
    if staged:
        prefix = d.relative_to(logo.PROJECTS).as_posix() + "/"
        return sorted(logo.PROJECTS / name for name in logo.staged_project_paths()
                      if name.startswith(prefix) and name.endswith(suffix) and "/" not in name[len(prefix):])
    return sorted(d.glob(f"*{suffix}"))


def cover_dir(p: "logo.Project", ref: str) -> Path:
    """把 001 / 001-spring 解析为封面目录。"""
    hits = [c for c in project_covers(p) if c.name == ref or c.name.split("-", 1)[0] == ref]
    if len(hits) != 1:
        raise logo.LogoError(f"封面不存在：{ref}（{logo.cli_prefix()} cover list {p.slug} 查看）")
    return hits[0]


def cover_cfg(cdir: Path, read=None) -> dict:
    """不能把读不到或结构损坏的封面记录当成取消首页头图。"""
    path = cdir / "cover.toml"
    if read is None:
        cfg = logo.load_toml(path)
    else:
        data = read(path)
        if data is None:
            raise logo.LogoError(f"缺少封面配置 {logo.rel(path)}")
        try:
            cfg = tomllib.loads(logo.decode_utf8(data, path))
        except tomllib.TOMLDecodeError as e:
            raise logo.LogoError(f"{logo.rel(path)} 格式错误：{e}") from e
    c, st = cfg.get("cover"), cfg.get("state")
    if not isinstance(c, dict) or not isinstance(st, dict):
        raise logo.LogoError(f"{logo.rel(path)} 缺少 [cover] 或 [state]")
    for field, items in (("platforms", c.get("platforms")), ("live_on", st.get("live_on"))):
        if not isinstance(items, list) or not all(isinstance(t, str) for t in items):
            raise logo.LogoError(f"{logo.rel(path)} 的 {field} 须为平台列表")
    if not c["platforms"] or st.get("status") not in COVER_STATUSES or not set(st["live_on"]) <= set(c["platforms"]):
        raise logo.LogoError(f"{logo.rel(path)} 的目标平台、status 或 live_on 无效")
    if "releases" in c and "members" not in c:
        raise logo.LogoError(f"{logo.rel(path)} 缺少家族封面的成员列表 members")
    if "members" not in c and (not isinstance(c.get("release"), str) or not logo.RELEASE_RE.fullmatch(c["release"])):
        raise logo.LogoError(f"{logo.rel(path)} 的 release 无效")
    if "readme" in st and (not isinstance(st["readme"], str) or not re.fullmatch(r"decisions/\d{3}-[^/]+\.md", st["readme"])):
        raise logo.LogoError(f"{logo.rel(path)} 的 readme 须引用首页头图决策")
    return cfg


def write_cover_cfg(cdir: Path, cfg: dict) -> None:
    """cover.toml 由命令维护（结构固定），整体重写。"""
    (cdir / "cover.toml").write_text(cover_cfg_text(cfg), encoding="utf-8")


def cover_cfg_text(cfg: dict) -> str:
    c, st = cfg["cover"], cfg["state"]

    def q(v) -> str:  # TOML 基本字符串与 JSON 的转义规则兼容（引号、反斜杠等）
        return json.dumps(v, ensure_ascii=False)

    def lst(v) -> str:
        return "[" + ", ".join(q(x) for x in v) + "]"
    skeleton = ""
    if c.get("skeleton"):  # 套用的系列封面骨架，及套用时各份骨架设计稿的版式指纹（骨架修改后据此提醒）
        shas = ", ".join(f"{q(k)} = {q(v)}" for k, v in c.get("skeleton_sha", {}).items())
        skeleton = f'skeleton = {q(c["skeleton"])}\nskeleton_sha = {{ {shas} }}\n'
    if "members" in c:  # 家族封面：各成员及其所用发布（第一个是要突出的品牌）
        rels = ", ".join(f"{q(k)} = {q(v)}" for k, v in c["releases"].items())
        used = f'members = {lst(c["members"])}\nreleases = {{ {rels} }}\n'
    else:
        used = f'release = {q(c["release"])}\n'
    return (
        "# 封面元数据（唯一事实来源），由 ./logo cover 命令维护，请勿手改\n"
        f'[cover]\nname = {q(c["name"])}\ntitle = {q(c["title"])}\ncreated = {q(c["created"])}\n'
        f'{used}platforms = {lst(c["platforms"])}\n{skeleton}\n'
        f'[state]\nstatus = {q(st["status"])}\nlive_on = {lst(st["live_on"])}\n'
        f'live_since = {q(st["live_since"])}\nupdated = {q(st["updated"])}\n'
        + (f'readme = {q(st["readme"])}\n' if st.get("readme") else ""))


# -- 几何：平台在画布上的裁切窗口、安全区与共同安全区 ----------------------------
def crop_window(platform: dict, canvas: dict) -> tuple[float, float, float, float]:
    """平台从画布“铺满后居中裁切”时，在画布坐标中保留的窗口 (x, y, 宽, 高)。"""
    cw, ch = canvas["width"], canvas["height"]
    rp = platform["width"] / platform["height"]
    if rp >= cw / ch:
        w, h = cw, cw / rp
    else:
        w, h = ch * rp, ch
    return (cw - w) / 2, (ch - h) / 2, w, h


def map_box(box, platform: dict, window) -> tuple[float, float, float, float]:
    """把平台像素坐标中的矩形映射到画布坐标。"""
    s = window[2] / platform["width"]
    return window[0] + box[0] * s, window[1] + box[1] * s, box[2] * s, box[3] * s


def intersect(a, b):
    x0, y0 = max(a[0], b[0]), max(a[1], b[1])
    x1, y1 = min(a[0] + a[2], b[0] + b[2]), min(a[1] + a[3], b[1] + b[3])
    return (x0, y0, x1 - x0, y1 - y0) if x1 > x0 and y1 > y0 else None


def common_safe(platforms: list[dict], canvas: dict):
    """所有平台的裁切窗口与安全区的交集（画布坐标）；没有交集时返回 None。"""
    area = (0, 0, canvas["width"], canvas["height"])
    for p in platforms:
        win = crop_window(p, canvas)
        area = intersect(area, map_box(p["safe"], p, win) if "safe" in p else win) if area else None
    return area


def guides_xml(platforms: list[dict], canvas: dict) -> str:
    """参考线层：各平台裁切窗口（虚线）、安全区（绿）、遮挡区（红）、共同安全区（粗绿）；导出时去掉。"""
    n = logo.fmt_num
    unit = max(canvas["width"], canvas["height"]) / 400
    out = [f'<g id="guides" fill="none" stroke-width="{n(unit)}" font-family="sans-serif" font-size="{n(unit * 9)}">']
    names = []  # 平台名最后画，名字较长时也不会被框线盖住
    for i, p in enumerate(platforms):
        x, y, w, h = crop_window(p, canvas)
        out.append(f'<rect x="{n(x)}" y="{n(y)}" width="{n(w)}" height="{n(h)}" stroke="#2F6FED" '
                   f'stroke-dasharray="{n(unit * 6)} {n(unit * 4)}"/>')
        names.append(f'<text x="{n(x + w - unit * 4)}" y="{n(y + unit * 12 * (i + 1))}" fill="#2F6FED" '
                     f'stroke="none" text-anchor="end">{p["id"]}</text>')  # 右上角逐行标注，不与左上角的 Logo 重叠
        win = (x, y, w, h)
        if "safe" in p:
            sx, sy, sw, sh = map_box(p["safe"], p, win)
            out.append(f'<rect x="{n(sx)}" y="{n(sy)}" width="{n(sw)}" height="{n(sh)}" stroke="#2DBE60"/>')
        for box in p.get("occlusions", []):
            ox, oy, ow, oh = map_box(box, p, win)
            out.append(f'<rect x="{n(ox)}" y="{n(oy)}" width="{n(ow)}" height="{n(oh)}" fill="#FF0000" '
                       f'fill-opacity="0.25" stroke="#FF0000"/>')
    if (cs := common_safe(platforms, canvas)):
        x, y, w, h = cs
        out.append(f'<rect id="common-safe" x="{n(x)}" y="{n(y)}" width="{n(w)}" height="{n(h)}" '
                   f'stroke="#2DBE60" stroke-width="{n(unit * 3)}"/>')
    return "\n  ".join([*out, *names, "</g>"])


# -- Logo：从发布嵌入，指纹校验 ----------------------------------------------------
def canonical(el: ET.Element) -> str:
    """去掉允许改动的根属性后做 XML 规范化，比较时不受空白与属性顺序影响。"""
    copy = ET.fromstring(ET.tostring(el))
    for k in LOGO_FREE_ATTRS:
        copy.attrib.pop(k, None)
    return ET.canonicalize(ET.tostring(copy, encoding="unicode"), strip_text=True)


def isolate(root: ET.Element, gid: str) -> ET.Element:
    """把嵌入的 Logo 与封面其余部分隔离：内部 id、class 加上前缀 yx-<分组>-，同步改写 url(#…)、href="#…"，
    内嵌 <style> 的选择器限定在该 Logo 的根元素之内。多个 Logo（或封面自己的 defs、样式）重名时，
    渐变、剪切、样式类就不会串到别的图形上。比对指纹时对发布版式做同样的处理，结果可重复。"""
    prefix = f"{ISOLATE_PREFIX}{gid}-"
    ids = {el.get("id") for el in root.iter() if el.get("id")}
    classes = {c for el in root.iter() for c in (el.get("class") or "").split()}

    def ref(m: re.Match) -> str:
        return m.group(1) + (prefix + m.group(2) if m.group(2) in ids else m.group(2)) + m.group(3)

    def name(m: re.Match) -> str:
        known = classes if m.group(1) == "." else ids
        return m.group(1) + (prefix + m.group(2) if m.group(2) in known else m.group(2))

    for el in root.iter():
        for k, v in list(el.attrib.items()):
            attr = k.split("}")[-1]
            if attr == "id":
                el.set(k, prefix + v)
            elif attr == "href" and v.startswith("#") and v[1:] in ids:
                el.set(k, "#" + prefix + v[1:])
            elif attr == "class":
                el.set(k, " ".join(prefix + c for c in v.split()))
            elif "url(" in v.lower():
                el.set(k, URL_REF_RE.sub(ref, v))
    anchor = root.get("id") or f"{ISOLATE_PREFIX}{gid}"
    root.set("id", anchor)

    def rule(m: re.Match) -> str:
        sel, body = m.group(1), URL_REF_RE.sub(ref, m.group(2))
        if sel.strip().startswith("@"):  # @font-face 等规则没有选择器
            return f"{sel}{{{body}}}"
        scoped = []
        for s in sel.split(","):
            lead = s[:len(s) - len(s.lstrip())]
            scoped.append(f"{lead}#{anchor} {CSS_NAME_RE.sub(name, s.strip())}" if s.strip() else s)
        return ",".join(scoped) + "{" + body + "}"

    for el in root.iter(f"{{{logo.SVG_NS}}}style"):
        if el.text:
            el.text = CSS_RULE_RE.sub(rule, el.text)
    return root


def embedded_root(p: "logo.Project", ldir: Path, layout: str, mode: str, gid: str, read=None) -> ET.Element:
    """发布版式在某配色下、按分组 gid 隔离后的根元素（嵌入与指纹比对共用）。"""
    return isolate(ET.fromstring(logo.layout_mode_text(p, ldir, layout, mode, read)), gid)


def logo_group(p: "logo.Project", ldir: Path, release: str, layout: str, mode: str,
               x: float, y: float, height: float, gid: str = "logo", box: tuple[float, float] | None = None) -> str:
    """把发布中的版式按指定配色嵌入为 <g id="logo">（家族封面为 logo-<项目>，并标注 data-project），
    内部 id 与样式按分组隔离，用 transform 定位与缩放。box 给出时改为把版式放进这个宽高的框里（等比、居中），
    分组只平移。"""
    root = embedded_root(p, ldir, layout, mode, gid)
    _, _, vw, vh = logo.svg_viewbox(root, f"{release}/{layout}（{mode}）")
    n = logo.fmt_num
    root.set("width", n(box[0] if box else vw))
    root.set("height", n(box[1] if box else vh))
    project = f' data-project="{p.slug}"' if gid != "logo" else ""
    place = f"translate({n(x)} {n(y)})" + ("" if box else f" scale({n(height / vh)})")
    return (f'<g id="{gid}"{project} data-release="{release}" data-layout="{layout}" data-mode="{mode}" '
            f'transform="{place}">' + ET.tostring(root, encoding="unicode") + "</g>")


def logo_errors(p: "logo.Project", root: ET.Element, where: str, read=None) -> list[str]:
    """封面中的 Logo 必须来自发布且未被改动（位置与缩放可以改）。"""
    groups = [el for el in root.iter(f"{{{logo.SVG_NS}}}g") if el.get("id") == "logo"]
    if len(groups) != 1:
        return [f"{where}: 须有且只有一个 <g id=\"logo\">（Logo 由 {logo.cli_prefix()} cover new / sync-logo 嵌入）"]
    return frame_errors(root, groups[0], where) + group_errors(p, groups[0], where, read)


def frame_errors(root: ET.Element, g: ET.Element, where: str) -> list[str]:
    """Logo 分组本身只能带定位与等比缩放（translate / scale），外层分组不能带任何会改变外观的属性——
    透明度、滤镜、遮罩、剪切、隐藏、变形、样式类等都会让 Logo 走样或消失，而分组内部的指纹查不到。"""
    out = []
    extra = sorted(k for k in g.attrib if k not in LOGO_GROUP_ATTRS)
    if extra:
        out.append(f"{where}: <g id=\"{g.get('id')}\"> 不能带 {', '.join(extra)}——Logo 只能移动、缩放，"
                   f"不能加透明度、滤镜、遮罩等效果")
    if not placement_ok(g.get("transform", "")):
        out.append(f"{where}: <g id=\"{g.get('id')}\"> 的 transform 只能是 translate(x y) scale(s)（s > 0），"
                   f"收到：{g.get('transform')!r}——Logo 不能旋转、斜切或变形")
    return out + outer_errors(root, g, where, "Logo")


def placement_ok(transform: str) -> bool:
    m = PLACE_RE.fullmatch(transform)
    return bool(m) and (m.group(1) is None or float(m.group(1)) > 0)


def outer_errors(root: ET.Element, g: ET.Element, where: str, what: str) -> list[str]:
    """来自发布的分组（Logo、标语）外层不能带任何会改变外观的属性。"""
    out = []
    parents = {c: el for el in root.iter() for c in el}
    el = parents.get(g)
    while el is not None and el is not root:
        attrs = sorted(k for k in el.attrib if k != "id" and not k.startswith("data-"))
        if el.tag != f"{{{logo.SVG_NS}}}g":
            out.append(f"{where}: <g id=\"{g.get('id')}\"> 的外层不能是 <{el.tag.split('}')[-1]}>，"
                       f"{what}只能放在画布或普通 <g> 分组内")
        elif attrs:
            out.append(f"{where}: <g id=\"{g.get('id')}\"> 的外层 <{el.tag.split('}')[-1]}> 带有 {', '.join(attrs)}，"
                       f"会改变{what}的外观；{what}外层只能是不带效果的分组")
        el = parents.get(el)
    return out


# -- 标语分组：生效的标语图逐行嵌入，每行只能移动、缩放 ------------------------------
TAGLINE_ATTRS = {"id", "data-source", "data-mode"}  # 标语分组允许的属性
TAGLINE_SOURCE_RE = re.compile(r"^(?:taglines/(\d{3}-[a-z0-9-]+)/(v\d{3})|releases/(r\d+))$")
SKIP_TOP = {"title", "desc", "metadata"}


def top_spans(text: str, where: str) -> list[tuple[str, int, int]]:
    """SVG 根元素下的顶层节点 [(种类, 起, 止)]：种类为注释 "#" 或元素名。按文本定位，内容逐字保留。"""
    m = re.search(r"<svg\b[^>]*>", text)
    end = text.rfind("</svg>")
    if not m or end < m.end():
        raise logo.LogoError(f"{where}: 找不到 <svg> 根元素")
    out, pos = [], m.end()
    while True:
        while pos < end and text[pos].isspace():
            pos += 1
        if pos >= end:
            return out
        if text.startswith("<!--", pos):
            stop = text.index("-->", pos) + 3
            out.append(("#", pos, stop))
            pos = stop
            continue
        tag = re.match(r"<([A-Za-z][\w:.-]*)\b[^>]*?(/?)>", text[pos:])
        if not tag:
            raise logo.LogoError(f"{where}: 无法解析第 {text.count(chr(10), 0, pos) + 1} 行附近的内容")
        name = tag.group(1)
        if tag.group(2):
            out.append((name, pos, pos + tag.end()))
            pos += tag.end()
            continue
        depth, cur = 1, pos + tag.end()
        for t in re.finditer(rf"<{re.escape(name)}\b[^>]*?(/?)>|</{re.escape(name)}\s*>", text[cur:]):
            if t.group(0).startswith("</"):
                depth -= 1
            elif not t.group(1):
                depth += 1
            if depth == 0:
                out.append((name, pos, cur + t.end()))
                pos = cur + t.end()
                break
        else:
            raise logo.LogoError(f"{where}: <{name}> 没有闭合")


def tagline_lines(text: str, where: str) -> list[dict]:
    """标语图的各行：根下每个 <g> 是一行（只能带 translate / scale），行前的转曲注释随行带走。
    返回 [{"comments": 行前注释文本, "attrs": 去掉 transform 的开始标签属性, "inner": 行内文本, "print": 指纹,
    "transform": 标语图里这一行的摆放}]。"""
    lines, comments = [], []
    for kind, a, b in top_spans(text, where):
        piece = text[a:b]
        if kind == "#":
            if logo.OUTLINE_FONT_RE.search(piece):  # 只随行带走转曲记录（字体与原文），其他注释留在标语图里
                comments.append(piece)
            continue
        if kind in SKIP_TOP:
            continue
        if kind != "g":
            raise logo.LogoError(f"{where}: 标语图的顶层只能是逐行的 <g> 分组（收到 <{kind}>），才能逐行放进封面")
        el = ET.fromstring(piece.replace("<g", f'<g xmlns="{logo.SVG_NS}"', 1))
        if not placement_ok(el.get("transform", "")):
            raise logo.LogoError(f"{where}: 第 {len(lines) + 1} 行的 transform 只能是 translate / scale，"
                                 f"收到 {el.get('transform')!r}")
        if any(x.get("id") or x.get("class") or x.tag.split("}")[-1] in ("style", "defs", "use") for x in el.iter()):
            # 带 class 的行会被封面自己的类选择器改掉外观，指纹查不到
            raise logo.LogoError(f"{where}: 第 {len(lines) + 1} 行带有 id、class、<style>、<defs> 或 <use>，不能逐行放进封面")
        opening = re.match(r"<g\b[^>]*>", piece).group(0)
        attrs = re.sub(r'\s(?:transform|data-line)="[^"]*"', "", opening[2:-1])
        lines.append({"comments": comments, "attrs": attrs.rstrip(), "inner": piece[len(opening):-len("</g>")],
                      "print": line_print(el), "transform": el.get("transform", "")})
        comments = []
    if not lines:
        raise logo.LogoError(f"{where}: 标语图里没有逐行的 <g> 分组")
    return lines


def line_print(el: ET.Element) -> str:
    """一行标语的指纹：不计位置（transform）与行号，其余（字形、颜色）须逐一相同。"""
    copy = ET.fromstring(ET.tostring(el))
    for k in ("transform", "data-line"):
        copy.attrib.pop(k, None)
    return canonical(copy)


def tagline_file(p: "logo.Project", source: str, dark: bool) -> Path:
    """标语分组 data-source 指向的冻结文件：独立标语图版本（深色稿用其 tagline.dark.svg）或发布里的 tagline.svg。"""
    import taglines  # 延迟导入：taglines.py 依赖 logo
    m = TAGLINE_SOURCE_RE.match(source or "")
    if not m:
        raise logo.LogoError(f"标语分组的 data-source 须为 taglines/<编号-名称>/vNNN 或 releases/rN，收到 {source!r}")
    if m.group(3):
        if dark:
            raise logo.LogoError("发布里的 tagline.svg 没有深色版；深色稿请用独立标语图及其 tagline.dark.svg")
        return p.dir / "releases" / m.group(3) / "layouts" / "tagline.svg"
    return p.dir / "taglines" / m.group(1) / m.group(2) / (taglines.DARK if dark else "tagline.svg")


def effective_source(p: "logo.Project", rid: str, read=None) -> str | None:
    """某次发布生效的标语图，写成 data-source 的形式；没有标语图时为 None。"""
    import taglines  # 延迟导入：taglines.py 依赖 logo
    hit = taglines.effective(p, release_layouts(p, rid, read), read)
    if not hit:
        return None
    origin = hit[1]
    return f"taglines/{origin['tagline']}/{origin['version']}" if "tagline" in origin else f"releases/{rid}"


def tagline_group(p: "logo.Project", source: str, dark: bool, places: list[tuple[float, float, float]]) -> str:
    """标语分组：data-source 所指标语图的各行，按 places [(x, y, 缩放)] 逐行摆放。"""
    f = tagline_file(p, source, dark)
    if not f.exists():
        raise logo.LogoError(f"{logo.rel(f)} 不存在" + (f"（{logo.cli_prefix()} tagline dark 生成深色版）" if dark else ""))
    lines = tagline_lines(logo.read_utf8(f), logo.rel(f))
    if len(places) != len(lines):
        raise logo.LogoError(f"{logo.rel(f)} 有 {len(lines)} 行，摆放位置有 {len(places)} 个")
    n = logo.fmt_num
    out = [f'<g id="tagline" data-source="{source}"' + (' data-mode="dark"' if dark else "") + ">"]
    for i, (line, (x, y, k)) in enumerate(zip(lines, places), 1):
        out += line["comments"]
        out.append(f'<g data-line="{i}" transform="translate({n(x)} {n(y)}) scale({n(k)})"{line["attrs"]}>'
                   f'{line["inner"]}</g>')
    return "\n".join(out + ["</g>"])


def tagline_errors(p: "logo.Project", root: ET.Element, where: str, read=None) -> list[str]:
    """封面中的标语分组须与 data-source 所指的标语图逐行一致：每行出现且只出现一次，只能移动、缩放。"""
    groups = [el for el in root.iter(f"{{{logo.SVG_NS}}}g") if el.get("id") == "tagline"]
    if not groups:
        return []
    if len(groups) > 1:
        return [f"{where}: 只能有一个 <g id=\"tagline\">"]
    g = groups[0]
    out = []
    extra = sorted(k for k in g.attrib if k not in TAGLINE_ATTRS)
    if extra:
        out.append(f"{where}: <g id=\"tagline\"> 不能带 {', '.join(extra)}——标语只能逐行移动、缩放")
    out += outer_errors(root, g, where, "标语")
    mode = g.get("data-mode", "")
    if mode not in ("", "dark"):
        return out + [f"{where}: 标语分组的 data-mode 只能省略（浅色）或为 dark（深色版 tagline.dark.svg）"]
    read = read or (lambda x: x.read_bytes() if x.exists() else None)
    try:
        f = tagline_file(p, g.get("data-source", ""), mode == "dark")
        data = read(f)
        if data is None:
            return out + [f"{where}: 标语分组所指的 {logo.rel(f)} 不存在"]
        lines = tagline_lines(logo.decode_utf8(data, f), logo.rel(f))
    except (logo.LogoError, ET.ParseError) as e:
        return out + [f"{where}: {e}"]
    seen: dict[int, ET.Element] = {}
    for el in g:
        k = el.get("data-line", "")
        if el.tag != f"{{{logo.SVG_NS}}}g" or not k.isdigit() or not 1 <= int(k) <= len(lines) or int(k) in seen:
            out.append(f"{where}: 标语分组里只能是 {len(lines)} 行 <g data-line=\"1…{len(lines)}\">，每行一次")
            return out
        seen[int(k)] = el
    if len(seen) != len(lines):
        miss = [str(i) for i in range(1, len(lines) + 1) if i not in seen]
        return out + [f"{where}: 标语分组缺少第 {'、'.join(miss)} 行——标语各行须完整出现"]
    for i, el in sorted(seen.items()):
        if not placement_ok(el.get("transform", "")):
            out.append(f"{where}: 标语第 {i} 行的 transform 只能是 translate(x y) scale(s)（s > 0）")
        elif line_print(el) != lines[i - 1]["print"]:
            out.append(f"{where}: 标语第 {i} 行与 {logo.rel(f)} 不一致——标语只能逐行移动、缩放，不能改字形或颜色；"
                       f"标语图更新后运行 {logo.cli_prefix()} cover sync-logo")
    return out


def outside_slogan(text: str, slogan: dict[str, str]) -> list[str]:
    """标语分组以外、与登记标语相同的转曲文字（自排的标语）。"""
    try:
        a0, a1 = group_span(text, "tagline")
        text = text[:a0] + text[a1:]
    except logo.LogoError:
        pass
    lines = [key for t in logo.OUTLINE_TEXT_RE.findall(text) if (key := logo.slogan_outline_key(t))]
    return [m.group().replace("\n", " ") for m in logo.slogan_pattern(slogan).finditer("\n".join(lines))]


def group_errors(p: "logo.Project", g: ET.Element, where: str, read=None) -> list[str]:
    """一个 Logo 分组须与 p 的发布中对应版式一致（只能移动、缩放）。"""
    rid, layout, mode = g.get("data-release", ""), g.get("data-layout", ""), g.get("data-mode", "")
    try:
        ldir = p.release_dir(rid) / "layouts"
    except logo.LogoError:
        return [f"{where}: Logo 标注的发布 {rid!r} 不存在"]
    base = ldir / f"{layout}.svg"
    if layout not in logo.LOGO_LAYOUTS or (read(base) is None if read else not base.is_file()):
        return [f"{where}: Logo 标注的版式 {layout!r} 不在 {rid} 中"]
    inner = list(g)
    try:
        expected = embedded_root(p, ldir, layout, mode, g.get("id", ""), read)
    except (logo.LogoError, ET.ParseError) as e:
        return [f"{where}: 无法读取 {rid}/{layout}（{mode}）：{e}"]
    if len(inner) != 1 or canonical(inner[0]) != canonical(expected):
        return [f"{where}: Logo 与 {rid}/{layout}.svg（{mode}）不一致——Logo 只能移动、缩放，不能改动内部；"
                f"如需更新请运行 {logo.cli_prefix()} cover sync-logo"]
    return []


def family_logo_errors(fam: Family, root: ET.Element, where: str, c: dict, read=None) -> list[str]:
    """家族封面：每个成员恰有一个 <g id="logo-<项目>">，标注的项目与发布与 cover.toml 一致，且与该项目的发布指纹一致。"""
    out = []
    groups = [el for el in root.iter(f"{{{logo.SVG_NS}}}g") if (el.get("id") or "").startswith("logo")]
    ids = [g.get("id") for g in groups]
    for g in groups:
        slug = g.get("id")[5:]
        if g.get("id") == "logo" or slug not in c["members"]:
            out.append(f"{where}: <g id=\"{g.get('id')}\"> 不是成员 Logo（家族封面的 Logo 分组为 logo-<项目>，"
                       f"成员：{', '.join(c['members'])}）")
            continue
        if g.get("data-project") != slug:
            out.append(f"{where}: <g id=\"{g.get('id')}\"> 标注的项目 {g.get('data-project')!r} 应为 {slug}")
            continue
        label = f"{where} Logo（{slug}）"
        found = frame_errors(root, g, label) + group_errors(logo.Project(slug), g, label, read)
        out.extend(found)
        if not found and g.get("data-release") != c["releases"].get(slug):
            out.append(f"{where}: Logo（{slug}）标注的发布 {g.get('data-release')} 与 cover.toml 记录的 "
                       f"{c['releases'].get(slug)} 不一致（请用 {logo.cli_prefix()} cover sync-logo 更新，不要手改）")
    for slug in c["members"]:
        n = ids.count(f"logo-{slug}")
        if n != 1:
            out.append(f"{where}: 成员 {slug} 的 Logo 分组 <g id=\"logo-{slug}\"> 应有 1 个，实有 {n} 个")
    return out


# -- 设计稿规则 --------------------------------------------------------------------
COVER_SELECTOR_RE = re.compile(rf"\.(?!{ISOLATE_PREFIX})-?[A-Za-z_][\w-]*")
XLINK_HREF = f"{{{logo.XLINK_NS}}}href"


def cover_href(el: ET.Element) -> str | None:
    """SVG 2 和旧版引用必须指向同一资源，不能让渲染器按属性顺序决定。"""
    ref, legacy = el.get("href"), el.get(XLINK_HREF)
    if ref is not None and legacy is not None and ref != legacy:
        raise logo.LogoError("href 与 xlink:href 冲突，请只保留一个引用")
    return ref if ref is not None else legacy


def normalize_hrefs(root: ET.Element) -> None:
    """只在渲染副本上合并双引用，保留旧软件也能读取的 xlink:href。"""
    for el in root.iter():
        if XLINK_HREF in el.attrib:
            cover_href(el)
            el.attrib.pop("href", None)


def animated_element(el: ET.Element) -> bool:
    """设计稿和导入底图共用同一套静态检查。"""
    tag = el.tag.split("}")[-1]
    return (tag in logo.ANIMATION_TAGS or (tag == "style" and logo.animated_style("".join(el.itertext())))
            or bool(el.get("style") and logo.animated_style(el.get("style"))))


def cover_css_problems(text: str) -> list[str]:
    """封面自己的 <style> 中不是简单类选择器的部分（Logo 内部的类已加前缀，类选择器碰不到 Logo）。"""
    text = logo.mask_css(text)
    rules = CSS_RULE_RE.findall(text)
    rest = CSS_RULE_RE.sub("", text).strip()
    out = [rest] if rest else []  # 没有配对的花括号，或 @media 等嵌套规则
    for sel, _ in rules:
        out += [s.strip() for s in sel.split(",") if not COVER_SELECTOR_RE.fullmatch(s.strip())]
    return out


def validate_cover_canvas(root: ET.Element, where: str, canvas: dict) -> None:
    """封面检查和首页展示卡生成共用画布规则，尺寸以登记的画幅为准。"""
    if logo.validate_svg_canvas(root, where) != (0, 0, canvas["width"], canvas["height"]):
        raise logo.LogoError(f"{where}: viewBox 须为 0 0 {canvas['width']} {canvas['height']}（该画幅的画布）")


def check_cover_svg(path: Path, canvas: dict, assets: set[str], errors: list[str], staged: bool,
                    family: bool = False, colors: set[str] | None = None, used: set[str] | None = None,
                    data: bytes | None = None) -> ET.Element | None:
    """封面设计稿规则：画布尺寸固定；位图只能引用已登记素材；颜色不限；文字须转曲（参考线层除外）；
    禁止脚本、事件属性与外部资源。首页头图画幅（colors 给出时）另有：只用矢量，颜色限 colors（色板及配色）。
    返回与导出相同、已去掉参考线的根元素。"""
    r = logo.rel(path)
    try:
        if data is None:
            data = logo.staged_bytes(path) if staged else path.read_bytes()
        root = ET.fromstring(data or b"")
    except (ET.ParseError, LookupError, ValueError) as e:
        errors.append(f"{r}: XML 解析失败：{e}")
        return None
    try:
        validate_cover_canvas(root, r, canvas)
    except logo.LogoError as e:
        errors.append(str(e))
        return None
    check_cover_elements(root, r, errors, assets=assets, family=family, colors=colors, used=used)
    remove_guides(root)
    errors.extend(logo.svg_reference_errors(root, r))
    return root


def check_cover_elements(root: ET.Element, r: str, errors: list[str], *, assets: set[str],
                         family: bool = False, colors: set[str] | None = None, used: set[str] | None = None) -> None:
    """检查已读取的图稿或去掉参考线后的展示卡成品。"""
    def walk(el: ET.Element, in_guides: bool, in_logo: bool = False, in_tagline: bool = False) -> None:
        tag = el.tag.split("}")[-1]
        guides = in_guides or el.get("id") == "guides"
        # 发布嵌入的 Logo 自带的样式已隔离。只认会被指纹核对的分组（单品牌 logo、家族 logo-<成员>）：
        # <style> 不论写在哪里都作用于整份设计稿，放进别名分组也不能躲过下面的选择器检查
        gid = el.get("id") or ""
        mark = tag == "g" and (gid.startswith("logo-") if family else gid == "logo")
        if (in_guides and (mark or gid == "tagline")) or (gid == "guides" and (in_logo or in_tagline)):
            errors.append(f"{r}: 参考线与 Logo、标语分组不能相互嵌套")
        in_logo = in_logo or mark
        if tag in ("script", "foreignObject"):
            errors.append(f"{r}: 禁止 <{tag}>")
        if animated_element(el):
            errors.append(f"{r}: <{tag}> 静态封面不能含动画或过渡效果")
        try:
            href = cover_href(el)
            if tag == "image" and not href:
                errors.append(f"{r}: <image> 缺少图片引用")
        except logo.LogoError as e:
            errors.append(f"{r}: <{tag}> {e}")
        if tag in ("text", "tspan", "textPath") and not guides:
            errors.append(f"{r}: <{tag}> 文字须转曲（{logo.cli_prefix()} outline）；只有参考线层可以用文字标注")
        if colors is not None and not guides:
            if tag == "image":
                errors.append(f"{r}: 首页头图只能用矢量，不能放位图 <image>")
            for attr, val in el.attrib.items():
                for prop, v in logo.attribute_colors(attr, val):
                    logo.check_color_value(v, colors, f"{r} <{tag} {prop}>", errors)
            if tag == "style" and el.text:
                for prop, v in logo.style_colors(el.text):
                    logo.check_color_value(v, colors, f"{r} <style {prop}>", errors)
        for attr, val in el.attrib.items():
            name = attr.split("}")[-1]
            if name.lower().startswith("on"):
                errors.append(f"{r}: <{tag} {name}> 禁止事件属性")
            elif (logo.external_css(val) if name == "style" else logo.EXTERNAL_CSS_RE.search(val)):
                errors.append(f"{r}: <{tag} {name}> 禁止引用外部资源")
            elif name == "href" and not val.startswith("#"):
                if tag != "image" or attr not in ("href", XLINK_HREF):
                    errors.append(f"{r}: 禁止外部引用 {val}")
                elif val not in assets:
                    errors.append(f"{r}: 位图 {val} 未登记（{logo.cli_prefix()} cover asset 登记来源与授权后再引用）")
                elif used is not None:
                    used.add(val)
        if tag == "style" and el.text and logo.external_css(el.text):
            errors.append(f"{r}: <style> 禁止 @import 或引用外部资源")
        if tag == "style" and el.text and not in_logo:
            bad = cover_css_problems(el.text)
            if bad:
                errors.append(f"{r}: 封面 <style> 只能用类选择器（如 .title），收到 {bad[0]!r}——"
                              f"元素、id、通配等选择器会改到 Logo 的外观")
        for child in el:
            walk(child, guides, in_logo, in_tagline or gid == "tagline")

    walk(root, False)


def artwork_errors(p: "logo.Project | Family", root: ET.Element, where: str, c: dict, read) -> list[str]:
    """去掉参考线后核对成品里的标志和标语来源，封面与首页展示卡共用。"""
    if is_family(p):
        return family_logo_errors(p, root, where, c, read)
    found = logo_errors(p, root, where, read)
    if not found:
        g = next(el for el in root.iter(f"{{{logo.SVG_NS}}}g") if el.get("id") == "logo")
        if g.get("data-release") != c.get("release"):
            found.append(f"{where}: Logo 标注的发布 {g.get('data-release')} 与 cover.toml 记录的 "
                         f"{c.get('release')} 不一致（请用 {logo.cli_prefix()} cover sync-logo 更新，不要手改）")
    return found + tagline_errors(p, root, where, read)


def readme_colors(p: "logo.Project") -> set[str]:
    """首页头图的颜色限于色板及各配色的映射色。"""
    colors = set(p.palette.values())
    for mode in p.cfg.get("color_modes", {}).get("modes", ["color"]):
        try:
            colors.update(p.mode_map(mode).values())
        except logo.LogoError:
            pass
    return colors


def check_covers(p: "logo.Project", errors: list[str], warnings: list[str], staged: bool = False) -> None:
    """检查项目的全部封面。"""
    try:
        load_config()
    except logo.LogoError:
        return  # 平台登记的问题由 check_platforms 报告
    for cdir in project_covers(p):
        if not staged or logo.staged_dir(cdir):  # 提交检查只看将提交的封面；整个未暂存的封面不在提交中
            check_cover(p, cdir, errors, warnings, staged)


def family_members_ok(fam: Family, c: dict, where: str, errors: list[str]) -> bool:
    """家族封面的成员：至少两个、都属于该系列、各自记录的发布存在。"""
    import series  # 延迟导入：series.py 依赖 logo
    members, rels = c.get("members"), c.get("releases")
    if not isinstance(members, list) or not isinstance(rels, dict) or len(members) < 2:
        errors.append(f"{where}: 家族封面须有 members（至少两个成员）与 releases")
        return False
    if not all(isinstance(s, str) and logo.SLUG_RE.fullmatch(s) for s in members) or len(set(members)) != len(members):
        errors.append(f"{where}: 家族封面的 members 须为互不重复的项目短名")
        return False
    ok = True
    for slug in members:
        try:
            proj = logo.Project(slug)
        except logo.LogoError:
            errors.append(f"{where}: 成员 {slug} 不存在")
            ok = False
            continue
        if (series.membership(proj) or {}).get("id") != fam.sid:
            errors.append(f"{where}: {slug} 不是系列 {fam.sid} 的成员")
            ok = False
        try:
            proj.release_dir(rels.get(slug, ""))
        except logo.LogoError:
            errors.append(f"{where}: 成员 {slug} 所用发布 {rels.get(slug)!r} 不存在")
            ok = False
    return ok


def check_family_covers(errors: list[str], warnings: list[str], staged: bool = False) -> None:
    """检查各系列的家族封面（<设计仓库>/_series/<系列>/covers/）。"""
    import series  # 延迟导入：series.py 依赖 logo
    try:
        load_config()
    except logo.LogoError:
        return
    for sid in series.all_series():
        fam = Family(sid)
        for cdir in project_covers(fam):
            if not staged or logo.staged_dir(cdir):
                check_cover(fam, cdir, errors, warnings, staged)


def skeleton_notes(cdir: Path, c: dict, staged: bool = False) -> list[str]:
    """套用骨架的封面：内容仍是骨架原文、骨架之后被修改（不渲染；check 与 status 共用）。"""
    out = []
    ratios = load_config()["ratios"]
    for svg in (s for s in cover_files(cdir, staged, ".svg") if s.stem in ratios):
        try:
            root = ET.fromstring(logo.staged_bytes(svg) or b"") if staged else ET.parse(svg).getroot()
        except ET.ParseError:
            continue  # 解析失败由 check 报告
        body = next((el for el in root.iter() if el.get("id") == "content"), None)
        if body is not None and body.get(SKELETON_ATTR) and len(body) and content_print(body) == body.get(SKELETON_ATTR):
            out.append(f"{logo.rel(svg)}: 关键内容仍是骨架原文（来自 {c.get('skeleton')}）；请按 cover.md 替换标题等文案")
    for name, sha in c.get("skeleton_sha", {}).items():  # 套用后骨架又被修改：提醒对照调整
        src = skeleton_dir(c.get("skeleton", "")) / name
        data = logo.staged_bytes(src) if staged else src.read_bytes() if src.is_file() else None
        if data is None or skeleton_print(logo.decode_utf8(data, src)) != sha:
            out.append(f"{logo.rel(cdir)}: 所套用的骨架 {c.get('skeleton')}/{name} 已{'删除' if data is None else '修改'}，"
                       "可对照调整本封面")
    return out


class CoverSnapshot:
    """预览和导出共用。按检查时读到的字节保存临时副本，多画幅共用的素材只存一次。"""

    def __init__(self, cdir: Path, root: Path):
        self.cdir, self.root = cdir, root / cdir.name  # 提醒中的 sync-logo 命令要保留真实封面编号
        self.root.mkdir()
        self.digests: dict[Path, str] = {}

    def read(self, path: Path) -> bytes | None:
        dst = self.root / path.relative_to(self.cdir)
        if path in self.digests:
            return dst.read_bytes()
        if not path.is_file():
            return None
        data = path.read_bytes()
        dst.parent.mkdir(exist_ok=True)
        dst.write_bytes(data)
        self.digests[path] = hashlib.sha256(data).hexdigest()
        return data

    def verify(self) -> None:
        for path, digest in self.digests.items():
            if not path.is_file() or logo.sha256_file(path) != digest:
                raise logo.LogoError(f"{logo.rel(path)}: 处理期间封面输入发生变化，请核对后重试")


def check_assets(files: list[Path], used: set[str], errors: list[str], warnings: list[str],
                 staged: bool, snapshot: CoverSnapshot | None) -> dict[str, bytes]:
    """双向核对所有登记，只解码实际引用的图片，并保留本次校验过的字节供成品检查。"""
    errors.extend(logo.image_pair_errors(files, staged))
    photos = {}
    paths = set(files)
    read = logo.staged_bytes if staged else (lambda x: x.read_bytes() if x.is_file() else None)
    for img in files:
        if img.suffix.lower() not in ASSET_SUFFIXES:
            continue
        if not re.fullmatch(r"\d{3}-[a-z0-9-]+", img.stem):
            errors.append(f"{logo.rel(img)}: 素材未登记，请用 {logo.cli_prefix()} cover asset 登记")
            continue
        referenced = f"assets/{img.name}" in used
        load = snapshot.read if snapshot and referenced else read
        md = img.with_suffix(".md")
        if md not in paths:
            continue  # 单边登记已经报错
        record = load(md)
        if record is None:
            errors.append(f"{logo.rel(img)}: 素材未登记（缺少 {md.name}" + ("或未暂存" if staged else "")
                          + f"；用 {logo.cli_prefix()} cover asset 登记）")
            continue
        # 旧说明可能只有摘要。只核对初始登记区，允许字段和冒号之间留空格。
        header = re.split(r"(?m)^##\s", record.decode("utf-8", errors="replace"), maxsplit=1)[0]
        names = re.findall(r"(?m)^[ \t]*(?:[-*+][ \t]*)?\*\*文件\*\*[ \t]*[:：](.*)$", header)
        if any(name.strip() not in {img.name, f"`{img.name}`"} for name in names):
            errors.append(f"{logo.rel(md)}: 登记的文件名与素材 {img.name} 不一致")
        m = re.search(r"sha256\*\*[ \t]*[:：]\s*([0-9a-f]{64})\b", header)
        if referenced or staged:
            data = load(img)
            if data is None:
                errors.append(f"{logo.rel(img)}: 缺少素材原件")
                continue
            digest = hashlib.sha256(data).hexdigest()
        else:
            digest = logo.sha256_file(img)
        if not m or m.group(1) != digest:
            errors.append(f"{logo.rel(img)}: 内容与登记的 sha256 不符（素材登记后不可替换，换图请重新登记）")
            continue
        if referenced:
            try:
                if warning := check_static_image(data, logo.rel(img)):
                    warnings.append(warning)
                photos[f"assets/{img.name}"] = data
            except logo.LogoError as e:
                errors.append(str(e))
    return photos


def check_cover(p: "logo.Project", cdir: Path, errors: list[str], warnings: list[str], staged: bool = False,
                *, snapshot: CoverSnapshot | None = None) -> None:
    """检查一个封面：元数据、画幅稿规则、Logo 指纹、素材登记，以及校对提醒（提交检查与导出共用）。"""
    plats, ratios = platforms_by_id(), load_config()["ratios"]
    where = logo.rel(cdir)
    try:
        cfg = cover_cfg(cdir, snapshot.read if snapshot else None)
        c = cfg["cover"]
        targets = list(c["platforms"])
    except (logo.LogoError, KeyError) as e:
        errors.append(f"{where}/cover.toml 无效：{e}")
        return
    unknown = [t for t in targets if t not in plats]
    if unknown:
        errors.append(f"{where}/cover.toml: 未登记的平台 {', '.join(unknown)}（{logo.cli_prefix()} cover platforms 查看）")
        return
    if is_family(p):
        if not family_members_ok(p, c, f"{where}/cover.toml", errors):
            return
    else:
        try:
            p.release_dir(c.get("release", ""))
        except logo.LogoError:
            errors.append(f"{where}/cover.toml: 所用 Logo 发布 {c.get('release')!r} 不存在")
    files = cover_files(cdir / "assets", staged)
    assets = {f"assets/{img.name}" for img in files if img.suffix.lower() in ASSET_SUFFIXES}
    used: set[str] = set()
    need = needed_ratios(targets)
    for key in need:
        if not logo.present(cdir / f"{key}.svg", staged):
            errors.append(f"{where}: 缺少画幅稿 {key}.svg（目标平台需要）" + ("（未暂存）" if staged else ""))
    readme = readme_ratios()
    read = logo.staged_bytes if staged else (lambda x: x.read_bytes() if x.exists() else None)
    colors = None if is_family(p) else readme_colors(p)
    darks, designs = [], []
    for svg in cover_files(cdir, staged, ".svg"):  # 目录里的每一份设计稿都按规则检查，不只是目标平台需要的
        ratio, dark = design_ratio(svg)
        if ratio not in ratios:
            errors.append(f"{logo.rel(svg)}: {svg.stem} 不是已登记的画幅（可选：{', '.join(ratios)}）")
            continue
        if dark and (ratio not in readme or is_family(p)):
            errors.append(f"{logo.rel(svg)}: 只有首页头图画幅（{', '.join(sorted(readme))}）可以有深色稿")
            continue
        if dark:
            darks.append(ratio)
            if not logo.present(cdir / f"{ratio}.svg", staged):
                errors.append(f"{logo.rel(svg)}: 深色稿须有对应的浅色稿 {ratio}.svg")
        if ratio not in need:
            warnings.append(f"{logo.rel(svg)}: 当前目标平台不需要画幅 {ratio}"
                            f"（若是为新平台预备，可用 {logo.cli_prefix()} cover retarget 加入目标平台）")
        data = (snapshot.read(svg) if snapshot else read(svg)) or b""
        root = check_cover_svg(svg, ratios[ratio], assets, errors, staged, is_family(p),
                               colors if ratio in readme else None, used, data)
        if root is None:
            continue
        errors.extend(artwork_errors(p, root, logo.rel(svg), c, read))
        designs.append((svg, ratio, root))
        if is_family(p):
            fonts = {f.get("id") for f in logo.load_fonts()}  # 家族封面不属于项目：转曲字体只须已登记
            text = data.decode("utf-8", errors="replace")
            for fid in sorted(set(logo.OUTLINE_FONT_RE.findall(text)) - fonts):
                errors.append(f"{logo.rel(svg)}: 转曲所用字体 {fid} 未在 fonts.toml 登记")
        elif ratio in readme:  # 宣传资料不自排标语：与登记标语相同的转曲文字只能在标语分组里
            import taglines  # 延迟导入：taglines.py 依赖 logo
            text = logo.decode_utf8(data, svg)
            for t in outside_slogan(text, taglines.slogan_of(p, c.get("release", ""), read)):
                errors.append(f"{logo.rel(svg)}: 转曲文字“{t}”是登记的标语，只能来自标语分组"
                              f'（<g id="tagline">，由生效的标语图嵌入），不能自排')
    photos = check_assets(files, used, errors, warnings, staged, snapshot)
    missing_dark = [r for r in need if r in readme and darks and r not in darks]
    if missing_dark:
        errors.append(f"{where}: 首页头图有深色稿时，每个首页头图画幅都要有（缺少 "
                      f"{', '.join(r + DARK_SUFFIX + '.svg' for r in missing_dark)}）")
    source = snapshot.root if snapshot else cdir
    notes = skeleton_notes(source, c, staged)
    if not any(e.startswith(where) for e in errors):  # 已有结构错误时，渲染类提醒不可靠，跳过
        marks = [f"logo-{s}" for s in c["members"]] if is_family(p) else ["logo"]
        for svg, ratio, root in designs:
            on_ratio = [plats[t] for t in targets if plats[t]["ratio"] == ratio]
            for pl in on_ratio or [{"id": "预备画幅", **ratios[ratio]}]:
                errors.extend(visibility_errors(root, logo.rel(svg), pl, marks, photos))
        notes.extend(cover_warnings(p, source, staged))
    warnings.extend(note.replace(logo.rel(source), where) for note in notes)


# -- 渲染：去掉参考线，按平台“铺满后居中裁切”（预览与导出共用同一套） ----------------
def design_root(cdir: Path, ratio: str, dark: bool = False, *, canvas: Path | None = None) -> ET.Element:
    """合并双引用，可选先渲染带参考线的校对画布，再从同一副本去掉参考线。"""
    root = ET.parse(cdir / f"{ratio}{DARK_SUFFIX if dark else ''}.svg").getroot()
    normalize_hrefs(root)
    if canvas is not None:
        logo.render_text(ET.tostring(root, encoding="unicode"), canvas, width=900, resources=cdir)
    remove_guides(root)
    return root


def remove_guides(root: ET.Element) -> None:
    for parent in list(root.iter()):
        for child in list(parent):
            if child.get("id") == "guides":
                parent.remove(child)


def platform_svg(root: ET.Element, platform: dict, overlay: bool = False) -> str:
    """把（已去参考线的）设计稿装进平台尺寸的外框，按比例铺满后居中裁切；overlay 时叠加安全区与遮挡区。"""
    w, h = platform["width"], platform["height"]
    inner = ET.fromstring(ET.tostring(root))
    normalize_hrefs(inner)
    for k, v in (("x", "0"), ("y", "0"), ("width", str(w)), ("height", str(h)),
                 ("preserveAspectRatio", "xMidYMid slice")):
        inner.set(k, v)
    outer = ET.Element(f"{{{logo.SVG_NS}}}svg", {"viewBox": f"0 0 {w} {h}"})
    outer.append(inner)
    if overlay:
        stroke = str(max(w, h) / 300)
        for box in platform.get("occlusions", []):
            ET.SubElement(outer, f"{{{logo.SVG_NS}}}rect", {
                "x": str(box[0]), "y": str(box[1]), "width": str(box[2]), "height": str(box[3]),
                "fill": "#FF0000", "fill-opacity": "0.35", "stroke": "#FF0000", "stroke-width": stroke})
        if "safe" in platform:
            x, y, bw, bh = platform["safe"]
            ET.SubElement(outer, f"{{{logo.SVG_NS}}}rect", {
                "x": str(x), "y": str(y), "width": str(bw), "height": str(bh),
                "fill": "none", "stroke": "#2DBE60", "stroke-width": stroke})
    return ET.tostring(outer, encoding="unicode")


def render_platform(cdir: Path, root: ET.Element, platform: dict, out: Path, width: int | None = None,
                    overlay: bool = False) -> Path:
    """渲染某平台的成品（默认平台像素尺寸；width 给出时按宽度缩放，用于缩略图）。"""
    return logo.render_text(platform_svg(root, platform, overlay), out, resources=cdir,
                            width=width or platform["width"], height=None if width else platform["height"])


@functools.cache
def _visibility_renderer() -> str:
    return logo.resvg_version()


def visibility_errors(root: ET.Element, where: str, platform: dict, marks: list[str],
                      photos: dict[str, bytes], *, read_only: bool = False) -> list[str]:
    """逐个隐藏必需标志，核对它在平台裁切后的成品中确实留下像素。局部裁切和小尺寸仍只提醒。"""
    text = platform_svg(root, platform)
    used = {ref: photos[ref] for el in root.iter() if (ref := cover_href(el)) in photos}

    def invisible() -> list[str]:
        missing = []
        scene = ET.fromstring(text)
        with tempfile.TemporaryDirectory() as td:
            directory = Path(td)
            for ref, data in used.items():  # 提交时必须使用暂存的照片，不能读工作区同名文件
                (directory / ref).parent.mkdir(exist_ok=True)
                (directory / ref).write_bytes(data)

            def render(name: str) -> Path:
                return logo.render_text(ET.tostring(scene, encoding="unicode"), directory / name,
                                        resources=directory, width=platform["width"], height=platform["height"])

            full = render("full.png")
            for g in scene.iter(f"{{{logo.SVG_NS}}}g"):
                if g.get("id") in marks:
                    g.set("display", "none")
                    # 同色边缘抗锯齿可能留下 1 级舍入差。逐通道取最大绝对差，包括透明度，
                    # 不按整图平均，避免误伤只剩很少可见像素的局部裁切。
                    diff = logo.run(["magick", str(full), str(render("hidden.png")), "-alpha", "on",
                                     "-channel", "RGBA", "-metric", "PAE", "-compare",
                                     "-format", "%[distortion]", "info:"], capture=True)
                    if not 0 <= (peak := float(diff)) <= 1:
                        raise logo.LogoError("像素对照结果无效")
                    if peak <= 1 / 255 + 1e-8:  # magick 输出的小数有舍入
                        missing.append(g.get("id"))
                    del g.attrib["display"]
        return missing

    try:
        digests = {ref: hashlib.sha256(data).hexdigest() for ref, data in used.items()}
        key = "cover-visibility-v2|" + json.dumps([_visibility_renderer(), marks, digests, text],
                                                 sort_keys=True, ensure_ascii=False)
        if read_only:  # index --preview 共用展示卡生成路径，冷缓存也不得落盘
            digest = hashlib.sha256(key.encode("utf-8")).hexdigest()
            cache = logo.load_cache(logo.STRUCTURE_CACHE)
            hidden = cache[digest] if digest in cache else invisible()
        else:
            hidden = logo.cached(key, invisible)
    except (logo.LogoError, ValueError) as e:
        return [f"{where}: 无法核对 {platform['id']} 成品中的 Logo：{e}"]
    return [f'{where}: <g id="{gid}"> 在 {platform["id"]} 成品中没有可见像素，请核对位置、裁切、遮挡和底色'
            for gid in hidden]


def image_chunks(data: bytes, kind: str):
    """按分段边界读取图片，避免把像素或附加信息里的同名字符串认作动画。"""
    if kind == "jpg":
        i = 0
        while m := JPEG_MARK.search(data, i):
            at, mark = m.start(), data[m.start() + 1]
            i = at + (2 if mark in (0x01, 0xD8, 0xD9) else 2 + int.from_bytes(data[at + 2:at + 4], "big"))
            yield mark, at, i
            if mark == 0xD9:
                break
    elif kind == "png":
        i = 8
        while i < len(data):
            name, end = data[i + 4:i + 8], i + 12 + int.from_bytes(data[i:i + 4], "big")
            yield name, i, end
            if name == b"IEND":
                break
            i = end
    elif kind == "webp":
        i, limit = 12, min(len(data), 8 + int.from_bytes(data[4:8], "little"))
        while i < limit:
            size = int.from_bytes(data[i + 4:i + 8], "little")
            end = min(limit, i + 8 + size + size % 2)
            yield data[i:i + 4], i, end
            i = end


def _compatible_jpeg_scans(data: bytes) -> bool:
    """同一条 SOS 警告也可能意味着 resvg 会略过整张照片。只兼容顺序 JPEG 把 Se 从 63 写成 0。"""
    compatible = False
    for mark, start, end in image_chunks(data, "jpg"):
        if mark != 0xDA:
            continue
        if end > len(data) or end < start + 10 or end != start + 8 + 2 * data[start + 4]:
            return False
        params = data[end - 3:end]  # Ss、Se、Ah/Al
        if params == b"\0\0\0":
            compatible = True
        elif params != b"\0\x3f\0":
            return False
    return compatible


def decode_picture(data: bytes, kind: str, *options: str, timeout: float | None = None) -> tuple[list[int], bool, str]:
    """完整解一遍原件，返回（宽高，末尾是否有多余字节，残缺时解码器的原话）。

    残缺的图片有时也只给警告并返回成功，须逐条核对提示。只有警告时，去掉色彩配置、时间等附带信息再解一遍，
    剩下的提示才与画面有关。
    """
    import importer  # 延迟导入：importer.py 依赖 logo

    def decode(picture: bytes) -> tuple[list[int], list[str], list[str]]:
        result = subprocess.run(["magick", *importer.MAGICK_LIMITS, *options, f"{kind}:-", "-format", "%w %h ", "info:"],
                                input=picture, capture_output=True, timeout=timeout)
        warnings, errors = [], []
        for line in result.stderr.decode("utf-8", errors="replace").splitlines():
            note = MAGICK_NOTE.fullmatch(re.sub(r" `[^`']*'", "", line))  # `…' 里是本机临时路径，不对外显示
            if note and note[2] == "warning":
                warnings.append(note[1])
            else:
                errors.append(note[1] if note else "无法识别的提示")
        if result.returncode and not errors:
            errors.append(f"退出码 {result.returncode}")
        return [int(n) for n in result.stdout.split()], warnings, errors

    size, warnings, errors = decode(data)
    if warnings and not errors:
        size, warnings, errors = decode(bare_image(data, kind))
    if kind == "jpg" and SOS_NOTE in warnings and _compatible_jpeg_scans(data):
        warnings = [w for w in warnings if w != SOS_NOTE]
    problems = errors or [w for w in warnings if not HARMLESS_NOTE.fullmatch(w) and not EXTRA_NOTE.fullmatch(w)]
    return size, any(map(EXTRA_NOTE.fullmatch, warnings)), problems[0] if problems else ""


def check_static_image(data: bytes, where: str, *, registering: bool = False) -> str | None:
    """用图片本身的字节完整解码，不替用户抽帧或修复原件。

    照片末尾有多余字节时画面可能完整，也可能残缺，机器分不出来，只在登记和导入时请用户看图，之后不反复提醒。
    """
    import importer  # 延迟导入：importer.py 依赖 logo
    kind = importer.sniff(data)
    if kind not in IMAGE_TYPES:
        raise logo.LogoError(f"{where}: 认不出图片格式，请使用单帧 PNG、JPG 或 WebP")
    warning = None
    for mark, i, end in image_chunks(data, kind):
        if kind == "jpg":
            if 0xC0 <= mark <= 0xCF and mark not in (0xC4, 0xC8, 0xCC):  # 帧头 SOF
                if data[i + 9:i + 10] == b"\x04":
                    warning = f"{where}: CMYK 等四分量 JPEG 在不同软件中可能偏色，建议另存为 RGB 并核对颜色"
                break
        elif (mark in (b"acTL", b"fcTL", b"fdAT", b"ANIM", b"ANMF")
              or (mark == b"VP8X" and i + 8 < end and data[i + 8] & 2)):
            raise logo.LogoError(f"{where}: 静态封面不能使用动画，请确认画面后另存为单帧图片并重新登记")
    try:
        _, extra, problem = decode_picture(data, kind)
    except FileNotFoundError:
        raise logo.LogoError("找不到命令：magick，请先安装")
    if problem:
        raise logo.LogoError(f"{where}: 图片无法完整解码，请核对原件，换图须重新登记。解码器提示：{problem}")
    if extra and registering:
        warning = f"{warning}。{EXTRA_BYTES}" if warning else f"{where}: {EXTRA_BYTES}"
    return warning


def bare_image(data: bytes, kind: str) -> bytes:
    """只留画面数据（原样保留，不重新压缩），去掉拍摄方向、位置、说明、色彩配置和附在文件末尾的内容。
    导出 PNG 时不看这些，浏览器却会照着旋转、调色，两边画面就不一致；位置等信息也不该随封面发出去。"""
    out, i = bytearray(), 0
    if kind == "jpg":
        for mark, at, end in image_chunks(data, kind):
            out += data[i:at]
            if mark == 0xD9:  # 画面到此结束，手机照片后面可能还附着视频
                return bytes(out) + b"\xff\xd9"
            i = end
            if mark in (0xE0, 0xEE) or not (0xE0 <= mark <= 0xEF or mark == 0xFE):  # 附带信息只留解码要用的两种
                out += data[at:i]
        return bytes(out) + data[i:]
    if kind == "png":
        out = bytearray(data[:8])
        for name, i, end in image_chunks(data, kind):
            if name in (b"IHDR", b"PLTE", b"tRNS", b"IDAT", b"IEND"):
                out += data[i:end]
        return bytes(out)
    for name, i, end in image_chunks(data, kind):
        if name == b"VP8X":
            if i + 8 >= end:
                raise logo.LogoError("WebP 图片头损坏")
            out += data[i:i + 8] + bytes([data[i + 8] & ~0x2C]) + data[i + 9:end]  # 去掉“含色彩配置 / Exif / XMP”的标记
        elif name in (b"VP8 ", b"VP8L", b"ALPH", b"ANIM", b"ANMF"):  # 普通概念图可保留动画
            out += data[i:end]
    return b"RIFF" + (len(out) + 4).to_bytes(4, "little") + b"WEBP" + bytes(out)


def finished_svg(cdir: Path, root: ET.Element, platform: dict) -> tuple[str, set[str]]:
    """某平台的成品 SVG，单个文件就能用：（已去参考线的）设计稿引用的图片一并写进文件。返回 (SVG 文本, 写进的图片)。
    平台与画布比例一致时保留设计稿的图层，方便在设计软件里打开；要裁切时与 PNG 用同一个外框，两者画面才一致。"""
    import importer  # 延迟导入：importer.py 依赖 logo
    canvas = load_config()["ratios"][platform["ratio"]]
    whole = platform["width"] * canvas["height"] == platform["height"] * canvas["width"]
    out = ET.fromstring(ET.tostring(root, encoding="unicode") if whole else platform_svg(root, platform))
    normalize_hrefs(out)
    used = set()
    for el in out.iter():
        ref = cover_href(el)
        if not ref or ref.startswith("#"):
            continue
        if el.tag.split("}")[-1] != "image":
            raise logo.LogoError(f"成品 SVG 不能引用外部资源 {ref}")
        img = cdir / ref
        data = img.read_bytes()
        check_static_image(data, logo.rel(img))
        kind = importer.sniff(data)  # 扩展名可能与内容不符，写错类型会显示不出来
        el.attrib.pop("href", None)
        text = base64.b64encode(bare_image(data, kind)).decode("ascii")
        el.set(XLINK_HREF, f"data:{IMAGE_TYPES[kind]};base64,{text}")  # 旧软件只认 xlink:href
        used.add(img.name)
    if any(not val.startswith(("#", "data:image/")) for el in out.iter() for key, val in el.attrib.items()
           if key.split("}")[-1] == "href"):
        raise logo.LogoError("成品 SVG 仍有未嵌入的外部引用，请核对设计稿")
    return ET.tostring(out, encoding="unicode") + "\n", used


def has_transparency(png: Path) -> bool:
    val = logo.run(["magick", str(png), "-alpha", "extract", "-format", "%[fx:minima]", "info:"], capture=True)
    try:
        minimum = float(val.strip())
        if 0 <= minimum <= 1:
            return minimum < 0.99
    except ValueError:
        pass
    raise logo.LogoError(f"{png.name} 透明度检测结果无效，未导出")


def cover_targets(p: "logo.Project", snapshot: CoverSnapshot, names: list[str]) -> tuple[dict, list[dict]]:
    """校验封面设计稿（违反规则时拒绝），返回 (cover.toml, 要处理的平台)。"""
    errors: list[str] = []
    warnings: list[str] = []
    check_cover(p, snapshot.cdir, errors, warnings, snapshot=snapshot)
    if errors:
        raise logo.LogoError("封面未通过检查：\n  " + "\n  ".join(errors))
    snapshot.verify()
    for w in warnings:
        print(f"⚠ {w}")
    cfg = cover_cfg(snapshot.root)
    targets = cfg["cover"]["platforms"]
    bad = [n for n in names if n not in targets]
    if bad:
        raise logo.LogoError(f"不是该封面的目标平台：{', '.join(bad)}（目标：{', '.join(targets)}）")
    plats = platforms_by_id()
    return cfg, [plats[t] for t in dict.fromkeys(names or targets)]


@logo.project_lock()
def cmd_preview(a) -> None:
    p = owner_of(a.slug)
    with tempfile.TemporaryDirectory() as td:
        preview(p, CoverSnapshot(cover_dir(p, a.cover), Path(td)), a.platforms)


def preview(p, snapshot: CoverSnapshot, names: list[str]) -> None:
    cdir, source = snapshot.cdir, snapshot.root
    cfg, platforms = cover_targets(p, snapshot, names)
    out_dir = (logo.CACHE / "_series" / p.sid if is_family(p) else logo.CACHE / p.slug) / "covers" / cdir.name
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)
    rows, order = [], []
    jobs = [(r, False) for r in load_config()["ratios"] if any(pl["ratio"] == r for pl in platforms)]
    jobs += [(r, True) for r, _ in list(jobs) if (source / f"{r}{DARK_SUFFIX}.svg").exists()]  # 首页头图的深色稿
    for ratio, dark in jobs:
        on_ratio = [pl for pl in platforms if pl["ratio"] == ratio]
        name = ratio + (DARK_SUFFIX if dark else "")
        canvas = out_dir / f"{name}-canvas.png"
        root = design_root(source, ratio, dark, canvas=canvas)
        crops, thumbs = [], []
        for pl in on_ratio:
            tag = pl["id"] + (DARK_SUFFIX if dark else "")
            crops.append(render_platform(source, root, pl, out_dir / f"{tag}.png", width=600, overlay=True))
            thumbs.append(render_platform(source, root, pl, out_dir / f"{tag}-thumb.png", width=thumb_width(pl)))
        row = out_dir / f"row-{name}.png"
        logo.run(["magick", "montage", str(canvas), *map(str, crops), *map(str, thumbs), "-tile",
                  f"{1 + 2 * len(on_ratio)}x", "-geometry", "+8+8", "-background", "#DDDDDD", str(row)])
        rows.append(row)
        order.append(f"{name}：画布 | " + " | ".join(f"{pl['id']} 裁切" for pl in on_ratio)
                     + " | " + " | ".join(f"{pl['id']} 缩略图" for pl in on_ratio))
    sheet = out_dir / "preview.png"
    logo.run(["magick", *map(str, rows), "-background", "#BBBBBB", "-gravity", "north", "-splice", "0x6",
              "-gravity", "west", "-append", str(sheet)])  # 分隔条加在每行顶部，各行左对齐
    snapshot.verify()
    print(f"预览：{logo.rel(sheet)}（单张图在同一目录）")
    print("每行一个画幅，从左到右：" + "\n  ".join([""] + order))
    print(f"红色为平台遮挡区（头像、按钮等），绿框为平台安全区；缩略图为手机上的常见显示宽度"
          f"（横幅 {rules()['thumb_width_landscape']}px、竖版/方形 {rules()['thumb_width_portrait']}px）")
    for w in stale_exports(p, cdir, cfg):
        print(f"⚠ {w}")


def export_images(dist: Path) -> list[Path]:
    """只清点实际存在的成品，不按清单中的路径读文件。"""
    if not dist.is_dir():
        return []
    return sorted(f for f in dist.iterdir() if f.suffix in (".png", ".svg") and f.is_file())


@logo.project_lock()
def cmd_export(a) -> None:
    p = owner_of(a.slug)
    with tempfile.TemporaryDirectory() as td:
        export(p, CoverSnapshot(cover_dir(p, a.cover), Path(td)), a)


def export(p, snapshot: CoverSnapshot, a) -> None:
    import indexing  # 与配置和首页共用文件组替换、回读和回滚
    cdir, source = snapshot.cdir, snapshot.root
    cfg, platforms = cover_targets(p, snapshot, a.platforms)
    dist = p.dir / "dist" / "covers" / cdir.name
    dist.mkdir(parents=True, exist_ok=True)
    jobs = {}
    for pl in platforms:
        if a.format in (None, "png"):
            jobs[dist / f"{pl['id']}-{pl['width']}x{pl['height']}.png"] = pl
        if a.format in (None, "svg"):
            jobs[dist / f"{pl['id']}.svg"] = pl
    manifest_path = dist / "manifest.json"
    # 逐个预检所有目标（含清单），非普通文件在渲染前就停。只替换点名的文件。
    before = {path: indexing._read(path) for path in [*jobs, manifest_path]}
    old = read_manifest(dist)
    designs = {pl["ratio"]: f"{pl['ratio']}.svg" for pl in platforms}
    roots = {ratio: design_root(source, ratio) for ratio in designs}
    assets = {ratio: {ref: snapshot.digests[cdir / ref] for el in root.iter()
                      if (ref := cover_href(el)) and ref.startswith("assets/")} for ratio, root in roots.items()}
    after, records, warnings, photos = {}, {}, [], set()
    origin = {"release": cfg["cover"].get("release") or cfg["cover"].get("releases"), "git_head": logo.short_head("projects"),
              "system_head": logo.short_head("system"), "renderer": logo.resvg_version()}
    with tempfile.TemporaryDirectory(dir=dist.parent, prefix=".build-") as td:
        for path, pl in jobs.items():
            root = roots[pl["ratio"]]
            if path.suffix == ".png":
                png = render_platform(source, root, pl, Path(td) / path.name)
                if has_transparency(png):
                    warnings.append(f"{path.name} 含透明区域：多数平台会以黑或白显示透明处，封面通常应铺满底色")
                after[path] = png.read_bytes()
            else:
                text, used = finished_svg(source, root, pl)
                photos |= used
                after[path] = text.encode("utf-8")
            design = designs[pl["ratio"]]
            records[path.name] = {"sha256": hashlib.sha256(after[path]).hexdigest(), "platform": pl["id"],
                                  "design": design, "design_sha256": snapshot.digests[cdir / design],
                                  "assets": assets[pl["ratio"]], **origin}
    # 部分导出只沿用仍与成品匹配的原记录，不能把外部改动算在上次导出名下。
    for path in export_images(dist):
        if path not in jobs:
            digest = logo.sha256_file(path)
            prev = old.get(path.name, {})
            records[path.name] = prev if prev.get("sha256") == digest else {"sha256": digest, "design": None}
    manifest = {"project": p.slug, "repository": logo.REPOSITORY_ID, "cover": cdir.name,
                "title": cfg["cover"]["title"], "files": dict(sorted(records.items()))}
    after[manifest_path] = (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    snapshot.verify()
    with indexing.replace_group(before, after):
        if any(indexing._read(path) != data for path, data in after.items()):
            raise logo.LogoError("导出期间成品或清单发生变化，请核对后重试")
        warnings.extend(stale_exports(p, cdir, cfg))
        snapshot.verify()
    print(f"已导出 {', '.join(path.name for path in jobs)} → {logo.rel(dist)}（不提交）")
    if photos:
        print(f"SVG 里带有整张图片 {', '.join(sorted(photos))}，发给别人前请核对素材说明里的授权"
              "。裁切后看不见的部分也能取出，请同时核对隐私信息。")
    for w in warnings:
        print(f"⚠ {w}")


def read_manifest(dist: Path) -> dict[str, dict]:
    """读取已导出封面的逐张记录 {文件名: 来源}；没有或无法解析时返回空。旧格式（文件名 → sha256）视为来源不明。"""
    path = dist / "manifest.json"
    files = logo.load_cache(path).get("files") if path.is_file() else None
    if not isinstance(files, dict):
        return {}
    return {k: (v if isinstance(v, dict) else {"sha256": v, "design": None}) for k, v in files.items()}


def stale_exports(p: "logo.Project", cdir: Path, cfg: dict) -> list[str]:
    """检查现存成品及来源。已移走的图无需重导，清单本身也可能缺失或损坏。"""
    dist = p.dir / "dist" / "covers" / cdir.name
    records = read_manifest(dist)
    targets = set(cfg["cover"]["platforms"])
    designs = {f"{ratio}.svg" for ratio in load_config()["ratios"]}
    images = {f"assets/{f.name}": f for f in (cdir / "assets").glob("*")
              if f.suffix.lower() in ASSET_SUFFIXES and f.is_file()}
    digests = {}
    out = []
    for path in export_images(dist):
        rec = records.get(path.name, {})
        design, platform = rec.get("design"), rec.get("platform")
        if not rec or not rec.get("sha256"):
            out.append(f"{logo.rel(path)}：来源不明（没有有效的导出记录），请重新导出")
        elif logo.sha256_file(path) != rec["sha256"]:
            out.append(f"{logo.rel(path)}：来源不明（成品已被修改，与清单摘要不符），请重新导出")
        elif not isinstance(design, str) or design not in designs or not isinstance(platform, str):
            out.append(f"{logo.rel(path)}：来源不明（旧版导出记录或记录不完整），请重新导出")
        elif platform not in targets:
            out.append(f"{logo.rel(path)}：{platform} 已不是该封面的目标平台，可删除")
        elif not (cdir / design).is_file() or logo.sha256_file(cdir / design) != rec.get("design_sha256"):
            out.append(f"{logo.rel(path)}：由旧版设计稿 {design} 导出，设计稿已修改，请重新导出")
        elif isinstance(rec.get("assets"), dict):
            for ref, digest in rec["assets"].items():
                if ref in images and ref not in digests:
                    digests[ref] = logo.sha256_file(images[ref])
                if ref not in digests or digest != digests[ref]:
                    out.append(f"{logo.rel(path)}：素材 {ref} 与导出时不一致，请核对后重新导出")
    return out


# -- 校对辅助：关键内容越界、Logo 过小、Logo 过时（只提醒）与 sync-logo ---------------
RULE_DEFAULTS = {"min_logo_display_px": 16, "thumb_width_landscape": 360, "thumb_width_portrait": 180}
KEY_GROUPS = (("logo", "Logo"), ("tagline", "标语"), ("content", "关键内容"))


def rules() -> dict:
    return {**RULE_DEFAULTS, **load_config().get("rules", {})}


def thumb_width(platform: dict) -> int:
    """手机上的常见显示宽度：横幅用 thumb_width_landscape，竖版与方形用 thumb_width_portrait。"""
    r = rules()
    return r["thumb_width_landscape"] if platform["width"] > platform["height"] else r["thumb_width_portrait"]


def keep_only(root: ET.Element, element_id: str) -> ET.Element | None:
    """复制设计稿，只保留指定分组（及 defs / style）；分组不存在或为空时返回 None。"""
    copy = ET.fromstring(ET.tostring(root))
    target = next((el for el in copy.iter() if el.get("id") == element_id), None)
    if target is None or not [c for c in target if not callable(c.tag)]:
        return None
    keep = set(target.iter())
    parents = {c: par for par in copy.iter() for c in par}
    node = target
    while node in parents:
        node = parents[node]
        keep.add(node)
    for par in list(copy.iter()):
        for child in list(par):
            if child not in keep and child.tag.split("}")[-1] not in ("defs", "style"):
                par.remove(child)
    return copy


def masked_alpha(png: Path, size: tuple[int, int], rects: list, inside: bool) -> float:
    """rects 之内（inside=True）或之外（False）的最大不透明度；边界按抗锯齿各放宽 1px。"""
    w, h = size
    fill, draw = ("black", "white") if inside else ("white", "black")
    pad = -1 if inside else 1
    cmd = ["magick", "-size", f"{w}x{h}", f"xc:{fill}", "-fill", draw]
    for x, y, rw, rh in rects:
        cmd += ["-draw", f"rectangle {x - pad},{y - pad} {x + rw + pad},{y + rh + pad}"]
    with tempfile.TemporaryDirectory() as td:
        mask = Path(td) / "mask.png"
        logo.run(cmd + [str(mask)])
        val = logo.run(["magick", str(png), "-alpha", "extract", str(mask), "-compose", "multiply",
                        "-composite", "-format", "%[fx:maxima]", "info:"], capture=True)
    return float(val.strip() or 0)


def geometry_warnings(cdir: Path, ratio: str, platforms: list[dict], groups=KEY_GROUPS, staged: bool = False) -> list[str]:
    """按平台检查关键内容（Logo、content）是否会被裁掉、超出安全区或被遮挡，以及 Logo 在手机上的显示高度。"""
    canvas = load_config()["ratios"][design_ratio(Path(f"{ratio}.svg"))[0]]  # 深色稿 <画幅>.dark 用其画幅的画布
    svg = cdir / f"{ratio}.svg"
    text = logo.decode_utf8(logo.staged_bytes(svg) or b"", svg) if staged else logo.read_utf8(svg)
    key = "cover-geometry-v2|" + json.dumps([text, canvas, platforms, rules()] + ([list(groups)] if groups != KEY_GROUPS else []),
                                             sort_keys=True, ensure_ascii=False)
    # 不缓存临时副本或其他同稿封面的路径。
    notes = logo.cached(key, lambda: _geometry_warnings(cdir, canvas, platforms, groups, text))
    return [f"{logo.rel(svg)}：{note}" for note in notes]


def _geometry_warnings(cdir: Path, canvas: dict, platforms: list[dict], groups, text: str) -> list[str]:
    out: list[str] = []
    root = ET.fromstring(text)
    remove_guides(root)
    cw, ch = canvas["width"], canvas["height"]
    rw, rh = (800, round(800 * ch / cw)) if cw >= ch else (round(800 * cw / ch), 800)
    s = rw / cw  # 渲染像素 / 画布单位
    with tempfile.TemporaryDirectory() as td:
        for gid, label in groups:
            part = keep_only(root, gid)
            if part is None:
                continue
            png = logo.render_text(ET.tostring(part, encoding="unicode"), Path(td) / f"{gid}.png", resources=cdir,
                                   width=rw, height=rh)
            if masked_alpha(png, (rw, rh), [], inside=False) < 0.5:
                continue  # 完全透明（如空分组）
            for pl in platforms:
                win = crop_window(pl, canvas)
                allowed = intersect(win, map_box(pl["safe"], pl, win)) if "safe" in pl else win
                px = [(v * s) for v in allowed] if allowed else [0, 0, 0, 0]
                if masked_alpha(png, (rw, rh), [px], inside=False) > 0.5:
                    out.append(f"{label}在 {pl['id']} 上会被裁掉或超出安全区")
                occ = [[v * s for v in map_box(b, pl, win)] for b in pl.get("occlusions", [])]
                if occ and masked_alpha(png, (rw, rh), occ, inside=True) > 0.5:
                    out.append(f"{label}在 {pl['id']} 上会被遮挡（平台头像、按钮等区域）")
            if gid.startswith("logo"):
                trim = logo.run(["magick", str(png), "-trim", "-format", "%h", "info:"], capture=True).strip()
                logo_h = float(trim or 0) / s  # Logo 实际高度（画布单位）
                for pl in platforms:
                    win = crop_window(pl, canvas)
                    shown = logo_h * thumb_width(pl) / win[2]
                    if shown < rules()["min_logo_display_px"]:
                        out.append(f"{'Logo' if gid == 'logo' else label} 在 {pl['id']} 手机显示（{thumb_width(pl)}px 宽）中只有约 "
                                   f"{shown:.0f}px 高，低于 {rules()['min_logo_display_px']}px，可能认不出")
    return out


def outdated_warning(p: "logo.Project", cdir: Path, cfg: dict, *, with_command: bool = True) -> str | None:
    """封面使用的 Logo 发布不是项目当前发布时提醒；上线中的优先、已下线的不提醒。"""
    cur = p.cfg["state"].get("current_release")
    used, st = cfg["cover"]["release"], cfg["state"]
    if not cur or used == cur or st["status"] == "archived":
        return None
    if st["status"] == "live":
        text = f"上线中的封面（{', '.join(st['live_on']) or '—'}）仍在使用旧 Logo {used}，当前发布为 {cur}"
    else:
        text = f"使用的 Logo 发布 {used} 不是当前发布 {cur}"
    hint = f"；可运行 {logo.cli_prefix()} cover sync-logo {p.slug} {cdir.name[:3]}" if with_command else ""
    return f"{logo.rel(cdir)}：{text}{hint}"


def family_outdated_warning(fam: Family, cdir: Path, cfg: dict, *, with_command: bool = True) -> str | None:
    """家族封面：逐个成员对照其当前发布；上线中的优先、已下线的不提醒。"""
    st = cfg["state"]
    if st["status"] == "archived":
        return None
    stale = [f"{s} 用 {r}（当前 {cur}）" for s, r in cfg["cover"]["releases"].items()
             if (cur := logo.Project(s).cfg["state"].get("current_release")) and cur != r]
    if not stale:
        return None
    head = (f"上线中的家族封面（{', '.join(st['live_on']) or '—'}）仍在使用旧 Logo" if st["status"] == "live"
            else "家族封面使用的 Logo 不是成员的当前发布")
    hint = f"；运行 {logo.cli_prefix()} cover sync-logo {fam.slug} {cdir.name[:3]}" if with_command else ""
    return f"{logo.rel(cdir)}：{head}：{'、'.join(stale)}{hint}"


def cover_warnings(p: "logo.Project", cdir: Path, staged: bool = False) -> list[str]:
    """一个封面的校对提醒（越界、Logo 过小、Logo 过时）；check、preview、export 共用。"""
    cfg = cover_cfg(cdir)
    out = []
    if (w := family_outdated_warning(p, cdir, cfg) if is_family(p) else outdated_warning(p, cdir, cfg)):
        out.append(w)
    groups = ([(f"logo-{s}", f"Logo（{s}）") for s in cfg["cover"]["members"]] + [("content", "关键内容")]
              if is_family(p) else KEY_GROUPS)
    plats = platforms_by_id()
    for ratio in needed_ratios(cfg["cover"]["platforms"]):
        on_ratio = [plats[t] for t in cfg["cover"]["platforms"] if plats[t]["ratio"] == ratio]
        for name in (ratio, ratio + DARK_SUFFIX):
            if name != ratio and not logo.present(cdir / f"{name}.svg", staged):
                continue
            try:
                out.extend(geometry_warnings(cdir, name, on_ratio, groups, staged))
            except logo.LogoError as e:
                out.append(f"{logo.rel(cdir / (name + '.svg'))}: 无法完成越界检查：{e}")
    return out


def group_span(text: str, group_id: str) -> tuple[int, int]:
    """在设计稿文本中定位 <g id="…">…</g> 的起止位置（按 <g> 的嵌套层级配对），用于逐字保留其余内容的替换。"""
    # 参考线整组移除或替换，可以接受不同的引号和空白。Logo、标语同步还要按原格式更新组内属性。
    if group_id == "guides":
        m = re.search(r"""<g\b[^>]*\sid\s*=\s*(["'])guides\1[^>]*>""", text)
        if m and m.group().endswith("/>"):
            return m.span()
    else:
        m = re.search(rf'<g\b[^>]*\bid="{re.escape(group_id)}"[^>]*>', text)
    if not m:
        raise logo.LogoError(f'找不到 <g id="{group_id}">')
    depth, pos = 1, m.end()
    for tag in re.finditer(r"<g\b[^>]*?(/?)>|</g\s*>", text[pos:]):
        if tag.group(0).startswith("</"):
            depth -= 1
        elif not tag.group(1):
            depth += 1
        if depth == 0:
            return m.start(), pos + tag.end()
    raise logo.LogoError(f'<g id="{group_id}"> 没有闭合')


def swap_logo(text: str, p: "logo.Project", ldir: Path, rid: str, gid: str = "logo") -> tuple[str, str]:
    """把设计稿中的 <g id="logo"> 换成 p 的发布 rid 中的 Logo：保留位置、缩放、配色与显示高度（宽度随新比例变化），
    沿用原版式（rid 中没有时退回图标/主版），设计稿其余内容逐字保留。返回 (新文本, 变化说明)。"""
    a0, a1 = group_span(text, gid)
    old = ET.fromstring(text[a0:a1])
    layout = old.get("data-layout", "")
    if layout not in logo.LOGO_LAYOUTS or not (ldir / f"{layout}.svg").exists():
        layout = logo.mark_layout(ldir)
    mode = old.get("data-mode", "color")
    inner = list(old)[0] if len(old) else None
    old_h = float(inner.get("height")) if inner is not None and inner.get("height") else None
    root = embedded_root(p, ldir, layout, mode, gid)
    _, _, vw, vh = logo.svg_viewbox(root, f"{rid}/{layout}（{mode}）")
    h = old_h or vh  # 保持原来的显示高度，宽度随新 Logo 的比例变化
    root.set("width", logo.fmt_num(h * vw / vh))
    root.set("height", logo.fmt_num(h))
    opening = re.match(r"<g\b[^>]*>", text[a0:a1]).group(0)
    opening = re.sub(r'data-release="[^"]*"', f'data-release="{rid}"', opening)
    opening = re.sub(r'data-layout="[^"]*"', f'data-layout="{layout}"', opening)
    change = f"{old.get('data-release')}/{old.get('data-layout')} → {rid}/{layout}（{mode}）"
    return text[:a0] + opening + ET.tostring(root, encoding="unicode") + "</g>" + text[a1:], change


TRANSLATE_RE = re.compile(rf"translate\(\s*({_NUM})(?:\s*[\s,]\s*({_NUM}))?\s*\)")


def swap_tagline(text: str, p: "logo.Project", source: str | None) -> tuple[str, str | None]:
    """把设计稿中的标语分组换成 source 所指的标语图：各行保留原来的位置与缩放，深色稿仍用深色版。没有标语分组时不变。"""
    try:
        a0, a1 = group_span(text, "tagline")
    except logo.LogoError:
        return text, None
    old = ET.fromstring(text[a0:a1].replace("<g", f'<g xmlns="{logo.SVG_NS}"', 1))
    if not source:
        raise logo.LogoError("新发布没有生效的标语图，无法更新封面里的标语分组；请与用户商定后手动删除 <g id=\"tagline\">")
    places = []
    for el in sorted(old, key=lambda e: int(e.get("data-line")) if (e.get("data-line") or "").isdigit() else 0):
        t, sc = TRANSLATE_RE.search(el.get("transform", "")), PLACE_RE.fullmatch(el.get("transform", ""))
        places.append((float(t.group(1)) if t else 0.0, float(t.group(2) or 0) if t else 0.0,
                       float(sc.group(1)) if sc and sc.group(1) else 1.0))
    dark = old.get("data-mode") == "dark"
    try:
        new = tagline_group(p, source, dark, places)
    except logo.LogoError as e:
        raise logo.LogoError(f"无法更新标语分组，原因是 {e}。如果标语行数变了，请新建封面重新排版。"
                             f"{logo.cli_prefix()} cover retarget 不会重排已有画幅的标语。")
    if text[a0:a1] == new:
        return text, None
    return text[:a0] + new + text[a1:], f"{old.get('data-source')} → {source}"


# -- 系列封面骨架：在骨架设计稿上逐字改写，换 Logo、照片转为图片区、参考线重画、标记内容原文 -----------
SKELETON_ATTR = "data-skeleton"
IMAGE_RE = re.compile(r"<image\b[^>]*?(?:/>|>.*?</image\s*>)", re.S)
GUIDES_MARK = "\x00guides\x00"


def skeleton_dir(ref: str) -> Path:
    """骨架引用 “项目/封面目录” 对应的封面目录。"""
    slug, _, cover = ref.partition("/")
    return logo.PROJECTS / slug / "covers" / cover


def skeleton_print(text: str) -> str:
    """骨架设计稿的版式指纹：Logo 只计位置与缩放，不计其内部图形、发布号与版式名——
    骨架项目 sync-logo 换了新 Logo 不算骨架修改，挪动 Logo、改动其余内容才算。"""
    try:
        a0, a1 = group_span(text, "logo")
    except logo.LogoError:
        return hashlib.sha256(text.encode("utf-8")).hexdigest()
    opening = re.sub(r'\s(data-release|data-layout)="[^"]*"', "", re.match(r"<g\b[^>]*>", text[a0:a1]).group(0))
    return hashlib.sha256((text[:a0] + opening + "</g>" + text[a1:]).encode("utf-8")).hexdigest()


def content_print(el: ET.Element) -> str:
    """关键内容分组的指纹（不含指纹属性本身；忽略空白与属性顺序），用于判断是否仍是骨架原文。"""
    copy = ET.fromstring(ET.tostring(el))
    copy.attrib.pop(SKELETON_ATTR, None)
    canon = ET.canonicalize(ET.tostring(copy, encoding="unicode"), strip_text=True)
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()[:16]


def from_skeleton(text: str, p: "logo.Project", ldir: Path, rid: str, on_ratio: list[dict], canvas: dict) -> str:
    """以骨架设计稿为起稿：Logo 换成本项目发布、照片换成参考线里的“图片区”（素材授权按封面登记，不能沿用）、
    参考线按本封面平台重画、关键内容保留作位置参考并记下原文指纹。其余内容（含转曲注释）逐字保留。"""
    text, _ = swap_logo(text, p, ldir, rid)
    try:
        g0, g1 = group_span(text, "guides")
        text = text[:g0] + GUIDES_MARK + text[g1:]
    except logo.LogoError:  # 骨架没有参考线层：补在末尾
        end = text.rindex("</svg>")
        text = text[:end] + "  " + GUIDES_MARK + "\n" + text[end:]
    boxes = []

    def drop(m: re.Match) -> str:
        attrs = dict(re.findall(r'\b(x|y|width|height)="([^"]*)"', m.group(0)))
        box = [attrs.get("x", "0"), attrs.get("y", "0"), attrs.get("width", ""), attrs.get("height", "")]
        if all(re.fullmatch(r"-?[\d.]+", v) for v in box):  # 带单位或缺尺寸的无法标注位置，只删除
            boxes.append(box)
        return ""
    text = IMAGE_RE.sub(drop, text)
    guides = guides_xml(on_ratio, canvas)
    if boxes:
        n, unit = logo.fmt_num, max(canvas["width"], canvas["height"]) / 400
        marks = "".join(
            f'\n  <rect x="{x}" y="{y}" width="{w}" height="{h}" stroke="#FF8C00" stroke-dasharray="{n(unit * 4)} {n(unit * 3)}"/>'
            f'\n  <text x="{n(float(x) + unit * 4)}" y="{n(float(y) + unit * 12)}" fill="#FF8C00" stroke="none">图片区（换成本封面登记的素材）</text>'
            for x, y, w, h in boxes)
        guides = guides[:guides.rindex("</g>")] + marks.replace("\n", "\n  ") + "\n  </g>"
    text = text.replace(GUIDES_MARK, guides)
    body = next((el for el in ET.fromstring(text).iter() if el.get("id") == "content"), None)
    if body is not None and len(body):
        c0, c1 = group_span(text, "content")
        opening = re.match(r"<g\b[^>]*>", text[c0:c1]).group(0)
        bare = re.sub(rf'\s{SKELETON_ATTR}="[^"]*"', "", opening)  # 骨架本身也可能是套用骨架得来的：换掉旧指纹
        text = text[:c0] + bare[:-1] + f' {SKELETON_ATTR}="{content_print(body)}">' + text[c0 + len(opening):]
    return text


def sync_family(fam: Family, cdir: Path, cfg: dict, a) -> None:
    """家族封面：逐个成员把 Logo 换成其当前发布（--member 只换一个，可配 --release 指定发布）。"""
    rels = dict(cfg["cover"]["releases"])
    if a.release and not a.member:
        raise logo.LogoError("家族封面指定 --release 时须同时用 --member 指明成员")
    if a.member and a.member not in rels:
        raise logo.LogoError(f"{a.member} 不是这张家族封面的成员（成员：{', '.join(rels)}）")
    wanted = {s: (a.release if a.member else None) or logo.Project(s).cfg["state"].get("current_release")
              for s in ([a.member] if a.member else rels)}
    wanted = {s: r for s, r in wanted.items() if r}
    changes = {s: r for s, r in wanted.items() if r != rels[s]}
    ratios = load_config()["ratios"]
    texts, report = {}, []
    for svg in sorted(s for s in cdir.glob("*.svg") if s.stem in ratios):
        text = old = logo.read_utf8(svg)
        for slug, rid in wanted.items():  # 发布未变也重新嵌入：旧封面的 Logo 未隔离 id 时借此更新
            proj = logo.Project(slug)
            new, change = swap_logo(text, proj, release_layouts(proj, rid), rid, gid=f"logo-{slug}")
            if new != text:
                report.append(f"{svg.stem} {slug}：{change}")
            text = new
        if text != old:
            texts[svg] = text
    if not texts and not changes:
        print(f"{cdir.name} 的成员 Logo 已是目标发布，无需同步")
        return
    for svg, text in texts.items():  # 全部生成成功后再写回
        svg.write_text(text, encoding="utf-8")
    cfg["cover"]["releases"] = {**rels, **changes}
    cfg["state"]["updated"] = logo.today()
    write_cover_cfg(cdir, cfg)
    print(f"已同步 {cdir.name} 的成员 Logo：\n  " + "\n  ".join(report))
    for w in cover_warnings(fam, cdir):
        print(f"⚠ {w}")
    print(f"请运行 {logo.cli_prefix()} cover preview {fam.slug} {cdir.name[:3]} 查看效果后提交")


@logo.project_lock()
def cmd_sync_logo(a) -> None:
    p = owner_of(a.slug)
    cdir = cover_dir(p, a.cover)
    cfg = cover_cfg(cdir)
    if is_family(p):
        return sync_family(p, cdir, cfg, a)
    if a.member:
        raise logo.LogoError("--member 只用于家族封面")
    rid = a.release or p.cfg["state"].get("current_release")
    ldir = release_layouts(p, rid)
    new_texts, report = {}, []
    ratios = load_config()["ratios"]
    source = effective_source(p, rid)
    for svg in design_files(cdir):  # 含预备中的画幅与深色稿，免得发布不一致
        old = logo.read_utf8(svg)
        new, change = swap_logo(old, p, ldir, rid)  # 发布未变也重新嵌入：旧封面的 Logo 未隔离 id 时借此更新
        new, tchange = swap_tagline(new, p, source)
        if new != old:
            new_texts[svg] = new
            report.append(f"{svg.stem}：{change}" + (f"；标语 {tchange}" if tchange else ""))
    if cfg["cover"]["release"] == rid and not new_texts:
        print(f"{cdir.name} 已在使用 {rid}，无需同步")
        return
    for svg, text in new_texts.items():  # 全部生成成功后再写回
        svg.write_text(text, encoding="utf-8")
    cfg["cover"]["release"] = rid
    cfg["state"]["updated"] = logo.today()
    write_cover_cfg(cdir, cfg)
    print(f"已同步 {cdir.name} 的 Logo 到 {rid}：\n  " + "\n  ".join(report))
    for w in cover_warnings(p, cdir):
        print(f"⚠ {w}")
    print(f"请运行 {logo.cli_prefix()} cover preview {p.slug} {cdir.name[:3]} 查看效果后提交")


# -- 命令 --------------------------------------------------------------------------
def logo_fill(svg_text: str) -> float:
    """Logo 图形实际占自身 viewBox 高度的比例（版式常带留白，按 viewBox 估算会偏大），结果按内容缓存。"""
    def compute() -> float:
        with tempfile.TemporaryDirectory() as td:
            png = logo.render_text(svg_text, Path(td) / "l.png", 400)
            full, trimmed = (float(logo.run(["magick", str(png), *extra, "-format", "%h", "info:"],
                                            capture=True).strip() or 0) for extra in ([], ["-trim"]))
        return min(trimmed / full, 1.0) if full and trimmed > 1 else 1.0
    return logo.cached(f"logo-fill-v1|{svg_text}", compute)


def place_logo(on_ratio: list[dict], canvas: dict, aspect: float, fill: float):
    """起稿时 Logo 的位置与大小 (x, y, 高) 及提示：在共同安全区内、避开遮挡区，并在各平台手机显示中不低于最小高度。"""
    safe = common_safe(on_ratio, canvas) or (0, 0, canvas["width"], canvas["height"])
    need_h = max(rules()["min_logo_display_px"] * 1.1 * crop_window(pl, canvas)[2] / thumb_width(pl)
                 for pl in on_ratio) / fill
    want = max(safe[3] * 0.15, need_h)
    for hmax, wmax in ((0.5, 0.6), (0.8, 0.9)):  # 常规上限；不够最小显示高度时放宽
        lh = min(want, safe[3] * hmax, safe[2] * wmax / aspect)
        if lh >= need_h:
            break
    lw = lh * aspect
    inset_x, inset_y = min(lh * 0.25, (safe[2] - lw) / 2), min(lh * 0.25, (safe[3] - lh) / 2)
    left, center, right = safe[0] + inset_x, safe[0] + (safe[2] - lw) / 2, safe[0] + safe[2] - inset_x - lw
    y = safe[1] + inset_y
    occ = [map_box(b, pl, crop_window(pl, canvas)) for pl in on_ratio for b in pl.get("occlusions", [])]
    candidates = (center, left, right) if canvas["height"] > canvas["width"] else (left, right, center)
    x = next((c for c in candidates if not any(intersect((c, y, lw, lh), o) for o in occ)), candidates[0])
    note = None
    if lh < need_h:
        shown = min(lh * fill * thumb_width(pl) / crop_window(pl, canvas)[2] for pl in on_ratio)
        note = (f"画幅太窄，Logo 放到最大在手机显示中仍只有约 {shown:.0f}px 高（低于 "
                f"{rules()['min_logo_display_px']}px）；建议在发布中提供更紧凑的 icon.svg")
    return x, y, lh, note


def backdrop_color(p: "logo.Project") -> str:
    """封面起稿与导入预演使用同一品牌底色。家族封面传入要突出的品牌。"""
    try:
        return logo.app_background(p)
    except logo.LogoError:
        return next(iter(p.palette.values()), "#FFFFFF")


def starter_svg(p: "logo.Project", ldir: Path, rid: str, layout: str, mode: str, on_ratio: list[dict],
                canvas: dict) -> tuple[str, str | None]:
    """某画幅的起稿：品牌底色、按规则摆放的 Logo、空的 content 分组与参考线层。返回 (SVG 文本, 提示)。"""
    bg = backdrop_color(p)
    text = logo.layout_mode_text(p, ldir, layout, mode)
    vb = logo.svg_viewbox(ET.fromstring(text), f"{rid}/{layout}（{mode}）")
    x, y, lh, note = place_logo(on_ratio, canvas, vb[2] / vb[3], logo_fill(text))
    return (f'<svg xmlns="{logo.SVG_NS}" xmlns:xlink="{logo.XLINK_NS}" viewBox="0 0 {canvas["width"]} {canvas["height"]}">\n'
            f'  <rect id="background" width="{canvas["width"]}" height="{canvas["height"]}" fill="{bg}"/>\n'
            f'  {logo_group(p, ldir, rid, layout, mode, x, y, lh)}\n'
            f'  <g id="content">\n    <!-- 关键内容（标题、副标题、行动号召）放在这里，须在共同安全区内 -->\n  </g>\n'
            f'  {guides_xml(on_ratio, canvas)}\n</svg>\n'), note


FAMILY_MAIN = 1.25  # 家族封面中要突出的品牌（第一个成员）的 Logo 高度是其他成员的倍数
FAMILY_GAP = 0.3    # 相邻 Logo 的间距（相对基准高度）


def family_starter(fam: Family, logos: list[tuple["logo.Project", Path, str]], on_ratio: list[dict],
                   canvas: dict) -> tuple[str, str | None]:
    """家族封面起稿：各成员 Logo 在共同安全区顶部排成一行（要突出的品牌更大），底色也取自它；
    按各 Logo 的实际图形高度保证手机显示的最小高度，整行依次尝试居中、靠右、靠左以避开遮挡区。"""
    bg = backdrop_color(logos[0][0])
    texts = [logo.layout_mode_text(p, ldir, logo.mark_layout(ldir), logo.icon_mode(p)) for p, ldir, _ in logos]
    aspects = []
    for text, (p, _, rid) in zip(texts, logos):
        vb = logo.svg_viewbox(ET.fromstring(text), f"{p.slug}/{rid}")
        aspects.append(vb[2] / vb[3])
    factors = [FAMILY_MAIN] + [1.0] * (len(logos) - 1)
    safe = common_safe(on_ratio, canvas) or (0, 0, canvas["width"], canvas["height"])
    per_px = max(rules()["min_logo_display_px"] * 1.1 * crop_window(pl, canvas)[2] / thumb_width(pl) for pl in on_ratio)
    need = max(per_px / logo_fill(text) / f for text, f in zip(texts, factors))  # 基准高度须满足每个 Logo
    span = sum(f * a for f, a in zip(factors, aspects)) + FAMILY_GAP * (len(logos) - 1)  # 整行宽度 / 基准高度
    want = max(safe[3] * 0.15, need)
    for hmax, wmax in ((0.5, 0.9), (0.8, 0.95)):
        h = min(want, safe[3] * hmax / FAMILY_MAIN, safe[2] * wmax / span)
        if h >= need:
            break
    width, tall = h * span, h * FAMILY_MAIN
    inset_x, inset_y = min(h * 0.25, (safe[2] - width) / 2), min(h * 0.25, (safe[3] - tall) / 2)
    y = safe[1] + inset_y
    candidates = (safe[0] + (safe[2] - width) / 2, safe[0] + safe[2] - inset_x - width, safe[0] + inset_x)
    occ = [map_box(b, pl, crop_window(pl, canvas)) for pl in on_ratio for b in pl.get("occlusions", [])]
    x = next((c for c in candidates if not any(intersect((c, y, width, tall), o) for o in occ)), candidates[0])
    groups = []
    for (p, ldir, rid), f, a in zip(logos, factors, aspects):
        lh = h * f
        groups.append(logo_group(p, ldir, rid, logo.mark_layout(ldir), logo.icon_mode(p), x, y + (tall - lh) / 2, lh,
                                 gid=f"logo-{p.slug}"))
        x += lh * a + h * FAMILY_GAP
    note = None
    if h < need:
        note = "画幅太窄，成员 Logo 排成一行后在手机显示中低于最小高度；可减少成员或改用更紧凑的 icon.svg"
    return (f'<svg xmlns="{logo.SVG_NS}" xmlns:xlink="{logo.XLINK_NS}" viewBox="0 0 {canvas["width"]} {canvas["height"]}">\n'
            f'  <rect id="background" width="{canvas["width"]}" height="{canvas["height"]}" fill="{bg}"/>\n'
            + "".join(f"  {g}\n" for g in groups)
            + f'  <g id="content">\n    <!-- 关键内容（标题、副标题、行动号召）放在这里，须在共同安全区内 -->\n  </g>\n'
            f'  {guides_xml(on_ratio, canvas)}\n</svg>\n'), note


def family_logos(fam: Family, releases: dict[str, str]) -> list[tuple["logo.Project", Path, str]]:
    return [(logo.Project(s), release_layouts(logo.Project(s), r), r) for s, r in releases.items()]


def new_family(fam: Family, a) -> None:
    """家族封面立项：--members 由用户决定（展示哪些品牌、第一个为主），成员须属于该系列且已发布。"""
    members, releases = family_members(fam, a)
    create_family_cover(fam, a, members, releases, parse_platforms(a.platforms))


def member_slugs(spec: str) -> list[str]:
    return list(dict.fromkeys(s.strip() for s in spec.split(",") if s.strip()))


def family_members(fam: Family, a) -> tuple[list[str], dict[str, str]]:
    """家族封面成员的全部检查（不写入）：须用户指定、至少两个、都属于该系列且已发布。返回 (成员, 各自发布)。"""
    import series  # 延迟导入：series.py 依赖 logo
    if a.release or a.from_skeleton or a.no_skeleton:
        raise logo.LogoError("家族封面的 Logo 取各成员的当前发布，不使用 --release 与封面骨架")
    if not a.members:
        raise logo.LogoError("家族封面须用 --members 指定成员（先问用户展示哪些品牌、想突出哪一个，把要突出的品牌排第一），"
                             f"如 --members brand,food")
    members = member_slugs(a.members)
    if len(members) < 2:
        raise logo.LogoError("家族封面至少要两个成员；只展示一个品牌请在该项目下做封面")
    releases = {}
    for slug in members:
        proj = logo.Project(slug)
        if (series.membership(proj) or {}).get("id") != fam.sid:
            raise logo.LogoError(f"{slug} 不是系列 {fam.sid} 的成员")
        rid = proj.cfg["state"].get("current_release")
        if not rid:
            raise logo.LogoError(f"成员 {slug} 还没有发布，家族封面里的 Logo 只能来自发布")
        releases[slug] = rid
    return members, releases


def create_family_cover(fam: Family, a, members: list[str], releases: dict[str, str], targets: list[str]) -> None:
    plats, ratios = platforms_by_id(), load_config()["ratios"]
    logos = family_logos(fam, releases)
    nums = [int(c.name[:3]) for c in project_covers(fam)]
    cid = f"{max(nums, default=0) + 1:03d}-{logo.to_slug(a.name)}"
    cdir = fam.dir / "covers" / cid
    texts, notes = {}, []
    need = needed_ratios(targets)
    for key in need:
        on_ratio = [plats[t] for t in targets if plats[t]["ratio"] == key]
        texts[key], note = family_starter(fam, logos, on_ratio, ratios[key])
        if note:
            notes.append(f"{key}.svg：{note}")
    cdir.mkdir(parents=True)
    (cdir / "assets").mkdir()
    write_cover_cfg(cdir, {"cover": {"name": logo.to_slug(a.name), "title": a.title or a.name, "created": logo.today(),
                                     "members": members, "releases": releases, "platforms": targets},
                           "state": {"status": "draft", "live_on": [], "live_since": "", "updated": logo.today()}})
    used = "、".join(f"{s} {r}" for s, r in releases.items())
    logo.write_new(cdir / "cover.md", logo.render_template(
        "cover.md", id=cid, title=a.title or a.name, platforms="、".join(plats[t]["name"] for t in targets),
        release=f"{used}（家族封面，突出 {members[0]}）", date=logo.today(), skeleton="无"))
    for key, text in texts.items():
        (cdir / f"{key}.svg").write_text(text, encoding="utf-8")
    print(f"已创建家族封面：{logo.rel(cdir)}（画幅：{', '.join(need)}；成员：{used}）")
    for n in notes:
        print(f"⚠ {n}")
    print("下一步：填写 cover.md；Logo 分组 logo-<项目> 只能移动缩放；关键内容放进 <g id=\"content\">")


def parse_platforms(spec: str) -> list[str]:
    targets = list(dict.fromkeys(t.strip() for t in spec.split(",") if t.strip()))
    unknown = [t for t in targets if t not in platforms_by_id()]
    if not targets or unknown:
        raise logo.LogoError(f"未登记的平台：{', '.join(unknown) or '（空）'}（{logo.cli_prefix()} cover platforms 查看）")
    return targets


def release_layouts(p: "logo.Project", rid: str, read=None) -> Path:
    ldir = p.release_dir(rid) / "layouts"
    primary = ldir / "primary.svg"
    if (read(primary) is None if read else not primary.is_file()):
        raise logo.LogoError(f"{rid} 缺少主版 primary.svg")
    return ldir


def skeleton_choice(p: "logo.Project", use: bool, skip: bool) -> str | None:
    """系列成员立项时是否套用系列封面骨架：系列已登记骨架时必须明确选择（先问用户）。返回骨架 “项目/封面” 或 None。"""
    import series  # 延迟导入：series.py 依赖 logo
    m = series.membership(p)
    skeleton = series.skeleton_of(m["id"]) if m else None
    if use and not skeleton:
        raise logo.LogoError(f"{p.slug} 所在的系列没有登记封面骨架（{logo.cli_prefix()} series skeleton 登记）")
    if skeleton and not (use or skip):
        raise logo.LogoError(f"系列 {m['id']} 已登记封面骨架 {skeleton}：请先问用户是否套用，"
                             "再用 --from-skeleton（套用）或 --no-skeleton（不套用）")
    if use and (problem := series.skeleton_problem(m["id"], skeleton)):
        raise logo.LogoError(f"{problem}，无法套用；请重新 {logo.cli_prefix()} series skeleton 登记")
    return skeleton if use else None


def cmd_new(a) -> None:
    p = owner_of(a.slug)
    if is_family(p):
        return new_family(p, a)
    if a.members:
        raise logo.LogoError(f"--members 只用于家族封面（{logo.cli_prefix()} cover new series:<系列名> …）")
    targets = parse_platforms(a.platforms)
    plats = platforms_by_id()
    rid = a.release or p.cfg["state"].get("current_release")
    if not rid:
        raise logo.LogoError(f"项目还没有 Logo 发布；先 {logo.cli_prefix()} release，或用 --release 指定")
    ldir = release_layouts(p, rid)
    nums = [int(c.name[:3]) for c in project_covers(p)]
    cid = f"{max(nums, default=0) + 1:03d}-{logo.to_slug(a.name)}"
    cdir = p.dir / "covers" / cid
    ratios = load_config()["ratios"]
    need = needed_ratios(targets)
    layout = logo.mark_layout(ldir)
    skeleton = skeleton_choice(p, a.from_skeleton, a.no_skeleton)
    skdir = skeleton_dir(skeleton) if skeleton else None
    texts, notes, shas = {}, [], {}
    opt = lambda k: getattr(a, k, None)  # noqa: E731  cover import 也经由这里立项，没有这些选项
    light = card_theme(p, opt("background"), opt("rule"))
    dark_theme = card_theme(p, opt("dark_background"), opt("dark_rule"), opt("dark_logo")) if opt("dark_background") else None
    if (opt("dark_rule") or opt("dark_logo")) and not opt("dark_background"):
        raise logo.LogoError("--dark-rule / --dark-logo 须与 --dark-background 一起用（深色稿的底色）")
    readme = readme_ratios()
    if (opt("background") or opt("rule") or opt("dark_background")) and not set(need) & readme:
        raise logo.LogoError("--background / --rule / --dark-* 只用于首页头图画幅（readme 平台）")
    for key in need:  # 先全部生成，成功后再落盘
        on_ratio = [plats[t] for t in targets if plats[t]["ratio"] == key]
        if key in readme and not (skdir and (skdir / f"{key}.svg").exists()):  # 首页头图：原展示卡版式
            texts[key], note = readme_starter(p, ldir, rid, key, on_ratio, ratios[key], light, False)
            if note:
                notes.append(f"{key}.svg：{note}")
            if dark_theme:
                texts[key + DARK_SUFFIX], note = readme_starter(p, ldir, rid, key, on_ratio, ratios[key], dark_theme, True)
                if note:
                    notes.append(f"{key}{DARK_SUFFIX}.svg：{note}")
            continue
        if skdir and (skdir / f"{key}.svg").exists():
            texts[key] = from_skeleton(logo.read_utf8(skdir / f"{key}.svg"), p, ldir, rid, on_ratio,
                                       ratios[key])
            shas[f"{key}.svg"] = skeleton_print(logo.read_utf8(skdir / f"{key}.svg"))
            continue
        texts[key], note = starter_svg(p, ldir, rid, layout, logo.icon_mode(p), on_ratio, ratios[key])
        if skdir:
            notes.append(f"{key}.svg：骨架 {skeleton} 没有这个画幅，已按常规起稿")
        if note:
            notes.append(f"{key}.svg：{note}")
    cdir.mkdir(parents=True)
    (cdir / "assets").mkdir()
    cfg = {"cover": {"name": logo.to_slug(a.name), "title": a.title or a.name, "created": logo.today(),
                     "release": rid, "platforms": targets},
           "state": {"status": "draft", "live_on": [], "live_since": "", "updated": logo.today()}}
    if shas:
        cfg["cover"].update(skeleton=skeleton, skeleton_sha=shas)
    write_cover_cfg(cdir, cfg)
    logo.write_new(cdir / "cover.md", logo.render_template(
        "cover.md", id=cid, title=a.title or a.name, platforms="、".join(plats[t]["name"] for t in targets),
        release=rid, date=logo.today(), skeleton=f"{skeleton}（替换其中的标题等文案与图片）" if shas else "无"))
    for key, text in texts.items():
        (cdir / f"{key}.svg").write_text(text, encoding="utf-8")
    for fid in sorted({f for text in texts.values() for f in logo.OUTLINE_FONT_RE.findall(text)}):
        if p.add_font(fid):  # 骨架中转曲文字所用的字体，与 ./logo outline --project 一样写入 [fonts] used
            print(f"骨架中的文字使用字体 {fid}，已写入 {p.slug} 的 [fonts] used")
    (p.dir / "covers" / ".gitkeep").unlink(missing_ok=True)
    if set(need) <= readme:  # 首页头图起稿用主版（有 slogan.svg 时用它）
        layout = "slogan" if (ldir / "slogan.svg").exists() else "primary"
    print(f"已创建封面：{logo.rel(cdir)}（画幅：{', '.join(need)}；Logo：{rid}/{layout}"
          + (f"；套用骨架 {skeleton}" if shas else "") + "）")
    for n in notes:
        print(f"⚠ {n}")
    print("下一步：填写 cover.md；在主视觉画幅定稿后延展到其他画幅；关键内容放进 <g id=\"content\">")
    if set(need) & readme:
        cli = logo.cli_prefix()
        print(f"首页头图（宣传资料）：{cli} cover preview {p.slug} {cid[:3]} 给用户看，确认后 "
              f"{cli} cover status {p.slug} {cid[:3]} live，再 {cli} cover select {p.slug} {cid[:3]} --readme --decision <编号>")


def card_theme(p: "logo.Project", background: str | None, rule: str | None, mode: str | None = None) -> dict:
    """首页头图起稿的配色：色名换成色值；底色默认为图标底色，短线默认不画，标志默认彩色。"""
    pal = p.palette
    for name in (background, rule):
        if name and name not in pal:
            raise logo.LogoError(f"色名 {name} 不在 {p.slug} 的色板中（可选：{', '.join(pal)}）")
    modes = p.cfg.get("color_modes", {}).get("modes", ["color"])
    if mode and mode not in modes:
        raise logo.LogoError(f"标志配色 {mode} 不在 [color_modes] modes 中（可选：{', '.join(modes)}）")
    bg = pal[background] if background else backdrop_color(p)
    return {"background": bg, "rule": pal[rule] if rule else None, "logo": mode or "color"}


def readme_starter(p: "logo.Project", ldir: Path, rid: str, key: str, on_ratio: list[dict], canvas: dict,
                   theme: dict, dark: bool) -> tuple[str, str | None]:
    import cards  # 延迟导入：cards.py 依赖 logo
    size = next(s for s, pl in readme_platforms().items() if pl["ratio"] == key)
    return cards.starter(p, ldir, rid, size, on_ratio, canvas, theme, dark)


def cmd_select(a) -> None:
    """把封面设为首页头图（只记一处：cover.toml 的 [state] readme），须引用决策记录；--clear 取消。"""
    import taglines  # 延迟导入：taglines.py 依赖 logo
    import cards  # 延迟导入：cards.py 依赖 logo
    p = owner_of(a.slug)
    if is_family(p):
        raise logo.LogoError("家族封面不能设为首页头图（首页头图属于单个品牌）")
    if not a.readme:
        raise logo.LogoError(f"目前只能把封面设为首页头图：{logo.cli_prefix()} cover select <项目> <编号> --readme --decision <编号>")
    decision = taglines.find_decision(p, a.decision)
    ref = f"decisions/{decision.name}"
    rec = f"- **决策**：{ref}\n"
    date = logo.today()
    def snapshot():
        return {c / "cover.toml": cards.default_read(c / "cover.toml") for c in project_covers(p)}

    def verify_selection():
        # 两次初选可能各自只改一张卡。拿到写锁后连同新增的候选卡一起核对。
        if snapshot() != originals:
            raise logo.LogoError(f"{p.slug} 的封面配置在操作期间发生变化，请重新核对首页头图")

    originals = snapshot()
    chosen = cards.selected(p, originals.get)
    changes = {}

    def record(cdir: Path, cfg: dict, action: str, selection: str = "") -> None:
        path, md = cdir / "cover.toml", cdir / "cover.md"
        if not md.is_file():
            raise logo.LogoError(f"缺少封面记录 {logo.rel(md)}，请先恢复原记录")
        history = md.read_bytes()
        logo.decode_utf8(history, md)
        cfg["state"].update(readme=selection, updated=date)
        changes[path] = originals[path], cover_cfg_text(cfg).encode()
        changes[md] = history, history + f"\n\n### {date} {action}\n{rec}".encode()

    if a.clear:
        if a.cover:
            raise logo.LogoError("--clear 取消首页头图，不再指定封面编号")
        if not chosen:
            raise logo.LogoError(f"{p.slug} 没有设为首页头图的封面")
        for cdir, cfg in chosen:
            record(cdir, cfg, "不再作为首页头图（取消）")
        message = f"已取消首页头图 {'、'.join(c.name for c, _ in chosen)}；首页改回静态主版（或 [readme.hero] 的动态标志）"
    else:
        if not a.cover:
            raise logo.LogoError(f"用法：{logo.cli_prefix()} cover select <项目> <编号> --readme --decision <编号>；取消时加 --clear")
        cdir = cover_dir(p, a.cover)
        if any(c == cdir for c, _ in chosen):
            raise logo.LogoError(f"{cdir.name} 已是首页头图")
        cfg = cover_cfg(cdir, originals.get)
        errors: list[str] = []
        check_cover(p, cdir, errors, [])
        errors += cards.selection_problems(p, cdir, cfg)
        if errors:
            raise logo.LogoError("不能设为首页头图：\n  " + "\n  ".join(dict.fromkeys(errors)))
        for other, ocfg in chosen:
            record(other, ocfg, f"不再作为首页头图（改用 {cdir.name}）")
        record(cdir, cfg, "设为首页头图", ref)
        message = f"已把 {cdir.name} 设为 {p.slug} 的首页头图（宣传资料）"
    logo.replace_documents(changes, verify_inputs=verify_selection)
    print(message)
    if p.cfg["state"].get("current_release"):
        print(f"运行 {logo.cli_prefix()} latest {p.slug} 更新 latest/ 中的展示卡。{logo.index_hint()}")


@logo.project_lock()
def cmd_retarget(a) -> None:
    """修改封面的目标平台：新需要的画幅起稿，共用画幅的参考线按新平台组合重画，其余内容逐字保留。"""
    p = owner_of(a.slug)
    cdir = cover_dir(p, a.cover)
    cfg = cover_cfg(cdir)
    old, new = list(cfg["cover"]["platforms"]), parse_platforms(a.platforms)
    if new == old:
        print(f"{cdir.name} 的目标平台未变化")
        return
    live = [t for t in cfg["state"]["live_on"] if t not in new]
    if live:
        raise logo.LogoError(f"{', '.join(live)} 正在上线，不能移除；先用 {logo.cli_prefix()} cover status 调整上线平台")
    plats, ratios = platforms_by_id(), load_config()["ratios"]
    family = is_family(p)
    rid = None if family else cfg["cover"]["release"]
    ldir = None if family else release_layouts(p, rid)
    layout, mode = (None, None) if family else (logo.mark_layout(ldir), logo.icon_mode(p))
    for svg in [] if family else sorted(s for s in cdir.glob("*.svg") if s.stem in ratios):  # 沿用已有 Logo 的版式与配色
        try:
            g = next((el for el in ET.parse(svg).getroot().iter() if el.get("id") == "logo"), None)
        except ET.ParseError:
            continue  # 解析失败由 check 报告
        if g is not None and g.get("data-layout") in logo.LOGO_LAYOUTS and (ldir / f"{g.get('data-layout')}.svg").exists():
            layout, mode = g.get("data-layout"), g.get("data-mode") or mode
            break
    texts, report, notes = {}, [], []
    for key in needed_ratios(new):
        on_ratio = [plats[t] for t in new if plats[t]["ratio"] == key]
        svg = cdir / f"{key}.svg"
        if not svg.exists():
            if family:  # 家族封面：用 cover.toml 记录的各成员发布起稿，与已有画幅一致
                texts[svg], note = family_starter(p, family_logos(p, cfg["cover"]["releases"]), on_ratio, ratios[key])
            elif key in readme_ratios():
                texts[svg], note = readme_starter(p, ldir, rid, key, on_ratio, ratios[key], card_theme(p, None, None), False)
            else:
                texts[svg], note = starter_svg(p, ldir, rid, layout, mode, on_ratio, ratios[key])
            report.append(f"{key}.svg：新起稿")
            if note:
                notes.append(f"{key}.svg：{note}")
            continue
        guides = guides_xml(on_ratio, ratios[key])
        for svg in [svg] + ([cdir / f"{key}{DARK_SUFFIX}.svg"] if (cdir / f"{key}{DARK_SUFFIX}.svg").exists() else []):
            text = logo.read_utf8(svg)
            try:
                g0, g1 = group_span(text, "guides")
                updated = text[:g0] + guides + text[g1:]
            except logo.LogoError:  # 参考线层被删掉时补回
                end = text.rindex("</svg>")
                updated = text[:end] + "  " + guides + "\n" + text[end:]
            if updated != text:
                texts[svg] = updated
                report.append(f"{svg.name}：参考线按 {', '.join(pl['id'] for pl in on_ratio)} 更新")
    for svg, text in texts.items():  # 全部生成成功后再写回
        svg.write_text(text, encoding="utf-8")
    cfg["cover"]["platforms"] = new
    cfg["state"]["updated"] = logo.today()
    write_cover_cfg(cdir, cfg)
    md = cdir / "cover.md"  # 只追加文件：在末尾记录调整
    logo.append_text(md, f"\n- {logo.today()} 目标平台调整：{', '.join(old)} → {', '.join(new)}\n")
    unused = [s.name for s in sorted(cdir.glob("*.svg")) if design_ratio(s)[0] not in needed_ratios(new)]
    print(f"已调整 {cdir.name} 的目标平台：{', '.join(old)} → {', '.join(new)}")
    for line in report:
        print(f"  {line}")
    for n in notes:
        print(f"⚠ {n}")
    if unused:
        print(f"不再需要的画幅稿已保留：{', '.join(unused)}（确认不用后可删除）")
    print(f"请运行 {logo.cli_prefix()} cover preview {p.slug} {cdir.name[:3]} 查看效果后提交")


@logo.project_lock()
def cmd_asset(a) -> None:
    p = owner_of(a.slug)
    cdir = cover_dir(p, a.cover)
    src = Path(a.image)
    if not src.exists():
        raise logo.LogoError(f"图片不存在：{src}")
    if src.suffix.lower() not in ASSET_SUFFIXES:
        raise logo.LogoError(f"素材只支持 {', '.join(sorted(ASSET_SUFFIXES))}，收到：{src.suffix}")
    _, dst = register_asset(cdir, src, a.name, a.source, a.license)
    print(f"已登记素材：{logo.rel(dst)}；在设计稿中用 <image href=\"assets/{dst.name}\" …/> 引用")


def register_asset(cdir: Path, src: Path, name: str, source: str, license: str, extra: str = "") -> tuple[str, Path]:
    """把图片登记为封面的下一个编号素材（图片与同名 .md）；./logo cover asset 与 cover import 共用。"""
    data = src.read_bytes()
    if warning := check_static_image(data, src.name, registering=True):
        print(f"⚠ {warning}")
    checked = hashlib.sha256(data).hexdigest()
    del data

    def make_record(stem, dst, sha256):
        if sha256 != checked:
            raise logo.LogoError(f"{src.name}: 登记期间图片发生变化，请核对后重试")
        return logo.render_template("cover-asset.md", id=stem, file=dst.name, sha256=sha256, date=logo.today(),
                                    source=source, license=license) + extra

    return logo.register_image_pair(cdir / "assets", src, name, make_record)


@logo.project_lock()
def cmd_status(a) -> None:
    p = owner_of(a.slug)
    cdir = cover_dir(p, a.cover)
    cfg = cover_cfg(cdir)
    targets = cfg["cover"]["platforms"]
    on = [t.strip() for t in a.on.split(",")] if a.on else (targets if a.status == "live" else [])
    if a.status != "live" and a.on:
        raise logo.LogoError("--on 只用于 live")
    bad = [t for t in on if t not in targets]
    if bad:
        raise logo.LogoError(f"不是该封面的目标平台：{', '.join(bad)}（目标：{', '.join(targets)}）")
    st = cfg["state"]
    wide = readme_platforms().get("wide", {}).get("id")
    if st.get("readme") and (a.status != "live" or wide not in on):  # 首页头图要一直在线
        raise logo.LogoError(f"{cdir.name} 是 {p.slug} 的首页头图，须在 {wide} 上保持上线；要下线先换掉或取消："
                             f"{logo.cli_prefix()} cover select {p.slug} <新编号> --readme --decision <编号>，"
                             f"或 {logo.cli_prefix()} cover select {p.slug} --readme --clear --decision <编号>")
    st["status"], st["live_on"] = a.status, on
    st["live_since"] = logo.today() if a.status == "live" else ""
    st["updated"] = logo.today()
    write_cover_cfg(cdir, cfg)
    print(f"{cdir.name}: {a.status}" + (f"（上线：{', '.join(on)}）" if on else ""))


def cmd_list(a) -> None:
    p = owner_of(a.slug)
    covers = project_covers(p)
    if not covers:
        print(f"{a.slug} 还没有封面（{logo.cli_prefix()} cover new 创建）")
        return
    print("".join(pad(h, w) for h, w in zip(("封面", "状态", "Logo", "目标平台"), (26, 10, 8, 40))) + "上线")
    for cdir in covers:
        cfg = cover_cfg(cdir)
        c, st = cfg["cover"], cfg["state"]
        used = c.get("release") or " ".join(f"{s}:{r}" for s, r in c.get("releases", {}).items())
        row = (cdir.name, st["status"], used, ", ".join(c["platforms"]))
        print("".join(pad(v, w) for v, w in zip(row, (26, 10, 8, 40))) + (", ".join(st["live_on"]) or "—"))


def register(sub) -> None:
    """在 ./logo 下注册 cover 子命令组。"""
    s = sub.add_parser("cover", help="封面（品牌物料）：立项起稿、素材登记、状态与平台登记")
    cs = s.add_subparsers(dest="cover_cmd", required=True, metavar="<封面命令>")
    c = cs.add_parser("new", help="立项：按目标平台推出画幅，生成 cover.toml、cover.md 与各画幅起稿")
    c.add_argument("slug", help="项目短名；家族封面写 series:<系列名>")
    c.add_argument("name", help="英文短名，如 spring-campaign")
    c.add_argument("--platforms", required=True, help="目标平台，逗号分隔，如 youtube,x,xiaohongshu")
    c.add_argument("--release", help="所用 Logo 发布（默认 current_release）")
    c.add_argument("--title", help="中文标题")
    sk = c.add_mutually_exclusive_group()
    sk.add_argument("--from-skeleton", action="store_true",
                    help="沿用系列已登记的封面布局（封面骨架）。有对应画幅时换成本品牌的标志，照片需另行登记。"
                         "缺少的画幅按常规起稿。")
    sk.add_argument("--no-skeleton", action="store_true", help="系列已有骨架但这张封面不套用")
    c.add_argument("--members", help="做家族封面时，先问用户展示哪些品牌、重点突出哪一个。用逗号分隔项目短名，"
                                     "把要突出的品牌排第一，如 brand,food。起稿时它的标志更大，底色也取自它。")
    c.add_argument("--background", help="首页头图起稿的底色（色名，默认图标底色）")
    c.add_argument("--rule", help="首页头图起稿在标志与标语之间的短线颜色（色名，默认不画）")
    c.add_argument("--dark-background", help="另起首页头图的深色稿 <画幅>.dark.svg：底色（色名）")
    c.add_argument("--dark-rule", help="深色稿的短线颜色（色名）")
    c.add_argument("--dark-logo", help="深色稿中标志的配色（默认 color）")
    c.set_defaults(fn=cmd_new)
    c = cs.add_parser("import", help="导入外部生成的封面图作底图（Logo 由系统从发布嵌入）：先 --analyze 预演")
    c.add_argument("slug", help="项目短名；家族封面写 series:<系列名>")
    c.add_argument("file", help="图片路径，或收件箱 inbox/ 中的相对路径")
    c.add_argument("--contains-logo", required=True, choices=["yes", "no"], help="图里是否已画了 Logo（先问用户；yes 会被拒绝）")
    c.add_argument("--contains-text", required=True, choices=["yes", "no"], help="图里是否有文字（先问用户）")
    c.add_argument("--analyze", action="store_true", help="预览底图在各画幅上的效果。预演会写入本地缓存，不改动项目文件。")
    c.add_argument("--platforms", help="新封面的目标平台，逗号分隔")
    c.add_argument("--cover", help="配合 --ratio 给已有封面换底图。家族封面沿用已登记的成员和顺序，无需再填 --members。")
    c.add_argument("--ratio", help="已有封面中要放入底图的画幅，如 3x1")
    c.add_argument("--fit", action="append", metavar="画幅=crop|pad",
                   help="图片与画幅比例不符时，逐个画幅问用户。crop 会居中裁切并铺满画布，"
                        "pad 会保留整张图，空余处露出底色。")
    c.add_argument("--name", help="英文短名（默认取文件名）")
    c.add_argument("--title", help="新封面的中文标题")
    c.add_argument("--release", help="新封面所用 Logo 发布（默认 current_release）")
    c.add_argument("--members", help="新建家族封面时，先问用户展示哪些品牌、重点突出哪一个。用逗号分隔项目短名，"
                                     "把要突出的品牌排第一，如 brand,food。")
    skf = c.add_mutually_exclusive_group()
    skf.add_argument("--from-skeleton", action="store_true",
                     help="新建封面时沿用系列已登记的封面布局（封面骨架）。有对应画幅时换成本品牌的标志，"
                          "照片需另行登记。缺少的画幅按常规起稿。")
    skf.add_argument("--no-skeleton", action="store_true", help="系列已有骨架但不套用")
    c.add_argument("--source", help="来源：哪个工具 / Agent / 模型")
    c.add_argument("--prompt", help="生成时的提示词")
    c.add_argument("--terms", help="使用条款或版权（须用户确认；不清楚写“不清楚”）")
    c.add_argument("--kind", choices=["candidate", "final"], help="candidate 候选 / final 成品")
    c.set_defaults(fn=lambda a: __import__("importer").cmd_cover_import(a))
    c = cs.add_parser("asset", help="登记照片/插画素材（记录来源、授权与 sha256，登记后不可替换）")
    c.add_argument("slug")
    c.add_argument("cover", help="封面编号，如 001")
    c.add_argument("image")
    c.add_argument("--name", required=True, help="英文短名")
    c.add_argument("--source", required=True, help="来源（作者、网址或“自摄”）")
    c.add_argument("--license", required=True, help="授权（如 CC BY 4.0、已购买商用授权、自有版权）")
    c.set_defaults(fn=cmd_asset)
    c = cs.add_parser("preview", help="校对图：画布、各平台裁切（叠遮挡区/安全区）与手机缩略图")
    c.add_argument("slug")
    c.add_argument("cover")
    c.add_argument("platforms", nargs="*", help="只看这些平台（默认全部目标平台）")
    c.set_defaults(fn=cmd_preview)
    c = cs.add_parser("export", help="导出成品到 dist/covers/，默认每个平台一份 PNG 和一份可单独使用的 SVG（含整张素材）",
                      description="默认同时导出 PNG 和 SVG。SVG 包含整张素材，包括裁切后看不见的部分。"
                                  "只需上传图片时可用 --format png，此前导出的 SVG 仍会保留。")
    c.add_argument("slug")
    c.add_argument("cover")
    c.add_argument("platforms", nargs="*", help="只导出这些平台（默认全部目标平台）")
    c.add_argument("--format", choices=["png", "svg"], help="只导出这一种格式（默认两种都导出）")
    c.set_defaults(fn=cmd_export)
    c = cs.add_parser("retarget", help="修改目标平台：新画幅起稿，共用画幅的参考线随之更新")
    c.add_argument("slug")
    c.add_argument("cover")
    c.add_argument("--platforms", required=True, help="新的目标平台（完整列表），逗号分隔")
    c.set_defaults(fn=cmd_retarget)
    c = cs.add_parser("sync-logo", help="Logo 出新发布后，替换各画幅中的 Logo（保留位置、缩放、配色与显示高度）")
    c.add_argument("slug")
    c.add_argument("cover")
    c.add_argument("--release", help="目标发布（默认 current_release）")
    c.add_argument("--member", help="家族封面：只同步这个成员的 Logo")
    c.set_defaults(fn=cmd_sync_logo)
    c = cs.add_parser("select", help="把封面设为首页头图（宣传资料，须引用决策记录）；--clear 取消")
    c.add_argument("slug")
    c.add_argument("cover", nargs="?", help="封面编号，如 001")
    c.add_argument("--readme", action="store_true", required=True, help="设为设计仓库首页的头图（展示卡）")
    c.add_argument("--clear", action="store_true", help="取消首页头图")
    c.add_argument("--decision", required=True, help="决策记录编号，如 003")
    c.set_defaults(fn=cmd_select)
    summary = "在本地记录封面状态，draft 为草稿，live 为已上线，下线后用 archived 标为已归档。此命令不会上传或下架封面。"
    c = cs.add_parser("status", help=summary, description=summary)
    c.add_argument("slug")
    c.add_argument("cover")
    c.add_argument("status", choices=COVER_STATUSES)
    c.add_argument("--on", help="live 时上线的平台，逗号分隔（默认全部目标平台）")
    c.set_defaults(fn=cmd_status)
    c = cs.add_parser("list", help="列出项目的封面：状态、所用 Logo、目标与上线平台")
    c.add_argument("slug")
    c.set_defaults(fn=cmd_list)
    c = cs.add_parser("platforms", help="列出封面平台：所属画幅、尺寸、从画布裁切的比例、规格依据")
    c.add_argument("--ratio", help="只看某个画幅，如 3x1")
    c.set_defaults(fn=cmd_platforms)
