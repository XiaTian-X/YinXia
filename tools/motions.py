"""动态标志模块：由标志派生、单独设计迭代的动画版本（开场、循环动效等）。

动态标志在 <设计仓库>/<slug>/motions/NNN-名称/：motion.toml（依据的标志发布、选定版本，由命令维护）、
motion.md（动画说明，只追加）与各版本 vNNN/{motion.svg, notes.md}（提交后冻结 / 只追加）。
母版是带 SMIL 动画的 SVG，只用一个可预测的子集（见 SMIL_RULES），系统自己按时间取样出静态帧，
用 resvg 渲染、ImageMagick 合成 GIF，结果可重复；不依赖浏览器。
不播放动画的环境（部分移动端、社交卡片、文件预览）显示去掉动画后的“静态画面”，所以静态画面须是完整的标志。
"""
from __future__ import annotations

import json
import math
import re
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

import logo

MOTION_DIR_RE = re.compile(r"^\d{3}-[a-z0-9-]+$")
VERSION_RE = re.compile(r"^v\d{3}$")
FOLLOW_RESULTS = {"follow": "跟进", "keep": "不跟进"}

# ---- SMIL 子集 -------------------------------------------------------------
ANIM_TAGS = ("animate", "animateTransform")
UNSUPPORTED_TAGS = {
    "animateMotion": "不支持沿路径运动，用 <animateTransform type=\"translate\"> 的 values 逐点移动",
    "set": "不支持 <set>，用 <animate calcMode=\"discrete\">",
    "animateColor": "不支持颜色动画（颜色须来自色板），用透明度切换两组图形",
    "discard": "不支持 <discard>",
    "mpath": "不支持沿路径运动",
}
ANIMATE_ATTRS = ("opacity", "fill-opacity", "stroke-opacity", "d", "stroke-dashoffset", "stroke-dasharray")
MASK_COLORS = {"#000000", "#FFFFFF"}  # 遮罩按亮度起作用：<mask> 内可用纯黑白，不进画面
TRANSFORM_TYPES = {"translate": (0.0, 0.0), "scale": (1.0, None), "rotate": (0.0, 0.0, 0.0)}  # 补齐省略的分量
CALC_MODES = ("linear", "spline", "discrete")
ALLOWED_ATTRS = {"attributeName", "attributeType", "type", "values", "from", "to", "keyTimes", "keySplines",
                 "calcMode", "dur", "begin", "repeatCount", "fill", "additive", "id"}
CSS_ANIM_RE = re.compile(r"@keyframes|(?<![\w-])(animation|transition)(-[a-z-]+)?\s*:", re.I)
CLOCK_RE = re.compile(r"^\s*(\d+(?:\.\d+)?|\.\d+)\s*(ms|s|min|h)?\s*$")
CLOCK_UNITS = {"ms": 0.001, "s": 1.0, "min": 60.0, "h": 3600.0, None: 1.0}
NUM_RE = re.compile(r"[-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?")
PATH_TOKEN_RE = re.compile(r"[A-Za-z]|[-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?")
EPS = 1e-9
SMIL_RULES = (
    "只用 <animate>（attributeName 为 opacity / fill-opacity / stroke-opacity、形状变形 d，"
    "或描边生长 stroke-dasharray / stroke-dashoffset）"
    "与 <animateTransform>（type 为 translate / scale / rotate）；动画元素放在要动的元素内部，不用 href 指向别处",
    "用 values（或 from + to）、keyTimes、calcMode（linear / spline / discrete）与 keySplines 控制节奏；"
    "dur 必填，begin 只写时间偏移（如 0.3s），repeatCount 写次数或 indefinite，结束后保持写 fill=\"freeze\"",
    "不用 CSS 动画（@keyframes / animation / transition）、<set>、<animateMotion>、颜色动画与脚本；"
    "形状变形的各个 d 须命令相同、数字个数相同",
    "元素本身的属性写成完整标志的样子（如 opacity 不写或为 1），动画从 values 的第一个值开始：不播放动画的环境显示的就是完整标志",
    "描边生长：线条路径直接动 stroke-dashoffset；已转曲的填充文字放在 <mask> 里，用沿笔顺的描边路径做遮罩逐笔露出，"
    "遮罩内可用纯黑白（不进画面），画面上的颜色仍只用色板；路径写 pathLength=\"1\" 便于用 0–1 表示长度",
    "要错开出场时，不用 begin 推迟（开始前会先显示完整元素再跳变），而是都从 0s 开始，用 keyTimes 留出等待段，"
    "如 values=\"0;0;1\" keyTimes=\"0;0.3;1\"",
)


@dataclass
class Anim:
    el: ET.Element
    parent: ET.Element
    kind: str                      # "animate" / "transform"
    attr: str                      # 动画属性（transform 动画为 transform）
    ttype: str = ""                # translate / scale / rotate
    values: list = field(default_factory=list)   # 数字列表；d 为 (路径模板, 数字列表)
    key_times: list[float] = field(default_factory=list)
    splines: list[tuple[float, float, float, float]] = field(default_factory=list)
    calc: str = "linear"
    begin: float = 0.0
    dur: float = 0.0
    repeat: float = 1.0            # math.inf 表示 indefinite
    freeze: bool = False
    additive: str = "replace"


def parse_clock(text: str) -> float:
    m = CLOCK_RE.match(text or "")
    if not m:
        raise ValueError(text)
    return float(m.group(1)) * CLOCK_UNITS[m.group(2)]


def parse_svg(text: str) -> ET.Element:
    """保留注释（转曲记录在注释里）地解析 SVG。"""
    parser = ET.XMLParser(target=ET.TreeBuilder(insert_comments=True))
    return ET.fromstring(text, parser=parser)


def local(tag) -> str:
    return tag.split("}")[-1] if isinstance(tag, str) else ""


def path_template(d: str) -> tuple[tuple, list[float]]:
    """把路径拆成 (命令与数字位置的模板, 数字)：两条路径模板相同才能逐个数字插值。"""
    tokens = PATH_TOKEN_RE.findall(d)
    shape, nums = [], []
    for tok in tokens:
        if tok.isalpha():
            shape.append(tok)
        else:
            shape.append(None)
            nums.append(float(tok))
    return tuple(shape), nums


def parse_values(a: Anim, raw: list[str], where: str, problems: list[str]) -> None:
    for item in raw:
        item = item.strip()
        if a.attr == "d":
            a.values.append(path_template(item))
            continue
        nums = [float(x) for x in NUM_RE.findall(item)]
        if a.kind == "transform":
            pad = TRANSFORM_TYPES[a.ttype]
            if not 1 <= len(nums) <= len(pad):
                problems.append(f"{where}: {a.ttype} 的值 “{item}” 须有 1–{len(pad)} 个数字")
                return
            full = nums + [nums[0] if d is None else d for d in pad[len(nums):]]
            a.values.append(full)
        elif a.attr == "stroke-dasharray":
            if not nums or any(x < 0 for x in nums):
                problems.append(f"{where}: stroke-dasharray 的值须为一个或多个非负数字，收到 “{item}”")
                return
            a.values.append(nums)
        elif a.attr == "stroke-dashoffset":
            if len(nums) != 1:
                problems.append(f"{where}: stroke-dashoffset 的值须为一个数字，收到 “{item}”")
                return
            a.values.append(nums)
        else:
            if len(nums) != 1 or not 0 <= nums[0] <= 1:
                problems.append(f"{where}: {a.attr} 的值须为 0–1 之间的一个数字，收到 “{item}”")
                return
            a.values.append(nums)
    if a.attr == "d" and len({v[0] for v in a.values}) > 1:
        problems.append(f"{where}: 形状变形的各个 d 命令或数字个数不一致，无法逐点插值")
    if a.attr == "stroke-dasharray" and len({len(v) for v in a.values}) > 1:
        problems.append(f"{where}: stroke-dasharray 的各个值数字个数须相同，才能逐个插值")


