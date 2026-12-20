"""应用图标模块：App 图标、网站图标、社交头像等由标志派生、在显示与表达上不同于标志的图标。

图标在 <设计仓库>/<slug>/icons/NNN-名称/：icon.toml（用途、依据的标志发布、选定版本，由命令维护）、
icon.md（与标志的关系，只追加）与各版本 vNNN/{icon.svg, small.svg（可选）, notes.md}（提交后冻结 / 只追加）。
导出时每个用途优先用选定的图标；没有时沿用旧发布中冻结的 app-icon.svg / avatar.svg，再没有就按标志自动排版。
"""
from __future__ import annotations

import copy
import json
import re
import shutil
import struct
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

import logo

USES = {"app": "App 图标", "favicon": "网站图标", "avatar": "社交头像"}
TARGET_USES = {"favicon": ("favicon", "app"), "ios": ("app",), "android": ("app",), "avatar": ("avatar",)}
LEGACY_LAYOUTS = {"app": "app-icon", "avatar": "avatar"}  # 旧发布中的手工覆盖文件（已冻结的照常使用）
ADOPT_USES = {"app-icon": "app", "avatar": "avatar"}
ICON_DIR_RE = re.compile(r"^\d{3}-[a-z0-9-]+$")
VERSION_RE = re.compile(r"^v\d{3}$")
ICON_REF_RE = re.compile(r"^icon:(\d{3}(?:-[a-z0-9-]+)?)(?:/(v\d{3}))?$")
FOLLOW_RESULTS = {"follow": "跟进", "keep": "不跟进"}
LAYER_IDS = ("background", "foreground")  # Android 自适应图标的背景层与前景层分组
IOS_CORNER = 0.2237  # iOS 图标圆角半径与边长之比（预览用）


# ---------------------------------------------------------------------------
# 读取
# ---------------------------------------------------------------------------
def project_icons(p: "logo.Project") -> list[Path]:
    return p.asset_groups("icon", ICON_DIR_RE)


def icon_dir(p: "logo.Project", ref: str) -> Path:
    """把 001 / 001-app 解析为图标目录。"""
    hits = [c for c in project_icons(p) if c.name == ref or c.name.split("-", 1)[0] == ref]
    if len(hits) != 1:
        raise logo.LogoError(f"图标不存在：{ref}（{logo.cli_prefix()} icon list {p.slug} 查看）")
    return hits[0]


def icon_cfg(idir: Path) -> dict:
    return logo.asset_config(idir, "icon")


def write_icon_cfg(idir: Path, cfg: dict) -> None:
    """icon.toml 由命令维护（结构固定），整体重写。"""
    c, st = cfg["icon"], cfg["state"]
    q = lambda v: json.dumps(v, ensure_ascii=False)  # noqa: E731  TOML 基本字符串与 JSON 转义兼容
    (idir / "icon.toml").write_text(
        "# 应用图标元数据（唯一事实来源），由 ./logo icon 命令维护，请勿手改\n"
        f'[icon]\nname = {q(c["name"])}\ntitle = {q(c["title"])}\ncreated = {q(c["created"])}\n'
        f'uses = [{", ".join(q(u) for u in c["uses"])}]\n\n'
        f'[state]\nrelease = {q(st["release"])}\nselected = {q(st.get("selected", ""))}\n'
        f'pending = {q(st.get("pending", ""))}\nupdated = {q(logo.today())}\n', encoding="utf-8")


def versions(idir: Path) -> list[Path]:
    return logo.project_subdirs(idir, VERSION_RE)


def version_dir(idir: Path, vid: str) -> Path:
    v = idir / vid
    if not VERSION_RE.match(vid) or not v.is_dir():
        raise logo.LogoError(f"图标版本不存在：{idir.name}/{vid}")
    return v


def version_release(vdir: Path) -> str:
    return logo.asset_version_release(vdir)


def parse_uses(spec: str) -> list[str]:
    uses = [u.strip() for u in spec.split(",") if u.strip()]
    bad = [u for u in uses if u not in USES]
    if bad or not uses:
        raise logo.LogoError(f"用途须为 {', '.join(USES)} 中的一个或多个，用逗号分隔；收到：{spec}")
    return [u for u in USES if u in uses]


def selected_icons(p: "logo.Project", use: str | None = None, read=None) -> list[tuple[Path, Path]]:
    """仅核对所需用途的图稿；读取失败或归属不明时不能擅自改用自动排版。"""
    chosen, owners = [], {}
    for idir in project_icons(p):
        cfg = logo.asset_config(idir, "icon", read, use=use)
        uses = cfg["icon"].get("uses")
        if not isinstance(uses, list) or not uses or any(not isinstance(u, str) or u not in USES for u in uses):
            raise logo.LogoError(f"{logo.rel(idir / 'icon.toml')} 的用途无效")
        if use is not None and use not in uses:
            continue
        if vdir := logo.selected_asset(idir, "icon", cfg, read):
            for u in (use,) if use else uses:
                if u in owners:
                    raise logo.LogoError(f"用途 {u} 同时由 {owners[u]}、{idir.name} 选定")
                owners[u] = idir.name
            chosen.append((idir, vdir))
    return chosen


def selected(p: "logo.Project", use: str) -> tuple[Path, Path] | None:
    chosen = selected_icons(p, use)
    return chosen[0] if chosen else None


