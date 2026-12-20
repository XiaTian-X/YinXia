"""系列模块：多个 Logo 项目组成的品牌系列（母品牌与子品牌）。

系列记录在所选设计仓库的 _series/<系列名>/：series.toml（名称、架构，由命令维护）与 series.md（系列规则）。
成员关系以各项目 project.toml 的 [series] 为准（由 ./logo new --series / ./logo series add 写入），不在系列记录里重复登记。
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import tempfile
import tomllib
import xml.etree.ElementTree as ET
from pathlib import Path

import logo

SERIES_DIR = logo.PROJECTS / "_series"
ARCHITECTURES = {"unified": "统一型", "endorsed": "背书型", "independent": "独立型"}
ARCHITECTURE_NOTES = {
    "unified": "子品牌沿用母品牌的标志，只加上子品牌名称或换个主题色。",
    "endorsed": "子品牌各有自己的标志，按系列约定用名称、文字或图形表明与母品牌的关系。",
    "independent": "各品牌独立取名、设计标志，只放在一起管理，外观不要求统一。",
}
ROLES = {"master": "母品牌", "sub": "子品牌"}
INHERITING = ("unified", "endorsed")  # 子品牌继承母品牌色板、需要母品牌先发布的架构


def all_series() -> dict[str, dict]:
    """全部系列 {系列名: series.toml 内容}；读取失败的跳过（由 check_series 报告）。"""
    out = {}
    for d in logo.project_subdirs(SERIES_DIR):
        if logo.present(d / "series.toml", logo.STAGED_CHECK):
            try:
                out[d.name] = logo.load_toml(d / "series.toml").get("series", {})
            except logo.LogoError:
                continue
    return out


def load_series(sid: str) -> dict:
    found = all_series()
    if sid not in found:
        names = ", ".join(found) or "（无）"
        raise logo.LogoError(f"系列不存在：{sid}（已有：{names}；用 {logo.cli_prefix()} series new 创建）")
    return found[sid]


def skeleton_of(sid: str) -> str | None:
    """系列登记的封面骨架（“项目/封面目录”），没有时为 None。"""
    try:
        return logo.load_toml(SERIES_DIR / sid / "series.toml").get("covers", {}).get("skeleton") or None
    except logo.LogoError:
        return None


def membership(p: "logo.Project") -> dict | None:
    try:
        return p.cfg.get("series") or None
    except logo.LogoError:
        return None  # project.toml 无法解析：由 check_project 报告，这里不中断系列检查与看板


def members(sid: str) -> list[tuple["logo.Project", str]]:
    """系列成员与角色；角色缺失时记为 “?”（由 check_series 报错，这里不中断看板与列表）。"""
    return [(p, m.get("role") or "?") for p in logo.all_projects() if (m := membership(p)) and m.get("id") == sid]


def master_of(sid: str) -> "logo.Project | None":
    return next((p for p, role in members(sid) if role == "master"), None)


def rules_holes(p: "logo.Project") -> list[str]:
    """系列成员开始设计前，系列规则 series.md 须已填完（系列层面的需求访谈）；返回未填写的占位，非成员为空。"""
    m = membership(p)
    if not m or not m.get("id"):
        return []
    md = SERIES_DIR / m["id"] / "series.md"
    if not md.exists():
        return [f"（缺少 {rules_path(m['id'])}）"]
    return logo.unfilled_placeholders(rules_path(m["id"]), logo.read_utf8(md))


def skeleton_problem(sid: str, ref: str) -> str | None:
    """登记的封面骨架是否仍然有效：封面目录存在、所属项目仍是该系列成员。"""
    import covers  # 延迟导入：covers.py 依赖 logo
    slug, _, cover = ref.partition("/")
    if not covers.COVER_DIR_RE.match(cover):
        return f"系列 {sid} 的封面骨架记录 {ref!r} 格式应为 项目/NNN-名称"
    if not covers.skeleton_dir(ref).is_dir():
        return f"系列 {sid} 登记的封面骨架 {ref} 不存在"
    try:
        if (membership(logo.Project(slug)) or {}).get("id") != sid:
            return f"系列 {sid} 的封面骨架 {ref} 所属项目 {slug} 已不是系列成员"
    except logo.LogoError:
        return f"系列 {sid} 的封面骨架 {ref} 所属项目 {slug} 不存在"
    return None


def rules_path(sid: str) -> str:
    return f"_series/{sid}/series.md"


def describe(sid: str | None, role: str | None) -> tuple[str, str]:
    """brief.md 中“项目类型与架构”两行的内容。"""
    if not sid:
        return "独立 Logo（不属于系列）", "无"
    s = load_series(sid)
    master = master_of(sid)
    who = ROLES[role] + (f"（母品牌：{master.slug}）" if role == "sub" and master else "")
    return (f"系列「{s.get('name', sid)}」（{sid}，{ARCHITECTURES.get(s.get('architecture'), '?')}）的{who}",
            f"`{rules_path(sid)}`")


def check_join(sid: str, role: str, slug: str) -> "logo.Project | None":
    """校验项目能否以该角色加入系列；返回需要继承的母品牌（无需继承时为 None）。"""
    s = load_series(sid)
    if role not in ROLES:
        raise logo.LogoError(f"--role 只能是 {' / '.join(ROLES)}")
    master = master_of(sid)
    if role == "master":
        if master and master.slug != slug:
            raise logo.LogoError(f"系列 {sid} 已有母品牌 {master.slug}，一个系列只能有一个母品牌")
        return None
    if s.get("architecture") not in INHERITING:
        return None
    if not master:
        raise logo.LogoError(f"{ARCHITECTURES[s['architecture']]}系列 {sid} 还没有母品牌：先用 "
                             f"{logo.cli_prefix()} new <slug> --series {sid} --role master 创建并完成发布")
    if not master.cfg["state"].get("current_release"):
        raise logo.LogoError(f"母品牌 {master.slug} 还没有发布；子品牌要以母品牌定稿的标志与色板为准，请先发布母品牌")
    return master


def toml_value(v) -> str:
    if isinstance(v, list):
        return "[" + ", ".join(toml_value(x) for x in v) + "]"
    return json.dumps(v, ensure_ascii=False)  # TOML 基本字符串与 JSON 的转义规则兼容


def series_section(sid: str, role: str, master_release: str | None) -> str:
    lines = ["[series]", "# 由 ./logo new --series / ./logo series add 写入，请勿手改",
             f"id = {toml_value(sid)}", f"role = {toml_value(role)}"]
    if master_release:
        lines.append(f"master_release = {toml_value(master_release)}  # 继承母品牌色板与起稿所依据的发布")
    return "\n".join(lines) + "\n"


def inherit_from(text: str, master: "logo.Project") -> str:
    """把新项目 project.toml（模板文本）中的色板、配色模式与 App 图标配色换成母品牌的。"""
    mc = master.cfg
    rid = mc["state"]["current_release"]
    block = [f"# 色板与配色模式继承自母品牌 {master.slug}（{rid}），按系列规则维护", "[palette]"]
    block += [f"{k} = {toml_value(v)}" for k, v in mc.get("palette", {}).items()]
    modes = mc.get("color_modes", {})
    block += ["", "[color_modes]"] + [f"{k} = {toml_value(v)}" for k, v in modes.items() if not isinstance(v, dict)]
    for name, table in modes.items():
        if isinstance(table, dict):
            block += [f"[color_modes.{name}]"] + [f"{k} = {toml_value(v)}" for k, v in table.items()]
    start, end = text.index("[palette]\n"), text.index("[fonts]\n")
    text = text[:start] + "\n".join(block) + "\n\n" + text[end:]
    ex = mc.get("export", {})
    bg, mode = ex.get("app_background") or ex.get("android_background"), logo.icon_mode(master)
    if bg:
        text = re.sub(r'^app_background = .*$', f"app_background = {toml_value(bg)}", text, count=1, flags=re.M)
    return re.sub(r'^icon_mode = .*$', f"icon_mode = {toml_value(mode)}", text, count=1, flags=re.M)


def master_start(p: "logo.Project") -> tuple[Path, str]:
    """子品牌以母品牌主版起稿：返回 (母品牌发布中的 primary.svg, 写进 notes.md 的来源说明)。"""
    m = membership(p)
    if not m or m.get("role") != "sub":
        raise logo.LogoError("--from-master 只用于系列子品牌")
    arch = load_series(m["id"]).get("architecture")
    if arch not in INHERITING:
        raise logo.LogoError(f"{ARCHITECTURES.get(arch, arch)}系列的子品牌独立设计，不能以母品牌起稿")
    master, rid = master_of(m["id"]), m.get("master_release")
    if not master or not rid:
        raise logo.LogoError(f"找不到系列 {m['id']} 的母品牌或其发布记录")
    svg = master.release_dir(rid) / "layouts" / "primary.svg"
    if not svg.exists():
        raise logo.LogoError(f"母品牌 {master.slug} 的 {rid} 缺少 primary.svg")
    return svg, f"母品牌 {master.slug} {rid}/primary.svg（系列 {m['id']}）"


# ---------------------------------------------------------------------------
# 系列评审：并排对比、评审清单、评审记录与子品牌发布门槛
# ---------------------------------------------------------------------------
REVIEW_RESULTS = {"pass": "通过", "revise": "需修改"}
REVIEW_HEAD_RE = re.compile(r"^### (\d{4}-\d{2}-\d{2}) 系列评审：(通过|需修改)\s*$")
REVIEW_WITH_RE = re.compile(r"^- \*\*对比\*\*：(.*)$")
RULE_LINE_RE = re.compile(r"^- \*\*(.+?)\*\*[:：]\s*(.*)$")
PROCESS_SECTIONS = {"改版跟进", "系列封面", "家族封面", "动效语言"}  # 流程约定或动态标志的约定，不进标志评审清单
MOTION_SECTION = "动效语言"
MOTION_UNSET = {"", "暂不规定", "各自设定", "无"}  # 这些写法表示系列没有约定共同的动效


def default_ref(p: "logo.Project") -> str | None:
    """对比时默认取的版本：当前发布 → 选定版本 → 各方向中最后新建的版本。"""
    st = p.cfg["state"]
    if st.get("current_release"):
        return st["current_release"]
    if st.get("selected_version"):
        return st["selected_version"]
    latest = [vid for d in p.directions() if (vid := p.latest_version_id(d))]
    return max(latest, key=lambda v: (int(v.split("-v")[1]), v)) if latest else None


def ref_text(p: "logo.Project", ref: str, mode: str) -> str:
    """成员某个版本（版本号、发布号或应用图标 icon:001-名称/v002）在某配色下的 SVG 文本；发布取主版。"""
    if ref.startswith("icon:"):
        import icons  # 延迟导入：icons.py 依赖 logo
        return logo.recolor_svg(icons.resolve_ref(p, ref)[1] / "icon.svg", p.mode_map(mode))
    if ref.startswith("motion:"):  # 动态标志取静态画面
        import motions  # 延迟导入：motions.py 依赖 logo
        still = motions.frame_svg(logo.read_utf8(motions.resolve_ref(p, ref)[1] / "motion.svg"), None)
        return logo.recolor_text(still, p.mode_map(mode))
    if logo.RELEASE_RE.fullmatch(ref):
        ldir = p.release_dir(ref) / "layouts"
        if not (ldir / "primary.svg").exists():
            raise logo.LogoError(f"{p.slug} 的 {ref} 缺少 primary.svg")
        return logo.layout_mode_text(p, ldir, "primary", mode)
    return logo.recolor_svg(p.version_dir(ref) / "logo.svg", p.mode_map(mode))


def compare_set(sid: str, with_: list[str] | None, *, explicit_only: bool = False) -> list[tuple["logo.Project", str, str]]:
    """参与对比的 [(项目, 角色, 版本)]：母品牌在前；--with slug=版本 覆盖默认版本。没有版本的成员跳过。"""
    load_series(sid)
    ms = sorted(members(sid), key=lambda x: (x[1] != "master", x[0].slug))
    picks: dict[str, str] = {}
    for item in with_ or []:
        slug, _, ref = item.partition("=")
        if not ref:
            raise logo.LogoError(f"--with 写法为 项目=版本，如 food=A-v003、brand=r2、应用图标 food=icon:001/v002 "
                                 f"或动态标志 food=motion:001/v002，收到：{item}")
        if slug in picks:
            raise logo.LogoError(f"--with 重复指定了 {slug}。每个成员只能选一稿，比较新旧两稿时请分别生成两张对比图。")
        picks[slug] = ref
    unknown = [s for s in picks if s not in {p.slug for p, _ in ms}]
    if unknown:
        raise logo.LogoError(f"不是系列 {sid} 的成员：{', '.join(unknown)}")
    out = []
    for p, role in ms:
        if explicit_only and p.slug not in picks:
            continue
        ref = picks.get(p.slug) or default_ref(p)
        if not ref:
            continue
        if ref.startswith("icon:"):
            import icons  # 延迟导入：icons.py 依赖 logo
            ref = icons.resolve_ref(p, ref)[0]  # 规范写法（icon:001-名称/v002），对比图与可选的评审记录一致
        elif ref.startswith("motion:"):
            import motions  # 延迟导入：motions.py 依赖 logo
            ref = motions.resolve_ref(p, ref)[0]
        elif logo.RELEASE_RE.fullmatch(ref):
            p.release_dir(ref)
        else:
            p.version_dir(ref)  # 校验存在
        out.append((p, role, ref))
    if not out:
        raise logo.LogoError(f"系列 {sid} 还没有可对比的成员版本")
    return out


def rules_lines(sid: str) -> list[str]:
    """series.md 的各行；文件缺失时为空（缺失由 check_series 报错，这里不中断检查与命令）。"""
    md = SERIES_DIR / sid / "series.md"
    if logo.STAGED_CHECK:
        return logo.decode_utf8(logo.staged_bytes(md) or b"", md).splitlines()
    return logo.read_utf8(md).splitlines() if md.exists() else []


def motion_language(sid: str) -> list[str]:
    """series.md 的“动效语言”：模板中的一节，或旧系列在末尾追加的 “## 动效语言”（也接受 ### 小标题）。
    返回 “字段：内容” 各行；没有这一节时为空。"""
    out, inside = [], False
    for line in rules_lines(sid):
        s = line.strip()
        if re.match(r"^#{2,3} ", s):
            inside = s.lstrip("#").strip() == MOTION_SECTION
            continue
        if inside and s and not s.startswith(">"):
            m = RULE_LINE_RE.match(s)
            out.append(f"{m.group(1)}：{m.group(2)}" if m else s.lstrip("- "))
    return out


def motion_language_set(sid: str) -> bool:
    """系列是否约定了共同的动效（有一项不是“暂不规定 / 各自设定”）。"""
    return any(line.split("：", 1)[-1].strip() not in MOTION_UNSET for line in motion_language(sid))


RULE_RECORD = "现行规则（印夏）"
RULE_FIELDS = ("原章节", "原字段", "依据", "当前要求")
DATE_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


def _rule_date(value: str) -> str:
    try:
        if DATE_RE.fullmatch(value) and dt.date.fromisoformat(value) <= dt.date.today():
            return value
    except ValueError:
        pass
    raise logo.LogoError(f"现行规则的日期须为有效的 YYYY-MM-DD，不能晚于今天，收到 {value!r}")


def _rule_sources(lines: list[str], numbers: list[int], start: int, end: int, recorded: str) -> str:
    """行号从 1 起。只引用已有的带日期记录，不从评语推断替代关系或规则内容。"""
    refs = []
    if not numbers or len(set(numbers)) != len(numbers):
        raise logo.LogoError("现行规则须引用已有的记录，行号不能重复")
    for n in numbers:
        if not start < n <= end:
            raise logo.LogoError(f"现行规则的依据须在评审追加区内，且早于本条记录，请核对第 {n} 行")
        source = lines[n - 1]
        date = re.match(r"(?:- |### )(" + DATE_RE.pattern + r")\s+\S", source)
        if re.match(r"^- \*\*用户意见\*\*[:：]\s*\S", source) and n - 2 > start:
            date = re.match(r"### (" + DATE_RE.pattern + r")\s+\S", lines[n - 3])
        if not date or source.endswith(RULE_RECORD) or _rule_date(date[1]) > recorded:
            raise logo.LogoError(f"请在第 {n} 行核对现行规则的来源和日期。可引用带日期的记录或相应的用户意见。")
        refs.append(f"第 {n} 行（{date[1]}）")
    return "、".join(refs)


def _rule_updates(lines: list[str], start: int, targets: list[tuple[str, str]]) -> dict[tuple[str, str], str]:
    """只接受追加区内有专用标题、固定字段和可查日期的记录。同一字段取最后一次明确更新。"""
    updates = {}
    for i in range(start, len(lines)):
        if not lines[i].startswith("### ") or not lines[i].endswith(" " + RULE_RECORD):
            continue
        recorded = _rule_date(lines[i][4:-(len(RULE_RECORD) + 1)])
        values = []
        for j, name in enumerate(RULE_FIELDS, 1):
            prefix = f"- **{name}**："
            if i + j >= len(lines) or not lines[i + j].startswith(prefix) or not (v := lines[i + j][len(prefix):].strip()):
                raise logo.LogoError(f"第 {i + 1} 行的现行规则须按顺序填写{'、'.join(RULE_FIELDS)}")
            values.append(v)
        section, field, sources, text = values
        key = section, field
        if targets.count(key) != 1:
            raise logo.LogoError(f"请核对原章节和原字段。标志评审清单中须恰有一项「{section} · {field}」。")
        numbers = [int(n) for n in re.findall(r"第 ([1-9][0-9]{0,8}) 行", sources)]
        if _rule_sources(lines, numbers, start, i, recorded) != sources:
            raise logo.LogoError(f"第 {i + 1} 行现行规则的依据与原记录不一致，请核对来源行号和日期")
        updates[key] = f"{text}（依据：{sources}）"
    return updates


def _record_lines(lines: list[str], *, for_append: bool = False) -> list[str]:
    """保留原始行号，避免将代码示例或注释中的内容读作用户决定。"""
    out, fence, comment = [], "", False
    for line in lines:
        s = line.strip()
        if fence:
            if re.fullmatch(re.escape(fence[0]) + "{" + str(len(fence)) + ",}", s):
                fence = ""
        elif not comment and (marker := re.match(r"^(`{3,}|~{3,})", s)):
            fence = marker[1]
        else:
            visible = []
            while line:
                prefix, marker, line = line.partition("-->" if comment else "<!--")
                if not comment:
                    visible.append(prefix)
                if marker:
                    comment = not comment
            out.append("".join(visible).rstrip())
            continue
        out.append("")
    if for_append and (fence or comment):
        raise logo.LogoError("series.md 中的代码块或注释尚未结束，请先核实并补齐结束标记，再追加记录。")
    return out


def _checklist(lines: list[str]) -> list[str]:
    lines = _record_lines(lines)
    rules, section = [], ""
    start = len(lines)
    for i, line in enumerate(lines):
        s = line.strip()
        if s.startswith("## "):
            section = s[3:]
            if "追加" in section:
                start = i + 1
                break
            continue
        if not s or s.startswith(("#", ">")) or not section or section in PROCESS_SECTIONS:  # 首个 ## 之前是标题与元数据
            continue
        m = RULE_LINE_RE.match(s)
        rules.append((section, m[1] if m else "", m[2] if m else s))
    updates = _rule_updates(lines, start, [(s, f) for s, f, _ in rules])
    out = []
    for section, field, value in rules:
        value = updates.get((section, field), value)
        # 旧模板保留原名用于定位，展示时与新模板一致。
        if section == "背书组合" and field == "背书写法":
            field = "表示方式"
        section = {"共享的视觉基因": "共同的设计特点", "背书组合": "如何表明与母品牌的关系"}.get(section, section)
        out.append(f"{section} · {field}：{value}" if field else f"{section}：{value}")
    return out


def checklist(sid: str) -> list[str]:
    """原始静态规则及明确登记的更新，供系列评审与交接共用。"""
    try:
        return _checklist(rules_lines(sid))
    except logo.LogoError as e:
        raise logo.LogoError(f"{rules_path(sid)}: {e}") from e


@logo.project_lock()
def cmd_rule(a) -> None:
    """将已确认的调整逐项追加到原记录中，不改写原始规则或历史意见。"""
    load_series(a.id)
    md = SERIES_DIR / a.id / "series.md"
    if not md.is_file():
        raise logo.LogoError(f"缺少系列规则 {rules_path(a.id)}")
    raw = md.read_bytes()
    lines = logo.decode_utf8(raw, md).splitlines()
    visible = _record_lines(lines, for_append=True)
    start = next((i for i, line in enumerate(visible, 1) if line.startswith("## ") and "追加" in line), None)
    if start is None:
        raise logo.LogoError("请先核对 series.md 的评审追加区")
    recorded = logo.today()
    sources = _rule_sources(visible, a.source, start, len(lines), recorded)
    values = [a.section, a.field, sources, a.text]
    for name, value in zip(RULE_FIELDS, values):
        if not value.strip() or value.splitlines() != [value]:
            raise logo.LogoError(f"{name}须写在一行，不能为空")
        if "<!--" in value:
            raise logo.LogoError(f"{name}请使用可直接阅读的文字，不能含 HTML 注释。")
    record = (f"\n\n### {recorded} {RULE_RECORD}\n"
              + "".join(f"- **{k}**：{v.strip()}\n" for k, v in zip(RULE_FIELDS, values)))
    _checklist(logo.decode_utf8(raw + record.encode(), md).splitlines())  # 预览、写入和提交检查共用同一套校验
    if a.preview:
        print(f"将向 {rules_path(a.id)} 追加以下内容，本次未写入。{record}")
        return
    logo.replace_documents({md: (raw, raw + record.encode())})
    print(f"已将「{a.section} · {a.field}」的现行规则追加到 {rules_path(a.id)}。")


def compare_motions(sid: str, items: list, frames: int) -> None:
    """动态标志的系列对比：每个指定了 motion: 的成员一行关键帧，按同一时间轴取样，方便比较节奏；只供参考。"""
    import motions  # 延迟导入：motions.py 依赖 logo
    chosen = [(p, role, ref) for p, role, ref in items if ref.startswith("motion:")]
    texts = [logo.read_utf8(motions.resolve_ref(p, ref)[1] / "motion.svg") for p, _, ref in chosen]
    ends = [motions.frame_times(t, 2)[1:] for t in texts]
    span = max(end for end, _ in ends)
    times = [span * i / (max(frames, 2) - 1) for i in range(max(frames, 2))]
    out = logo.CACHE / "_series" / sid / "compare-motion.png"
    with tempfile.TemporaryDirectory() as td:
        rows = []
        for i, ((p, role, ref), text) in enumerate(zip(chosen, texts)):
            row = Path(td) / f"row-{i}.png"
            motions.keyframe_sheet(p, text, row, len(times), f"{p.slug} {ROLES.get(role, role)} ", times=times)
            rows.append(str(row))
        out.parent.mkdir(parents=True, exist_ok=True)
        logo.run(["magick", *rows, "-background", "#DDDDDD", "-gravity", "west", "-append", str(out)])
    print(f"动态标志对比图：{logo.rel(out)}（每行一个成员，第一格为静态画面，其后按同一时间轴取样）")
    for (p, role, ref), (end, loops) in zip(chosen, ends):
        print(f"  {p.slug}（{ROLES.get(role, role)}，{ref}）：{motions.describe_timeline(end, loops)}")
    if (rest := [p.slug for p, _, ref in items if not ref.startswith("motion:")]):
        print(f"未指定动态标志、不在对比中：{'、'.join(rest)}（用 --with <项目>=motion:<编号> 加入）")
    lang = motion_language(sid)
    if lang and motion_language_set(sid):
        print(f"\n系列动效语言（来自 {rules_path(sid)}），可逐条请用户对照：")
        for i, r in enumerate(lang, 1):
            print(f"  {i}. {r}")
    else:
        print(f"\n系列 {sid} 还没有约定共同的动效语言；需要统一时与用户商定后在 {rules_path(sid)} 末尾追加 “## {MOTION_SECTION}”")
    print("动态标志是标志的延伸，选定不要求系列评审；用户的意见追加到对应版本的 notes.md。")


def _comparison(items: list, rules: list[str]) -> tuple[list[dict[str, str]], dict]:
    """摘要使用真正交给渲染器的内容。32px 是同一份彩色稿，单色可能另有原稿。"""
    artwork = [{mode: ref_text(p, ref, mode) for mode in ("color", "mono")} for p, _, ref in items]
    labels = [[p.slug, role, ref] for p, role, ref in items]
    digest = hashlib.sha256(json.dumps([labels, rules, artwork], ensure_ascii=False).encode()).hexdigest()
    return artwork, {"members": labels, "digest": digest}


@logo.project_lock()
def cmd_compare(a) -> None:
    items = compare_set(a.id, a.with_)
    if any(ref.startswith("motion:") for _, _, ref in items):
        compare_motions(a.id, items, a.frames)
        return
    shown = [f"{p.slug} {ref}" for p, _, ref in items if ref.startswith("icon:")]
    rules = [] if shown else checklist(a.id)
    artwork, snapshot = _comparison(items, rules)
    out = logo.CACHE / "_series" / a.id / "compare.png"
    with tempfile.TemporaryDirectory() as td:
        cells = []
        for row, (mode, size) in enumerate((("color", 300), ("mono", 300), ("color", 32))):
            for i, (p, role, ref) in enumerate(items):
                png = logo.render_text(artwork[i][mode], Path(td) / f"{row}-{i}.png", size)
                if size < 100:  # 小尺寸放大显示，看清像素级效果
                    logo.run(["magick", str(png), "-filter", "point", "-resize", "800%", str(png)])
                cell = Path(td) / f"cell-{row}-{i}.png"
                logo.run(["magick", str(png), "-background", "white", "-gravity", "center", "-extent", "320x320",
                          str(cell)])
                cells += ["-label", f"{p.slug} · {role} · {ref} · {'32px' if size < 100 else mode}", str(cell)]
        out.parent.mkdir(parents=True, exist_ok=True)
        logo.run(["magick", "montage", *logo.label_font_args(), *cells, "-tile", f"{len(items)}x3", "-geometry", "+8+8",
                  "-background", "#DDDDDD", str(out)])
    snapshot["image"] = logo.sha256_file(out)
    logo.write_atomic(out.with_suffix(".json"), json.dumps(snapshot))
    print(f"系列对比图：{logo.rel(out)}")
    print("每列一个成员：" + "、".join(f"{p.slug}（{ROLES.get(role, role)}，{ref}）" for p, role, ref in items))
    print("三行依次为：彩色、单色（看结构是否一致）、32px 放大（看小尺寸下是否还像一家）")
    if shown:
        # 应用图标是标志的延伸，风格可以与系列不同：对比只供参考，不列评审清单、不要求记录
        print(f"\n对比含应用图标（{'、'.join(shown)}）：只供用户参考，选定图标不要求系列评审；"
              "用户的意见可追加到该图标版本的 notes.md。评审标志时请不带 icon: 重新对比")
        return
    if rules:
        print(f"\n评审清单来自 {rules_path(a.id)}。请先核对后续决定，再逐条向用户确认。")
        for i, r in enumerate(rules, 1):
            print(f"  {i}. {r}")
    else:
        print(f"\n未找到标志评审条目，请先向用户核实 {rules_path(a.id)} 中的约定。")
    with_ = " ".join(f"--with {p.slug}={ref}" for p, _, ref in items)
    print("\n请核对图中的稿号。若待评稿与图中不同，请用 --with 指定后重新对比。请把图给用户看。")
    print(f"用户给出结论后，保留下列全部稿号。把结果换成 pass（通过）或 revise（需修改），填入用户意见。\n"
          f"{logo.cli_prefix()} series review {a.id} --result 结果 --note \"用户意见\" {with_}")


def reviews(sid: str) -> list[dict]:
    """series.md 中的评审记录（按出现顺序）：[{date, result, pairs: {(slug, 版本)}}]。"""
    out: list[dict] = []
    in_review = False
    for line in _record_lines(rules_lines(sid)):
        if (m := REVIEW_HEAD_RE.match(line)):
            out.append({"date": m.group(1), "result": m.group(2), "pairs": set()})
            in_review = True
        elif in_review and (m := REVIEW_WITH_RE.match(line)):
            out[-1]["pairs"] |= {tuple(x.split(" ", 1)) for x in m.group(1).split("、") if " " in x}
            in_review = False
        elif line.startswith("#"):
            in_review = False
    return out


def review_passed(sid: str, slug: str, vid: str) -> bool:
    """该成员版本最近一次参与的系列评审结论为“通过”。"""
    hits = [r for r in reviews(sid) if (slug, vid) in r["pairs"]]
    return bool(hits) and hits[-1]["result"] == "通过"


def release_gate(p: "logo.Project", vid: str) -> None:
    """统一型 / 背书型子品牌以版本定稿发布前，须有该版本通过的系列评审（先给用户看对比、听用户结论）。"""
    m = membership(p)
    if not m or m.get("role") != "sub" or load_series(m["id"]).get("architecture") not in INHERITING:
        return
    if not review_passed(m["id"], p.slug, vid):
        raise logo.LogoError(
            f"{p.slug} 是系列 {m['id']} 的子品牌，发布 {vid} 前须先做系列评审。请运行 "
            f"{logo.cli_prefix()} series compare {m['id']} --with {p.slug}={vid}，把图给用户看，"
            "按清单逐条确认，再沿用对比结果中的全部成员和稿号记录结论。")


def _verify_review(a, items: list) -> None:
    """线下评审由用户明确列出稿件。仅有旧记录时，保留无歧义的默认取稿方式。"""
    rules = checklist(a.id)
    if a.offline:
        return
    image = logo.CACHE / "_series" / a.id / "compare.png"
    snapshot = image.with_suffix(".json")
    if image.exists() or snapshot.exists():
        previous = logo.load_cache(snapshot)
        if image.is_file() and previous.get("image") == logo.sha256_file(image):
            _, current = _comparison(items, rules)
            if all(previous.get(k) == v for k, v in current.items()):
                return
        raise logo.LogoError(
            f"无法确认本次评审与最近的对比图一致。请核对成员、稿号、图样和系列规则，再用 "
            f"{logo.cli_prefix()} series compare {a.id} --with 项目=待评稿 重新对比。"
            "若用户已在线下评审，请用 --offline 和 --with 逐一列出实际看过的稿件。")
    explicit = {s.partition("=")[0] for s in a.with_ or []}
    for p, role, ref in items:
        if p.slug in explicit:
            continue
        selected = p.cfg["state"].get("selected_version")
        single_version = sum(len(p.versions_in(d)) for d in p.directions()) == 1
        if logo.RELEASE_RE.fullmatch(ref):
            if (role == "master" or single_version) and (not selected or selected == p.release_root_version(ref)):
                continue
        elif single_version:
            continue
        raise logo.LogoError(f"未找到可核对的对比记录，{p.slug} 有多个可选稿件。请用 --with {p.slug}=稿号 指定用户看过的稿件。")
    print("未找到可核对的对比记录。本次按指定稿件和其余成员的默认稿件记录。")


@logo.project_lock()
def cmd_review(a) -> None:
    if a.offline and not a.with_:
        raise logo.LogoError("线下评审请用 --with 项目=稿号 逐一列出用户实际看过的稿件。")
    items = compare_set(a.id, a.with_, explicit_only=a.offline)
    note = " ".join(a.note.split())  # 合并为一行，保持记录格式固定
    if not note:
        raise logo.LogoError("--note 须写明用户的意见（原话或要点）")
    md = SERIES_DIR / a.id / "series.md"
    if not md.exists():
        raise logo.LogoError(f"缺少系列规则 {rules_path(a.id)}，无法记录评审")
    _record_lines(rules_lines(a.id), for_append=True)
    if "<!--" in note:
        raise logo.LogoError("请用可直接阅读的文字记录用户意见，不能含 HTML 注释。")
    _verify_review(a, items)
    refs = "、".join(f"{p.slug} {ref}" for p, _, ref in items)
    record = (f"\n\n### {logo.today()} 系列评审：{REVIEW_RESULTS[a.result]}\n"
              f"- **对比**：{refs}\n"
              f"- **用户意见**：{note}\n")
    if a.offline:
        record += "- **评审方式**：线下评审\n"
    logo.append_text(md, record)
    print(f"已记录系列评审（{REVIEW_RESULTS[a.result]}）→ {rules_path(a.id)}\n参与评审的稿件：{refs}")
    if a.result == "revise":
        print("结论为需修改：按用户意见出新版本后重新对比与评审")


# ---------------------------------------------------------------------------
# 改版跟进：母品牌出新发布后，逐个子品牌征求用户意见并同步色板
# ---------------------------------------------------------------------------
def palette_diff(sub: "logo.Project", master: "logo.Project") -> tuple[dict, dict]:
    """比较当前色板。返回同名不同值的颜色（子品牌、母品牌）和仅母品牌有的颜色。"""
    mine, theirs = sub.palette, master.palette
    changed = {k: (mine[k], v) for k, v in theirs.items() if k in mine and mine[k] != v}
    added = {k: v for k, v in theirs.items() if k not in mine}
    return changed, added


def diff_text(changed: dict, added: dict) -> str:
    parts = [f"{k} {a}→{b}" for k, (a, b) in changed.items()] + [f"新增 {k} {v}" for k, v in added.items()]
    return "当前可同步的配色差异（子品牌→母品牌）：" + "、".join(parts) if parts else "没有需要同步的颜色"


def sync_advice(changed: dict, added: dict) -> tuple[str, str]:
    """供检查与状态共用的提问建议和 --palette 参数。"""
    if not changed and not added:
        return "请确认图形是否需要调整。", "none"
    special = "".join(f"若只同步名为 {k} 的颜色，写成 --palette '{k},'，保留末尾的逗号。"
                      for k in ("all", "none") if k in changed or k in added)
    return ("请与用户确认哪些颜色要同步，哪些要保留。请另行确认图形是否需要调整。"
            "同步部分颜色时用逗号分隔色名，全部保留用 none。"
            "all 会同步上述全部差异，也可能包括以前保留的颜色。" + special, "色名或选项")


def pending_update(p: "logo.Project") -> tuple[str, "logo.Project", str, str] | None:
    """继承型子品牌是否落后于母品牌：(系列名, 母品牌, 子品牌依据的发布, 母品牌当前发布)；不需要跟进时为 None。"""
    m = membership(p)
    if not m or m.get("role") != "sub":
        return None
    try:
        arch = load_series(m["id"]).get("architecture")
    except logo.LogoError:
        return None
    master = master_of(m["id"])
    if arch not in INHERITING or not master:
        return None
    latest = master.cfg["state"].get("current_release")
    based = m.get("master_release")
    return (m["id"], master, based, latest) if latest and based != latest else None


def palette_users(p: "logo.Project") -> dict[str, set[tuple[str, ...]]]:
    """原稿颜色 → 各用途额外允许的映射模式。空元组表示该处必须直接使用色板色。"""
    import covers

    used: dict[str, set[tuple[str, ...]]] = {}
    modes = tuple(p.cfg.get("color_modes", {}).get("modes", []))

    def collect(svg: Path, allowed=(), *, black_white=False, cover=False, motion=False) -> None:
        if not svg.exists():
            return
        try:
            root = ET.parse(svg).getroot()
        except ET.ParseError as e:
            raise logo.LogoError(f"{logo.rel(svg)} 无法解析用色，未写入配置和系列记录：{e}") from e

        def walk(el: ET.Element, mask=False) -> None:
            if cover and el.get("id") == "guides":
                return
            tag = el.tag.split("}")[-1]
            mask = mask or (motion and tag == "mask")
            values = [v for k, v in el.attrib.items() if k.split("}")[-1] in logo.COLOR_ATTRS]
            values += [v for _, v in logo.STYLE_COLOR_RE.findall(el.get("style", ""))]
            if tag == "style":
                values += [v for _, v in logo.STYLE_COLOR_RE.findall(el.text or "")]
            for value in values:
                color = value.strip().upper()
                if (black_white or mask) and color in ("#000000", "#FFFFFF"):
                    continue
                if logo.HEX6_RE.fullmatch(color):
                    used.setdefault(color, set()).add(allowed)
            for child in el:
                walk(child, mask)

        walk(root)

    for d in p.directions():
        for v in p.versions_in(d):
            collect(v / "logo.svg")
    for rd in p.releases():
        for svg in (rd / "layouts").glob("*.svg"):
            m = re.fullmatch(r"(.+)\.([a-z]+)", svg.stem)
            if m and m[2] != "color":
                collect(svg, (m[2],), black_white=True)
            else:
                collect(svg)
    for kind in ("icons", "motions", "taglines"):
        for svg in (p.dir / kind).glob("*/v[0-9][0-9][0-9]/*.svg"):  # 含 small.svg、tagline.dark.svg
            collect(svg, modes if kind == "icons" else (), black_white=kind == "icons", motion=kind == "motions")
    if cdirs := covers.project_covers(p):
        ratios = covers.readme_ratios()
        for cdir in cdirs:
            for svg in cdir.glob("*.svg"):
                if covers.design_ratio(svg)[0] in ratios:
                    collect(svg, modes, cover=True)
    return used


def toml_set(text: str, table: str, key: str, literal: str) -> str:
    """在 TOML 文本的 [table] 中设置 key（已有则替换该行，否则加到表末尾；表不存在则新建），保留其余内容与注释。"""
    m = re.search(rf"^[ \t]*\[[ \t]*{re.escape(table)}[ \t]*\][ \t]*(?:#.*)?$", text, re.M)
    line = f"{key} = {literal}"
    if not m:
        return text.rstrip("\n") + f"\n\n[{table}]\n{line}\n"
    start = m.end()
    nxt = re.search(r"^[ \t]*\[", text[start:], re.M)
    end = start + nxt.start() if nxt else len(text)
    section = text[start:end]
    pat = re.compile(rf"^[ \t]*{re.escape(key)}[ \t]*=.*$", re.M)
    if pat.search(section):
        section = pat.sub(lambda _: line, section, count=1)
    else:
        body = section.rstrip("\n")
        section = body + "\n" + line + "\n" + ("\n" if nxt else "")
    return text[:start] + section + text[end:]


def sync_palette(p: "logo.Project", text: str, keys: list[str], changed: dict, based: str) -> tuple[str, dict]:
    """母品牌选中的颜色已全部写到内存，按最终色名和实际生效的映射保护旧稿。"""
    def conflict(reason: str) -> logo.LogoError:
        return logo.LogoError(f"同步后的 {logo.rel(p.toml_path)} {reason}，未写入配置和系列记录")

    def parse(candidate: str) -> dict:
        try:
            return tomllib.loads(candidate)
        except tomllib.TOMLDecodeError as e:
            raise conflict(f"格式无效（{e}）") from e

    cfg = parse(text)
    if not keys:
        return text, {}
    modes = set(cfg.get("color_modes", {}).get("modes", [])) | {"color"}
    original = p.cfg
    before = {mode: logo.palette_mode_map(original, mode) for mode in modes}
    after = {mode: logo.palette_mode_map(cfg, mode) for mode in modes}
    palette = {k: v.upper() for k, v in cfg["palette"].items()}
    selected = {palette[name] for name in keys}
    for k, color in palette.items():
        if color in selected:
            # 同一 HEX 最终只能有一种映射，不能让后出现的名称静默覆盖前面的配色。
            single = {**cfg, "palette": {k: color}}
            if any(logo.palette_mode_map(single, mode)[color] != after[mode][color] for mode in modes):
                raise conflict(f"{k} 与其他色名共用 {color}，配色映射冲突")

    if not any(k in changed for k in keys):
        return text, {}
    used = palette_users(p)

    def missing(maps):
        return {(color, allowed) for color, groups in used.items() for allowed in groups
                if color not in maps["color"] and not any(color in maps.get(mode, {}).values() for mode in allowed)}

    # 仅保护本次跟进前合法的用色。手工版式只能借用相应模式，图标和展示卡可借用全部模式。
    previous = missing(before)
    lost = missing(after) - previous
    retained = set(after["color"])
    occupied = set(palette)
    for table in cfg.get("color_modes", {}).values():
        if isinstance(table, dict):
            occupied.update(table)
    preserved = {}
    for k in keys:
        if k not in changed:
            continue
        old = changed[k][0]
        if old in retained:
            continue
        if old not in used and not any(before.get(mode, {}).get(old) == color
                                       for color, allowed in lost for mode in allowed):
            continue
        legacy, n = f"{k}_{based}", 2
        while legacy in occupied:
            legacy, n = f"{k}_{based}_{n}", n + 1
        occupied.add(legacy)
        retained.add(old)
        preserved[k] = legacy
        text = toml_set(text, "palette", legacy, toml_value(old))
        for mode, table in original.get("color_modes", {}).items():
            if isinstance(table, dict) and k in table:
                value = before.get(mode, {}).get(old, table[k])
                text = toml_set(text, f"color_modes.{mode}", legacy, toml_value(value))
    final = parse(text)
    effective = {mode: logo.palette_mode_map(final, mode) for mode in modes}
    for color in sorted(used.keys() & before["color"].keys()):
        if any(before[mode][color] != effective[mode].get(color) for mode in modes):
            raise conflict(f"无法保留已有设计使用的 {color} 的原配色映射")
    lost = missing(effective) - previous
    if lost:
        raise conflict("无法保留已有设计的用色 " + "、".join(sorted({color for color, _ in lost})))
    return text, preserved


def cmd_sync(a) -> None:
    p = logo.Project(a.slug)
    m = membership(p)
    if not m or m.get("role") != "sub":
        raise logo.LogoError(f"{p.slug} 不是系列子品牌")
    if load_series(m["id"]).get("architecture") not in INHERITING:
        raise logo.LogoError("独立型系列的子品牌不继承母品牌，无需跟进")
    master = master_of(m["id"])
    latest = master.cfg["state"].get("current_release") if master else None
    if not latest:
        raise logo.LogoError(f"系列 {m['id']} 的母品牌还没有发布")
    note = " ".join(a.note.split())
    if not note:
        raise logo.LogoError("--note 须写明用户的决定（跟随哪些颜色、是否需要改版）")
    changed, added = palette_diff(p, master)
    offered = {**{k: v[1] for k, v in changed.items()}, **added}
    if m.get("master_release") == latest and not offered:
        print(f"{p.slug} 已跟进母品牌 {master.slug} {latest}，目前无需同步颜色")
        return
    if a.palette == "all":
        keys = list(offered)
    elif a.palette == "none":
        keys = []
    else:
        keys = list(dict.fromkeys(k.strip() for k in a.palette.split(",") if k.strip()))
        if not keys:
            raise logo.LogoError("请写明要同步的色名，保留原色用 --palette none")
        bad = [k for k in keys if k not in offered]
        if bad:
            raise logo.LogoError(f"以下颜色不在当前可同步的范围内：{', '.join(bad)}（可选：{', '.join(offered) or '无'}）")
    md = SERIES_DIR / m["id"] / "series.md"
    if not md.is_file():
        raise logo.LogoError(f"缺少系列规则 {rules_path(m['id'])}，无法记录跟进，未写入配置")
    history = md.read_bytes()
    _record_lines(logo.decode_utf8(history, md).splitlines(), for_append=True)
    if "<!--" in note:
        raise logo.LogoError("请用可直接阅读的文字记录用户意见，不能含 HTML 注释。")
    original = p.toml_path.read_bytes()
    text = logo.decode_utf8(original, p.toml_path).replace("\r\n", "\n").replace("\r", "\n")
    master_modes = master.cfg.get("color_modes", {})
    copied = set()
    based = m.get("master_release") or "旧版"
    for k in keys:
        text = toml_set(text, "palette", k, toml_value(offered[k]))
        for mode, table in master_modes.items():
            if isinstance(table, dict) and k in table:
                text = toml_set(text, f"color_modes.{mode}", k, toml_value(table[k]))
                copied.add((mode, k))
    text = toml_set(text, "series", "master_release",
                    toml_value(latest) + "  # 继承母品牌色板与起稿所依据的发布")
    text, preserved = sync_palette(p, text, keys, changed, based)
    report = []
    for k in keys:
        item = f"{k} {changed[k][0]}→{offered[k]}" if k in changed else f"新增 {k} {offered[k]}"
        if k in preserved:
            item += f"（旧值仍被已有设计使用，保留为 {preserved[k]}）"
        report.append(item)
    # 母品牌可能在提交前再次改色。将本次写入的显式映射与色值记在同一行，不约束子品牌自有映射。
    names = [*keys, *preserved.values()]
    mappings = [f"{mode}.{name} {str(table[name]).upper()}"
                for mode, table in tomllib.loads(text).get("color_modes", {}).items() if isinstance(table, dict)
                for name in names if name in table and ((mode, name) in copied or name in preserved.values())]
    summary = "、".join(report) or "不改"
    if mappings:
        summary += "；配色映射：" + "、".join(mappings)
    skipped = [k for k in offered if k not in keys]
    if skipped:
        summary += "；未跟随：" + "、".join(skipped)
    sync_values(summary)  # 写入前确认生成的记录可以完整读取
    record = (f"\n\n### {logo.today()} 改版跟进：{p.slug} {based} → {master.slug} {latest}\n"
              f"- **色板**：{summary}\n"
              f"- **用户意见**：{note}\n")
    logo.replace_documents({p.toml_path: (original, text.encode()), md: (history, history + record.encode())})
    print(f"{p.slug} 已跟进母品牌 {master.slug} {latest}：" + ("；".join(report) or "色板不改"))
    if skipped:
        print(f"未跟随：{'、'.join(skipped)}")
    print(f"如用户决定调整图形，请出新稿后运行 {logo.cli_prefix()} series compare {m['id']} --with {p.slug}=新稿号，再请用户评审。")


# ---------------------------------------------------------------------------
# 检查与看板
# ---------------------------------------------------------------------------
def sync_values(summary: str) -> dict[str, str]:
    """读取一次跟进明确写入的色名与“模式.色名”。兼容未记录配色映射的旧格式。"""
    colors, sep, mappings = summary.partition("；未跟随：")[0].partition("；配色映射：")
    if colors == "不改" and not sep:
        return {}
    values = {}

    def add(key: str, color: str) -> None:
        if key in values:
            raise logo.LogoError(f"跟进记录中重复的色名或配色映射 {key}")
        values[key] = color.upper()

    for item in colors.split("、"):
        added = re.fullmatch(r"新增 ([\w-]+) (#[0-9A-Fa-f]{6})", item)
        changed = re.fullmatch(r"([\w-]+) (#[0-9A-Fa-f]{6})→(#[0-9A-Fa-f]{6})"
                               r"(?:（旧值仍被已有设计使用，保留为 ([\w-]+)）)?", item)
        if added:
            name, color = added.groups()
        elif changed:
            name, old, color, legacy = changed.groups()
            if legacy:
                add(legacy, old)
        else:
            raise logo.LogoError(f"无法识别跟进的色板记录 {item!r}")
        add(name, color)
    if sep:
        for item in mappings.split("、"):
            match = re.fullmatch(r"([\w-]+)\.([\w-]+) (#[0-9A-Fa-f]{6})", item)
            if not match or match[2] not in values:
                raise logo.LogoError(f"无法识别跟进的配色映射 {item!r}")
            add(f"{match[1]}.{match[2]}", match[3])
    return values


def check_sync_records(sid: str, master: str | None, children: dict[str, str], errors: list[str]) -> None:
    """只核对此次追加的跟进。首次加入系列可以直接登记依据，随后按各子品牌分别追溯。"""
    staged = logo.STAGED_CHECK
    md = SERIES_DIR / sid / "series.md"
    data = logo.staged_bytes(md) if staged else md.read_bytes() if md.is_file() else None
    prior = logo.head_bytes(md) or b""
    if data is None or not data.startswith(prior):
        return  # 缺文件、改写历史另有检查
    based = {}
    for slug in children:
        raw = logo.head_bytes(logo.PROJECTS / slug / "project.toml")
        try:
            old = tomllib.loads((raw or b"").decode()).get("series")
        except (UnicodeError, tomllib.TOMLDecodeError):
            continue  # 允许修复旧配置
        if isinstance(old, dict) and old.get("id") == sid and old.get("role") == "sub" and old.get("master_release"):
            based[slug] = old["master_release"]

    lines = logo.decode_utf8(data[len(prior):], md).splitlines()
    where = logo.rel(md)
    # 同一次提交可多次跟进，各子品牌的每个色名和映射分别以最后一次写入为准。
    expected: dict[str, dict[str, str]] = {}
    for i, line in enumerate(lines):
        if not re.match(r"### \d{4}-\d\d-\d\d 改版跟进", line):
            continue
        if not master or not children:
            errors.append(f"{where}: 跟进记录缺少对应的母品牌或子品牌，请一起提交成员的 project.toml：{line}")
            continue
        match = re.fullmatch(r"### \d{4}-\d\d-\d\d 改版跟进：(\S+) (r\d+|旧版) → (\S+) (r\d+)", line)
        if not match or match[1] not in children or match[3] != master:
            errors.append(f"{where}: 跟进记录须写明本系列的子品牌、母品牌 {master} 与前后发布：{line}")
            continue
        slug, source, _, target = match.groups()
        if slug in based and source != based[slug]:
            errors.append(f"{where}: {slug} 的跟进记录从 {source} 开始，与此前依据 {based[slug]} 不一致")
        for rid in (source, target):
            if rid != "旧版" and not logo.present(logo.PROJECTS / master / "releases" / rid / "release.md", staged):
                errors.append(f"{where}: {slug} 跟进的母品牌 {master} 发布 {rid} 不存在或未暂存")
        if (i + 2 >= len(lines) or not (palette := re.fullmatch(r"- \*\*色板\*\*[:：]\s*(\S.*)", lines[i + 1]))
                or not re.fullmatch(r"- \*\*用户意见\*\*[:：]\s*\S.*", lines[i + 2])):
            errors.append(f"{where}: {slug} 跟进 {target} 须记录色板和用户意见")
        else:
            try:
                expected.setdefault(slug, {}).update(sync_values(palette[1].strip()))
            except logo.LogoError as e:
                errors.append(f"{where}: {slug} 跟进 {target}，{e}")
        based[slug] = target
    for slug, rid in based.items():
        if rid != children[slug]:
            errors.append(f"{where}: {slug}/project.toml 依据 {master} {children[slug]}，与跟进记录的 {rid} 不一致；"
                          "请将 series sync 追加的用户意见与项目配置一起提交")
    for slug, values in expected.items():
        cfg = logo.Project(slug).cfg
        missing = []
        for key, color in values.items():
            mode, _, name = key.rpartition(".")
            table = cfg.get("color_modes", {}).get(mode) if mode else cfg.get("palette")
            if not isinstance(table, dict) or str(table.get(name)).upper() != color:
                missing.append(f"{key} {color}")
        if missing:
            errors.append(f"{where}: {slug}/project.toml 与跟进记录的色板或配色映射不一致（{'、'.join(missing)}）；"
                          "请将 series sync 更新的项目配置和跟进记录一起提交")


def check_series(errors: list[str], warnings: list[str]) -> None:
    """系列记录与成员关系：系列须有效、角色合法、一个系列最多一个母品牌、继承型子品牌须有母品牌及其发布。"""
    valid: dict[str, dict] = {}
    staged = logo.STAGED_CHECK  # 提交检查以暂存区为准：未暂存的系列不在提交中，引用它的成员会被报出
    for d in logo.project_subdirs(SERIES_DIR):
        where = logo.rel(d)
        if not logo.SLUG_RE.fullmatch(d.name):
            errors.append(f"{where}: 系列名只能使用小写英文、数字和短横线")
            continue
        try:
            s = logo.load_toml(d / "series.toml").get("series", {})
        except logo.LogoError as e:
            errors.append(f"{where}: {e}")
            continue
        if s.get("id") != d.name:
            errors.append(f"{where}/series.toml: id 须与目录名 {d.name} 一致")
        if s.get("architecture") not in ARCHITECTURES:
            errors.append(f"{where}/series.toml: architecture 须为 {' / '.join(ARCHITECTURES)}")
        if not s.get("name"):
            errors.append(f"{where}/series.toml: 缺少 name")
        if not logo.present(d / "series.md", staged):
            errors.append(f"{where}: 缺少系列规则 series.md" + ("（未暂存）" if staged else ""))
        else:
            try:
                checklist(d.name)
            except logo.LogoError as e:
                errors.append(str(e))
        if (ref := s and logo.load_toml(d / "series.toml").get("covers", {}).get("skeleton")):
            if (problem := skeleton_problem(d.name, ref)):
                errors.append(f"{where}/series.toml: {problem}（重新用 {logo.cli_prefix()} series skeleton 登记）")
        valid[d.name] = s
    masters: dict[str, list[str]] = {}
    children: dict[str, dict[str, str]] = {}
    for p in logo.all_projects():
        m = membership(p)
        if not m:
            continue
        r = logo.rel(p.toml_path)
        sid, role = m.get("id"), m.get("role")
        if sid not in valid:
            errors.append(f"{r}: [series] 所属系列 {sid!r} 不存在（_series/{sid}/）")
            continue
        if role not in ROLES:
            errors.append(f"{r}: [series] role 须为 {' / '.join(ROLES)}")
            continue
        if role == "master":
            masters.setdefault(sid, []).append(p.slug)
    for sid, slugs in masters.items():
        if len(slugs) > 1:
            errors.append(f"系列 {sid} 有多个母品牌：{', '.join(slugs)}（一个系列只能有一个母品牌）")
    for p in logo.all_projects():
        m = membership(p)
        if not m or m.get("id") not in valid or m.get("role") != "sub":
            continue
        if valid[m["id"]].get("architecture") not in INHERITING:
            continue
        r = logo.rel(p.toml_path)
        slugs = masters.get(m["id"], [])
        if not slugs:
            errors.append(f"{r}: 子品牌所属的{ARCHITECTURES[valid[m['id']]['architecture']]}系列 {m['id']} 没有母品牌")
            continue
        rid = m.get("master_release")
        children.setdefault(m["id"], {})[p.slug] = rid
        try:
            logo.Project(slugs[0]).release_dir(rid or "")
        except logo.LogoError:
            errors.append(f"{r}: [series] master_release {rid!r} 不是母品牌 {slugs[0]} 的发布")
        cur = p.cfg["state"].get("current_release")
        try:
            root = p.release_root_version(cur) if cur else None
        except logo.LogoError:
            root = None  # 追溯链问题由 check_project 报告
        if root and not review_passed(m["id"], p.slug, root):
            warnings.append(f"{logo.rel(p.dir)}: 当前发布 {cur}（{root}）没有通过的系列评审记录；"
                            f"可运行 {logo.cli_prefix()} series compare {m['id']} --with {p.slug}={root} 后与用户补做评审")
        if (up := pending_update(p)):
            _, master, based, latest = up
            changed, added = palette_diff(p, master)
            advice, palette = sync_advice(changed, added)
            warnings.append(f"{logo.rel(p.dir)}: 母品牌 {master.slug} 已发布 {latest}（子品牌依据 {based}），"
                            f"{diff_text(changed, added)}。{advice}确认后用 {logo.cli_prefix()} series sync {p.slug} "
                            f"--palette {palette} --note \"用户的决定\"")
    # 首个成员的配置也可能漏交，不能靠本次提交中已经存在子品牌才发现跟进记录。
    for sid, info in valid.items():
        if info.get("architecture") in INHERITING:
            check_sync_records(sid, next(iter(masters.get(sid, [])), None), children.get(sid, {}), errors)


def index_groups() -> list[tuple[str, str, list[tuple["logo.Project", str, str]]]]:
    """看板分组：[(系列标题, 类型说明, [(项目, 角色名, 母品牌发布)])]，母品牌在前；子品牌落后于母品牌当前发布时标出最新。"""
    out = []
    for sid, s in all_series().items():
        ms = sorted(members(sid), key=lambda x: (x[1] != "master", x[0].slug))
        master = next((p for p, role in ms if role == "master"), None)
        latest = master.cfg["state"].get("current_release") if master else None
        rows = []
        for p, role in ms:
            based = (membership(p) or {}).get("master_release") or ""
            shown = "—" if not based else based if based == latest else f"{based}（最新 {latest or '—'}）"
            rows.append((p, ROLES.get(role, role), shown))
        title = f"系列：{s.get('name', sid)}（{sid}，{ARCHITECTURES.get(s.get('architecture'), '?')}）"
        out.append((title, ARCHITECTURE_NOTES.get(s.get("architecture"), ""), rows))
    return out


# ---------------------------------------------------------------------------
# 命令
# ---------------------------------------------------------------------------
def cmd_list(a) -> None:
    found = all_series()
    if not found:
        print(f"还没有系列（{logo.cli_prefix()} series new <系列名> --name 名称 --architecture unified|endorsed|independent）")
        return
    for sid, s in found.items():
        print(f"{sid}  {s.get('name', '')}  [{ARCHITECTURES.get(s.get('architecture'), '?')}]  规则：{rules_path(sid)}"
              + (f"  封面骨架：{sk}" if (sk := skeleton_of(sid)) else ""))
        ms = members(sid)
        for p, role in sorted(ms, key=lambda x: (x[1] != "master", x[0].slug)):
            extra = f"（基于母品牌 {membership(p).get('master_release')}）" if membership(p).get("master_release") else ""
            print(f"  {ROLES.get(role, role)}  {p.slug}  {p.cfg['project'].get('name', '')}{extra}")
        if not ms:
            print("  （还没有成员）")


def cmd_new(a) -> None:
    import repositories
    if repositories.kind(logo.PROJECTS) == "single":
        raise logo.LogoError("single 仓库只管理独立品牌；系列请放在 workspace 仓库")
    if not logo.projects_repo_ready():
        raise logo.LogoError(logo.missing_repo_hint())
    if not logo.SLUG_RE.fullmatch(a.id):
        raise logo.LogoError("系列名只能使用小写英文、数字和短横线，例如 pets")
    if a.architecture not in ARCHITECTURES:
        raise logo.LogoError(f"--architecture 须为 {' / '.join(ARCHITECTURES)}")
    d = SERIES_DIR / a.id
    if d.exists():
        raise logo.LogoError(f"系列已存在：{logo.rel(d)}")
    name = a.name or a.id
    logo.write_new(d / "series.toml", (
        "# 系列元数据，由 ./logo series 命令维护，请勿手改；成员以各项目 project.toml 的 [series] 为准\n"
        f"[series]\nid = {toml_value(a.id)}\nname = {toml_value(name)}\n"
        f"architecture = {toml_value(a.architecture)}\ncreated = {toml_value(logo.today())}\n"))
    logo.write_new(d / "series.md", logo.render_template(f"series-{a.architecture}.md", id=a.id, name=name,
                                                         date=logo.today()))
    print(f"已创建系列：{logo.rel(d)}（{ARCHITECTURES[a.architecture]}）")
    print(f"下一步：按需求访谈填写 {rules_path(a.id)}，再用 {logo.cli_prefix()} new <slug> --series {a.id} --role master 创建母品牌")


def cmd_skeleton(a) -> None:
    """登记系列封面骨架：系列成员的一张通过检查的封面；成员立项时可套用（cover new --from-skeleton）。"""
    import covers  # 延迟导入：covers.py 依赖 logo
    load_series(a.id)
    p = logo.Project(a.slug)
    if (membership(p) or {}).get("id") != a.id:
        raise logo.LogoError(f"{p.slug} 不是系列 {a.id} 的成员，不能作为系列封面骨架")
    cdir = covers.cover_dir(p, a.cover)
    errors: list[str] = []
    covers.check_cover(p, cdir, errors, [])
    if errors:
        raise logo.LogoError("骨架封面未通过检查：\n  " + "\n  ".join(errors))
    note = " ".join(a.note.split())
    if not note:
        raise logo.LogoError("--note 须写明用户的意见（为什么以这张为骨架）")
    ref = f"{p.slug}/{cdir.name}"
    path = SERIES_DIR / a.id / "series.toml"
    path.write_text(toml_set(logo.read_utf8(path), "covers", "skeleton", toml_value(ref)), encoding="utf-8")
    ratios = "、".join(s.stem for s in sorted(cdir.glob("*.svg")))
    md = SERIES_DIR / a.id / "series.md"
    if md.exists():
        logo.append_text(md, (
            f"\n\n### {logo.today()} 封面骨架：{ref}\n- **画幅**：{ratios}\n- **用户意见**：{note}\n"))
    print(f"已登记系列 {a.id} 的封面骨架：{ref}（画幅：{ratios}）")
    print(f"成员立项封面时须先问用户是否套用：{logo.cli_prefix()} cover new <项目> <名称> --platforms … --from-skeleton | --no-skeleton")


def cmd_add(a) -> None:
    """已有项目加入系列（新项目请用 ./logo new --series）。只登记关系，不改动已有的色板与设计。"""
    import repositories
    if repositories.kind(logo.PROJECTS) == "single":
        raise logo.LogoError("single 仓库只管理独立品牌；系列请放在 workspace 仓库")
    p = logo.Project(a.slug)
    if membership(p):
        raise logo.LogoError(f"{p.slug} 已属于系列 {membership(p).get('id')}")
    master = check_join(a.id, a.role, p.slug)
    rid = master.cfg["state"]["current_release"] if master else None
    text = logo.read_utf8(p.toml_path)
    p.toml_path.write_text(text.rstrip("\n") + "\n\n" + series_section(a.id, a.role, rid), encoding="utf-8")
    kind, rules = describe(a.id, a.role)
    brief = p.dir / "brief.md"
    if brief.exists():  # brief 可随时修改：更新“项目类型与架构”两行（老项目没有这两行时跳过）
        b = logo.read_utf8(brief)
        b = re.sub(r"^- \*\*项目类型\*\*[:：].*$", f"- **项目类型**：{kind}", b, count=1, flags=re.M)
        b = re.sub(r"^- \*\*系列规则\*\*[:：].*$", f"- **系列规则**：{rules}", b, count=1, flags=re.M)
        brief.write_text(b, encoding="utf-8")
    print(f"{p.slug} 已加入系列 {a.id}（{ROLES[a.role]}）")
    if master:
        print(f"已有项目的色板不会自动替换；请按 {rules_path(a.id)} 复核与母品牌 {master.slug}（{rid}）的一致性")


def register(sub) -> None:
    s = sub.add_parser("series", help="品牌系列：创建系列、项目加入系列、查看系列与成员")
    ss = s.add_subparsers(dest="series_cmd", metavar="<系列命令>")
    s.set_defaults(fn=cmd_list)
    c = ss.add_parser("list", help="列出系列、架构与成员（默认）")
    c.set_defaults(fn=cmd_list)
    c = ss.add_parser("new", help="创建系列：series.toml 与按架构生成的系列规则 series.md")
    c.add_argument("id", help="系列名（小写英文/数字/短横线），如 pets")
    c.add_argument("--name", help="系列显示名称，可用中文")
    c.add_argument("--architecture", required=True, choices=list(ARCHITECTURES),
                   help="unified 统一型（沿用母品牌标志） / endorsed 背书型（各有标志，并表明与母品牌的关系） / "
                        "independent 独立型（只分组管理）")
    c.set_defaults(fn=cmd_new)
    c = ss.add_parser("rule", help="依据已有的用户决定，追加一项现行标志规则")
    c.add_argument("id", help="系列名")
    c.add_argument("--section", required=True, help="series.md 追加区之前的原章节名")
    c.add_argument("--field", required=True, help="原章节中的字段名")
    c.add_argument("--source", required=True, type=int, action="append", metavar="行号",
                   help="series.md 追加区已有决定的行号，从 1 开始。依据有多条时可重复指定")
    c.add_argument("--text", required=True, help="用户已确认的完整要求，将替代原字段用于评审和交接")
    c.add_argument("--preview", action="store_true", help="核对来源并预览将追加的记录，不写入")
    c.set_defaults(fn=cmd_rule)
    c = ss.add_parser("compare", help="系列对比图（彩色/单色/小尺寸）与评审清单")
    c.add_argument("id", help="系列名")
    c.add_argument("--with", dest="with_", action="append", metavar="项目=版本",
                   help="定稿评审时指定待评稿，如 food=A-v003。未指定时依次取当前发布、选定版本、最新版本。每个成员限一稿。"
                        "应用图标写 food=icon:001，动态标志写 food=motion:001（改为逐帧对比节奏）")
    c.add_argument("--frames", type=int, default=6, help="动态标志对比时每行的关键帧数量（默认 6）")
    c.set_defaults(fn=cmd_compare)
    c = ss.add_parser("review", help="记录系列评审结论（用户的意见），追加到 series.md")
    c.add_argument("id", help="系列名")
    c.add_argument("--result", required=True, choices=list(REVIEW_RESULTS), help="pass 通过 / revise 需修改")
    c.add_argument("--note", required=True, help="用户的意见（原话或要点）")
    c.add_argument("--with", dest="with_", action="append", metavar="项目=版本",
                   help="沿用对比结果列出的全部成员和稿号，每个成员限一稿")
    c.add_argument("--offline", action="store_true", help="记录线下评审。用 --with 逐一列出用户看过的稿件，不补入其他成员")
    c.set_defaults(fn=cmd_review)
    c = ss.add_parser("sync", help="子品牌跟进母品牌新发布：按用户决定同步色板并记录到 series.md")
    c.add_argument("slug", help="子品牌项目")
    c.add_argument("--palette", required=True,
                   help="all 同步当前所有同名不同值的颜色，并补入仅母品牌有的颜色，包括以往决定保留的差异。"
                        "只同步其中几种时，用逗号分隔色名。单选名为 all 或 none 的颜色，写 'all,' 或 'none,'。"
                        "所选颜色的配色设置也会同步。none 只记录已核对的母品牌发布，不改颜色。")
    c.add_argument("--note", required=True, help="用户的决定（原话或要点）")
    c.set_defaults(fn=cmd_sync)
    c = ss.add_parser("skeleton", help="登记系列封面骨架：成员立项封面时可套用")
    c.add_argument("id", help="系列名")
    c.add_argument("--from", dest="slug", required=True, help="提供骨架的成员项目")
    c.add_argument("cover", help="该项目的封面编号，如 001")
    c.add_argument("--note", required=True, help="用户的意见（为什么以这张为骨架）")
    c.set_defaults(fn=cmd_skeleton)
    c = ss.add_parser("add", help="已有项目加入系列（新项目用 ./logo new --series）")
    c.add_argument("id", help="系列名")
    c.add_argument("slug", help="项目短名")
    c.add_argument("--role", required=True, choices=list(ROLES),
                   help="master 母品牌（每个系列最多一个） / sub 子品牌（可有多个）")
    c.set_defaults(fn=cmd_add)
