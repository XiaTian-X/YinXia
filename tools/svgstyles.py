"""SVG 颜色、样式与内部引用。只替换颜色值的原文区间，保留图样、引用和转曲记录的其他字节。"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from bisect import bisect_right
from collections.abc import Iterator

COLOR_ATTRS = {"fill", "stroke", "stop-color", "flood-color", "lighting-color", "color"}
HEX_IN_TEXT_RE = re.compile(r"#[0-9A-Fa-f]{6}\b")
# 以等长空格遮住注释，用非空占位符遮住字符串。这样可以在原文中定位声明值，
# 也不会把选择器、注释或自定义属性的字符串内容当成新声明。
# 与浏览器一致，字符串遇到换行就中断，转义的引号不开始字符串。没有写完的注释和字符串不遮，照常检查。
# 各处重复都用占有匹配（*+、++），匹配不上时不回头重试，避免特殊内容让解析停不下来。
CSS_SKIP = re.compile(r"""\\.|/\*.*?(?:(\*/)|\Z)|"(?:\\(?:\r\n|.)|[^"\\\n\r\f])*+(")?"""
                      r"""|'(?:\\(?:\r\n|.)|[^'\\\n\r\f])*+(')?""", re.S)
CSS_ESC = re.compile(r"\\([0-9a-fA-F]{1,6})\s?|\\(.)")
CSS_DECL = re.compile(r"(?:^|[;{}])\s*((?:[\w-]|\\(?:[0-9a-fA-F]{1,6}\s?|.))++)\s*:\s*([^;{}]*)")
CSS_IMPORTANT = re.compile(r"(?<!\s)\s*+!\s*important\s*$", re.I)
CSS_URL = re.compile(r"""\burl\(\s*(["']?)(#[^\s"'()]+)\1\s*\)""", re.I)
CSS_RESOURCE = re.compile(r"url\([^)]*(?:\)|$)|@import[^;}]*;?", re.I)
CSS_ANIMATION = re.compile(r"(?:-(?:webkit|moz|ms|o)-)?(?:animation|transition)(?:-[a-z-]+)?", re.I)
CSS_FILTER = {"filter", "-webkit-filter", "backdrop-filter", "-webkit-backdrop-filter"}
FILTER_TOKEN = re.compile(r"(?:\\(?:[0-9a-fA-F]{1,6}\s?|.)|[^\s()#\\])+\(?|#[\w-]*|[()\\]")
SHADOW_LENGTH = re.compile(r"[+-]?(?:\d*\.\d+|\d+)(?:e[+-]?\d+)?[a-z]*", re.I)


def mask_css(css: str) -> str:
    return CSS_SKIP.sub(lambda m: (" " if m[1] else "\0") * len(m[0]) if m.lastindex else m[0], css)


def _unescape(css: str) -> str:
    return CSS_ESC.sub(lambda m: chr(min(int(m[1], 16), 0x10FFFF)) if m[1] else m[2], css)


def animated_style(css: str) -> bool:
    text = _unescape(mask_css(css))
    return bool(re.search(r"@(?:-(?:webkit|moz|ms|o)-)?keyframes\b", text, re.I)
                or any(CSS_ANIMATION.fullmatch(m[1]) for m in CSS_DECL.finditer(text)))


def _filter_tokens(masked: str) -> Iterator[tuple[int, int]]:
    """仅在顶层分词，把 url(#id)、rgb(…) 等整个函数作为一个值。"""
    depth = 0
    for m in FILTER_TOKEN.finditer(masked):
        if not depth:
            start = m.start()
        if m[0].endswith("("):
            depth += 1
        elif depth and m[0] == ")":
            depth -= 1
        if not depth:
            yield start, m.end()
    if depth:
        yield start, len(masked)