def resolve_ref(p: "logo.Project", ref: str) -> tuple[str, Path]:
    """系列对比用的图标写法 icon:001[/v002] → (规范写法 icon:001-名称/v002, 版本目录)；省略版本时取选定或最新版本。"""
    m = ICON_REF_RE.match(ref)
    if not m:
        raise logo.LogoError(f"图标写法为 icon:编号[/版本]，如 icon:001 或 icon:001/v002，收到：{ref}")
    idir = icon_dir(p, m.group(1))
    vid = m.group(2) or icon_cfg(idir)["state"].get("selected") or (versions(idir)[-1].name if versions(idir) else "")
    if not vid:
        raise logo.LogoError(f"{p.slug} 的图标 {idir.name} 还没有版本")
    vdir = version_dir(idir, vid)
    return f"icon:{idir.name}/{vid}", vdir


# ---------------------------------------------------------------------------
# 导出用的图形来源
# ---------------------------------------------------------------------------
def render_square(text: str, out: Path, size: int, background: str | None = None, *, padding: str | None = None) -> Path:
    """先按原 SVG 等比渲染，保留根节点的变换、透明度与裁切。只在 PNG 未铺满方形时居中补边。"""
    logo.render_text(text, out, size, background)
    with out.open("rb") as f:
        w, h = struct.unpack_from(">II", f.read(24), 16)
    if (w, h) != (size, size):
        # Copy 只给新增区域上色，保留原画布上的透明像素。去掉时间戳等元数据以便重复导出。
        logo.run(["magick", str(out), "-gravity", "center", "-background", padding or background or "none",
                  "-compose", "Copy", "-extent", f"{size}x{size}", "-strip", f"PNG32:{out}"])
    return out


def source(p: "logo.Project", ldir: Path, use: str) -> tuple[str, dict]:
    """某用途在导出时使用的 SVG 与来源记录：选定的图标 → 旧发布中的手工覆盖 → 按标志自动排版。"""
    if (hit := selected(p, use)):
        idir, vdir = hit
        release = logo.checked_asset_release(vdir)
        return logo.read_utf8(vdir / "icon.svg"), {"icon": idir.name, "version": vdir.name, "release": release}
    legacy = LEGACY_LAYOUTS.get(use)
    if legacy:
        path = ldir / f"{legacy}.svg"
        if (data := p.optional_artwork(path)) is not None:
            return logo.decode_utf8(data, path), {"layout": f"{ldir.parent.name}/{legacy}.svg"}
    mark = logo.mark_layout(ldir, p.optional_artwork)
    origin = {"auto": f"{ldir.parent.name}/{mark}.svg"}
    mode = "color" if use == "favicon" else logo.icon_mode(p)
    text = logo.layout_mode_text(p, ldir, mark, mode, read=p.optional_artwork)
    if use == "favicon":  # 网站图标沿用透明底的彩色图形
        return text, origin
    comp = logo.load_targets()["compose"]
    content = comp["app_icon_content"] if use == "app" else comp["avatar_content"]
    return logo.compose_svg(text, content, logo.app_background(p)), origin


def small_source(p: "logo.Project", ldir: Path) -> str:
    """16/32px 网站图标用的图形：选定图标的 small.svg（简化稿），没有时与大尺寸相同。"""
    if hit := selected(p, "favicon"):
        small = hit[1] / "small.svg"
        if (data := p.optional_artwork(small)) is not None:
            return logo.decode_utf8(data, small)
    return source(p, ldir, "favicon")[0]


def layer(text: str, keep: str) -> str | None:
    """只保留根下 id 为 keep 的分组（及 defs / style）；没有该分组时为 None。"""
    root = ET.fromstring(text)
    if not any(child.get("id") == keep for child in root):
        return None
    out = copy.deepcopy(root)
    for child in list(out):
        if child.get("id") != keep and child.tag.split("}")[-1] not in ("defs", "style"):
            out.remove(child)
    return ET.tostring(out, encoding="unicode")


def android_layers(p: "logo.Project", ldir: Path) -> tuple[str, str, str]:
    """Android 自适应图标的 (背景层, 前景层, 单色层)。选定的 App 图标按 background / foreground 分组拆层；
    没有分组时整张图缩进安全区当前景、品牌底色当背景；没有选定图标时与原来的自动排版一致。"""
    ap = logo.load_targets()["android"]
    if (hit := selected(p, "app")):
        text = logo.read_utf8(hit[1] / "icon.svg")
        bg, fg = layer(text, "background"), layer(text, "foreground")
        if bg and fg:
            return bg, fg, logo.recolor_text(fg, p.mode_map("mono"))
        return (logo.solid_svg(logo.app_background(p)), logo.compose_svg(text, ap["adaptive_safe_ratio"], None),
                logo.compose_svg(logo.recolor_text(text, p.mode_map("mono")), ap["adaptive_safe_ratio"], None))
    return (logo.solid_svg(logo.app_background(p)), logo.android_foreground_text(p, ldir, logo.icon_mode(p)),
            logo.android_foreground_text(p, ldir, "mono"))


def describe(origin: dict) -> str:
    if "icon" in origin:
        return f"图标 {origin['icon']} {origin['version']}"
    if "layout" in origin:
        return f"旧发布中的 {origin['layout']}"
    return f"按 {origin['auto']} 自动排版"