def parse_animations(root: ET.Element) -> tuple[list[Anim], list[str]]:
    """按文档顺序解析动画元素；返回 (动画, 不符合子集的问题)。"""
    parents = {c: p for p in root.iter() for c in p}
    anims: list[Anim] = []
    problems: list[str] = []
    for el in root.iter():
        tag = local(el.tag)
        if tag in UNSUPPORTED_TAGS:
            problems.append(f"<{tag}>: {UNSUPPORTED_TAGS[tag]}")
            continue
        if tag == "style" and el.text and CSS_ANIM_RE.search(el.text):
            problems.append("<style>: 不支持 CSS 动画（@keyframes / animation / transition），请用 SMIL <animate>")
        if el.get("style") and CSS_ANIM_RE.search(el.get("style")):
            problems.append(f"<{tag} style>: 不支持 CSS 动画，请用 SMIL <animate>")
        if tag not in ANIM_TAGS:
            continue
        where = f"<{tag}{' id=' + chr(34) + el.get('id') + chr(34) if el.get('id') else ''}>"
        extra = sorted(local(k) for k in el.attrib if local(k) not in ALLOWED_ATTRS)
        if extra:
            problems.append(f"{where}: 不支持的属性 {', '.join(extra)}（子集不含 href、by、repeatDur、accumulate、restart 等）")
            continue
        parent = parents.get(el)
        if parent is None or parent is root:
            problems.append(f"{where}: 须放在要动的图形或分组内部（不能直接放在根元素下）")
            continue
        attr = el.get("attributeName", "")
        if tag == "animate":
            a = Anim(el, parent, "animate", attr)
            if attr not in ANIMATE_ATTRS:
                problems.append(f"{where}: attributeName 只能是 {' / '.join(ANIMATE_ATTRS)}，收到 “{attr}”")
                continue
            if el.get("additive", "replace") != "replace":
                problems.append(f"{where}: <animate> 不支持 additive=\"sum\"")
                continue
        else:
            a = Anim(el, parent, "transform", "transform", ttype=el.get("type", "translate"))
            if attr != "transform":
                problems.append(f"{where}: attributeName 须为 transform")
                continue
            if a.ttype not in TRANSFORM_TYPES:
                problems.append(f"{where}: type 只能是 {' / '.join(TRANSFORM_TYPES)}，收到 “{a.ttype}”")
                continue
            a.additive = el.get("additive", "replace")
            if a.additive not in ("replace", "sum"):
                problems.append(f"{where}: additive 只能是 replace 或 sum")
                continue
        if el.get("values") is not None:
            raw = [v for v in el.get("values").split(";")]
            raw = raw[:-1] if raw and not raw[-1].strip() else raw  # 允许末尾多一个分号
        elif el.get("from") is not None and el.get("to") is not None:
            raw = [el.get("from"), el.get("to")]
        else:
            problems.append(f"{where}: 须写 values，或同时写 from 与 to")
            continue
        before = len(problems)
        parse_values(a, raw, where, problems)
        if len(problems) > before:
            continue
        a.calc = el.get("calcMode", "linear")
        if a.calc not in CALC_MODES:
            problems.append(f"{where}: calcMode 只能是 {' / '.join(CALC_MODES)}，收到 “{a.calc}”")
            continue
        n = len(a.values)
        if n < 2 and a.calc != "discrete":
            problems.append(f"{where}: 至少需要两个值")
            continue
        try:
            a.dur = parse_clock(el.get("dur", ""))
            a.begin = parse_clock(el.get("begin", "0s"))
        except ValueError as e:
            problems.append(f"{where}: dur / begin 须为时间（如 1.2s、300ms），收到 “{e}”"
                            "；begin 不支持事件、同步基准与多个开始时间")
            continue
        if a.dur <= 0:
            problems.append(f"{where}: dur 须大于 0")
            continue
        rc = el.get("repeatCount", "1").strip()
        try:
            a.repeat = math.inf if rc == "indefinite" else float(rc)
            if not a.repeat > 0:
                raise ValueError
        except ValueError:
            problems.append(f"{where}: repeatCount 须为正数或 indefinite，收到 “{rc}”")
            continue
        fill = el.get("fill", "remove")
        if fill not in ("freeze", "remove"):
            problems.append(f"{where}: fill 只能是 freeze 或 remove")
            continue
        a.freeze = fill == "freeze"
        if el.get("keyTimes") is not None:
            try:
                kt = [float(x) for x in el.get("keyTimes").strip().rstrip(";").split(";")]
            except ValueError:
                problems.append(f"{where}: keyTimes 须为分号分隔的数字")
                continue
            ok = (len(kt) == n and kt[0] == 0 and all(x <= y for x, y in zip(kt, kt[1:]))
                  and kt[-1] <= 1 and (a.calc == "discrete" or kt[-1] == 1))
            if not ok:
                problems.append(f"{where}: keyTimes 须与 values 个数相同、从 0 开始递增"
                                + ("" if a.calc == "discrete" else "、以 1 结束"))
                continue
            a.key_times = kt
        if a.calc == "spline":
            try:
                sp = [tuple(float(x) for x in NUM_RE.findall(s)) for s in (el.get("keySplines") or "").split(";") if s.strip()]
            except ValueError:
                sp = []
            if len(sp) != n - 1 or any(len(s) != 4 or not all(0 <= x <= 1 for x in s) for s in sp):
                problems.append(f"{where}: calcMode=\"spline\" 须有 {n - 1} 组 keySplines，每组 4 个 0–1 的数字")
                continue
            a.splines = sp
        anims.append(a)
    return anims, problems


IDENTITY = {"translate": [0.0, 0.0], "scale": [1.0, 1.0], "rotate": [0.0]}


def describe(a: Anim) -> str:
    return f"<{local(a.el.tag)}{' id=' + chr(34) + a.el.get('id') + chr(34) if a.el.get('id') else ''} {a.attr}>"


def start_jumps(text: str) -> list[str]:
    """延迟开始的动画：开始前显示元素本身的样子，开始时跳到 values 的第一个值；两者不同就会闪一下。"""
    try:
        anims, _ = parse_animations(parse_svg(text))
    except ET.ParseError:
        return []
    out = []
    for a in anims:
        if a.begin <= EPS:
            continue
        first = a.values[0]
        if a.attr == "d":
            jump = path_template(a.parent.get("d", ""))[1] != first[1]
        elif a.kind == "transform":
            ident = IDENTITY[a.ttype]
            moved = any(abs(x - y) > 1e-6 for x, y in zip(first, ident))
            jump = moved if a.additive == "sum" else (moved or bool(a.parent.get("transform")))
        elif a.attr == "stroke-dasharray":
            base = [float(x) for x in NUM_RE.findall(a.parent.get(a.attr, ""))]
            jump = len(base) != len(first) or any(abs(x - y) > 1e-6 for x, y in zip(base, first))
        else:
            default = "0" if a.attr == "stroke-dashoffset" else "1"
            try:
                base = float(a.parent.get(a.attr, default))
            except ValueError:
                base = float(default)
            jump = abs(base - first[0]) > 1e-6
        if jump:
            out.append(f"{describe(a)} 从 {a.begin:g}s 开始：之前显示元素本身的样子，开始时跳到第一个值，画面会闪一下；"
                       f"要先隐藏或先停在起点，就从 0s 开始并用 keyTimes 留出等待段，如 values=\"0;0;1\" keyTimes=\"0;0.3;1\"")
    return out


def timeline(anims: list[Anim]) -> tuple[float, bool]:
    """(播放一遍的时长, 是否循环)：无限重复的动画按一遍计。"""
    end = max((a.begin + a.dur * (1 if math.isinf(a.repeat) else a.repeat) for a in anims), default=0.0)
    return end, any(math.isinf(a.repeat) for a in anims)


def motion_config() -> dict:
    cfg = logo.load_targets().get("motion", {})
    return {"fps": int(cfg.get("fps", 25)), "gif_size": int(cfg.get("gif_size", 480)),
            "hold": float(cfg.get("hold", 1.5)), "max_seconds": float(cfg.get("max_seconds", 10)),
            "gif_background": str(cfg.get("gif_background", "#FFFFFF")),
            "preview_frames": int(cfg.get("preview_frames", 8))}