def _filter_colors(masked: str) -> Iterator[tuple[int, int]]:
    """阴影色可在偏移量之前或之后。无法判定时把整个表达式交给颜色检查，避免局部换色。"""
    for i, j in _filter_tokens(masked):
        token = masked[i:j]
        fn, _, body = token.partition("(")
        name = _unescape(fn).lower()
        if name == "var":
            yield i, j
        if name != "drop-shadow":
            continue
        args = body[:-1]
        lengths, colors = 0, []
        for a, b in _filter_tokens(args):
            if SHADOW_LENGTH.fullmatch(args[a:b]):
                lengths += 1
            else:
                colors.append((a, b))
            if len(colors) > 1 or lengths > 3:
                break
        if not token.endswith(")") or lengths not in (2, 3) or len(colors) > 1:
            yield i, j
        elif colors:
            a, b = colors[0]
            value = args[a:b]
            if value.lower() == "none" or not re.fullmatch(r"#[\da-f]+|[a-z]+|rgb\(.*\)", value, re.I | re.S):
                yield i, j
            else:
                offset = i + len(fn) + 1
                yield offset + a, offset + b


def style_color_spans(css: str) -> Iterator[tuple[str, int, int]]:
    """内联样式和样式表共用，起止位置不含两侧空白、注释与 !important。"""
    for m in CSS_DECL.finditer(mask_css(css)):
        name = _unescape(m[1]).lower()
        if name in COLOR_ATTRS:
            value = CSS_IMPORTANT.sub("", m[2]).rstrip()
            if value:
                yield name, m.start(2), m.start(2) + len(value)
        elif name in CSS_FILTER:
            for i, j in _filter_colors(CSS_IMPORTANT.sub("", m[2])):
                yield name, m.start(2) + i, m.start(2) + j


def style_colors(css: str) -> list[tuple[str, str]]:
    return [(name, css[i:j]) for name, i, j in style_color_spans(css)]


def attribute_color_spans(name: str, value: str) -> Iterator[tuple[str, int, int]]:
    if name in COLOR_ATTRS:
        yield name, 0, len(value)
    elif name == "style":
        for prop, i, j in style_color_spans(value):
            yield f"style {prop}", i, j
    elif name == "filter":
        for i, j in _filter_colors(mask_css(value)):
            yield name, i, j


def attribute_colors(name: str, value: str) -> list[tuple[str, str]]:
    return [(prop, value[i:j]) for prop, i, j in attribute_color_spans(name, value)]


def external_spans(css: str) -> Iterator[tuple[int, int, str]]:
    """在原文核对引用类型，跳过注释和字符串内的普通文字。"""
    for m in CSS_RESOURCE.finditer(mask_css(css)):
        if not CSS_URL.match(css, m.start()):
            yield m.start(), m.end(), "" if m[0].startswith("@") else "none"


def external_css(css: str) -> bool:
    return next(external_spans(css), None) is not None


def strip_external_css(css: str) -> str:
    parts, start = [], 0
    for i, j, replacement in external_spans(css):
        parts.extend([css[start:i], replacement])
        start = j
    return "".join([*parts, css[start:]])


def paint_color(value: str) -> str:
    """颜色值或内部引用之后的备用色。只有引用时返回空串。"""
    v = value.strip()
    ref = CSS_URL.match(v)
    return v[ref.end():].strip() if ref else v


# 跳过注释等非标签内容。完整匹配带有引号的标签，不能从任意文本中搜索 fill=。
XML_TOKEN = re.compile(r"""<!--.*?-->|<!\[CDATA\[.*?\]\]>|<\?.*?\?>|<(/?[\w:.-]+)(?:[^>"']|"[^"]*"|'[^']*')*>""", re.S)
XML_ATTR = re.compile(r"""\s+([\w:.-]+)\s*=\s*(["'])(.*?)\2""", re.S)
XML_REF = r"&(?:amp|lt|gt|quot|apos|#\d+|#x[\da-fA-F]+);"
XML_VALUE = re.compile(r"<!--.*?-->|<!\[CDATA\[(.*?)\]\]>|<\?.*?\?>|" + XML_REF, re.S)
XML_ATTR_VALUE = re.compile(r"\r\n|[\r\n\t]|" + XML_REF)