def export_sources(p: "logo.Project", ldir: Path, targets: list[str]) -> dict[str, dict]:
    """这次导出各用途的来源 {用途: 来源记录}，写入 manifest，自动排版的用途另行提醒。"""
    uses = [u for u in USES if any(u in TARGET_USES.get(t, ()) for t in targets)]
    return {u: source(p, ldir, u)[1] for u in uses}


def stale_delivery(p: "logo.Project") -> list[str]:
    """当前发布的交付目录里，图形来源与现在不一致的目标（如导出后又选定了新图标），需要重新导出。
    旧的导出记录没有来源时，只有之后选定了图标才算过期，避免对没变的交付物误报。"""
    rid = p.cfg.get("state", {}).get("current_release")
    manifest = p.dir / "dist" / (rid or "") / "manifest.json"
    if not rid or not manifest.exists():
        return []
    try:
        targets = json.loads(manifest.read_text(encoding="utf-8")).get("targets", {})
        ldir = p.release_dir(rid) / "layouts"
    except (OSError, ValueError, AttributeError, logo.LogoError):
        return []
    out = []
    for target, record in targets.items() if isinstance(targets, dict) else []:
        if target not in TARGET_USES or not isinstance(record, dict):
            continue
        recorded = record.get("sources")
        for use in TARGET_USES[target]:
            try:
                now = source(p, ldir, use)[1]
            except (OSError, logo.LogoError):
                continue
            if (recorded.get(use) != now) if isinstance(recorded, dict) else "icon" in now:
                out.append(target)
                break
    return out


def _check_version(p: "logo.Project", vdir: Path, favicon: bool, errors: list[str]) -> None:
    palette = icon_palette(p)
    logo.check_svg(vdir / "icon.svg", palette, errors, [])
    small = vdir / "small.svg"
    if favicon and (data := p.optional_artwork(small)) is not None:
        logo.check_svg(small, palette, errors, [], data=data)


def validate_selected(p: "logo.Project", targets: list[str]) -> None:
    """导出前检查这次要用到的选定图标（与发布版式一样，不合规范就不导出）。"""
    validate_uses(p, [u for u in USES if any(u in TARGET_USES.get(t, ()) for t in targets)])


def validate_uses(p: "logo.Project", uses: list[str]) -> None:
    errors: list[str] = []
    for use in uses:
        if hit := selected(p, use):
            _check_version(p, hit[1], use == "favicon", errors)
    if errors:
        raise logo.LogoError("选定的应用图标未通过检查：\n  " + "\n  ".join(dict.fromkeys(errors)))


# ---------------------------------------------------------------------------
# 检查
# ---------------------------------------------------------------------------
def check_icons(p: "logo.Project", errors: list[str], warnings: list[str], staged: bool = False) -> None:
    icons = project_icons(p)
    if not icons:
        return
    palette = icon_palette(p)
    cur = p.cfg.get("state", {}).get("current_release", "")
    owners: dict[str, list[str]] = {}
    for idir in icons:
        if staged and not logo.staged_dir(idir):  # 整个图标都没暂存：不在这次提交中
            continue
        where = logo.rel(idir)
        missing = [n for n in ("icon.toml", "icon.md") if not logo.present(idir / n, staged)]
        if missing:
            errors.append(f"{where}: 缺少 {'、'.join(missing)}" + ("（未暂存）" if staged else ""))
            if "icon.toml" in missing:
                continue
        try:
            cfg = icon_cfg(idir)
        except logo.LogoError as e:
            errors.append(f"{where}: icon.toml 无效：{e}")
            continue
        c, st = cfg["icon"], cfg["state"]
        md = idir / "icon.md"
        logo.check_selection_record(p, md, st, errors, staged)
        uses = c.get("uses", [])
        if not uses or not isinstance(uses, list) or any(u not in USES for u in uses):
            errors.append(f"{where}: 用途须为 {', '.join(USES)} 中的一个或多个，当前：{uses!r}")
            uses = [u for u in uses if u in USES] if isinstance(uses, list) else []
        release = st.get("release", "")
        try:
            p.release_dir(release)
        except logo.LogoError as e:
            errors.append(f"{where}: 依据的标志发布无效：{e}")
        for vdir in versions(idir):
            if staged and not logo.staged_dir(vdir):
                continue
            for need in ("icon.svg", "notes.md"):
                if not logo.present(vdir / need, staged):
                    errors.append(f"{logo.rel(vdir)}: 缺少 {need}" + ("（未暂存）" if staged else ""))
            for name in ("icon.svg", "small.svg"):
                if logo.present(vdir / name, staged):
                    logo.check_svg(vdir / name, palette, errors, warnings, staged)
        sel = st.get("selected", "")
        if sel:
            vdir = idir / sel
            if not VERSION_RE.match(sel) or not logo.present(vdir / "icon.svg", staged):
                errors.append(f"{where}: 选定版本 {sel} 不存在" + ("或没有暂存" if staged else ""))
            else:
                for u in uses:
                    owners.setdefault(u, []).append(idir.name)
                if not staged:
                    warnings.extend(selected_warnings(p, vdir, uses))
        elif versions(idir):
            warnings.append(f"{where}: 已有 {len(versions(idir))} 个版本，尚未选定；"
                            f"给用户看后 {logo.cli_prefix()} icon select {p.slug} {idir.name[:3]} <版本> --decision <编号>")
        if cur and release and release != cur:
            warnings.append(f"{where}: 依据的标志发布是 {release}，标志已更新到 {cur}；"
                            f"问用户是否跟进后 {logo.cli_prefix()} icon follow {p.slug} {idir.name[:3]} --result follow|keep --note \"…\"")
        if st.get("pending"):
            warnings.append(f"{where}: 已决定跟进标志 {st['pending']}，待按新标志出版本并选定")
    for use, names in owners.items():
        if len(names) > 1:
            errors.append(f"{logo.rel(p.dir / 'icons')}: 用途 {use} 同时由 {'、'.join(names)} 选定；每个用途只能由一个图标负责")


