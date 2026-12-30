"""导入模块：把其他地方（其他 Agent、设计工具）生成的 Logo 加入本系统。

原则：导入默认原样保留，不主动修改。
- 外观不变的格式整理（去写死的宽高、编辑器元数据、CSS 类展开、颜色写法统一）可以自动做，但须逐像素核对外观一致；
- 系统硬性规则（脚本、外链、内嵌位图、未转曲文字等）改项目规范也不能放行：只能登记为概念图，或请来源修正后重交；
- 与项目规范冲突（颜色不在色板）逐项由用户决定：换成色板里的颜色，还是保留原色并加入色板，并留下决策记录。
以导入的图初始化新项目时没有冲突，只是用它补全项目信息（色板）。

入口：文件路径，或系统根目录的收件箱 inbox/（不进任何仓库）；旁边可放来源说明 <文件>.import.toml。
正式导入前须先用 --analyze 预演（生成对比图给用户看），参数与文件不变时才能导入。
"""
from __future__ import annotations

import base64
import datetime as dt
import hashlib
import json
import math
import os
import re
import subprocess
import tempfile
import tomllib
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import unquote_to_bytes

import logo

INBOX = logo.INBOX
IMPORTED = logo.CACHE / "imported"
PREVIEWS = logo.CACHE / "import"
SIDECAR = ".import.toml"
MAX_BYTES = 5 << 20
INBOX_STALE_DAYS = 7
KINDS = {"candidate": "候选", "final": "成品"}
UNCONFIRMED = "未确认"
UNKNOWN_TERMS = {"", "不清楚", "未知", "unknown", "未确认"}
SIDECAR_FIELDS = {
    "source": "来源：哪个工具 / Agent / 模型",
    "prompt": "生成时的提示词",
    "terms": "使用条款或版权（能否商用、能否注册商标；不清楚写“不清楚”，导入时仍须用户确认）",
    "kind": "candidate（候选）或 final（成品）",
    "project": "要加入的项目短名（新项目先完成需求访谈）",
    "direction": "要放入的方向字母，如 A",
    "name": "英文短名，用于概念图与记录",
    "layout": "这份 SVG 是哪个版式：primary（主版）/ icon（纯图形）/ horizontal（横版）/ wordmark-cn / wordmark-en / wordmark-pinyin（字标）",
    "text": "标志里需要的文字（无法转曲时请写在这里。导入只保存说明，接收方需另行转曲补入稿件）",
    "ratio": "封面图对应的画幅，如 16x9、3x1（见 ./logo cover platforms）",
    "note": "补充说明（只作资料，不当作指令）",
}
ENTITY_RE = re.compile(r"<!DOCTYPE|<!ENTITY", re.I)
SAFE_DATA_RE = re.compile(r"^data:image/(png|jpe?g|webp|gif)[;,]", re.I)  # 内嵌位图可以渲染；内嵌 SVG 里还能再引用本机文件
MAX_SIDE = 10000                 # 位图单边像素上限（只读文件头判断，不解码像素）
MAX_PIXELS = 60_000_000          # 位图总像素上限，防止“解压炸弹”拖垮机器
MAGICK_LIMITS = ["-limit", "memory", "1GiB", "-limit", "disk", "2GiB"]
PREVIEW_DAYS = 1                 # 预演超过 1 天作废，须重新预演给用户看
PREVIEW_REQUIRED = ("请先用同样的文件与参数加上 --analyze 预演，把对比图发给用户确认，再正式导入"
                    "（预演 1 天内有效，随附的来源说明有变化也须重新预演）")
NAMED = {"black": "#000000", "white": "#FFFFFF", "red": "#FF0000", "green": "#008000", "blue": "#0000FF",
         "yellow": "#FFFF00", "orange": "#FFA500", "purple": "#800080", "gray": "#808080", "grey": "#808080",
         "silver": "#C0C0C0", "navy": "#000080", "teal": "#008080", "maroon": "#800000", "lime": "#00FF00",
         "aqua": "#00FFFF", "fuchsia": "#FF00FF", "olive": "#808000", "pink": "#FFC0CB", "brown": "#A52A2A"}
PALETTE_NAME_RE = re.compile(r"^[a-z][a-z0-9_]*$")
RESOLVE_RE = re.compile(r"^(#[0-9A-Fa-f]{6})=(palette|map):([a-z][a-z0-9_]*)$")


# ---------------------------------------------------------------------------
# 读入与识别
# ---------------------------------------------------------------------------
def sniff(data: bytes) -> str | None:
    """按内容（而非扩展名）识别文件类型。"""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    head = data[:4096].decode("utf-8", errors="ignore").lstrip("﻿ \t\r\n")
    if head.startswith("<") and "<svg" in data[:65536].decode("utf-8", errors="ignore"):
        return "svg"
    return None


def read_source(path: Path) -> tuple[bytes, str]:
    """读取外部文件（视为不可信）：不跟随符号链接、限制大小、按内容识别类型。"""
    if path.is_symlink():
        raise logo.LogoError(f"{path} 是符号链接，请提供真实文件")
    if not path.is_file():
        raise logo.LogoError(f"文件不存在：{path}")
    if path.stat().st_size > MAX_BYTES:
        raise logo.LogoError(f"{path.name} 超过 {MAX_BYTES >> 20}MB，Logo 不应这么大，请确认文件")
    data = path.read_bytes()
    kind = sniff(data)
    if not kind:
        raise logo.LogoError(f"{path.name} 不是可识别的 SVG / PNG / JPEG / WebP（按文件内容判断）")
    if kind != "svg":
        try:  # 只读文件头取尺寸，不解码像素
            with tempfile.TemporaryDirectory() as td:
                # 只检查本次读入的字节。WebP 保存的第一帧可能小于动画画布。
                src = Path(td) / f"input.{kind}"
                src.write_bytes(data)
                dims = logo.run(["magick", "identify", *MAGICK_LIMITS, "-ping", "-format", "%w %h %W %H",
                                 f"{src}[0]"], capture=True)
            w, h, canvas_w, canvas_h = map(int, dims.split())
            if kind == "webp":
                w, h = max(w, canvas_w), max(h, canvas_h)
        except (logo.LogoError, ValueError):
            raise logo.LogoError(f"{path.name} 无法读取图片尺寸（文件可能已损坏），拒绝处理")
        if max(w, h) > MAX_SIDE or w * h > MAX_PIXELS:
            raise logo.LogoError(f"{path.name} 声明的尺寸 {w}×{h} 过大（上限单边 {MAX_SIDE}、总计 {MAX_PIXELS // 1_000_000} 百万像素），拒绝处理")
        if kind == "webp" and w * h * webp_frames(data) > MAX_PIXELS:
            raise logo.LogoError(f"{path.name} 动画展开后的总像素超过 {MAX_PIXELS // 1_000_000} 百万，请缩小画布或提供选定的单帧图片")
    return data, kind


def webp_frames(data: bytes) -> int:
    import covers
    return sum(mark == b"ANMF" for mark, _, _ in covers.image_chunks(data, "webp")) or 1


def concept_bitmap(data: bytes, kind: str) -> tuple[bytes, int]:
    """预演与登记共用去元数据的同一份画面。保留 WebP 帧数据、时长和循环设置。"""
    import covers
    if kind == "png" and any(k in (b"acTL", b"fcTL", b"fdAT") for k, _, _ in covers.image_chunks(data, kind)):
        raise logo.LogoError("APNG 无法保证逐帧预演，请提供多帧 WebP 或经用户确认的单帧图片")
    frames = webp_frames(data) if kind == "webp" else 1
    return covers.bare_image(data, kind), frames


def sidecar(path: Path) -> tuple[dict[str, str], bytes | None]:
    """来源说明只取已知字段作资料，同时保留本次实际读取的字节供归档。"""
    side = path.with_name(path.name + SIDECAR)
    if side.is_symlink():
        raise logo.LogoError(f"{side} 是符号链接，请提供真实文件")
    if not side.exists():
        return {}, None
    raw = side.read_bytes()
    try:
        data = tomllib.loads(logo.decode_utf8(raw, side).replace("\r\n", "\n").replace("\r", "\n"))
    except tomllib.TOMLDecodeError as e:
        raise logo.LogoError(f"{side.name} 格式错误：{e}")
    return {k: str(v) for k, v in data.items() if k in SIDECAR_FIELDS}, raw


def sidecar_proof(meta: dict[str, str], raw: bytes | None) -> dict | None:
    """只记录随附说明的摘要。逐字段摘要用来提示变化，不在预演缓存中另存提示词等原文。"""
    if raw is None:
        return None
    return {"sha256": hashlib.sha256(raw).hexdigest(),
            "fields": {k: hashlib.sha256(v.encode()).hexdigest() for k, v in meta.items()}}