def _xml_value(raw: str, offset: int, *, attribute: bool):
    """合并同一声明内的 XML 文本、CDATA 和字符引用，记录每段文本在原稿中的位置。"""
    parts, starts, positions = [], [], []
    length = 0

    def append(value: str, start: int, end: int):
        nonlocal length
        if value:
            parts.append(value)
            starts.append(length)
            positions.append((offset + start, offset + end))
            length += len(value)

    start = 0
    for m in (XML_ATTR_VALUE if attribute else XML_VALUE).finditer(raw):
        append(raw[start:m.start()], start, m.start())
        if m[0].startswith("&"):
            append(ET.fromstring(f"<v>{m[0]}</v>").text, m.start(), m.end())
        elif attribute:
            # XML 将属性原文的换行（含 CRLF）或制表符折为一个空格，字符引用和样式表不折。
            append(" ", m.start(), m.end())
        elif m[1] is not None:
            append(m[1], m.start(1), m.end(1))
        start = m.end()
    append(raw[start:], start, len(raw))

    def ranges(i: int, j: int):
        # 一个色值可以跨越多段。保留段间的注释与 CDATA 边界。
        while i < j:
            k = bisect_right(starts, i) - 1
            a, b = positions[k]
            n = min(j - i, len(parts[k]) - (i - starts[k]))
            pos = a + i - starts[k]
            yield pos, b if len(parts[k]) == 1 else pos + n, n
            i += n

    return "".join(parts), ranges


def _paint_spans(text: str):
    """只认 SVG 颜色属性和样式中的颜色值。url(#id) 后可另有备用色。"""
    def paints(raw: str, offset: int, name: str, *, attribute: bool):
        value, ranges = _xml_value(raw, offset, attribute=attribute)
        for _, i, j in attribute_color_spans(name, value):
            color = paint_color(value[i:j])
            if HEX_IN_TEXT_RE.fullmatch(color):
                pos = value.rindex(color, i, j)
                yield color, ranges(pos, pos + len(color))

    style_start = None
    for tag in XML_TOKEN.finditer(text):
        if not tag[1]:
            continue
        if style_start is not None:
            yield from paints(text[style_start:tag.start()], style_start, "style", attribute=False)
            style_start = None
        if tag[1].startswith("/"):
            continue
        if tag[1].split(":")[-1] == "style" and not tag[0].endswith("/>"):
            style_start = tag.end()
        for attr in XML_ATTR.finditer(text, tag.start(), tag.end()):
            if attr[1] in COLOR_ATTRS or attr[1] in ("style", "filter"):
                yield from paints(attr[3], attr.start(3), attr[1], attribute=True)


def svg_colors(text: str) -> list[str]:
    return [color for color, _ in _paint_spans(text)]


def recolor_text(text: str, mapping: dict[str, str]) -> str:
    if not mapping:
        return text
    parts, cursor = [], 0
    for color, ranges in _paint_spans(text):
        if color.upper() not in mapping:
            continue
        replacement = mapping[color.upper()]
        for i, j, count in ranges:
            parts.extend((text[cursor:i], replacement[:count]))
            replacement = replacement[count:]
            cursor = j
    return "".join([*parts, text[cursor:]])


def svg_reference_errors(root: ET.Element, where: str) -> list[str]:
    """按最终文档核对片段引用，允许先引用后定义。素材路径由封面模块核对。"""
    ids = {el.get("id") for el in root.iter() if el.get("id")}
    refs = set()

    def collect(css: str) -> None:
        if "#" in css and "url(" in css.lower():
            masked = mask_css(css)
            refs.update(m[2][1:] for m in CSS_URL.finditer(css) if masked[m.start()] == css[m.start()])

    for el in root.iter():
        for attr, value in el.attrib.items():
            if attr.split("}")[-1] == "href" and value.startswith("#"):
                refs.add(value[1:])
            elif attr in {"fill", "stroke", "filter", "clip-path", "mask", "marker", "marker-start",
                          "marker-mid", "marker-end", "cursor", "style"}:
                collect(value)
        if el.tag.split("}")[-1] == "style":
            collect("".join(el.itertext()))
    return [f"{where}: 内部引用 #{ref} 找不到对应的图形或定义" for ref in sorted(refs - ids)]