def icon_palette(p: "logo.Project") -> set[str]:
    """应用图标可用的颜色：色板，加上各配色模式的映射色与黑白（如品牌色底上的白色图形）。"""
    out = set(p.palette.values()) | {"#000000", "#FFFFFF"}
    for mode in p.cfg.get("color_modes", {}).get("modes", []):
        try:
            out |= set(p.mode_map(mode).values())
        except logo.LogoError:
            pass  # 未知配色模式由 check_project 报告
    return out


def selected_warnings(p: "logo.Project", vdir: Path, uses: list[str]) -> list[str]:
    """选定图标按用途的渲染检查：App 图标须不透明、Android 前景在安全区内，头像图形在圆形安全区内。"""
    out = []
    svg = vdir / "icon.svg"
    try:
        text = logo.read_utf8(svg)
        root = ET.fromstring(text)
    except (logo.LogoError, ET.ParseError):
        return out  # 编码与 XML 错误已由 check_svg 报告
    if "app" in uses:
        if (w := logo.app_icon_transparency_warning(svg)):
            out.append(w)
        ids = [child.get("id") for child in root]
        if any(i in ids for i in LAYER_IDS) and not all(i in ids for i in LAYER_IDS):
            out.append(f"{logo.rel(svg)}: Android 分层需要根下同时有 id=\"background\" 与 id=\"foreground\" 的分组，"
                       "缺一个时整张图会被当作前景")
        fg = layer(text, "foreground")
        if fg:
            ap = logo.load_targets()["android"]
            with tempfile.TemporaryDirectory() as td:
                png = render_square(fg, Path(td) / "fg.png", ap["adaptive_size"])
                if (w := logo.android_safe_warning(png, ap)):
                    out.append(f"{logo.rel(svg)}: {w}")
    if "avatar" in uses and (w := logo.avatar_safe_warning(svg, logo.load_targets()["avatar"])):
        out.append(w)
    return out


def todos(p: "logo.Project") -> list[tuple[str, str]]:
    """./logo status 的图标待办 [(说明, 命令)]；只读、不渲染。"""
    out = []
    cur = p.cfg.get("state", {}).get("current_release", "")
    for idir in project_icons(p):
        n = idir.name[:3]
        try:
            st = icon_cfg(idir)["state"]
        except logo.LogoError:
            out.append((f"{idir.name}：icon.toml 无效", f"{logo.cli_prefix()} check {p.slug}"))
            continue
        vs = [v.name for v in versions(idir)]
        sel = st.get("selected", "")
        if not vs:
            if not st.get("pending"):
                out.append((f"{idir.name}：还没有设计版本", f"{logo.cli_prefix()} icon version {p.slug} {n}"))
        elif not sel:
            out.append((f"{idir.name}：已有 {len(vs)} 个版本，尚未选定",
                        f"{logo.cli_prefix()} icon compare {p.slug} {n} 给用户看，选定后 {logo.cli_prefix()} icon select {p.slug} {n} <版本> --decision <编号>"))
        elif (newer := [v for v in vs if v > sel]):
            out.append((f"{idir.name}：选定 {sel} 之后又有新版本 {'、'.join(newer)}",
                        f"{logo.cli_prefix()} icon compare {p.slug} {n} {sel} {' '.join(newer)} 给用户看后决定"))
        if cur and st.get("release") and st["release"] != cur:
            out.append((f"{idir.name}：标志已更新到 {cur}（图标依据 {st['release']}）",
                        f"问用户后 {logo.cli_prefix()} icon follow {p.slug} {n} --result follow|keep --note \"…\""))
        if st.get("pending"):
            out.append((f"{idir.name}：已决定跟进标志 {st['pending']}，待出新版本并选定", f"{logo.cli_prefix()} icon version {p.slug} {n}"))
    return out


# ---------------------------------------------------------------------------
# 命令
# ---------------------------------------------------------------------------
def next_icon_id(p: "logo.Project", name: str) -> str:
    nums = [int(c.name[:3]) for c in project_icons(p)]
    return f"{max(nums, default=0) + 1:03d}-{logo.to_slug(name)}"


def create_icon(p: "logo.Project", name: str, title: str, uses: list[str], rid: str) -> Path:
    p.release_dir(rid)
    iid = next_icon_id(p, name)
    idir = p.dir / "icons" / iid
    idir.mkdir(parents=True)
    write_icon_cfg(idir, {"icon": {"name": logo.to_slug(name), "title": title, "created": logo.today(), "uses": uses},
                          "state": {"release": rid}})
    logo.write_new(idir / "icon.md", logo.render_template(
        "icon.md", id=iid, title=title, uses="、".join(f"{u}（{USES[u]}）" for u in uses), release=rid, date=logo.today()))
    return idir