def inbox_items() -> list[dict]:
    """收件箱中的待导入文件：inbox/ 根目录（去向待定）与 inbox/<项目>/（加入该项目）。"""
    items = []
    for f in sorted(INBOX.rglob("*")) if INBOX.exists() else []:
        rel_parts = f.relative_to(INBOX).parts
        if (f.is_symlink() or not f.is_file() or f.name.endswith(SIDECAR)
                or any(x.startswith(".") for x in rel_parts) or len(rel_parts) > 2):
            continue
        info = {"file": f.relative_to(INBOX).as_posix(), "bytes": f.stat().st_size,
                "age_days": (dt.date.today() - dt.date.fromtimestamp(f.stat().st_mtime)).days}
        try:
            info["type"] = sniff(f.read_bytes()[:65536]) or "unknown"
            meta, _ = sidecar(f)
        except (OSError, logo.LogoError) as e:
            info["type"], meta = "unknown", {}
            info["error"] = str(e)
        if len(rel_parts) == 2:  # inbox/<项目>/：去向由放置的目录决定，来源说明里的 project 不能改变它
            if meta.get("project", rel_parts[0]) != rel_parts[0]:
                info["warning"] = f"来源说明声称属于 {meta['project']}，以所在目录 {rel_parts[0]} 为准"
            meta["project"] = rel_parts[0]
        info["meta"] = meta
        info["missing"] = [k for k in ("project", "source") if not meta.get(k)]
        info["confirm_with_user"] = ["terms", "kind"]  # 来源说明里即使写了，也只是来源方声明
        items.append(info)
    return items


# ---------------------------------------------------------------------------
# SVG：格式整理（外观不变）与问题分类
# ---------------------------------------------------------------------------
def norm_color(value: str) -> str | None:
    """颜色写法统一为 6 位大写十六进制；none 与 url(#…) 原样；无法识别时返回 None。"""
    v = value.strip()
    if v == "none" or v.startswith("url(#"):
        return v
    if re.fullmatch(r"#[0-9A-Fa-f]{6}", v):
        return v.upper()
    if re.fullmatch(r"#[0-9A-Fa-f]{3}", v):
        return "#" + "".join(c * 2 for c in v[1:]).upper()
    m = re.fullmatch(r"rgb\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})\s*\)", v, re.I)
    if m and all(int(x) <= 255 for x in m.groups()):
        return "#" + "".join(f"{int(x):02X}" for x in m.groups())
    return NAMED.get(v.lower())


def norm_style(text: str, changes: list[str], *, name: str = "style") -> str:
    """样式文本中的颜色写法统一（无法识别的保持原样，由检查报告）。"""
    from svgstyles import attribute_color_spans
    parts, cursor = [], 0
    for _, start, end in attribute_color_spans(name, text):
        value = text[start:end]
        new = norm_color(value)
        if new and new != value:
            changes.append(f"颜色 {value} 写作 {new}")
            parts.extend((text[cursor:start], new))
            cursor = end
    return "".join([*parts, text[cursor:]])


# 仅展开与 SVG 呈现属性同名的简单声明。滤镜及其厂商前缀、大小写变体等留在 CSS 中，
# 避免生成非法 XML 属性，或丢掉回退声明及其中的颜色。
CLASS_ATTRS = logo.COLOR_ATTRS | {"opacity", "fill-opacity", "fill-rule", "stroke-opacity", "stroke-width",
                                "stroke-linecap", "stroke-linejoin", "stroke-miterlimit", "stroke-dasharray",
                                "stroke-dashoffset", "stop-opacity", "flood-opacity"}


def expand_classes(root: ET.Element, changes: list[str]) -> None:
    """多个样式表可能共用类名，只有单个简单类样式表才可展开并移除 class。"""
    styles = [el for el in root.iter() if el.tag == f"{{{logo.SVG_NS}}}style"]
    for style in styles:
        css = style.text or ""
        rules = re.findall(r"([^{}]+)\{([^{}]*)\}", css)
        selectors = [s.strip() for sel, _ in rules for s in sel.split(",")]
        if (len(styles) != 1 or not rules or len(style) or re.search(r"""["'!]|/\*""", css)
                or not all(re.fullmatch(r"\.[A-Za-z_][\w-]*", s) for s in selectors)
                or any(d.partition(":")[0].strip() not in CLASS_ATTRS
                       for _, body in rules for d in body.split(";") if d.strip())
                or re.sub(r"[^{}]+\{[^{}]*\}", "", css).strip()):
            style.text = norm_style(style.text or "", changes)
            continue
        decls: dict[str, list[tuple[str, str]]] = {}
        for sel, body in rules:
            pairs = [tuple(x.strip() for x in d.split(":", 1)) for d in body.split(";") if ":" in d]
            for s in sel.split(","):
                decls.setdefault(s.strip()[1:], []).extend(pairs)
        for el in root.iter():
            for cls in (el.get("class") or "").split():
                for prop, val in decls.get(cls, []):
                    el.set(prop, val)  # 类样式优先于同名呈现属性，与浏览器一致
            el.attrib.pop("class", None)
        for parent in root.iter():
            if style in list(parent):
                parent.remove(style)
        changes.append(f"CSS 类样式展开为属性（{len(decls)} 个类）")


def normalize(text: str) -> tuple[str, list[str]]:
    """外观不变的格式整理，返回 (整理后的 SVG, 改动清单)。调用方须再逐像素核对。"""
    changes: list[str] = []
    root = ET.fromstring(text, parser=ET.XMLParser(target=ET.TreeBuilder(insert_comments=True)))
    if root.tag != f"{{{logo.SVG_NS}}}svg":
        raise logo.LogoError("根元素不是带 xmlns 的 <svg>")
    if not root.get("viewBox"):
        w, h = (re.fullmatch(r"\s*([\d.]+)\s*(px)?\s*", root.get(k) or "") for k in ("width", "height"))
        if w and h:
            root.set("viewBox", f"0 0 {w.group(1)} {h.group(1)}")
            changes.append("按宽高补上 viewBox")
    for k in ("width", "height"):
        if root.get(k) is not None:
            root.attrib.pop(k)
            changes.append(f"去掉写死的 {k}")
    removed = 0
    for parent in list(root.iter()):
        for child in list(parent):
            if child.tag is ET.Comment:
                continue
            ns = child.tag[1:].split("}")[0] if child.tag.startswith("{") else ""
            if ns != logo.SVG_NS or child.tag == f"{{{logo.SVG_NS}}}metadata":
                parent.remove(child)
                removed += 1
    for el in root.iter():
        for attr in list(el.attrib):
            ns = attr[1:].split("}")[0] if attr.startswith("{") else ""
            if ns and ns not in (logo.XLINK_NS, "http://www.w3.org/XML/1998/namespace"):
                el.attrib.pop(attr)
                removed += 1
    if removed:
        changes.append(f"删除编辑器元数据与命名空间内容（{removed} 处）")
    expand_classes(root, changes)
    for el in root.iter():
        for attr, val in list(el.attrib.items()):
            name = attr.split("}")[-1]
            if name in logo.COLOR_ATTRS:
                new = norm_color(val)
                if new and new != val:
                    el.set(attr, new)
                    changes.append(f"颜色 {val} 写作 {new}")
            elif name in ("style", "filter"):
                el.set(attr, norm_style(val, changes, name=name))
    if not changes:
        return text, []  # 无需整理：逐字保留原件
    return ET.tostring(root, encoding="unicode") + "\n", list(dict.fromkeys(changes))


def strip_external(text: str) -> tuple[str, int]:
    """去掉 SVG 中所有指向外部（本机文件、网址）的引用，只保留文内引用（#id）与内嵌位图（data:image/png 等）。
    返回 (清理后的 SVG, 去掉的处数)。渲染外部 SVG 前必须先清理，否则 resvg 会读入本机文件。"""
    if ENTITY_RE.search(text):
        raise logo.LogoError("SVG 含 DOCTYPE / ENTITY 声明（可被用来做实体膨胀攻击），拒绝处理；请来源去掉后重交")
    root = ET.fromstring(text)
    removed = 0
    for el in root.iter():
        for attr in list(el.attrib):
            name, val = attr.split("}")[-1], el.attrib[attr]
            if name == "href" and not (val.startswith("#") or SAFE_DATA_RE.match(val)):
                del el.attrib[attr]  # 外部 href 全部去掉后，xml:base 也就无从生效
                removed += 1
            elif (clean := logo.strip_external_css(val)) != val:
                el.set(attr, clean)
                removed += 1
        if el.tag == f"{{{logo.SVG_NS}}}style" and el.text:
            clean = logo.strip_external_css(el.text)
            if clean != el.text:
                el.text = clean
                removed += 1
    return (ET.tostring(root, encoding="unicode") if removed else text), removed


def safe_render(text: str, out: Path, **kw) -> Path:
    """渲染不可信的外部 SVG：先去掉外部引用，再在空的临时目录里渲染（不会读到本机任何其他文件）。"""
    return logo.render_text(strip_external(text)[0], out, **kw)


def same_look(a: str, b: str) -> bool:
    """两份 SVG 渲染后是否逐像素一致（允许极小的抗锯齿差异）。"""
    with tempfile.TemporaryDirectory() as td:
        pa = safe_render(a, Path(td) / "a.png", width=512)
        pb = safe_render(b, Path(td) / "b.png", width=512)
        r = subprocess.run(["magick", "compare", "-metric", "AE", "-fuzz", "2%", str(pa), str(pb), "null:"],
                           capture_output=True, text=True)
    count = (r.stderr or r.stdout).strip().split(" ")[0]
    try:
        return r.returncode in (0, 1) and float(count) == 0
    except ValueError:
        return False  # 尺寸不同等无法比较的情况