def mask_color_problems(root: ET.Element, palette: set[str]) -> list[str]:
    """纯黑白不在色板时只能用在 <mask> 里（遮罩按亮度起作用，不进画面），画面上的颜色仍须来自色板。"""
    extra = MASK_COLORS - {c.upper() for c in palette}
    out: list[str] = []

    def walk(el: ET.Element, in_mask: bool) -> None:
        tag = local(el.tag)
        in_mask = in_mask or tag == "mask"
        if not in_mask:
            values = [v for k, v in el.attrib.items() if k.split("}")[-1] in logo.COLOR_ATTRS]
            values += [v for _, v in logo.style_colors(el.get("style", ""))]
            if tag == "style":
                values += [v for _, v in logo.style_colors(el.text or "")]
            for v in values:
                color = logo.paint_color(v).upper()
                if color in extra:
                    out.append(f"<{tag}> 用了色板外的 {color}：纯黑白只能直接写在 <mask> 遮罩里的元素上")
        for child in el:
            walk(child, in_mask)
    walk(root, False)
    return list(dict.fromkeys(out))


def smil_problems(text: str, palette: set[str] | None = None) -> list[str]:
    """动态母版是否只用了系统能取样的 SMIL 子集、时长是否在上限内；给 palette 时另查遮罩外的纯黑白。"""
    try:
        root = parse_svg(text)
    except ET.ParseError:
        return []  # XML 错误由 check_svg 报告
    anims, problems = parse_animations(root)
    problems += path_length_problems(root)
    if palette is not None:
        problems += mask_color_problems(root, palette)
    if not anims and not problems:
        problems.append("没有动画：动态标志至少需要一个 <animate> 或 <animateTransform>")
    end, _ = timeline(anims)
    limit = motion_config()["max_seconds"]
    if end > limit:
        problems.append(f"播放一遍需要 {end:.2f}s，超过上限 {limit:g}s（config/logo-targets.toml 的 [motion] max_seconds）")
    return problems


# ---- 取样 -------------------------------------------------------------------
def bezier_ease(spline: tuple[float, float, float, float], x: float) -> float:
    x1, y1, x2, y2 = spline

    def bez(u: float, p1: float, p2: float) -> float:
        return 3 * (1 - u) ** 2 * u * p1 + 3 * (1 - u) * u ** 2 * p2 + u ** 3
    lo, hi = 0.0, 1.0
    for _ in range(60):  # 曲线 x(u) 单调，二分求 u
        mid = (lo + hi) / 2
        if bez(mid, x1, x2) < x:
            lo = mid
        else:
            hi = mid
    return bez((lo + hi) / 2, y1, y2)


def progress(a: Anim, t: float) -> float | None:
    """动画在时刻 t 的简单进度 0–1；未开始或已结束且不保持时为 None（显示元素本身的属性）。"""
    if t < a.begin - EPS:
        return None
    elapsed = t - a.begin
    if not math.isinf(a.repeat) and elapsed >= a.dur * a.repeat - EPS:
        if not a.freeze:
            return None
        frac = a.repeat % 1
        return 1.0 if frac < EPS else frac
    return (elapsed % a.dur) / a.dur


def value_at(a: Anim, p: float):
    n = len(a.values)
    kt = a.key_times or ([i / n for i in range(n)] if a.calc == "discrete" else [i / (n - 1) for i in range(n)])
    if a.calc == "discrete" or n == 1:
        return a.values[max(i for i, k in enumerate(kt) if k <= p + EPS)]
    if p >= 1 - EPS:
        return a.values[-1]
    i = max(i for i in range(n - 1) if kt[i] <= p + EPS)
    span = kt[i + 1] - kt[i]
    f = 0.0 if span <= EPS else (p - kt[i]) / span
    if a.calc == "spline":
        f = bezier_ease(a.splines[i], f)
    v0, v1 = a.values[i], a.values[i + 1]
    if a.attr == "d":
        return v0[0], [x + (y - x) * f for x, y in zip(v0[1], v1[1])]
    return [x + (y - x) * f for x, y in zip(v0, v1)]


def num(v: float) -> str:
    s = f"{v:.4f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def format_value(a: Anim, v) -> str:
    if a.attr == "d":
        shape, nums = v
        it = iter(nums)
        return " ".join(tok if tok else num(next(it)) for tok in shape)
    if a.kind == "transform":
        return f"{a.ttype}({' '.join(num(x) for x in v)})"
    if a.attr == "stroke-dasharray":
        return " ".join(num(x) for x in v)
    return num(v[0])


def strip_style(el: ET.Element, prop: str) -> None:
    """动画属性写在 style 里会盖过属性值：取样时去掉 style 中的同名声明。"""
    style = el.get("style")
    if style:
        rest = "; ".join(d.strip() for d in style.split(";") if d.strip() and d.split(":")[0].strip() != prop)
        if rest:
            el.set("style", rest)
        else:
            del el.attrib["style"]


def remove_anims(root: ET.Element, anims: list[Anim]) -> None:
    for a in anims:
        if a.el in list(a.parent):
            a.parent.remove(a.el)


DASH_PROPS = ("stroke-dasharray", "stroke-dashoffset")


def shape_length(el: ET.Element) -> float | None:
    """图形的实际长度（用户坐标）；不支持的图形返回 None。"""
    tag = local(el.tag)

    def f(name: str, default: float = 0.0) -> float:
        try:
            return float(el.get(name, default))
        except ValueError:
            return float("nan")

    if tag == "path":
        from fontTools.pens.perimeterPen import PerimeterPen
        from fontTools.svgLib.path import parse_path
        pen = PerimeterPen()
        try:
            parse_path(el.get("d", ""), pen)
        except Exception:
            return None
        return pen.value
    if tag == "line":
        return math.hypot(f("x2") - f("x1"), f("y2") - f("y1"))
    if tag in ("polyline", "polygon"):
        nums = [float(x) for x in NUM_RE.findall(el.get("points", ""))]
        pts = list(zip(nums[0::2], nums[1::2]))
        if tag == "polygon" and pts:
            pts.append(pts[0])
        return sum(math.dist(a, b) for a, b in zip(pts, pts[1:]))
    if tag == "circle":
        return 2 * math.pi * f("r")
    if tag == "rect" and not el.get("rx") and not el.get("ry"):
        return 2 * (f("width") + f("height"))
    return None


def path_length_problems(root: ET.Element) -> list[str]:
    out: list[str] = []
    for el in root.iter():
        if el.get("pathLength") is None:
            continue
        where = f"<{local(el.tag)}{' id=' + repr(el.get('id')) if el.get('id') else ''}>"
        try:
            declared = float(el.get("pathLength", ""))
        except ValueError:
            declared = 0.0
        length = shape_length(el)
        if not declared > 0:
            out.append(f"{where}: pathLength 须为正数")
        elif length is None or not length > 0:
            out.append(f"{where}: pathLength 只能用在 path / line / polyline / polygon / circle / 无圆角 rect 上，且图形长度须大于 0")
    return out


def short_num(x: float) -> str:
    s = f"{x:.4f}".rstrip("0").rstrip(".")
    return "0" if s in ("", "-0") else s


def resolve_path_lengths(root: ET.Element) -> None:
    """resvg 不支持 pathLength：按“实际长度 ÷ pathLength”换算描边虚线与偏移，再去掉 pathLength，与浏览器效果一致。"""

    def own(el: ET.Element, prop: str) -> str | None:
        for decl in (el.get("style") or "").split(";"):
            if ":" in decl and decl.split(":")[0].strip() == prop:
                return decl.split(":", 1)[1].strip()
        return el.get(prop)

    def walk(el: ET.Element, inherited: dict[str, str]) -> None:
        current = dict(inherited)
        for prop in DASH_PROPS:
            if (v := own(el, prop)) is not None:
                current[prop] = v
        if el.get("pathLength") is not None:
            length, declared = shape_length(el), float(el.get("pathLength"))
            k = length / declared
            for prop in DASH_PROPS:
                v = current.get(prop)
                if v is None or v.strip() in ("none", "inherit"):
                    continue
                strip_style(el, prop)
                el.set(prop, " ".join(short_num(float(x) * k) for x in NUM_RE.findall(v)))
            del el.attrib["pathLength"]
        for child in el:
            walk(child, current)
    walk(root, {})