def create_version(p: "logo.Project", idir: Path, svg: str, based_on: str) -> Path:
    nums = [int(v.name[1:]) for v in versions(idir)]
    vdir = idir / f"v{max(nums, default=0) + 1:03d}"
    vdir.mkdir()
    (vdir / "icon.svg").write_text(svg, encoding="utf-8")
    logo.write_new(vdir / "notes.md", logo.render_template(
        "icon-notes.md", id=f"{idir.name}/{vdir.name}", icon=idir.name, based_on=based_on,
        release=icon_cfg(idir)["state"]["release"], date=logo.today()))
    return vdir


def starter_svg(p: "logo.Project", ldir: Path, use: str) -> str:
    """新图标的起稿：品牌底色与标志图形分成 background / foreground 两组，方便 Android 拆层。"""
    comp = logo.load_targets()["compose"]
    name = logo.mark_layout(ldir, p.optional_artwork)
    mark = logo.layout_mode_text(p, ldir, name, logo.icon_mode(p), read=p.optional_artwork)
    content = comp["avatar_content"] if use == "avatar" else comp["app_icon_content"]
    inner = ET.fromstring(logo.compose_svg(mark, content, None))[0]  # 已定好位置与大小的标志图形
    outer = ET.Element(f"{{{logo.SVG_NS}}}svg", {"viewBox": "0 0 1000 1000"})
    bg = ET.SubElement(outer, f"{{{logo.SVG_NS}}}g", {"id": "background"})
    ET.SubElement(bg, f"{{{logo.SVG_NS}}}rect", {"width": "1000", "height": "1000", "fill": logo.app_background(p)})
    ET.SubElement(outer, f"{{{logo.SVG_NS}}}g", {"id": "foreground"}).append(inner)
    return ET.tostring(outer, encoding="unicode") + "\n"


def cmd_list(a) -> None:
    p = logo.Project(a.slug)
    icons = project_icons(p)
    if not icons:
        print(f"{p.slug} 还没有应用图标（{logo.cli_prefix()} icon new {p.slug} <英文短名> --uses app,favicon,avatar）")
    for idir in icons:
        try:
            cfg = icon_cfg(idir)
        except logo.LogoError as e:
            print(f"{idir.name}  ✗ {e}")
            continue
        c, st = cfg["icon"], cfg["state"]
        vs = [v.name for v in versions(idir)]
        print(f"{idir.name}  {c.get('title', '')}  用途：{'、'.join(c.get('uses', []))}  依据 {st.get('release')}  "
              f"版本：{'、'.join(vs) or '无'}  选定：{st.get('selected') or '—'}")
    rid = p.cfg["state"].get("current_release")
    if rid:
        ldir = p.release_dir(rid) / "layouts"
        print(f"\n导出 {rid} 时各用途的来源：")
        for use, label in USES.items():
            try:
                print(f"  {use}（{label}）← {describe(source(p, ldir, use)[1])}")
            except logo.LogoError as e:
                print(f"  {use}（{label}）← 无法确定：{e}")


def cmd_new(a) -> None:
    p = logo.Project(a.slug)
    uses = parse_uses(a.uses)
    rid = a.release or p.cfg["state"].get("current_release")
    if not rid:
        raise logo.LogoError(f"应用图标需要一份标志发布。请用 --release 指定已有发布，或先用 {logo.cli_prefix()} release 创建发布")
    idir = create_icon(p, a.name, a.title or a.name, uses, rid)
    print(f"已创建应用图标：{logo.rel(idir)}（用途：{'、'.join(uses)}；依据标志 {rid}）")
    gi = logo.PROJECTS / ".gitignore"
    if not gi.exists() or gi.read_bytes() != logo.PROJECTS_GITIGNORE_TEMPLATE.read_bytes():
        print(f"⚠ {logo.rel(gi)} 还是旧模板，icons/ 下的文件不会被 Git 记录；"
              f"先运行 {logo.cli_prefix()} setup，并在设计仓库提交 .gitignore")
    print(f"请填写 icon.md 的“与标志的关系”和“视觉说明”，再运行以下命令起稿。\n"
          f"{logo.cli_prefix()} icon version {p.slug} {idir.name[:3]}")


def cmd_version(a) -> None:
    p = logo.Project(a.slug)
    idir = icon_dir(p, a.icon)
    cfg = icon_cfg(idir)
    if a.based_on and a.blank:
        raise logo.LogoError("--from 与 --blank 不能同时使用")
    if a.blank:
        svg, based = logo.template_text("blank.svg"), "（无，全新起稿）"
    elif a.based_on or versions(idir):
        vdir = version_dir(idir, a.based_on) if a.based_on else versions(idir)[-1]
        svg, based = logo.read_utf8(vdir / "icon.svg"), vdir.name
    else:
        rid = cfg["state"]["release"]
        svg = starter_svg(p, p.release_dir(rid) / "layouts", cfg["icon"]["uses"][0])
        based = f"标志 {rid} 自动排版起稿"
    vdir = create_version(p, idir, svg, based)
    print(f"已创建图标版本：{idir.name}/{vdir.name} → {logo.rel(vdir)}（基于 {based}）")
    print("Android 分层：底色放在 <g id=\"background\">，图形放在 <g id=\"foreground\">；16/32px 需要简化时另放 small.svg")
    print(f"完成 icon.svg 和 notes.md 后，请把预览发给用户。提交后图稿会冻结。\n"
          f"{logo.cli_prefix()} icon preview {p.slug} {idir.name[:3]}/{vdir.name}")