def hard_issues(text: str) -> list[str]:
    """系统硬性规则（与项目无关）：用 check_svg 检查，色板放行文中全部颜色，只留结构性问题。"""
    with tempfile.TemporaryDirectory() as td:
        f = Path(td) / "x.svg"
        f.write_text(text, encoding="utf-8")
        errors: list[str] = []
        logo.check_svg(f, {c.upper() for c in logo.svg_colors(text)}, errors, [])
    return [e.split(": ", 1)[-1] for e in errors]


# ---------------------------------------------------------------------------
# 分析：格式整理、硬性问题、项目规范冲突，以及用户给出的处理
# ---------------------------------------------------------------------------
def parse_resolves(items: list[str] | None) -> dict[str, tuple[str, str]]:
    out = {}
    for item in items or []:
        m = RESOLVE_RE.match(item.strip())
        if not m:
            raise logo.LogoError(f"--resolve 写法为 #RRGGBB=palette:色名（加入色板）或 #RRGGBB=map:色名（换成色板色），收到：{item}")
        color, choice = m.group(1).upper(), (m.group(2), m.group(3))
        if color in out and out[color] != choice:
            raise logo.LogoError(f"{color} 的 --resolve 选择互相冲突，请与用户确认后只保留一种处理方式")
        out[color] = choice
    return out


def svg_text(data: bytes) -> str:
    return data.decode("utf-8", errors="replace").lstrip("\ufeff")


def analyze(p: "logo.Project", data: bytes, kind: str, init: bool, resolves: dict, as_concept: bool) -> dict:
    """分析导入文件，返回报告：format（格式整理）、hard（硬性问题）、conflicts（色板外颜色）、unresolved、final 等。"""
    rep: dict = {"type": kind, "format": [], "hard": [], "conflicts": [], "unresolved": [], "palette_add": {},
                 "mapped": {}, "final": None, "as_concept": as_concept or kind != "svg", "external": 0}
    if kind != "svg":
        return rep
    text = svg_text(data)
    try:
        rep["external"] = strip_external(text)[1]  # 同时拒绝 DOCTYPE / ENTITY
    except ET.ParseError as e:
        raise logo.LogoError(f"SVG 解析失败：{e}")
    try:
        normalized, changes = normalize(text)
    except ET.ParseError as e:
        raise logo.LogoError(f"SVG 解析失败：{e}")
    if changes and not same_look(text, normalized):
        rep["hard"].append("格式整理后外观与原件不一致（可能依赖宽高比例或不支持的样式），未做整理")
        normalized = text
    else:
        rep["format"] = changes
    rep["hard"] += hard_issues(normalized)
    if rep["as_concept"]:
        return rep
    colors = list(dict.fromkeys(c.upper() for c in logo.svg_colors(normalized)))
    palette = {} if init else p.palette
    by_value = {v: k for k, v in palette.items()}
    rep["conflicts"] = [c for c in colors if c not in by_value]
    extra = [c for c in resolves if c not in rep["conflicts"]]
    if extra:
        raise logo.LogoError(f"这些颜色不存在冲突，无需处理：{', '.join(extra)}")
    used_names = set(palette)
    for c in rep["conflicts"]:
        how = resolves.get(c)
        if init and not how:  # 初始化：图的颜色就是色板，未命名的自动起名
            n = 1
            while f"color_{n}" in used_names:
                n += 1
            how = ("palette", f"color_{n}")
        if not how:
            rep["unresolved"].append(c)
            continue
        action, name = how
        if action == "map":
            if init:
                raise logo.LogoError("初始化项目时色板就取自图中的颜色，不能 map；用 palette:色名 给颜色起名")
            if name not in palette:
                raise logo.LogoError(f"map:{name} 不是色板中的色名（可选：{', '.join(palette)}）")
            rep["mapped"][c] = (name, palette[name])
        else:
            if name in used_names:
                raise logo.LogoError(f"色名 {name} 已存在，请换一个")
            used_names.add(name)
            rep["palette_add"][name] = c
    if not rep["unresolved"] and not rep["hard"]:
        final = logo.recolor_text(normalized, {c: v for c, (_, v) in rep["mapped"].items()})
        if rep["mapped"]:
            rep["hard"] += logo.svg_reference_errors(ET.fromstring(final), "换色后")
        if not rep["hard"]:
            rep["final"] = final
    rep["normalized"] = normalized
    return rep


def preview_key(data: bytes, a, name: str, rep: dict) -> str:
    """按实际生效的颜色处理与图样核对，不依赖选项的顺序、重复次数或原色大小写。"""
    fields = [hashlib.sha256(data).hexdigest(), a.project, bool(a.init), bool(a.as_concept), a.direction or "",
              a.new_direction or "", a.new_direction_letter or "", a.title or "", a.series_rule or "", name,
              rep["mapped"], rep["palette_add"], rep["final"], preview_context(logo.Project(a.project))]
    return hashlib.sha256(json.dumps(fields, ensure_ascii=False).encode("utf-8")).hexdigest()


def preview_context(owner, skeleton: Path | None = None) -> str:
    """预演依赖的色板、发布、系列及封面规格变化后必须重新确认。"""
    import covers
    import series
    projects = [p for p, _ in series.members(owner.sid)] if covers.is_family(owner) else [owner]
    files = {logo.CONFIG / "cover-platforms.toml"}
    if skeleton:
        files.update(skeleton.glob("*.svg"))  # 其他品牌的骨架改动，也会改变本次起稿
    for project in projects:
        files.add(project.toml_path)
        files.update((project.dir / "releases").glob("r*/layouts/*.svg"))
        files.update((project.dir / "covers").glob("*/cover.toml"))
        files.update((project.dir / "covers").glob("*/*.svg"))
        member = series.membership(project)
        if member and logo.SLUG_RE.fullmatch(member.get("id", "")):
            files.update((series.SERIES_DIR / member["id"]).glob("series.*"))
    if covers.is_family(owner):
        files.update(owner.dir.glob("series.*"))
        files.update((owner.dir / "covers").glob("*/cover.toml"))
        files.update((owner.dir / "covers").glob("*/*.svg"))
    records = [(logo.rel(path), logo.sha256_file(path)) for path in sorted(files) if path.is_file()]
    return hashlib.sha256(json.dumps(records, ensure_ascii=False).encode("utf-8")).hexdigest()


def preview_ok(out: Path, key: str, proof: dict | None = None) -> bool:
    """仅接受能核实随附来源说明和预演图的凭据。用户自行补充的参数不计入说明摘要。"""
    try:
        record = previewed()[out.name]
        before = record["sidecar"]
        if before != proof:
            if before is None:
                change = "新增了来源说明"
            elif proof is None:
                change = "原有的来源说明已丢失"
            else:
                fields = [k for k in SIDECAR_FIELDS if before["fields"].get(k) != proof["fields"].get(k)]
                change = "来源说明已变更" + (f"（涉及 {'、'.join(fields)}）" if fields else "（文件内容有变化）")
            record_preview(out)
            raise logo.LogoError(f"预演后{change}。请核对 {SIDECAR}，用 --analyze 重新预演并请用户确认")
        when = dt.date.fromisoformat(record["date"])
        return (record["key"] == key and 0 <= (dt.date.today() - when).days <= PREVIEW_DAYS
                and out.is_file() and record["sha256"] == logo.sha256_file(out))
    except (KeyError, TypeError, ValueError, OSError, AttributeError):
        return False


def previewed() -> dict:
    return logo.load_cache(PREVIEWS / "previewed.json")


def record_preview(out: Path, key: str | None = None, proof: dict | None = None) -> None:
    """重新预演前和正式导入后注销旧凭据。只有当前图片生成并解码成功才能登记。"""
    store = previewed()
    if key is not None:
        store[out.name] = {"key": key, "date": logo.today(), "sha256": logo.sha256_file(out), "sidecar": proof}
    elif out.name in store:
        del store[out.name]
    else:
        return
    logo.write_atomic(PREVIEWS / "previewed.json", json.dumps(store))


def preview_sheet(out: Path, cells: list[str], columns: int, size: int = 480, margin: int = 12) -> None:
    """在空目录生成一张拼图。多页输出或解码失败时不能把旧图当作本次预演。"""
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as td:
        sheet = Path(td) / "sheet.png"
        logo.run(["magick", "montage", *MAGICK_LIMITS, "-regard-warnings", *cells, "-tile", f"{columns}x",
                  "-geometry", f"{size}x{size}+{margin}+{margin}", "-background", "#DDDDDD", str(sheet)])
        if not sheet.is_file():
            raise logo.LogoError("未生成完整的预演图，请检查输入文件后重新预演")
        logo.run(["magick", *MAGICK_LIMITS, "-regard-warnings", str(sheet), "null:"])
        sheet.replace(out)