def frame_svg(text: str, t: float | None) -> str:
    """时刻 t 的静态 SVG；t 为 None 时去掉全部动画，即不播放动画的环境显示的“静态画面”。"""
    root = parse_svg(text)
    anims, problems = parse_animations(root)
    problems += path_length_problems(root)
    if problems:
        raise logo.LogoError("动画不在支持的 SMIL 子集内：\n  " + "\n  ".join(problems))
    if t is not None:
        transforms: dict[ET.Element, list[str]] = {}
        replaced: set[ET.Element] = set()
        for a in anims:
            p = progress(a, t)
            if p is None:
                continue
            val = format_value(a, value_at(a, p))
            if a.kind == "transform":
                if a.additive == "replace":
                    transforms[a.parent] = [val]
                    replaced.add(a.parent)
                else:
                    transforms.setdefault(a.parent, []).append(val)
            else:
                a.parent.set(a.attr, val)
                strip_style(a.parent, a.attr)
        for el, vals in transforms.items():
            base = [] if el in replaced or not el.get("transform") else [el.get("transform")]
            el.set("transform", " ".join(base + vals))
    remove_anims(root, anims)
    resolve_path_lengths(root)
    return ET.tostring(root, encoding="unicode") + "\n"


def frame_times(text: str, count: int) -> tuple[list[float], float, bool]:
    """预览用的关键帧时刻（含开头与结尾）、时长、是否循环。"""
    anims, _ = parse_animations(parse_svg(text))
    end, loops = timeline(anims)
    count = max(2, count)
    return [end * i / (count - 1) for i in range(count)], end, loops


def same_picture(a: Path, b: Path) -> bool:
    r = subprocess.run(["magick", "compare", "-metric", "AE", "-fuzz", "2%", str(a), str(b), "null:"],
                       capture_output=True, text=True)
    m = NUM_RE.match(r.stderr.strip())
    return r.returncode == 0 or (m is not None and float(m.group(0)) == 0)


def rest_warning(svg: Path, text: str) -> str | None:
    """最后一帧与静态画面不同：不播放动画的环境与播放完的样子不一致。"""
    anims, _ = parse_animations(parse_svg(text))
    end, loops = timeline(anims)
    if loops:
        return None  # 循环动画没有停止画面
    with tempfile.TemporaryDirectory() as td:
        t = Path(td)
        rest = logo.render_text(frame_svg(text, end), t / "rest.png", 256, "#FFFFFF")
        still = logo.render_text(frame_svg(text, None), t / "still.png", 256, "#FFFFFF")
        if same_picture(rest, still):
            return None
    return (f"{logo.rel(svg)}: 播放结束的画面与静态画面不一致；不播放动画的环境（部分移动端、社交卡片）显示静态画面，"
            "请让元素本身的属性等于动画结束时的样子")


def view_ratio(text: str) -> float | None:
    nums = [float(x) for x in NUM_RE.findall(parse_svg(text).get("viewBox", ""))]
    return nums[2] / nums[3] if len(nums) == 4 and nums[3] else None


def hero_warning(p: "logo.Project", vdir: Path, ldir: Path) -> str | None:
    """用作首页头图的动态标志：静态画面须与当前发布的主版一致，否则不播放动画时头图与标志不符。结果按内容缓存。"""
    svg = vdir / "motion.svg"
    text, primary = logo.read_utf8(svg), logo.read_utf8(ldir / "primary.svg")

    def same() -> bool:
        still = frame_svg(text, None)
        a, b = view_ratio(still), view_ratio(primary)
        if not a or not b or abs(a / b - 1) > 0.01:
            return False
        with tempfile.TemporaryDirectory() as td:
            t = Path(td)
            return same_picture(logo.render_text(still, t / "still.png", width=480, background="#FFFFFF"),
                                logo.render_text(primary, t / "primary.png", width=480, background="#FFFFFF"))
    if logo.cached(f"hero-v1|{text}|{primary}", same):
        return None
    return (f"{logo.rel(svg)} 用作首页头图（repository.toml [readme.hero] {p.slug}），但静态画面与当前发布的"
            f"主版 {logo.rel(ldir / 'primary.svg')} 不一致：不播放动画的环境会显示一个与标志不符的头图；"
            "请按当前主版出新版本并选定，或去掉这项配置")


def _transparent_gif(data: bytes) -> bytearray:
    """为 ImageMagick 输出的全不透明帧补上透明索引，供播放器在帧结束时清空画布。"""
    if len(data) < 14 or not data.startswith(b"GIF89a") or not data.endswith(b";"):
        raise logo.LogoError("ImageMagick 未生成完整的 GIF89a 文件")
    gif = bytearray(data)

    def table_size(flags: int) -> int:
        return (2 << (flags & 7)) if flags & 0x80 else 0

    # GIF89a 的全局色表可以供多帧共用，也可以逐帧指定局部色表。按块长度跳过压缩数据和注释，
    # 不在任意字节中搜索控制标记。图像数据和延时原样保留。
    global_size = table_size(gif[10])
    expand = {}
    control = None
    first = True
    i = 13 + 3 * global_size
    while i < len(gif) and gif[i] != 0x3B:
        if gif[i] == 0x21:  # 扩展块
            if gif[i + 1:i + 3] == b"\xf9\x04":  # 图形控制扩展
                control = i + 3
            i += 2
        elif gif[i] == 0x2C and control is not None and i + 10 < len(gif):  # 图像描述符
            local_size = table_size(gif[i + 9])
            if not gif[control] & 1:
                # -colors 255 为最大色表预留了最后一项。小色表可能恰好用满，扩展一级，
                # 取原表之外的第一项，绝不把画面中的某个颜色改成透明。
                size = local_size or global_size
                if size < 256:
                    if local_size:
                        expand[i + 9] = (i + 10, size)
                    else:
                        expand[10] = (13, size)
                gif[control] |= 1
                gif[control + 3] = min(size, 255)
            if first and not local_size:
                gif[11] = gif[control + 3]  # 逻辑画布的背景也使用首帧的透明索引
            first = False
            control = None
            i += 10 + 3 * local_size + 1  # 跳过描述符、局部色表和 LZW 最小码长
        else:
            raise logo.LogoError("无法识别 ImageMagick 生成的 GIF 帧")
        while i < len(gif) and gif[i]:
            i += 1 + gif[i]
        i += 1
    if first or i != len(gif) - 1:
        raise logo.LogoError("ImageMagick 生成的 GIF 帧不完整")
    # 逆序扩展，保证前面记录的偏移量仍有效。
    for flags, (start, size) in sorted(expand.items(), reverse=True):
        gif[flags] += 1
        end = start + 3 * size
        gif[end:end] = bytes(3 * size)
    return gif


def build_gif(text: str, out: Path, cfg: dict | None = None) -> tuple[float, bool, int]:
    """按 [motion] 的帧率逐帧取样并合成 GIF：一次性动画在结尾停留 hold 秒后重播。返回 (时长, 是否循环, 帧数)。"""
    cfg = cfg or motion_config()
    anims, problems = parse_animations(parse_svg(text))
    if problems:
        raise logo.LogoError("动画不在支持的 SMIL 子集内：\n  " + "\n  ".join(problems))
    end, loops = timeline(anims)
    fps = cfg["fps"]
    n = max(1, round(end * fps))
    times = [i / fps for i in range(n)]
    if not loops:
        times.append(end)  # 时长不一定是整帧，停留在真正的结束画面
    delay = max(2, round(100 / fps))  # GIF 以 1/100 秒计；多数播放器把小于 2 的延迟当作 10
    bg = None if cfg["gif_background"] in ("none", "transparent") else cfg["gif_background"]
    with tempfile.TemporaryDirectory() as td:
        # 透明底：每帧显示完先清空，否则透明处会露出上一帧。此时不用 -layers Optimize：
        # 裁剪后的帧可能不含透明像素，有的解码器会把空白处当成不透明。
        args = ["magick"] if bg else ["magick", "-dispose", "Background"]
        for i, t in enumerate(times):
            png = logo.render_text(frame_svg(text, t), Path(td) / f"f{i:04d}.png", cfg["gif_size"], bg)
            last = i == len(times) - 1 and not loops
            args += ["-delay", str(delay + (round(cfg["hold"] * 100) if last else 0)), str(png)]
        out.parent.mkdir(parents=True, exist_ok=True)
        if bg:
            logo.run([*args, "-loop", "0", "-layers", "Optimize", str(out)])
        else:
            raw = Path(td) / "frames.gif"
            # 先按 GIF 原有的 50% 分界处理半透明边缘，避免量化时把低透明度像素变成实色。
            logo.run([*args, "-loop", "0", "-channel", "A", "-threshold", "50%", "+channel", "-colors", "255", str(raw)])
            out.write_bytes(_transparent_gif(raw.read_bytes()))
    return end, loops, len(times)