def preview_target(p: "logo.Project", ref: str) -> tuple[Path, Path]:
    """001 或 001/v002 → (图标目录, 版本目录)；省略版本时取选定版本，没有选定则取最新版本。"""
    icon, _, vid = ref.partition("/")
    idir = icon_dir(p, icon)
    vid = vid or icon_cfg(idir)["state"].get("selected") or (versions(idir)[-1].name if versions(idir) else "")
    if not vid:
        raise logo.LogoError(f"图标 {idir.name} 还没有版本（{logo.cli_prefix()} icon version {p.slug} {idir.name[:3]}）")
    return idir, version_dir(idir, vid)


def masked(png: Path, shape: str, out: Path, size: int) -> Path:
    """用 iOS 圆角或圆形遮罩裁切图标，放在浅灰底上，模拟实际显示。"""
    mask = out.with_suffix(".mask.png")
    r = size * IOS_CORNER
    draw = f"roundrectangle 0,0 {size - 1},{size - 1} {r},{r}" if shape == "rounded" else \
        f"circle {size / 2},{size / 2} {size / 2},0"
    logo.run(["magick", "-size", f"{size}x{size}", "xc:none", "-fill", "white", "-draw", draw, str(mask)])
    # 遮罩内保留原图透明度（含补边），铺底前切回 Over。
    logo.run(["magick", str(png), "-alpha", "set", str(mask), "-compose", "DstIn", "-composite",
              "-compose", "Over", "-background", "#E8E8E8", "-flatten", str(out)])
    return out


def cmd_preview(a) -> None:
    p = logo.Project(a.slug)
    idir, vdir = preview_target(p, a.target)
    uses = icon_cfg(idir)["icon"].get("uses", [])
    text = logo.read_utf8(vdir / "icon.svg")
    data = p.optional_artwork(vdir / "small.svg")
    small = logo.decode_utf8(data, vdir / "small.svg") if data is not None else text
    ap = logo.load_targets()["android"]
    out = logo.CACHE / p.slug / "icons" / f"{idir.name}-{vdir.name}.png"
    cells: list[str] = []
    with tempfile.TemporaryDirectory() as td:
        t = Path(td)

        def cell(name: str, png: Path, label: str, box: str = "300x300", bg: str = "white") -> None:
            c = t / f"cell-{name}.png"
            logo.run(["magick", str(png), "-background", bg, "-gravity", "center", "-extent", box, str(c)])
            cells.extend(["-label", label, str(c)])

        padding = logo.app_background(p) if "app" in uses else None
        base = render_square(text, t / "base.png", 260, padding=padding)
        ios = render_square(text, t / "opaque.png", 260, padding) if padding else base
        cell("ios", masked(ios, "rounded", t / "ios.png", 260), "iOS 圆角")
        # Android 启动图标按品牌色补边，头像按透明补边。两者画面相同时共用一格。
        avatar = render_square(text, t / "avatar.png", 260) if padding and "avatar" in uses else base
        split = avatar != base and avatar.read_bytes() != base.read_bytes()
        label = "Android 圆形" if padding else "头像圆形裁切"
        if padding and "avatar" in uses and not split:
            label += " / 头像圆形裁切"
        cell("round", masked(base, "circle", t / "round.png", 260), label)
        if split:
            cell("avatar", masked(avatar, "circle", t / "avatar-round.png", 260), "头像圆形裁切")
        cell("mono", render_square(logo.recolor_text(text, p.mode_map("mono")), t / "mono.png", 260), "单色")
        for s, zoom in ((16, 12), (32, 6), (64, 3)):
            png = render_square(small if s <= 32 else text, t / f"s{s}.png", s)
            logo.run(["magick", str(png), "-filter", "point", "-resize", f"{zoom * 100}%", str(png)])
            cell(f"s{s}", png, f"{s}px（放大 {zoom} 倍）" + ("，用 small.svg" if s <= 32 and small is not text else ""))
        dark = render_square(small, t / "dark.png", 32)
        logo.run(["magick", str(dark), "-filter", "point", "-resize", "600%", str(dark)])
        cell("dark", dark, "32px 深色底", bg=logo.dark_background(p))
        if "app" in uses:
            bg, fg = layer(text, "background"), layer(text, "foreground")
            if bg and fg:
                cell("bg", render_square(bg, t / "bg.png", 260, padding=padding), "Android 背景层")
                fpng = base  # 前景叠在背景上看，浅色图形也看得清
                radius = 130 * ap.get("adaptive_safe_zone", 66 / 108)
                logo.run(["magick", str(fpng), "-fill", "none", "-stroke", "#E53935", "-strokewidth", "2",
                          "-draw", f"circle 130,130 130,{130 - radius}", str(fpng)])
                cell("fg", fpng, "Android 前景层（红圈内为安全区）")
        out.parent.mkdir(parents=True, exist_ok=True)
        logo.run(["magick", "montage", *logo.label_font_args(), *cells, "-tile", "4x", "-geometry", "+6+6",
                  "-background", "#DDDDDD", str(out)])
    print(f"预览：{logo.rel(out)}")
    print(f"{idir.name}/{vdir.name}，用途：{'、'.join(uses)}；每格下方标明显示方式，请把图发给用户看")