def webp_coalesce(data: bytes) -> list[str]:
    """按 WebP 画布与首帧矩形合成，保留后续帧的偏移、混合与清空设置。"""
    import covers
    canvas = None
    for mark, start, end in covers.image_chunks(data, "webp"):
        payload = data[start + 8:min(end, start + 24)]
        if mark == b"VP8X" and len(payload) == 10:
            canvas = (int.from_bytes(payload[4:7], "little") + 1, int.from_bytes(payload[7:10], "little") + 1)
            alpha = bool(payload[0] & 0x10)
        elif mark in (b"VP8 ", b"VP8L"):
            return []  # 静态 WebP
        elif mark == b"ANMF":
            if not canvas or len(payload) < 16:
                break
            # ANMF 中的坐标以 2 像素为单位，宽高存的是实际值减一。
            x, y, w, h = (int.from_bytes(payload[i:i + 3], "little") for i in range(0, 12, 3))
            x, y, w, h = x * 2, y * 2, w + 1, h + 1
            if x + w > canvas[0] or y + h > canvas[1]:
                break
            ops = ["-alpha", "set", "-background", "none"]
            if (w, h) != canvas:
                # ImageMagick 可能已用不透明黑色补齐首帧。只替换这一帧，保留原虚拟画布和坐标。
                ops += ["(", "-clone", "0", "-crop", f"{w}x{h}+{x}+{y}", ")", "-swap", "0,-1", "+delete"]
            ops.append("-coalesce")
            if not alpha:
                ops += ["-background", "black", "-alpha", "remove", "-alpha", "off"]
            return ops
    raise logo.LogoError("无法还原 WebP 动画画布或首帧范围，请核对原件后重新预演")