def describe_timeline(end: float, loops: bool) -> str:
    return f"一遍 {end:.2f}s，" + ("循环播放" if loops else "SVG 动画结束后停止，GIF 在结束画面停留后重播")


# ---------------------------------------------------------------------------
# 读取
# ---------------------------------------------------------------------------
def project_motions(p: "logo.Project") -> list[Path]:
    return p.asset_groups("motion", MOTION_DIR_RE)


def motion_dir(p: "logo.Project", ref: str) -> Path:
    hits = [c for c in project_motions(p) if c.name == ref or c.name.split("-", 1)[0] == ref]
    if len(hits) != 1:
        raise logo.LogoError(f"动态标志不存在：{ref}（{logo.cli_prefix()} motion list {p.slug} 查看）")
    return hits[0]


def motion_cfg(mdir: Path) -> dict:
    return logo.asset_config(mdir, "motion")


def write_motion_cfg(mdir: Path, cfg: dict) -> None:
    """motion.toml 由命令维护（结构固定），整体重写。"""
    c, st = cfg["motion"], cfg["state"]
    q = lambda v: json.dumps(v, ensure_ascii=False)  # noqa: E731  TOML 基本字符串与 JSON 转义兼容
    (mdir / "motion.toml").write_text(
        "# 动态标志元数据（唯一事实来源），由 ./logo motion 命令维护，请勿手改\n"
        f'[motion]\nname = {q(c["name"])}\ntitle = {q(c["title"])}\ncreated = {q(c["created"])}\n\n'
        f'[state]\nrelease = {q(st["release"])}\nselected = {q(st.get("selected", ""))}\n'
        f'pending = {q(st.get("pending", ""))}\nupdated = {q(logo.today())}\n', encoding="utf-8")


def versions(mdir: Path) -> list[Path]:
    return logo.project_subdirs(mdir, VERSION_RE)


def version_dir(mdir: Path, vid: str) -> Path:
    v = mdir / vid
    if not VERSION_RE.match(vid) or not v.is_dir():
        raise logo.LogoError(f"动态标志版本不存在：{mdir.name}/{vid}")
    return v


def version_release(vdir: Path) -> str:
    return logo.asset_version_release(vdir)


def selected_motions(p: "logo.Project", exists=None, read=None) -> list[tuple[Path, Path]]:
    """读取所有选定的动态标志，缺少配置或母版时停止生成。"""
    out = []
    for mdir in project_motions(p):
        cfg = logo.asset_config(mdir, "motion", read)
        if vdir := logo.selected_asset(mdir, "motion", cfg, read, exists):
            out.append((mdir, vdir))
    return out


def target(p: "logo.Project", ref: str) -> tuple[Path, Path]:
    """001 或 001/v002 → (目录, 版本目录)；省略版本时取选定版本，没有选定则取最新版本。"""
    ref_id, _, vid = ref.partition("/")
    mdir = motion_dir(p, ref_id)
    vid = vid or motion_cfg(mdir)["state"].get("selected") or (versions(mdir)[-1].name if versions(mdir) else "")
    if not vid:
        raise logo.LogoError(f"动态标志 {mdir.name} 还没有版本（{logo.cli_prefix()} motion version {p.slug} {mdir.name[:3]}）")
    return mdir, version_dir(mdir, vid)


MOTION_REF_RE = re.compile(r"^motion:(\d{3}(?:-[a-z0-9-]+)?)(?:/(v\d{3}))?$")


def resolve_ref(p: "logo.Project", ref: str) -> tuple[str, Path]:
    """系列对比用的写法 motion:001[/v002] → (规范写法 motion:001-名称/v002, 版本目录)；省略版本时取选定或最新版本。"""
    m = MOTION_REF_RE.match(ref)
    if not m:
        raise logo.LogoError(f"动态标志写法为 motion:编号[/版本]，如 motion:001 或 motion:001/v002，收到：{ref}")
    mdir, vdir = target(p, m.group(1) + (f"/{m.group(2)}" if m.group(2) else ""))
    return f"motion:{mdir.name}/{vdir.name}", vdir


def series_note(p: "logo.Project") -> list[str]:
    """系列成员做动态标志时要参照的系列动效语言；没有约定时，统一型 / 背书型给出商定提醒。非成员为空。"""
    import series  # 延迟导入：series.py 依赖 logo
    m = series.membership(p)
    if not m or not m.get("id"):
        return []
    sid = m["id"]
    lang = series.motion_language(sid)
    if series.motion_language_set(sid):
        return [f"系列 {sid} 的动效语言（{series.rules_path(sid)}）："] + [f"  - {x}" for x in lang]
    arch = series.load_series(sid).get("architecture")
    if arch in series.INHERITING:
        return [f"系列 {sid}（{series.ARCHITECTURES[arch]}）还没有约定动效语言：先与用户商定共同的动作、节奏与含义，"
                f"在 {series.rules_path(sid)} 末尾追加 “## {series.MOTION_SECTION}”；不需要统一时写“各自设定”"]
    return []


def motion_palette(p: "logo.Project") -> set[str]:
    """画面上允许的颜色：项目色板。"""
    return set(p.palette.values())


def svg_palette(p: "logo.Project") -> set[str]:
    """交给 check_svg 的颜色：色板与纯黑白；黑白的位置另由 mask_color_problems 限制。"""
    return motion_palette(p) | MASK_COLORS


# ---------------------------------------------------------------------------
# 导出
# ---------------------------------------------------------------------------
def build_target(p: "logo.Project", out: Path) -> None:
    """motion 目标：每个选定的动态标志导出母版 SVG（可直接在网页、README 中播放）与 GIF。"""
    chosen = selected_motions(p)
    if not chosen:
        raise logo.LogoError(f"没有选定的动态标志：先 {logo.cli_prefix()} motion select {p.slug} <编号> <版本> --decision <编号>")
    for mdir, vdir in chosen:
        text = logo.read_utf8(vdir / "motion.svg")
        (out / f"{p.slug}-motion-{mdir.name}.svg").write_text(text, encoding="utf-8")
        build_gif(text, out / f"{p.slug}-motion-{mdir.name}.gif")


def export_sources(p: "logo.Project") -> dict[str, dict]:
    """manifest 记录 motion 目标里每个动态标志来自哪个版本、依据哪次标志发布。"""
    return {mdir.name: {"motion": mdir.name, "version": vdir.name,
                        "release": logo.checked_asset_release(vdir)}
            for mdir, vdir in selected_motions(p)}


def stale_delivery(p: "logo.Project") -> bool:
    """当前发布的交付目录里已有 motion 目标，但记录的动态标志与现在选定的不一致，需要重新导出。"""
    rid = p.cfg.get("state", {}).get("current_release")
    manifest = p.dir / "dist" / (rid or "") / "manifest.json"
    if not rid or not manifest.exists():
        return False
    try:
        record = json.loads(manifest.read_text(encoding="utf-8")).get("targets", {}).get("motion")
        return isinstance(record, dict) and record.get("sources") != export_sources(p)
    except (OSError, ValueError, AttributeError, logo.LogoError):
        return False