def cmd_compare(a) -> None:
    p = logo.Project(a.slug)
    idir = icon_dir(p, a.icon)
    vids = a.versions or [v.name for v in versions(idir)]
    if not vids:
        raise logo.LogoError(f"图标 {idir.name} 还没有版本")
    out = logo.CACHE / p.slug / "icons" / f"{idir.name}-compare{'' if a.mode == 'color' else '-' + a.mode}.png"
    cells: list[str] = []
    with tempfile.TemporaryDirectory() as td:
        for vid in vids:
            text = logo.read_utf8(version_dir(idir, vid) / "icon.svg")
            if a.mode != "color":
                text = logo.recolor_text(text, p.mode_map(a.mode))
            png = logo.render_text(text, Path(td) / f"{vid}.png", 300)
            c = Path(td) / f"cell-{vid}.png"
            logo.run(["magick", str(png), "-background", "white", "-gravity", "center", "-extent", "320x320", str(c)])
            cells.extend(["-label", vid, str(c)])
        out.parent.mkdir(parents=True, exist_ok=True)
        logo.run(["magick", "montage", *logo.label_font_args(), *cells, "-tile", f"{min(len(vids), 4)}x", "-geometry", "+6+6",
                  "-background", "#DDDDDD", str(out)])
    print(f"对比图：{logo.rel(out)}" + ("" if a.mode == "color" else f"（{a.mode} 配色）"))
    print(f"顺序：{', '.join(vids)}")


@logo.project_lock()
def cmd_select(a) -> None:
    p = logo.Project(a.slug)
    idir = icon_dir(p, a.icon)
    vdir = version_dir(idir, a.version)
    if not (vdir / "icon.svg").exists():
        raise logo.LogoError(f"{logo.rel(vdir)} 缺少 icon.svg")
    hits = sorted((p.dir / "decisions").glob(f"{a.decision}-*.md")) if re.fullmatch(r"\d{3}", a.decision) else []
    if len(hits) != 1:
        raise logo.LogoError(f"决策记录不存在：{a.decision}（先用 {logo.cli_prefix()} decision {p.slug} … 记下为什么选定这个版本，再传编号如 003）")
    based = logo.checked_asset_release(vdir)
    cfg = icon_cfg(idir)
    uses = cfg["icon"]["uses"]
    errors: list[str] = []
    _check_version(p, vdir, "favicon" in uses, errors)
    if errors:
        raise logo.LogoError("不能选定：\n  " + "\n  ".join(dict.fromkeys(errors)))
    for other in project_icons(p):
        if other == idir:
            continue
        oc = icon_cfg(other)
        clash = [u for u in uses if u in oc["icon"].get("uses", [])]
        if clash and oc["state"].get("selected"):
            raise logo.LogoError(f"用途 {'、'.join(clash)} 已由 {other.name}（{oc['state']['selected']}）负责；"
                                 "每个用途只能由一个图标负责，先调整用途或取消那边的选定")
    # 应用图标是标志的延伸，风格可以与标志和系列不同，选定不要求系列评审；需要时可用 series compare --with <项目>=icon:<编号> 对比
    st = cfg["state"]
    st["selected"] = vdir.name
    if st.get("pending") and based == st["pending"]:
        st["pending"] = ""  # 已按新标志出版本并选定，跟进完成
    write_icon_cfg(idir, cfg)
    logo.append_text(idir / "icon.md", f"\n\n### {logo.today()} 选定 {vdir.name}\n- **决策**：decisions/{hits[0].name}\n")
    print(f"已选定 {idir.name}/{vdir.name}（用途：{'、'.join(uses)}）；导出时这些用途改用它")
    if (p.dir / "latest").exists():
        print(f"请更新 latest/ 里的图标，与本次改动一起提交。\n{logo.cli_prefix()} latest {p.slug}")
    print(logo.index_hint())


@logo.project_lock()
def cmd_follow(a) -> None:
    p = logo.Project(a.slug)
    idir = icon_dir(p, a.icon)
    cfg = icon_cfg(idir)
    st = cfg["state"]
    cur = p.cfg["state"].get("current_release")
    if not cur:
        raise logo.LogoError("项目没有当前发布")
    if st.get("release") == cur:
        raise logo.LogoError(f"{idir.name} 已依据当前发布 {cur}，无需跟进")
    note = " ".join(a.note.split())
    if not note:
        raise logo.LogoError("--note 须写明用户的决定（原话或要点）")
    old = st.get("release", "")
    st["release"] = cur
    st["pending"] = cur if a.result == "follow" else ""
    write_icon_cfg(idir, cfg)
    logo.append_text(idir / "icon.md", f"\n\n### {logo.today()} 标志 {old} → {cur}：{FOLLOW_RESULTS[a.result]}\n"
                                        f"- **用户意见**：{note}\n")
    if a.result == "follow":
        print(f"已记录按标志 {cur} 更新图标的决定。请另建一版，按新标志调整并选定后才算完成。\n"
              f"{logo.cli_prefix()} icon version {p.slug} {idir.name[:3]}")
    else:
        print(f"已记录不跟进：{idir.name} 继续使用 {st.get('selected') or '当前设计'}，依据改为 {cur}")