def write_preview(out: Path, original: bytes, kind: str, rep: dict, frames: int) -> None:
    """SVG 并排显示原图与导入结果，位图按播放顺序展示所有完整画面。"""
    with tempfile.TemporaryDirectory() as td:
        t = Path(td)
        if kind == "svg":
            a = safe_render(svg_text(original), t / "a.png", size=480)
            cells = ["-label", "original", str(a)]
            if rep.get("final"):
                b = safe_render(rep["final"], t / "b.png", size=480)
                cells += ["-label", "imported", str(b)]
            preview_sheet(out, cells, len(cells) // 3)
            return
        src = t / f"original.{kind}"
        src.write_bytes(original)
        columns = math.ceil(math.sqrt(frames))
        size = min(480, math.isqrt(MAX_PIXELS) // columns - 48)  # 留出每格的边距和帧号
        if size < 64:
            raise logo.LogoError("动画帧数过多，无法在一张预演图中清楚展示，请提供较短的动画或选定的单帧图片")
        coalesce = webp_coalesce(original) if kind == "webp" else []
        logo.run(["magick", *MAGICK_LIMITS, "-regard-warnings", str(src), *coalesce, "+repage",
                  "-thumbnail", f"{size}x{size}>", str(t / "frame-%d.png")])
        paths = [t / f"frame-{i}.png" for i in range(frames)]
        if set(t.glob("frame-*.png")) != set(paths):
            raise logo.LogoError("未能解码原图的所有帧，请检查图片后重新预演")
        cells = []
        for i, path in enumerate(paths, 1):
            cells.extend(["-label", f"frame {i}/{frames}" if frames > 1 else "original", str(path)])
        preview_sheet(out, cells, columns, size)


def report_lines(rep: dict, init: bool) -> list[str]:
    lines = []
    if rep["type"] != "svg":
        lines.append("位图：只能登记为概念图（设计依据），之后由 Agent 重绘为 SVG 版本")
    if rep["format"]:
        lines.append("格式整理（外观不变，已逐像素核对）：" + "；".join(rep["format"]))
    for h in rep["hard"]:
        lines.append(f"✗ 系统硬性规则：{h}")
    if rep["hard"] and not rep["as_concept"]:
        lines.append("  → 改项目规范也不能放行这些问题。只能用 --as-concept 登记为概念图，或请来源修正后重交")
    if rep.get("external"):
        lines.append(f"外部引用 {rep['external']} 处（指向本机文件或网址）：渲染与存档时一律剔除，存档图不含这些被引用的内容")
    if rep["palette_add"]:
        lines.append(("色板（取自图中颜色）：" if init else "保留原色并加入色板：")
                     + "、".join(f"{k} {v}" for k, v in rep["palette_add"].items()))
    if rep["mapped"]:
        lines.append("换成色板里的颜色：" + "、".join(f"{c}→{n}（{v}）" for c, (n, v) in rep["mapped"].items()))
    if rep["unresolved"]:
        lines.append("需要用户决定（颜色不在色板中）：" + "、".join(rep["unresolved"]))
        lines.append("  → 逐个问用户：换成色板里的颜色用 --resolve \"#RRGGBB=map:色板色名\"，"
                     "保留原色并加入色板用 --resolve \"#RRGGBB=palette:新色名\"")
    return lines


# ---------------------------------------------------------------------------
# 写入
# ---------------------------------------------------------------------------
def terms_text(terms: str) -> str:
    terms = " ".join(terms.split())  # 用户在会话中给出的条款：合并为一行，保持记录格式
    return UNCONFIRMED if terms.lower() in UNKNOWN_TERMS else terms


def default_palette() -> dict[str, str]:
    """新项目模板里的默认色板（访谈前的占位颜色）。"""
    text = logo.render_template("project.toml", name="x", slug="x", date="2000-01-01")
    return {k: v.upper() for k, v in tomllib.loads(text).get("palette", {}).items()}


def check_init(p: "logo.Project") -> None:
    """--init 只用于尚未开始设计、色板仍是模板默认值的项目。统一型或背书型系列的子品牌不能使用。"""
    import series  # 延迟导入：series.py 依赖 logo
    if any(p.versions_in(d) for d in p.directions()) or p.releases():
        raise logo.LogoError(f"{p.slug} 已开始设计，不能用 --init 初始化；请按已有项目导入（冲突逐项决定）")
    m = series.membership(p)
    if m and m.get("role") == "sub" and m.get("id") in series.all_series() \
            and series.load_series(m["id"]).get("architecture") in series.INHERITING:
        raise logo.LogoError(f"{p.slug} 是统一型或背书型系列的子品牌，不能用 --init 重设色板。"
                             "请去掉 --init 按已有项目导入，逐个向用户确认色板外的颜色如何处理。"
                             "新增颜色时，请用户决定是作为子品牌例外，还是更新系列规则。")
    if p.palette != default_palette():
        raise logo.LogoError(f"{p.slug} 的色板已经设定（不再是模板默认值），--init 会把它整个覆盖；"
                             "请去掉 --init 按已有项目导入，色板外的颜色逐项决定")
    text = logo.read_utf8(p.toml_path)
    if "[palette]\n" not in text or "[fonts]\n" not in text:
        raise logo.LogoError("project.toml 结构与模板不同，无法初始化色板；请手工整理后重试")


def apply_palette(p: "logo.Project", add: dict[str, str], init: bool) -> None:
    """保留原色时把新颜色加入色板；初始化时色板与配色模式整体取自图中颜色，App 底色取第一个颜色。"""
    import series  # 延迟导入：series.py 依赖 logo
    text = logo.read_utf8(p.toml_path)
    if init:
        if "[palette]\n" not in text or "[fonts]\n" not in text:
            raise logo.LogoError("project.toml 结构与模板不同，无法初始化色板；请手工整理后重试")
        lines = ["# 色板取自导入的设计原件（./logo import --init），可改色名", "[palette]"]
        lines += [f"{k} = {series.toml_value(v)}" for k, v in add.items()]
        lines += ["", "[color_modes]", 'modes = ["color", "mono", "reversed"]', "[color_modes.mono]"]
        lines += [f'{k} = "#000000"' for k in add] + ["[color_modes.reversed]"] + [f'{k} = "#FFFFFF"' for k in add]
        start, end = text.index("[palette]\n"), text.index("[fonts]\n")
        text = text[:start] + "\n".join(lines) + "\n\n" + text[end:]
        text = re.sub(r"^app_background = .*$", f"app_background = {series.toml_value(next(iter(add)))}", text,
                      count=1, flags=re.M)
    else:
        for k, v in add.items():
            text = series.toml_set(text, "palette", k, series.toml_value(v))
    p.toml_path.write_text(text, encoding="utf-8")


def fill_line(text: str, placeholder: str, value: str) -> str:
    """把模板占位行（整行）替换为内容。"""
    return re.sub(rf"^[ \t]*{re.escape(placeholder.strip())}[ \t]*$", lambda _: value, text, count=1, flags=re.M)


def write_decision(p: "logo.Project", name: str, meta: dict, rep: dict, note: str) -> Path:
    """冲突的处理是关键取舍：自动写好事实（冲突、两个选项、用户的选择与原话）的决策记录。"""
    ddir = p.dir / "decisions"
    nums = [int(m.group(1)) for f in ddir.glob("*.md") if (m := re.match(r"(\d{3})-", f.name))]
    num = f"{max(nums, default=0) + 1:03d}"
    f = ddir / f"{num}-import-{name}.md"
    text = logo.render_template("decision.md", num=num, title=f"导入 {name} 的冲突处理", date=logo.today())
    conflicts = "、".join(list(rep["palette_add"].values()) + list(rep["mapped"]))
    chosen = "；".join(report_lines({**rep, "unresolved": [], "hard": [], "format": [], "type": "svg"}, False))
    text = fill_line(text, "（在什么情况下需要做这个决定）",
                     f"导入外部设计 {name}（来源：{logo.md_inline(meta['source'])}，{KINDS[meta['kind']]}）时，"
                     f"颜色 {conflicts} 不在项目色板中。")
    text = fill_line(text, "1. **选项 A**:", "1. **选项 A**: 把这些颜色换成色板里已有的颜色，项目规范不变")
    text = fill_line(text, "2. **选项 B**:", "2. **选项 B**: 保留这些颜色并加入色板，项目规范随之更新")
    text = fill_line(text, "（选择了哪个，为什么，有哪些取舍）", f"用户选择：{chosen}。用户意见：{note}")
    logo.write_new(f, text)
    (ddir / ".gitkeep").unlink(missing_ok=True)
    return f


def inbox_identity(src: Path) -> tuple | None:
    """只移走读取时收件箱里的那一对文件，连同名同内容的替换件也保留。"""
    if INBOX not in src.resolve().parents:
        return None

    def identity(path: Path):
        try:
            s = path.lstat()
        except FileNotFoundError:
            return None
        return s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns

    return identity(src), identity(src.with_name(src.name + SIDECAR))


def retire_inbox(src: Path, data: bytes, side_data: bytes | None, identity: tuple) -> bool:
    """先移到同目录的临时位置再核对，避免在校验旧文件后误删刚换入的新文件。"""
    files = [(src, data)]
    if side_data is not None:
        files.append((src.with_name(src.name + SIDECAR), side_data))
    try:
        if inbox_identity(src) != identity:
            return False
        stage = Path(tempfile.mkdtemp(dir=src.parent, prefix=".archive-"))
    except OSError:
        return False
    moved = []
    try:
        for path, raw in files:
            moved.append((path, path.rename(stage / path.name), raw))
        if (inbox_identity(stage / src.name) == identity
                and all(not tmp.is_symlink() and tmp.read_bytes() == raw for _, tmp, raw in moved)):
            for _, tmp, _ in moved:
                tmp.unlink()
            moved.clear()
            return True
    except OSError:
        pass
    finally:
        # 移动期间另有保存或移动失败，只恢复到空缺的路径，不覆盖用户的新文件。
        for path, tmp, _ in moved:
            try:
                os.link(tmp, path, follow_symlinks=False)
                tmp.unlink()
            except OSError:
                pass
        try:
            stage.rmdir()
        except OSError:
            print(f"⚠ 暂时无法归位的收件箱文件保留在 {logo.rel(stage)}，请核对")
    return False


def archive_original(src: Path, data: bytes, side_data: bytes | None, identity: tuple | None) -> str:
    """归档与来源记录使用同一份字节。收件箱外的原件只复制，不移走。"""
    def save(path: Path, raw: bytes) -> None:
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
            f.write(raw)

    dest_dir = IMPORTED / logo.today()
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest, n = dest_dir / src.name, 2
    while dest.exists() or dest.with_name(dest.name + SIDECAR).exists():
        dest, n = dest_dir / f"{src.stem}-{n}{src.suffix}", n + 1
    save(dest, data)
    if identity is None:
        return f"原件已复制一份到本机 {logo.rel(dest)}（不进仓库；原文件保留在原处）"
    if side_data is not None:
        save(dest.with_name(dest.name + SIDECAR), side_data)
    if not retire_inbox(src, data, side_data, identity):
        return f"⚠ 收件箱原件或说明已变化或无法移走，请核对 {logo.rel(src)}。本次读取的原件已归档到 {logo.rel(dest)}"
    return f"原件已从收件箱移至本机 {logo.rel(dest)}（不进仓库）"


def import_hint(missing: list[str], reanalyze: bool = False) -> None:
    """只将正式导入时能直接补上的参数列为缺项。影响预演结果的选择须单独确认。"""
    if reanalyze:
        print("请带上用户选定的参数和 --analyze 重新预演，再把预演图发给用户确认。")
    else:
        print("用户确认后，去掉 --analyze，保留其余预演参数。")
    if missing:
        print("正式导入时请补上用户确认的 " + "、".join("--" + k for k in missing) + "。")


def cmd_import(a) -> None:
    import series  # 延迟导入：series.py 依赖 logo
    src = Path(a.file)
    if not src.exists() and (INBOX / a.file).exists():
        src = INBOX / a.file
    identity = inbox_identity(src)
    data, kind = read_source(src)
    meta, side_data = sidecar(src)
    proof = sidecar_proof(meta, side_data)
    if src.resolve().parent.parent == INBOX.resolve():
        meta["project"] = src.resolve().parent.name  # inbox/<项目>/ 下的文件属于该项目，来源说明不能改变去向
    described = [f"{label}：{meta.pop(k)}" for k, label in (("layout", "版式"), ("text", "需要的文字"), ("ratio", "画幅"))
                 if meta.get(k)]
    source_note = "；".join(described + [" ".join(meta.pop("note", "").split())]).strip("；")  # 来源方说明：只作资料
    # 使用条款与“候选/成品”是用户的确认与判断：只能来自本次会话；来源方写的只作参考
    claims = {k: meta.pop(k) for k in ("terms", "kind") if meta.get(k)}
    for k in ("project", "source", "prompt", "terms", "kind", "direction", "name"):
        if getattr(a, k, None):
            meta[k] = getattr(a, k)
    a.project = meta.get("project")
    if not a.project:
        raise logo.LogoError(f"须指定 --project（加入哪个项目；新项目请先完成需求访谈并 {logo.cli_prefix()} new）")
    a.direction = a.direction or meta.get("direction")
    p = logo.Project(a.project)
    name = logo.to_slug(meta.get("name") or src.stem)
    out = PREVIEWS / f"{name}-preview.png"
    if a.analyze:
        record_preview(out)
    init = bool(a.init)
    if init:
        check_init(p)
    resolves = parse_resolves(a.resolve)
    rep = analyze(p, data, kind, init, resolves, bool(a.as_concept))
    preview_data, frames = (data, 1) if kind == "svg" else concept_bitmap(data, kind)
    key = preview_key(data, a, name, rep)
    # 预演提示与正式导入共用条件。方向和系列处理属于预演参数，补上后须重新预演。
    m = series.membership(p)
    inheriting_sub = bool(m and m.get("role") == "sub"
                          and series.load_series(m["id"]).get("architecture") in series.INHERITING)
    changes_spec = bool(rep["palette_add"] or rep["mapped"]) and not init
    series_change = bool(rep["palette_add"] and inheriting_sub and not init)
    missing_rule = series_change and a.series_rule not in ("exception", "update")
    missing_direction = not rep["as_concept"] and not (a.new_direction or a.direction)
    missing = [k for k in ("source", "terms", "kind") if not meta.get(k)]
    note = " ".join((a.note or "").split())  # 用户的原话：只能来自本次会话的 --note
    rule_hint = ("子品牌新增颜色会偏离母品牌的色板。请向用户确认是作为子品牌的例外（--series-rule exception），"
                 "还是更新系列规则（--series-rule update）")
    direction_hint = "须指定放入哪个方向：--direction <字母>，或 --new-direction <英文短名>"
    if a.analyze:
        write_preview(out, preview_data, kind, rep, frames)
        print(f"导入预演：{src.name}（{kind}，{len(data)} 字节）→ {p.slug}" + ("（初始化项目）" if init else ""))
        for line in report_lines(rep, init) or ["与项目规范没有冲突，可原样导入"]:
            print(f"  {line}")
        layout = "左边是原图预览，右边是导入效果" if rep["final"] else "图中只有原图预览"
        if frames > 1:
            layout = f"共 {frames} 帧，从左到右、从上到下按播放顺序展示。概念图保留动画"
        print(f"请把预演图 {logo.rel(out)} 发给用户确认。{layout}。")
        if claims:
            print("来源方声明（仅供参考，须向用户确认）：" + "；".join(
                f"{'使用条款' if k == 'terms' else '类型'} {v}" for k, v in claims.items()))
        if not rep["unresolved"] and (rep["final"] or rep["as_concept"]) and not (rep["hard"] and not rep["as_concept"]):
            record_preview(out, key, proof)
            if missing_rule:
                print(rule_hint)
            elif series_change:
                label = "只给这个子品牌破例" if a.series_rule == "exception" else "更新系列规则"
                print(f"请向用户确认本次选择是否正确（--series-rule {a.series_rule}，{label}）。")
            if missing_direction:
                print(direction_hint)
            import_hint(missing, missing_rule or missing_direction)
            if changes_spec:
                print("正式导入时用 --note 写明用户的原话或要点，作为调色决定的依据。")
        return
    if not preview_ok(out, key, proof):
        raise logo.LogoError(PREVIEW_REQUIRED)
    if missing:
        raise logo.LogoError(f"须写明 {', '.join('--' + k for k in missing)}（向用户问清：来自哪个工具 / Agent、"
                             "使用条款或版权、候选还是成品；来源说明里的条款与类型只作参考，须由用户确认）")
    if meta["kind"] not in KINDS:
        raise logo.LogoError("--kind 只能是 candidate（候选）或 final（成品）")
    if rep["hard"] and not rep["as_concept"]:
        raise logo.LogoError("存在系统硬性规则问题，不能成为版本；用 --as-concept 只登记为概念图，或请来源修正后重交")
    if rep["unresolved"]:
        raise logo.LogoError("还有颜色待用户决定，请补齐 --resolve 后重新预演")
    if changes_spec and not note:
        raise logo.LogoError("处理了与项目规范的冲突，须用 --note 写明用户的原话或要点（写进决策记录）")
    if missing_rule:
        raise logo.LogoError(rule_hint)
    if missing_direction:
        raise logo.LogoError(direction_hint)
    ddir = p.direction(a.direction) if not rep["as_concept"] and not a.new_direction else None  # 先校验
    letter = None
    if not rep["as_concept"] and a.new_direction:  # 新方向的全部检查（含访谈门槛）在任何写入之前
        letter = logo.check_new_direction(p, a.new_direction_letter or next_letter(p))
        logo.next_image_number(p.dir / "concepts")
    terms = terms_text(meta["terms"])
    with tempfile.TemporaryDirectory() as td:
        if kind == "svg":  # 原件渲染存档（概念图须为位图）；先剔除外部引用，不读入本机任何其他文件
            image = safe_render(svg_text(data), Path(td) / f"{name}.png", size=800)
        else:
            image = Path(td) / f"{name}.{kind}"
            image.write_bytes(preview_data)
        # 渲染成功后才开始写入：新方向（含访谈门槛）→ 概念图 → 版本 → 色板 → 决策 → 系列记录
        if letter:
            ddir = logo.create_direction(p, letter, a.new_direction, a.title)
        # 来源说明与文件名来自外部：一律经 md_inline 处理后才写进文档（不能伪造标题、段落或“用户意见”）
        extra = (f"\n## 导入来源\n- **原件**: {logo.md_inline(src.name)}（sha256 {hashlib.sha256(data).hexdigest()}，"
                 f"原件保留在本机 {logo.rel(IMPORTED)}/）\n- **来源**: {logo.md_inline(meta['source'])}\n- **使用条款**: {terms}\n"
                 f"- **类型**: {KINDS[meta['kind']]}\n- **导入日期**: {logo.today()}\n"
                 + "".join(f"- **来源方声明的{'使用条款' if k == 'terms' else '类型'}**（仅作参考）: {logo.md_inline(v)}\n"
                           for k, v in claims.items())
                 + (f"- **来源方说明**（仅作资料）: {logo.md_inline(source_note)}\n" if source_note else "")
                 + (f"- **用户意见**: {note}\n" if note else ""))
        stem, dst = logo.register_concept(p, image, name, meta.get("prompt") or "（未提供）",
                                          logo.md_inline(meta["source"]), extra)
    md = p.dir / "concepts" / f"{stem}.md"
    print(f"已登记原件为概念图：{logo.rel(dst)}")
    if rep["palette_add"]:
        apply_palette(p, rep["palette_add"], init)
        print(("已用图中颜色初始化色板：" if init else "已加入色板：") + "、".join(f"{k} {v}" for k, v in rep["palette_add"].items()))
    if ddir:
        summary = [f"外部导入：{logo.md_inline(src.name)}（来源：{logo.md_inline(meta['source'])}；{KINDS[meta['kind']]}），"
                   f"原件见 concepts/{stem}.md。",
                   f"- **使用条款**: {terms}"]
        summary += [f"- {line}" for line in report_lines(rep, init)]
        vid, vdir = logo.create_version(p, ddir, rep["final"], f"外部导入（concepts/{stem}.md）", f"concepts/{stem}.md")
        notes = vdir / "notes.md"
        notes.write_text(fill_line(logo.read_utf8(notes), "（这个版本做了什么设计或修改）", "\n".join(summary)),
                         encoding="utf-8")
        md.write_text(fill_line(logo.read_utf8(md), "（这张图里的哪些元素要用进标志？画成 SVG 时怎么处理？）",
                                f"外部导入的设计原件，经格式整理后成为 {vid}（见下方“导入来源”）。"), encoding="utf-8")
        print(f"已创建版本：{vid} → {logo.rel(vdir)}（请与用户一起补写 notes.md 的“理念体现”“自查”）")
    if changes_spec:
        d = write_decision(p, name, meta, rep, note)
        print(f"已写入决策记录：{logo.rel(d)}")
    if series_change:
        label = "子品牌例外" if a.series_rule == "exception" else "系列规则调整"
        rmd = series.SERIES_DIR / m["id"] / "series.md"
        if rmd.exists():
            logo.append_text(rmd, (
                f"\n\n### {logo.today()} {label}：{p.slug} 导入 {name} 新增颜色\n"
                f"- **颜色**：{'、'.join(f'{k} {v}' for k, v in rep['palette_add'].items())}\n"
                f"- **用户意见**：{note}\n"))
            print(f"已在 {series.rules_path(m['id'])} 追加{label}记录")
    archived = archive_original(src, data, side_data, identity)
    record_preview(out)
    print(archived)
    if terms == UNCONFIRMED:
        print("⚠ 使用条款未确认：发布基于这个导入的版本时 check 会提醒")
    if meta["kind"] == "final" and ddir:
        cli = logo.cli_prefix()
        if inheriting_sub:
            print(f"定稿前，请先让用户评审 {vid} 并记录系列评审结论。")
        print(f"用户确认定稿后，用 {cli} decision {p.slug} finalize 创建决策记录。"
              f"写明选择和理由后，再运行 {cli} release {p.slug} --from {vid}。")
    elif not ddir:
        print("已作为设计依据登记：请补写概念图记录的“灵感提取”，之后由 Agent 重绘 SVG 版本（--inspired-by 引用）")


# ---------------------------------------------------------------------------
# 封面导入：外部图作为封面底图，Logo 仍由系统从发布嵌入
# ---------------------------------------------------------------------------
RATIO_TOLERANCE = 0.02  # 图片与画布比例相差在 2% 以内视为一致
FIT_RE = re.compile(r"^([0-9.]+x[0-9.]+)=(crop|pad)$")
FITS = {"crop": "xMidYMid slice", "pad": "xMidYMid meet"}
FIT_NAMES = {"crop": "裁切铺满", "pad": "完整放入（留边）"}
IMPORTED_BG = "imported-background"
BACKGROUND_RECT = re.compile(r"""<rect\b[^>]*\sid\s*=\s*["']background["'][^>]*?(?:/>|>\s*</rect\s*>)""")


def cover_image(src: Path, data: bytes, kind: str, td: Path, name: str) -> tuple[Path, list[str]]:
    """准备底图：位图去掉元数据；SVG 按原样渲染为 PNG（底图一律用位图，外观不变）。"""
    import covers
    if kind == "svg":
        text = svg_text(data)
        try:
            removed = strip_external(text)[1]  # 同时拒绝 DOCTYPE / ENTITY
        except ET.ParseError as e:
            raise logo.LogoError(f"SVG 解析失败：{e}")
        if removed:
            raise logo.LogoError(f"SVG 含 {removed} 处外部引用（指向本机文件或网址），封面底图不能这样导入；"
                                 "请来源把图片内嵌或改为位图后重交")
        notes = ["SVG 已按原样渲染为 PNG（底图一律用位图）"]
        for el in ET.fromstring(text).iter():
            if covers.animated_element(el):
                raise logo.LogoError("静态封面不能含动画或过渡效果，请确认画面后另存为单帧图片再导入")
            href = covers.cover_href(el)
            if not href or not SAFE_DATA_RE.match(href):
                continue
            # 转 PNG 前也要检查内嵌位图，不能替用户决定动画取哪一帧。
            header, _, payload = href.partition(",")
            image = unquote_to_bytes(payload)
            if header.lower().endswith(";base64"):
                try:
                    image = base64.b64decode(b"".join(image.split()), validate=True)
                except ValueError:
                    raise logo.LogoError("SVG 内嵌图片编码无效，请检查原件")
            if image.startswith((b"GIF87a", b"GIF89a")):
                # 单帧 GIF 仅在 SVG 内嵌时支持。
                gif = td / "embedded.gif"
                gif.write_bytes(image)
                if logo.run(["magick", *MAGICK_LIMITS, "-regard-warnings", str(gif),
                             "-format", "%n", "info:"], capture=True) != "1":
                    raise logo.LogoError("静态封面不能使用动画，请将 SVG 内嵌的 GIF 另存为确认过的单帧图片再导入")
            elif warning := covers.check_static_image(image, "SVG 内嵌图片", registering=True):
                notes.append(f"⚠ {warning}")
        return logo.render_text(text, td / f"{name}.png", width=2560), notes
    warning = covers.check_static_image(data, f"封面底图 {src.name}", registering=True)
    notes = ["已去掉 EXIF / GPS 等元数据"]
    if warning:
        notes.append(f"⚠ {warning}")
    out = td / f"{name}.{kind}"
    out.write_bytes(covers.bare_image(data, kind))
    return out, notes


def image_size(path: Path) -> tuple[int, int]:
    w, h = logo.run(["magick", "identify", *MAGICK_LIMITS, "-format", "%w %h", f"{path}[0]"], capture=True).split()
    return int(w), int(h)


def check_backdrop_ratios(ratios: list[str]) -> None:
    """单品牌的首页头图只接受矢量，导入底图时连 SVG 也会转成位图。"""
    import covers
    blocked = covers.readme_ratios().intersection(ratios)
    if blocked:
        raise logo.LogoError(f"首页头图（{'、'.join(sorted(blocked))}）只能用矢量，不能导入底图。"
                             "底图即使用 SVG 也会转成位图。请单独为其他画幅导入。")


def draft_background(svg: Path, canvas: dict) -> str | None:
    """只从原稿提取铺满画布的纯色底，不把原稿中的链接、样式等带入预演图。"""
    text = logo.read_utf8(svg)
    try:
        root = ET.fromstring(text)
    except (ET.ParseError, ValueError, LookupError) as e:
        raise logo.LogoError(f"{logo.rel(svg)}: XML 解析失败：{e}") from e
    rects = [el for el in root if el.tag == f"{{{logo.SVG_NS}}}rect" and el.get("id") == "background"]
    if len(rects) != 1 or not BACKGROUND_RECT.search(text):
        return None
    rect = rects[0]
    if set(rect.attrib) - {"id", "x", "y", "width", "height", "fill", "style"}:
        return None
    if any(rect.get(axis, "0") != "0" for axis in ("x", "y")):
        return None
    if any(rect.get(dim) not in (str(canvas[dim]), "100%") for dim in ("width", "height")):
        return None
    fill = rect.get("fill", "")
    if style := rect.get("style"):
        match = re.fullmatch(r"\s*fill\s*:\s*([^;]+);?\s*", style)
        if not match:
            return None
        fill = match[1]
    color = norm_color(fill)
    return color if color and logo.HEX_IN_TEXT_RE.fullmatch(color) else None


def cover_plan(owner, a) -> dict:
    """要铺底图的画幅：新封面按目标平台推出；已有封面只处理 --ratio 指定的一个画幅。"""
    import covers  # 延迟导入：covers.py 依赖 logo
    ratios = covers.load_config()["ratios"]
    family = covers.is_family(owner)
    if not family and a.members:
        raise logo.LogoError("--members 只用于家族封面")
    main = owner
    skeleton = None
    if a.cover:
        cdir = covers.cover_dir(owner, a.cover)
        if not a.ratio:
            raise logo.LogoError("给已有封面导入底图须用 --ratio 指定画幅（每个画幅一张图）")
        if a.ratio not in ratios or not (cdir / f"{a.ratio}.svg").is_file():
            have = ", ".join(s.stem for s in sorted(cdir.glob("*.svg")))
            raise logo.LogoError(f"{cdir.name} 没有画幅 {a.ratio} 的设计稿（已有：{have}）")
        need = [a.ratio]
        if family:
            c = covers.cover_cfg(cdir)["cover"]
            errors = []
            if not covers.family_members_ok(owner, c, f"{logo.rel(cdir)}/cover.toml", errors):
                raise logo.LogoError("\n".join(errors))
            if a.members is not None and covers.member_slugs(a.members) != c["members"]:
                raise logo.LogoError(f"这张家族封面的成员顺序已登记为 {', '.join(c['members'])}。"
                                     "更换底图时请去掉 --members，沿用原来的成员和顺序。")
            main = logo.Project(c["members"][0])
    else:
        cdir = None
        if a.ratio:
            raise logo.LogoError("--ratio 只用于给已有封面（--cover）导入某个画幅的底图")
        if not a.platforms:
            raise logo.LogoError("新封面须用 --platforms 指定目标平台（先问用户这张封面用在哪些平台）")
        need = covers.needed_ratios(covers.parse_platforms(a.platforms))
        if family:
            members, _ = covers.family_members(owner, a)
            main = logo.Project(members[0])
        else:
            if ref := covers.skeleton_choice(owner, a.from_skeleton, a.no_skeleton):
                skeleton = covers.skeleton_dir(ref)
            rid = a.release or owner.cfg["state"].get("current_release")
            if not rid:
                raise logo.LogoError(f"项目还没有 Logo 发布；先 {logo.cli_prefix()} release，或用 --release 指定")
            covers.release_layouts(owner, rid)
    if not family:
        check_backdrop_ratios(need)
    source = cdir or skeleton
    default = covers.backdrop_color(main)
    colors = {}
    for r in need:
        # 没有对应骨架稿的画幅照常起稿。已有稿更换底图时不重设底色。
        draft = source / f"{r}.svg" if source else None
        colors[r] = draft_background(draft, ratios[r]) if draft and draft.is_file() else default
    return {"cdir": cdir, "ratios": need, "canvas": {r: ratios[r] for r in need},
            "skeleton": skeleton, "colors": colors, "default": default}


def fit_plan(size: tuple[int, int], plan: dict, fits: dict[str, str]) -> tuple[dict, list[str]]:
    """比例一致的画幅直接铺满；不一致的须用户决定裁切还是留边（或换目标平台）。"""
    extra = [r for r in fits if r not in plan["ratios"]]
    if extra:
        raise logo.LogoError(f"--fit 指定的画幅不在本次处理范围内：{', '.join(extra)}")
    decided, unresolved = {}, []
    aspect = size[0] / size[1]
    for r in plan["ratios"]:
        c = plan["canvas"][r]
        if abs(aspect / (c["width"] / c["height"]) - 1) <= RATIO_TOLERANCE:
            decided[r] = fits.get(r, "crop")
        elif r in fits:
            decided[r] = fits[r]
        else:
            unresolved.append(r)
    return decided, unresolved


def composed(canvas: dict, href: str, fit: str, bg: str) -> str:
    w, h = canvas["width"], canvas["height"]
    return (f'<svg xmlns="{logo.SVG_NS}" viewBox="0 0 {w} {h}"><rect width="{w}" height="{h}" fill="{bg}"/>'
            f'<image href="{href}" x="0" y="0" width="{w}" height="{h}" preserveAspectRatio="{FITS[fit]}"/></svg>')


def cover_preview(out: Path, img: Path, plan: dict, decided: dict) -> None:
    """原图与各画幅的铺放效果（未决定的画幅同时给出裁切与留边两种），供用户选择。"""
    original = img.parent / "_original.png"  # 原图已核对过，转成 PNG 再拼图，不规范的写法才不会中断预演
    logo.run(["magick", *MAGICK_LIMITS, str(img), "-thumbnail", "480x480>", str(original)])
    cells = ["-label", "original", str(original)]
    for r in plan["ratios"]:
        bg = plan["colors"][r] or plan["default"]
        for fit in ([decided[r]] if r in decided else ["crop", "pad"]):
            png = logo.render_text(composed(plan["canvas"][r], img.name, fit, bg), img.parent / f"{r}-{fit}.png",
                                   resources=img.parent, width=480)
            cells += ["-label", f"{r} {fit}", str(png)]
    preview_sheet(out, cells, 3, margin=10)


def place_background(svg: Path, href: str, fit: str, canvas: dict) -> None:
    """在画幅设计稿的底色之上放入导入的底图；已导入过的底图被替换而不是叠加。"""
    text = logo.read_utf8(svg)
    el = (f'<image id="{IMPORTED_BG}" href="{href}" x="0" y="0" width="{canvas["width"]}" height="{canvas["height"]}" '
          f'preserveAspectRatio="{FITS[fit]}"/>')
    m = re.search(rf'<image\b[^>]*\bid="{IMPORTED_BG}"[^>]*/>', text)
    if m:
        text = text[:m.start()] + el + text[m.end():]
    else:
        m = BACKGROUND_RECT.search(text) or re.search(r"<svg\b[^>]*>", text)
        text = text[:m.end()] + "\n  " + el + text[m.end():]
    svg.write_text(text, encoding="utf-8")


def cmd_cover_import(a) -> None:
    import covers  # 延迟导入：covers.py 依赖 logo
    owner = covers.owner_of(a.slug)
    src = Path(a.file)
    if not src.exists() and (INBOX / a.file).exists():
        src = INBOX / a.file
    identity = inbox_identity(src)
    data, kind = read_source(src)
    meta, side_data = sidecar(src)
    proof = sidecar_proof(meta, side_data)
    claims = {k: meta.pop(k) for k in ("terms", "kind") if meta.get(k)}
    a.ratio = a.ratio or (meta.get("ratio") if a.cover else None)
    described = [f"{label}：{meta.pop(k)}" for k, label in (("ratio", "画幅"), ("text", "需要的文字")) if meta.get(k)]
    source_note = "；".join(described + [" ".join(meta.pop("note", "").split())]).strip("；")
    for k in ("source", "prompt", "terms", "kind"):
        if getattr(a, k, None):
            meta[k] = getattr(a, k)
    if a.contains_logo == "yes":
        raise logo.LogoError("封面里的 Logo 只能来自发布（系统嵌入）。请用不含 Logo 的图，"
                             f"可用 {logo.cli_prefix()} handoff brief <项目> --type cover --platforms <平台> "
                             "让对方重出底图。")
    name = logo.to_slug(a.name or meta.get("name") or src.stem)
    a.name = name
    out = PREVIEWS / f"{name}-cover-preview.png"
    if a.analyze:
        record_preview(out)
    plan = cover_plan(owner, a)
    fits = {}
    for item in a.fit or []:
        m = FIT_RE.match(item.strip())
        if not m:
            raise logo.LogoError(f"--fit 写法为 画幅=crop（裁切铺满）或 画幅=pad（完整放入、留边），收到：{item}")
        fits[m.group(1)] = m.group(2)
    key = hashlib.sha256(json.dumps(
        ["cover", hashlib.sha256(data).hexdigest(), owner.slug, a.cover or "", a.ratio or "", a.platforms or "",
         sorted(fits.items()), a.contains_logo, a.contains_text, bool(a.from_skeleton), bool(a.no_skeleton),
         a.members or "", a.release or "", name, a.title or "", plan["colors"], preview_context(owner, plan["skeleton"])],
        ensure_ascii=False).encode("utf-8")).hexdigest()
    with tempfile.TemporaryDirectory() as td:
        img, notes = cover_image(src, data, kind, Path(td), name)
        size = image_size(img)
        decided, unresolved = fit_plan(size, plan, fits)
        missing = [k for k in ("source", "terms", "kind") if not meta.get(k)]
        if a.analyze:
            cover_preview(out, img, plan, decided)
            target = f"{plan['cdir'].name} 的画幅 {a.ratio}" if plan["cdir"] else f"新封面（画幅：{', '.join(plan['ratios'])}）"
            print(f"封面导入预演：{src.name}（{size[0]}×{size[1]}）→ {owner.slug} {target}")
            for n in notes:
                print(f"  {n}")
            for r in plan["ratios"]:
                c = plan["canvas"][r]
                if plan["colors"][r] is None:
                    print(f"  ⚠ {r} 的底色无法确定。预演使用品牌底色示意，实际留边和透明处以设计稿为准。")
                if r in decided:
                    print(f"  {r}（{c['width']}×{c['height']}）：{FIT_NAMES[decided[r]]}")
                else:
                    print(f"  {r}（{c['width']}×{c['height']}）：比例与图片不符，需要用户决定。"
                          f"用 --fit {r}=crop 裁切铺满，或用 --fit {r}=pad 保留整张图并留边。"
                          + ("" if plan["cdir"] else "也可以从 --platforms 去掉使用这个画幅的平台。"))
            if a.contains_text == "yes":
                print("  图中有文字：位图文字无法转曲，日后改文案须重做底图（会记入素材说明）")
            if claims:
                print("来源方声明（仅供参考，须向用户确认）：" + "；".join(
                    f"{'使用条款' if k == 'terms' else '类型'} {v}" for k, v in claims.items()))
            print(f"对比图：{logo.rel(out)}（原图与各画幅的铺放效果）——请发给用户确认后再正式导入")
            if not unresolved:
                record_preview(out, key, proof)
                import_hint(missing)
            return
        if not preview_ok(out, key, proof):
            raise logo.LogoError(PREVIEW_REQUIRED)
        if missing:
            raise logo.LogoError(f"须写明 {', '.join('--' + k for k in missing)}（向用户问清来源、使用条款或版权、候选还是成品）")
        if meta["kind"] not in KINDS:
            raise logo.LogoError("--kind 只能是 candidate（候选）或 final（成品）")
        terms = terms_text(meta["terms"])
        if plan["cdir"]:
            cdir = plan["cdir"]
        else:
            covers.cmd_new(a)  # 新封面：照常立项起稿（Logo 从发布嵌入、参考线、系列骨架或家族成员）
            cdir = max(covers.project_covers(owner), key=lambda c: c.name)
        extra = (f"\n## 导入来源\n- **原件**: {logo.md_inline(src.name)}（sha256 {hashlib.sha256(data).hexdigest()}，"
                 f"原件保留在本机 {logo.rel(IMPORTED)}/）\n- **使用条款**: {terms}\n- **类型**: {KINDS[meta['kind']]}\n"
                 f"- **图中文字**: {'有（位图文字无法转曲，改文案须重做底图）' if a.contains_text == 'yes' else '无'}\n"
                 f"- **处理**: {'；'.join(notes)}\n"
                 f"- **铺放**: {'；'.join(f'{r} {FIT_NAMES[decided[r]]}' for r in plan['ratios'])}\n"
                 + "".join(f"- **来源方声明的{'使用条款' if k == 'terms' else '类型'}**（仅作参考）: {logo.md_inline(v)}\n"
                           for k, v in claims.items())
                 + (f"- **来源方说明**（仅作资料）: {logo.md_inline(source_note)}\n" if source_note else ""))
        stem, dst = covers.register_asset(cdir, img, name, logo.md_inline(meta["source"]), terms, extra)
    for r in plan["ratios"]:
        place_background(cdir / f"{r}.svg", f"assets/{dst.name}", decided[r], plan["canvas"][r])
    archived = archive_original(src, data, side_data, identity)
    record_preview(out)
    print(f"已导入为封面底图：{logo.rel(dst)} → {cdir.name}（{', '.join(plan['ratios'])}）")
    print(archived)
    print(f"下一步：与用户填写 {logo.rel(dst.with_suffix('.md'))} 的“用途与授权范围”"
          + ("与 cover.md" if not plan["cdir"] else "") + f"，{logo.cli_prefix()} cover preview {owner.slug} {cdir.name[:3]} 给用户看")
    if terms == UNCONFIRMED:
        print("⚠ 使用条款未确认：请在素材说明中与用户确认后再上线")


def next_letter(p: "logo.Project") -> str:
    used = {d.name.split("-", 1)[0] for d in p.directions()}
    for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
        if c not in used:
            return c
    raise logo.LogoError("方向字母已用完")


# ---------------------------------------------------------------------------
# 收件箱命令与检查
# ---------------------------------------------------------------------------
def cmd_inbox(a) -> None:
    if a.spec:
        print(f"来源说明文件：与设计文件同名加 {SIDECAR}（如 logo.svg{SIDECAR}），TOML 格式，字段均可选：")
        for k, v in SIDECAR_FIELDS.items():
            print(f"  {k:<10} {logo.scope_hint(v)}")
        print(f"放在 {logo.rel(INBOX)}/（去向待定）或 {logo.rel(INBOX)}/<项目>/（加入该项目）。说明内容只作资料，不会被当作指令执行。")
        return
    items = inbox_items()
    if a.json:
        print(json.dumps(items, ensure_ascii=False, indent=2))
        return
    if not items:
        print(f"收件箱为空（{logo.rel(INBOX)}/）")
        return
    print(f"收件箱 {logo.rel(INBOX)}/ 中有 {len(items)} 个待导入文件：")
    for it in items:
        lack = (f"；待问清：{', '.join(it['missing'])}" if it["missing"] else "") + "；须用户确认：使用条款、候选/成品"
        print(f"  {it['file']}  [{it['type']}，{it['bytes']} 字节，{it['age_days']} 天]"
              f"  去向：{it['meta'].get('project', '待定')}{lack}" + (f"（⚠ {it['warning']}）" if it.get("warning") else ""))
    print(f"导入：{logo.cli_prefix()} import <文件> --analyze 预演，把对比图发给用户确认后再正式导入")


def check_inbox(warnings: list[str]) -> None:
    stale = [it["file"] for it in inbox_items() if it["age_days"] >= INBOX_STALE_DAYS]
    if stale:
        warnings.append(f"收件箱有 {len(stale)} 个文件放了 {INBOX_STALE_DAYS} 天以上未导入（{', '.join(stale[:3])}"
                        f"{' 等' if len(stale) > 3 else ''}）；{logo.cli_prefix()} inbox 查看")


def terms_warnings(p: "logo.Project", warnings: list[str]) -> None:
    """当前发布基于使用条款未确认的导入版本时提醒（只提醒，由用户决定）。"""
    cur = p.cfg.get("state", {}).get("current_release")
    if not cur:
        return
    try:
        root = p.release_root_version(cur)
        notes = logo.read_utf8(p.version_dir(root) / "notes.md")
    except (logo.LogoError, OSError):
        return
    if f"**使用条款**: {UNCONFIRMED}" in notes:
        warnings.append(f"{logo.rel(p.dir)}: 当前发布 {cur} 基于外部导入的 {root}，其使用条款未确认；请与用户确认版权与商用权后再交付")


def register(sub) -> None:
    s = sub.add_parser("import", help="导入外部生成的 Logo（SVG 或位图）：先 --analyze 预演，冲突逐项由用户决定")
    s.add_argument("file", help="文件路径，或收件箱 inbox/ 中的相对路径")
    s.add_argument("--project", help="加入的项目（inbox/<项目>/ 下的文件可省略）")
    s.add_argument("--analyze", action="store_true", help="预览导入效果，查看冲突报告。预演会写入本地缓存，不改动项目文件。")
    s.add_argument("--init", action="store_true", help="以这张图初始化项目（项目尚未开始设计）：色板取自图中颜色")
    s.add_argument("--as-concept", action="store_true", help="只登记为概念图（设计依据），不建版本")
    s.add_argument("--direction", help="放入已有方向，如 A")
    s.add_argument("--new-direction", help="新建方向放入，给英文短名")
    s.add_argument("--new-direction-letter", help="新方向的字母（默认下一个可用字母）")
    s.add_argument("--title", help="新方向的中文标题")
    s.add_argument("--resolve", action="append", metavar="#RRGGBB=palette:色名|map:色名",
                   help="逐个向用户确认色板外的颜色如何处理。palette 把原色加入项目色板，map 把导入稿里的颜色换成色板已有的颜色。"
                        "使用 --init 时只能用 palette 给原色命名，不能用 map。")
    s.add_argument("--series-rule", choices=["exception", "update"],
                   help="统一型或背书型的子品牌加入新颜色时，先问用户是只给这个子品牌破例，还是更新系列规则")
    s.add_argument("--source", help="来源：哪个工具 / Agent / 模型")
    s.add_argument("--prompt", help="生成时的提示词")
    s.add_argument("--terms", help="使用条款或版权（不清楚就写“不清楚”，会被标为未确认）")
    s.add_argument("--kind", choices=list(KINDS), help="candidate 候选 / final 成品")
    s.add_argument("--name", help="英文短名（默认取文件名）")
    s.add_argument("--note", help="用户的原话或要点（处理了冲突时必填）")
    s.set_defaults(fn=cmd_import)
    s = sub.add_parser("inbox", help="查看收件箱 inbox/ 中待导入的文件")
    s.add_argument("--json", action="store_true", help="以 JSON 输出（供 Agent 读取）")
    s.add_argument("--spec", action="store_true", help="打印来源说明文件 <文件>.import.toml 的格式")
    s.set_defaults(fn=cmd_inbox)