def validate_selected(p: "logo.Project", targets: list[str]) -> None:
    if "motion" not in targets:
        return
    errors: list[str] = []
    for _, vdir in selected_motions(p):
        logo.checked_asset_release(vdir)
        svg = vdir / "motion.svg"
        logo.check_svg(svg, svg_palette(p), errors, [], animated=True)
        errors += [f"{logo.rel(svg)}: {m}" for m in smil_problems(logo.read_utf8(svg), motion_palette(p))]
    if errors:
        raise logo.LogoError("选定的动态标志未通过检查：\n  " + "\n  ".join(dict.fromkeys(errors)))


# ---------------------------------------------------------------------------
# 检查
# ---------------------------------------------------------------------------
def check_motions(p: "logo.Project", errors: list[str], warnings: list[str], staged: bool = False) -> None:
    motions = project_motions(p)
    if not motions:
        return
    palette = motion_palette(p)
    cur = p.cfg.get("state", {}).get("current_release", "")
    import series  # 延迟导入：series.py 依赖 logo
    m = series.membership(p)
    if not staged and m and m.get("id") and not series.motion_language(m["id"]) and any(versions(d) for d in motions):
        try:
            arch = series.load_series(m["id"]).get("architecture")
        except logo.LogoError:
            arch = None  # 系列配置错误由 check_series 报告
        if arch in series.INHERITING:
            warnings.append(f"{logo.rel(p.dir / 'motions')}: 系列 {m['id']}（{series.ARCHITECTURES[arch]}）还没有约定动效语言；"
                            f"与用户商定后在 {series.rules_path(m['id'])} 末尾追加 “## {series.MOTION_SECTION}”（不需要统一写“各自设定”）")
    for mdir in motions:
        if staged and not logo.staged_dir(mdir):
            continue
        where = logo.rel(mdir)
        missing = [n for n in ("motion.toml", "motion.md") if not logo.present(mdir / n, staged)]
        if missing:
            errors.append(f"{where}: 缺少 {'、'.join(missing)}" + ("（未暂存）" if staged else ""))
            if "motion.toml" in missing:
                continue
        try:
            cfg = motion_cfg(mdir)
        except logo.LogoError as e:
            errors.append(f"{where}: motion.toml 无效：{e}")
            continue
        st = cfg["state"]
        md = mdir / "motion.md"
        logo.check_selection_record(p, md, st, errors, staged)
        release = st.get("release", "")
        try:
            p.release_dir(release)
        except logo.LogoError as e:
            errors.append(f"{where}: 依据的标志发布无效：{e}")
        for vdir in versions(mdir):
            if staged and not logo.staged_dir(vdir):
                continue
            for need in ("motion.svg", "notes.md"):
                if not logo.present(vdir / need, staged):
                    errors.append(f"{logo.rel(vdir)}: 缺少 {need}" + ("（未暂存）" if staged else ""))
            svg = vdir / "motion.svg"
            if logo.present(svg, staged):
                logo.check_svg(svg, svg_palette(p), errors, warnings, staged, animated=True)
                data = logo.staged_bytes(svg) if staged else svg.read_bytes()
                try:
                    text = logo.decode_utf8(data or b"", svg)
                except logo.LogoError as e:
                    errors.append(str(e))
                    continue
                errors.extend(f"{logo.rel(svg)}: {m}" for m in smil_problems(text, palette))
                if not staged:
                    warnings.extend(f"{logo.rel(svg)}: {m}" for m in start_jumps(text))
        sel = st.get("selected", "")
        if sel:
            svg = mdir / sel / "motion.svg"
            if not VERSION_RE.match(sel) or not logo.present(svg, staged):
                errors.append(f"{where}: 选定版本 {sel} 不存在" + ("或没有暂存" if staged else ""))
            elif not staged:
                try:
                    text = logo.read_utf8(svg)
                    if not smil_problems(text) and (w := rest_warning(svg, text)):
                        warnings.append(w)
                except (logo.LogoError, ET.ParseError):
                    pass  # 已在上面报告
        elif versions(mdir):
            warnings.append(f"{where}: 已有 {len(versions(mdir))} 个版本，尚未选定；"
                            f"给用户看后 {logo.cli_prefix()} motion select {p.slug} {mdir.name[:3]} <版本> --decision <编号>")
        if cur and release and release != cur:
            warnings.append(f"{where}: 依据的标志发布是 {release}，标志已更新到 {cur}；"
                            f"问用户是否跟进后 {logo.cli_prefix()} motion follow {p.slug} {mdir.name[:3]} --result follow|keep --note \"…\"")
        if st.get("pending"):
            warnings.append(f"{where}: 已决定跟进标志 {st['pending']}，待按新标志出版本并选定")


def todos(p: "logo.Project") -> list[tuple[str, str]]:
    """./logo status 的动态标志待办 [(说明, 命令)]；只读、不渲染。"""
    out = []
    cur = p.cfg.get("state", {}).get("current_release", "")
    import series  # 延迟导入：series.py 依赖 logo
    m = series.membership(p)
    if m and m.get("id") and project_motions(p) and not series.motion_language(m["id"]):
        try:
            arch = series.load_series(m["id"]).get("architecture")
        except logo.LogoError:
            arch = None
        if arch in series.INHERITING:
            out.append((f"系列 {m['id']} 还没有约定动效语言", f"与用户商定后在 {series.rules_path(m['id'])} 末尾追加 “## 动效语言”"))
    for mdir in project_motions(p):
        n = mdir.name[:3]
        try:
            st = motion_cfg(mdir)["state"]
        except logo.LogoError:
            out.append((f"{mdir.name}：motion.toml 无效", f"{logo.cli_prefix()} check {p.slug}"))
            continue
        vs = [v.name for v in versions(mdir)]
        sel = st.get("selected", "")
        if not vs:
            if not st.get("pending"):
                out.append((f"动态标志 {mdir.name}：还没有设计版本", f"{logo.cli_prefix()} motion version {p.slug} {n}"))
        elif not sel:
            out.append((f"动态标志 {mdir.name}：已有 {len(vs)} 个版本，尚未选定",
                        f"{logo.cli_prefix()} motion compare {p.slug} {n} 给用户看，选定后 {logo.cli_prefix()} motion select {p.slug} {n} <版本> --decision <编号>"))
        elif (newer := [v for v in vs if v > sel]):
            out.append((f"动态标志 {mdir.name}：选定 {sel} 之后又有新版本 {'、'.join(newer)}",
                        f"{logo.cli_prefix()} motion compare {p.slug} {n} {sel} {' '.join(newer)} 给用户看后决定"))
        if cur and st.get("release") and st["release"] != cur:
            out.append((f"动态标志 {mdir.name}：标志已更新到 {cur}（动画依据 {st['release']}）",
                        f"问用户后 {logo.cli_prefix()} motion follow {p.slug} {n} --result follow|keep --note \"…\""))
        if st.get("pending"):
            out.append((f"动态标志 {mdir.name}：已决定跟进标志 {st['pending']}，待出新版本并选定",
                        f"{logo.cli_prefix()} motion version {p.slug} {n}"))
    return out


# ---------------------------------------------------------------------------
# 命令
# ---------------------------------------------------------------------------
def starter_svg(p: "logo.Project", ldir: Path, layout: str) -> str:
    """新动态标志的起稿：发布版式的全部内容包进一个分组，附一段淡入示例（静态画面仍是完整标志）。"""
    src = ldir / f"{layout}.svg"
    if not src.exists():
        raise logo.LogoError(f"{logo.rel(ldir)} 没有版式 {layout}（可选：{', '.join(logo.release_logo_layouts(ldir))}）")
    root = parse_svg(logo.read_utf8(src))
    group = ET.Element(f"{{{logo.SVG_NS}}}g", {"id": "motion"})
    keep = []
    for child in list(root):
        if child.tag is ET.Comment or local(child.tag) in ("title", "desc", "defs", "metadata"):
            keep.append(child)
        else:
            group.append(child)
        root.remove(child)
    for child in keep:
        root.append(child)
    root.append(group)
    ET.SubElement(group, f"{{{logo.SVG_NS}}}animate", {
        "attributeName": "opacity", "values": "0;1", "dur": "0.8s", "calcMode": "spline",
        "keySplines": "0.4 0 0.2 1", "fill": "freeze"})
    root.insert(0, ET.Comment(" 动态标志母版：只用 ./logo motion rules 列出的 SMIL 子集；元素本身的属性保持完整标志的样子 "))
    return ET.tostring(root, encoding="unicode") + "\n"