def cmd_adopt(a) -> None:
    p = logo.Project(a.slug)
    if a.layout not in ADOPT_USES:
        raise logo.LogoError(f"只能转入旧发布中的 {' / '.join(ADOPT_USES)}")
    src = p.release_dir(a.release) / "layouts" / f"{a.layout}.svg"
    if not src.exists():
        raise logo.LogoError(f"{logo.rel(src)} 不存在")
    use = ADOPT_USES[a.layout]
    name = a.name or ("app" if use == "app" else "avatar")
    idir = create_icon(p, name, a.title or f"{USES[use]}（由 {a.release} 转入）", [use], a.release)
    vdir = create_version(p, idir, logo.read_utf8(src), f"releases/{a.release}/layouts/{a.layout}.svg")
    notes = vdir / "notes.md"
    notes.write_text(logo.read_utf8(notes).replace(
        "（这个版本做了什么设计或修改；新起稿时写下构造：画布、底色、图形占比、圆角）",
        f"由 releases/{a.release}/layouts/{a.layout}.svg 原样转入（原为发布中的手工覆盖文件），未做改动。"), encoding="utf-8")
    print(f"已转入：{logo.rel(src)} → {logo.rel(vdir / 'icon.svg')}")
    print(f"请与用户填完 icon.md 和 {vdir.name}/notes.md，再创建决策记录。\n"
          f"{logo.cli_prefix()} decision {p.slug} <英文短名>\n"
          "写明选定理由后，请用决策编号选定图标。\n"
          f"{logo.cli_prefix()} icon select {p.slug} {idir.name[:3]} {vdir.name} --decision <编号>")


def register(sub) -> None:
    """在 ./logo 下注册 icon 子命令组。"""
    s = sub.add_parser("icon", help="应用图标与头像：由标志派生、单独设计迭代的 App 图标、网站图标、社交头像")
    ss = s.add_subparsers(dest="icon_cmd", required=True)
    c = ss.add_parser("list", help="列出项目的应用图标，以及导出时各用途的来源")
    c.add_argument("slug")
    c.set_defaults(fn=cmd_list)
    c = ss.add_parser("new", help="新建应用图标：记录用途与依据的标志发布")
    c.add_argument("slug")
    c.add_argument("name", help="英文短名，如 app、avatar")
    c.add_argument("--uses", required=True, help=f"用途，逗号分隔：{', '.join(f'{k}（{v}）' for k, v in USES.items())}")
    c.add_argument("--title", help="中文名称")
    c.add_argument("--release", help="依据的标志发布（默认当前发布）")
    c.set_defaults(fn=cmd_new)
    c = ss.add_parser("version", help="新建图标版本（默认基于最新版本；首个版本按标志自动排版起稿）")
    c.add_argument("slug")
    c.add_argument("icon", help="图标编号，如 001")
    c.add_argument("--from", dest="based_on", help="基于的版本，如 v002")
    c.add_argument("--blank", action="store_true", help="从空白画布起稿")
    c.set_defaults(fn=cmd_version)
    c = ss.add_parser("preview", help="按实际显示方式预览：iOS 圆角、Android 圆形与分层、小尺寸、深色底、单色")
    c.add_argument("slug")
    c.add_argument("target", help="填 001 时优先预览已选定的版本，尚未选定时看最新版本。填 001/v002 可指定版本。")
    c.set_defaults(fn=cmd_preview)
    c = ss.add_parser("compare", help="对比同一图标的多个版本")
    c.add_argument("slug")
    c.add_argument("icon")
    c.add_argument("versions", nargs="*", help="版本，如 v001 v002（默认全部）")
    c.add_argument("--mode", default="color", help="配色：color（默认）/ mono / reversed")
    c.set_defaults(fn=cmd_compare)
    c = ss.add_parser("select", help="选定图标版本（须引用决策记录）")
    c.add_argument("slug")
    c.add_argument("icon")
    c.add_argument("version", help="如 v002")
    c.add_argument("--decision", required=True, help="决策记录编号，如 003")
    c.set_defaults(fn=cmd_select)
    c = ss.add_parser("follow", help="标志出新发布后，记录图标是否跟进（用户的决定）")
    c.add_argument("slug")
    c.add_argument("icon")
    c.add_argument("--result", required=True, choices=list(FOLLOW_RESULTS),
                   help="follow 只记录按新标志调整图标的决定，另建并选定新版本后才算完成。keep 表示沿用现有设计。")
    c.add_argument("--note", required=True, help="用户的决定（原话或要点）")
    c.set_defaults(fn=cmd_follow)
    c = ss.add_parser("adopt", help="把旧发布中的 app-icon.svg / avatar.svg 转为应用图标的 v001")
    c.add_argument("slug")
    c.add_argument("release", help="发布号，如 r2")
    c.add_argument("layout", choices=list(ADOPT_USES))
    c.add_argument("--name", help="英文短名（默认 app / avatar）")
    c.add_argument("--title", help="中文名称")
    c.set_defaults(fn=cmd_adopt)