def next_motion_id(p: "logo.Project", name: str) -> str:
    nums = [int(c.name[:3]) for c in project_motions(p)]
    return f"{max(nums, default=0) + 1:03d}-{logo.to_slug(name)}"


def create_version(mdir: Path, svg: str, based_on: str) -> Path:
    nums = [int(v.name[1:]) for v in versions(mdir)]
    vdir = mdir / f"v{max(nums, default=0) + 1:03d}"
    vdir.mkdir()
    (vdir / "motion.svg").write_text(svg, encoding="utf-8")
    logo.write_new(vdir / "notes.md", logo.render_template(
        "motion-notes.md", id=f"{mdir.name}/{vdir.name}", motion=mdir.name, based_on=based_on,
        release=motion_cfg(mdir)["state"]["release"], date=logo.today()))
    return vdir


def cmd_rules(a) -> None:
    print("动态标志母版支持的 SMIL 子集：")
    for i, r in enumerate(SMIL_RULES, 1):
        print(f"{i}. {r}")
    cfg = motion_config()
    print(f"取样：每秒 {cfg['fps']} 帧，GIF 边长 {cfg['gif_size']}px，一次性动画结尾停留 {cfg['hold']:g}s，"
          f"一遍最长 {cfg['max_seconds']:g}s（config/logo-targets.toml 的 [motion]）")


def cmd_list(a) -> None:
    p = logo.Project(a.slug)
    motions = project_motions(p)
    if not motions:
        print(f"{p.slug} 还没有动态标志（{logo.cli_prefix()} motion new {p.slug} <英文短名> --title <中文名>）")
    for mdir in motions:
        try:
            cfg = motion_cfg(mdir)
        except logo.LogoError as e:
            print(f"{mdir.name}  ✗ {e}")
            continue
        c, st = cfg["motion"], cfg["state"]
        vs = [v.name for v in versions(mdir)]
        print(f"{mdir.name}  {c.get('title', '')}  依据 {st.get('release')}  "
              f"版本：{'、'.join(vs) or '无'}  选定：{st.get('selected') or '—'}")


def cmd_new(a) -> None:
    p = logo.Project(a.slug)
    rid = a.release or p.cfg["state"].get("current_release")
    if not rid:
        raise logo.LogoError(f"动态标志需要一份标志发布。请用 --release 指定已有发布，或先用 {logo.cli_prefix()} release 创建发布")
    p.release_dir(rid)
    mid = next_motion_id(p, a.name)
    mdir = p.dir / "motions" / mid
    mdir.mkdir(parents=True)
    title = a.title or a.name
    write_motion_cfg(mdir, {"motion": {"name": logo.to_slug(a.name), "title": title, "created": logo.today()},
                            "state": {"release": rid}})
    logo.write_new(mdir / "motion.md", logo.render_template(
        "motion.md", id=mid, title=title, release=rid, date=logo.today()))
    print(f"已创建动态标志：{logo.rel(mdir)}（依据标志 {rid}）")
    for line in series_note(p):
        print(line)
    gi = logo.PROJECTS / ".gitignore"
    if not gi.exists() or gi.read_bytes() != logo.PROJECTS_GITIGNORE_TEMPLATE.read_bytes():
        print(f"⚠ {logo.rel(gi)} 还是旧模板，motions/ 下的文件不会被 Git 记录；"
              f"先运行 {logo.cli_prefix()} setup，并在设计仓库提交 .gitignore")
    print(f"请与用户填写 motion.md 的“用途与时长”“动效含义”和“动画说明”，再运行以下命令起稿。\n"
          f"{logo.cli_prefix()} motion version {p.slug} {mid[:3]}")


def cmd_version(a) -> None:
    p = logo.Project(a.slug)
    mdir = motion_dir(p, a.motion)
    cfg = motion_cfg(mdir)
    if a.based_on and a.layout:
        raise logo.LogoError("--from 与 --layout 不能同时使用")
    if a.based_on or (versions(mdir) and not a.layout):
        vdir = version_dir(mdir, a.based_on) if a.based_on else versions(mdir)[-1]
        svg, based = logo.read_utf8(vdir / "motion.svg"), vdir.name
    else:
        rid = cfg["state"]["release"]
        layout = a.layout or "primary"
        svg = starter_svg(p, p.release_dir(rid) / "layouts", layout)
        based = f"标志 {rid} 的 {layout}.svg（附淡入示例）"
    vdir = create_version(mdir, svg, based)
    print(f"已创建动态标志版本：{mdir.name}/{vdir.name} → {logo.rel(vdir)}（基于 {based}）")
    print(f"动画写法见 {logo.cli_prefix()} motion rules。完成 motion.svg 和 notes.md 后，请把关键帧和 GIF 发给用户。提交后图稿会冻结。\n"
          f"{logo.cli_prefix()} motion preview {p.slug} {mdir.name[:3]}/{vdir.name}")


def keyframe_sheet(p: "logo.Project", text: str, out: Path, count: int, label: str = "",
                   times: list[float] | None = None) -> tuple[float, bool]:
    """关键帧拼图：第一格是静态画面，其后按时间均匀取样（含开头与结尾）；times 指定共同的时间轴（系列对比）。"""
    own, end, loops = frame_times(text, count)
    times = times or own
    cells: list[str] = []
    with tempfile.TemporaryDirectory() as td:
        t = Path(td)

        def cell(name: str, svg: str, caption: str) -> None:
            png = logo.render_text(svg, t / f"{name}.png", 240)
            c = t / f"cell-{name}.png"
            logo.run(["magick", str(png), "-background", "white", "-gravity", "center", "-extent", "260x260", str(c)])
            cells.extend(["-label", caption, str(c)])
        cell("still", frame_svg(text, None), f"{label}静态画面")
        for i, tm in enumerate(times):
            cap = f"{tm:.2f}s" + ("（结束）" if not loops and tm >= end - EPS and (i == 0 or times[i - 1] < end - EPS) else "")
            cell(f"t{i:02d}", frame_svg(text, tm), cap)
        out.parent.mkdir(parents=True, exist_ok=True)
        n = len(cells) // 3  # 每格三项：-label、说明、图片
        per_row = n if label else min(n, 5)  # 对比时每个版本一行
        logo.run(["magick", "montage", *logo.label_font_args(), *cells, "-tile", f"{per_row}x",
                  "-geometry", "+6+6", "-background", "#DDDDDD", str(out)])
    return end, loops


def cmd_preview(a) -> None:
    p = logo.Project(a.slug)
    mdir, vdir = target(p, a.target)
    svg = vdir / "motion.svg"
    text = logo.read_utf8(svg)
    errors: list[str] = []
    logo.check_svg(svg, svg_palette(p), errors, [], animated=True)
    errors += smil_problems(text, motion_palette(p))
    if errors:
        raise logo.LogoError("母版未通过检查：\n  " + "\n  ".join(errors))
    base = logo.CACHE / p.slug / "motions" / f"{mdir.name}-{vdir.name}"
    end, loops = keyframe_sheet(p, text, base.with_suffix(".png"), a.frames or motion_config()["preview_frames"])
    build_gif(text, base.with_suffix(".gif"))
    print(f"关键帧：{logo.rel(base.with_suffix('.png'))}")
    print(f"动画：{logo.rel(base.with_suffix('.gif'))}（{describe_timeline(end, loops)}）")
    print(f"母版可直接在浏览器中播放：{logo.rel(svg)}")
    if (w := rest_warning(svg, text)):
        print(f"⚠ {w}")
    for w in start_jumps(text):
        print(f"⚠ {w}")
    if (note := series_note(p)):
        print("\n".join(note) + f"\n与系列其他成员一起看：{logo.cli_prefix()} series compare <系列> "
              f"--with {p.slug}=motion:{mdir.name[:3]}/{vdir.name} --with <成员>=motion:<编号>")
    print("第一格是不播放动画时显示的静态画面；请把关键帧和动画都发给用户看")


def cmd_compare(a) -> None:
    p = logo.Project(a.slug)
    mdir = motion_dir(p, a.motion)
    vids = a.versions or [v.name for v in versions(mdir)]
    if not vids:
        raise logo.LogoError(f"动态标志 {mdir.name} 还没有版本")
    out = logo.CACHE / p.slug / "motions" / f"{mdir.name}-compare.png"
    rows: list[str] = []
    lines = []
    with tempfile.TemporaryDirectory() as td:
        for vid in vids:
            text = logo.read_utf8(version_dir(mdir, vid) / "motion.svg")
            row = Path(td) / f"{vid}.png"
            end, loops = keyframe_sheet(p, text, row, a.frames, f"{vid} ")
            rows.append(str(row))
            lines.append(f"{vid}：{describe_timeline(end, loops)}")
        out.parent.mkdir(parents=True, exist_ok=True)
        logo.run(["magick", *rows, "-background", "#DDDDDD", "-gravity", "west", "-append", str(out)])
    print(f"对比图：{logo.rel(out)}（每个版本一段，第一格为静态画面）")
    print("\n".join(lines))
    print(f"需要看动画时逐个 {logo.cli_prefix()} motion preview {p.slug} {mdir.name[:3]}/<版本>，GIF 一并发给用户")


@logo.project_lock()
def cmd_select(a) -> None:
    p = logo.Project(a.slug)
    mdir = motion_dir(p, a.motion)
    vdir = version_dir(mdir, a.version)
    if not (vdir / "motion.svg").exists():
        raise logo.LogoError(f"{logo.rel(vdir)} 缺少 motion.svg")
    based = logo.checked_asset_release(vdir)
    svg = vdir / "motion.svg"
    errors: list[str] = []
    logo.check_svg(svg, svg_palette(p), errors, [], animated=True)
    if errors:
        raise logo.LogoError("不能选定：\n  " + "\n  ".join(dict.fromkeys(errors)))
    if (problems := smil_problems(logo.read_utf8(svg), motion_palette(p))):
        raise logo.LogoError("母版不在支持的 SMIL 子集内：\n  " + "\n  ".join(problems))
    hits = sorted((p.dir / "decisions").glob(f"{a.decision}-*.md")) if re.fullmatch(r"\d{3}", a.decision) else []
    if len(hits) != 1:
        raise logo.LogoError(f"决策记录不存在：{a.decision}（先用 {logo.cli_prefix()} decision {p.slug} … 记下为什么选定这个版本，再传编号如 003）")
    cfg = motion_cfg(mdir)
    st = cfg["state"]
    st["selected"] = vdir.name
    if st.get("pending") and based == st["pending"]:
        st["pending"] = ""
    write_motion_cfg(mdir, cfg)
    logo.append_text(mdir / "motion.md", f"\n\n### {logo.today()} 选定 {vdir.name}\n- **决策**：decisions/{hits[0].name}\n")
    print(f"已选定 {mdir.name}/{vdir.name}；export 的 motion 目标与仓库首页改用它")
    if (p.dir / "latest").exists():
        print(f"请更新 latest/ 里的动态标志，与本次改动一起提交。\n{logo.cli_prefix()} latest {p.slug}")
    print(logo.index_hint())


@logo.project_lock()
def cmd_follow(a) -> None:
    p = logo.Project(a.slug)
    mdir = motion_dir(p, a.motion)
    cfg = motion_cfg(mdir)
    st = cfg["state"]
    cur = p.cfg["state"].get("current_release")
    if not cur:
        raise logo.LogoError("项目没有当前发布")
    if st.get("release") == cur:
        raise logo.LogoError(f"{mdir.name} 已依据当前发布 {cur}，无需跟进")
    note = " ".join(a.note.split())
    if not note:
        raise logo.LogoError("--note 须写明用户的决定（原话或要点）")
    old = st.get("release", "")
    st["release"] = cur
    st["pending"] = cur if a.result == "follow" else ""
    write_motion_cfg(mdir, cfg)
    logo.append_text(mdir / "motion.md", f"\n\n### {logo.today()} 标志 {old} → {cur}：{FOLLOW_RESULTS[a.result]}\n"
                                          f"- **用户意见**：{note}\n")
    if a.result == "follow":
        print(f"已记录按标志 {cur} 更新动画的决定。用下面的命令从主版起稿。\n"
              f"{logo.cli_prefix()} motion version {p.slug} {mdir.name[:3]} --layout primary\n"
              "已有动画稿时，也可以去掉 --layout primary，从最新稿另建一版，再按新标志调整。选定新版后才算完成。")
    else:
        print(f"已记录不跟进：{mdir.name} 继续使用 {st.get('selected') or '当前设计'}，依据改为 {cur}")


def register(sub) -> None:
    """在 ./logo 下注册 motion 子命令组。"""
    s = sub.add_parser("motion", help="动态标志：由标志派生、单独设计迭代的 SVG 动画（导出 SVG 与 GIF）")
    ss = s.add_subparsers(dest="motion_cmd", required=True)
    c = ss.add_parser("rules", help="查看动态母版支持的 SMIL 子集与取样设置")
    c.set_defaults(fn=cmd_rules)
    c = ss.add_parser("list", help="列出项目的动态标志")
    c.add_argument("slug")
    c.set_defaults(fn=cmd_list)
    c = ss.add_parser("new", help="新建动态标志：记录依据的标志发布")
    c.add_argument("slug")
    c.add_argument("name", help="英文短名，如 intro、loop")
    c.add_argument("--title", help="中文名称")
    c.add_argument("--release", help="依据的标志发布（默认当前发布）")
    c.set_defaults(fn=cmd_new)
    c = ss.add_parser("version", help="新建版本（默认基于最新版本；首个版本由发布版式起稿并附淡入示例）")
    c.add_argument("slug")
    c.add_argument("motion", help="动态标志编号，如 001")
    c.add_argument("--from", dest="based_on", help="基于的版本，如 v002")
    c.add_argument("--layout", help="改由依据发布中的某个版式重新起稿，如 primary、horizontal")
    c.set_defaults(fn=cmd_version)
    c = ss.add_parser("preview", help="预览：静态画面与关键帧拼图，以及 GIF 动画")
    c.add_argument("slug")
    c.add_argument("target", help="填 001 时优先预览已选定的版本，尚未选定时看最新版本。填 001/v002 可指定版本。")
    c.add_argument("--frames", type=int, help="关键帧数量（默认见 [motion] preview_frames）")
    c.set_defaults(fn=cmd_preview)
    c = ss.add_parser("compare", help="对比同一动态标志的多个版本（每个版本一行关键帧）")
    c.add_argument("slug")
    c.add_argument("motion")
    c.add_argument("versions", nargs="*", help="版本，如 v001 v002（默认全部）")
    c.add_argument("--frames", type=int, default=5, help="每个版本的关键帧数量（默认 5）")
    c.set_defaults(fn=cmd_compare)
    c = ss.add_parser("select", help="选定版本（须引用决策记录）")
    c.add_argument("slug")
    c.add_argument("motion")
    c.add_argument("version", help="如 v002")
    c.add_argument("--decision", required=True, help="决策记录编号，如 003")
    c.set_defaults(fn=cmd_select)
    c = ss.add_parser("follow", help="标志出新发布后，记录动态标志是否跟进（用户的决定）")
    c.add_argument("slug")
    c.add_argument("motion")
    c.add_argument("--result", required=True, choices=list(FOLLOW_RESULTS),
                   help="follow 只记录按新标志调整动画的决定，另建并选定新版本后才算完成。keep 表示沿用现有设计。")
    c.add_argument("--note", required=True, help="用户的决定（原话或要点）")
    c.set_defaults(fn=cmd_follow)
