"""印夏 YìnXià 品牌原稿目录。沿用当前仓的登记，按对象收录，稿次和版式只作变体。"""
from __future__ import annotations

import hashlib
import re
from pathlib import Path

import covers
import gif_check
import icons
import logo
import motions
import taglines
import visual_library

LAYOUTS = {"primary": "主版", "icon": "独立图形", "horizontal": "横版", "wordmark-cn": "中文字标",
           "wordmark-en": "英文字标", "wordmark-pinyin": "拼音字标", "slogan": "标语组合版",
           "tagline": "仅标语", "app-icon": "旧版应用图标", "avatar": "旧版头像"}
GROUPS = (("icon", icons.project_icons, icons.versions, ("icon.svg", "small.svg")),
          ("motion", motions.project_motions, motions.versions, ("motion.svg",)),
          ("tagline", taglines.project_taglines, taglines.versions, ("tagline.svg", "tagline.dark.svg")))
VARIANTS = {"icon.svg": "图标", "small.svg": "小尺寸", "motion.svg": "动态标志",
            "tagline.svg": "标语图", "tagline.dark.svg": "深色稿"}


def _path(path: Path) -> str:
    return path.relative_to(logo.PROJECTS).as_posix()


def _title(value, default: str) -> str:
    return " ".join(value.split()) if isinstance(value, str) and value.strip() else default


def _item(path: Path, kind: str, title: str, *tags: str) -> dict:
    return {"id": _path(path), "title": title, "kind": kind, "tags": list(tags), "files": [], "warnings": []}


def _add(item: dict, path: Path, version: str, label: str, selected=False, source="", tags=(),
         historical_sha=None, *, frame="") -> None:
    try:
        if path.is_symlink() or not path.is_file():
            item["warnings"].append(f"{_path(path)} 缺少原稿")
            return
        # 方向起稿和 icon version --blank 可以只创建画布。只对小文件比对原模板，完整检查由下游做。
        size = path.stat().st_size
        if path.suffix == ".svg" and 0 < size < 256 and (
                logo.read_utf8(path).strip() == logo.template_text("blank.svg").strip()):
            if not selected:
                item.setdefault("notices", []).append(f"{_path(path)} 仍是空白画布，未收录此稿")
                return
            item["warnings"].append(f"{_path(path)} 仍是空白画布")
            return
        if not size:
            item["warnings"].append(f"{_path(path)} 是空文件")
            return
    except (logo.LogoError, OSError):
        item["warnings"].append(f"{_path(path)} 无法读取原稿")
        return
    file = {"path": _path(path), "version": version, "label": label, "selected": selected,
            "motion": item["kind"] == "motion", "source": source, "tags": list(tags)}
    if historical_sha:
        file.update(historical=True, sha256=historical_sha)
    if frame:
        file["frame"] = frame
    item["files"].append(file)


class HistoryConflict(ValueError):
    """原件或登记与已提交、已暂存内容不一致，不能用当前文件替代。"""


def _release_tree(folder: Path) -> tuple[dict, dict]:
    """按品牌或系列清点两棵树。只用 HEAD 判定历史发布，新增暂存稿也要保护。"""
    scope = _path(folder) + "/"
    head = logo.git("ls-tree", "-rz", "HEAD", "--", scope, check=False, repo="projects")
    if head.returncode and not logo.git("rev-parse", "--verify", "HEAD", check=False, repo="projects").returncode:
        raise HistoryConflict
    index = logo.git("ls-files", "--stage", "-z", "--", scope, check=False, repo="projects")
    if index.returncode:
        raise HistoryConflict
    prior, staged = {}, {}
    for tree, result in ((head, prior), (index, staged)):
        for entry in filter(None, tree.stdout.decode().split("\0")):
            meta, name = entry.split("\t", 1)
            mode, middle, end = meta.split()
            oid = end if tree is head else middle
            if mode not in ("100644", "100755") or tree is index and end != "0":
                oid = ""  # 无法核实的类型或存在合并冲突，不能误当作未跟踪文件。
            result[logo.PROJECTS / name] = oid
    return prior, staged


def brand_history(path: Path, cache: dict) -> tuple[dict, dict]:
    """缓存只在一次查找、预览或检查内复用。写入前另取两棵树。"""
    parts = path.relative_to(logo.PROJECTS).parts
    if parts[0] == "_visual":
        return {}, {}
    folder = logo.PROJECTS.joinpath(*parts[:2 if parts[0] == "_series" else 1])
    if folder not in cache:
        if not logo.projects_repo_ready():
            return {}, {}
        try:
            cache[folder] = _release_tree(folder)
        except (OSError, logo.LogoError, ValueError):
            cache[folder] = None
    if cache[folder] is None:
        raise HistoryConflict
    return cache[folder]


def verify_bytes(path: Path, raw: bytes, history: tuple[dict, dict]) -> None:
    """逐层核对实际读取的字节。原稿须完全一致，已有登记只允许在末尾追加。"""
    old, indexed = (tree.get(path) for tree in history)
    if old is None and indexed is None:
        return
    name = _path(path)
    if any(pt.fullmatch(name) for pt in logo.FROZEN_PATTERNS):
        if not indexed or (old is not None and old != indexed) or not visual_library._matches_blob(raw, indexed):
            raise HistoryConflict
    elif any(pt.fullmatch(name) for pt in logo.APPEND_ONLY_PATTERNS):
        if not indexed or old == "":
            raise HistoryConflict
        for oid in dict.fromkeys((indexed, old)):
            if oid and not visual_library._matches_blob(raw, oid):
                previous = visual_library._blob(oid)
                if not raw.startswith(previous) or (path.name == "release.md" and
                                                     logo.changed_frozen_slogan(previous, raw)):
                    raise HistoryConflict
                raw = previous


def registrations(path: Path):
    """仅核对这份原稿对应的既有登记，不要求新建草稿补齐发布材料。"""
    parts = path.relative_to(logo.PROJECTS).parts
    if len(parts) < 3:
        return
    if parts[-3] == "covers":
        yield path.parent / "cover.md"
    elif parts[1] == "releases":
        yield path.parent.parent / "release.md"
        yield path.parent.parent / "guide.md"
    elif parts[1] in {"directions", "icons", "motions", "taglines"}:
        yield path.parent.parent / (parts[1][:-1] + ".md")
        yield path.parent / "notes.md"


def _document(path: Path, blobs: dict[Path, str]) -> str:
    """只认上次提交中已有的决定，允许其后追加说明。"""
    if path not in blobs:
        return ""
    raw = gif_check._snapshot(path)
    if not visual_library._matches_blob(raw, blobs[path]):
        previous = visual_library._blob(blobs[path])
        if not raw.startswith(previous):
            return ""
        raw = previous
    text = logo.decode_utf8(raw, path)
    return "" if logo.document_issues(_path(path), text) else text


def _historical(rd: Path, layouts: list[Path], blobs: dict[Path, str]) -> dict[Path, str]:
    """旧发布可没有指南，但须有发布记录、决策和原主版。各版式仍逐件核对。"""
    primary = rd / "layouts" / "primary.svg"
    if primary not in blobs:
        return {}
    record = _document(rd / "release.md", blobs)
    decisions = set(logo.DECISION_REF_RE.findall(record))
    if not decisions or not all(_document(rd.parent.parent / "decisions" / ref, blobs) for ref in decisions):
        return {}
    guide = rd / "guide.md"
    if guide in blobs and not _document(guide, blobs):
        return {}
    history = {}
    for path in layouts:
        if path in blobs:
            raw = gif_check._snapshot(path)
            if visual_library._matches_blob(raw, blobs[path]):
                history[path] = hashlib.sha256(raw).hexdigest()
    return history if primary in history else {}


def _logo(p: logo.Project, state: dict, name: str, blobs: dict) -> dict:
    item = _item(p.dir / "logo", "logo", f"{name} Logo", "品牌标志")
    selected, current = state.get("selected_version"), state.get("current_release")
    releases = p.releases()
    for rd in reversed(releases):
        try:
            base = logo.load_release_meta(rd).get("based_on", "")
        except (logo.LogoError, OSError):
            base = ""
        if not (logo.VERSION_ID_RE.fullmatch(base) or logo.RELEASE_RE.fullmatch(base)):
            item["warnings"].append(f"{_path(rd)}/release.md 未能核实发布依据")
            base = ""
        layouts = rd / "layouts"
        if not (layouts / "primary.svg").is_file():
            item["warnings"].append(f"{_path(rd)} 缺少主版 primary.svg")
        drawings = sorted((f for f in layouts.glob("*.svg") if logo.is_layout_file(f.name)),
                          key=lambda f: (f.name != "primary.svg", f.name))
        try:
            history = _historical(rd, drawings, blobs) if base and rd.name != current else {}
        except (OSError, logo.LogoError):
            history = {}
            item.setdefault("notices", []).append(f"{_path(rd)} 无法核对历史发布")
        for svg in drawings:
            layout, _, mode = svg.stem.partition(".")
            label = LAYOUTS.get(layout, layout) + (" · " + logo.MODE_NAMES.get(mode, mode) if mode else "")
            tag = "发布" if rd.name == current or svg in history else "未发布"
            _add(item, svg, rd.name, label, rd.name == current, base, (tag, svg.stem), history.get(svg))

    for direction in p.directions():
        if not re.fullmatch(r"[A-Z]-[a-z0-9-]+", direction.name):
            continue
        letter, title = direction.name[0], direction.name
        try:
            with (direction / "direction.md").open(encoding="utf-8") as md:
                hit = re.fullmatch(rf"#\s*方向\s*{letter}\s*[:：]\s*(.+)", md.readline().strip())
                if hit:
                    title = hit[1]
        except (OSError, UnicodeError):
            item["warnings"].append(f"{_path(direction)}/direction.md 无法读取方向名")
        for vd in reversed(p.versions_in(direction)):
            vid = f"{letter}-{vd.name}"
            _add(item, vd / "logo.svg", vid, f"{letter} · {title}", vid == selected, tags=("方向稿", direction.name))

    files = item["files"]
    for version, role in ((selected, "选定版本"), (current, "当前发布")):
        if version and not any(f["version"] == version and f["selected"] for f in files):
            item["warnings"].append(f"{p.slug} 缺少{role} {version} 的原稿")
    if any(f["version"] == current and f["path"].endswith("/primary.svg") for f in files):
        item["state"] = "released"
    files.sort(key=lambda f: (not f["selected"], f["version"] != current))
    return item


def _derived(kind: str, group: Path, versions, names: tuple[str, ...]) -> dict:
    item = _item(group, kind, group.name)
    selected = ""
    try:
        cfg = logo.asset_config(group, kind)
        selected = cfg["state"]["selected"]
        item["title"] = _title(cfg[kind].get("title"), group.name)
        if kind == "icon":
            uses = cfg[kind].get("uses")
            if not isinstance(uses, list) or not uses or any(not isinstance(u, str) or u not in icons.USES for u in uses):
                raise logo.LogoError("用途无效")
            item["tags"].extend(uses)
            item["summary"] = "、".join(icons.USES[u] for u in uses)
    except (logo.LogoError, OSError):
        selected = ""
        item["warnings"].append(f"{_path(group)}/{kind}.toml 无法核实选定状态或用途")
    for vd in sorted(versions(group), key=lambda d: (d.name == selected, d.name), reverse=True):
        try:
            source = logo.asset_version_release(vd)
        except (logo.LogoError, OSError):
            source = ""
        if not source:
            item["warnings"].append(f"{_path(vd)}/notes.md 未能核实原稿依据")
        for name in names:
            if name == names[0] or (vd / name).is_file():
                _add(item, vd / name, vd.name, VARIANTS[name], vd.name == selected, source)
    if selected and not any(f["selected"] and f["path"].endswith("/" + names[0]) for f in item["files"]):
        item["warnings"].append(f"{_path(group)} 缺少选定稿 {selected}")
        for file in item["files"]:
            file["selected"] = False
    return item


def _selection_confirmed(md: Path, selected: str, history: tuple[dict, dict]) -> bool:
    """只核同组最后一次选定及其决策，不遍历项目的决策目录。"""
    try:
        raw = gif_check._snapshot(md)
        verify_bytes(md, raw, history)
        lines = logo.decode_utf8(raw, md).splitlines()
        # 与 logo.check_selection_record 的事件格式一致，跟进意见不改变已选稿。
        for i in reversed(range(len(lines))):
            event = re.fullmatch(r"### \d{4}-\d{2}-\d{2} (取消选定|选定) (v\d{3})(?:，改用 .+|，改用发布版式)?", lines[i])
            if not event:
                continue
            detail = lines[i + 1] if i + 1 < len(lines) else ""
            ref = logo.DECISION_REF_RE.search(detail)
            if event.groups() != ("选定", selected) or not detail.startswith("- **决策**") or not ref:
                return False
            decision = md.parent.parent.parent / "decisions" / ref[1]
            raw = gif_check._snapshot(decision)
            verify_bytes(decision, raw, history)
            return not logo.document_issues(_path(decision), logo.decode_utf8(raw, decision))
    except (OSError, ValueError, logo.LogoError):
        return False
    return False


def check_versions(item: dict, warnings: list[str], cache: dict) -> None:
    """只限制缺证的稿号，不影响同设计其他完整的发布或未选试排稿。"""
    kind, files = item["kind"], item["files"]
    if item.get("uid") or not files or kind not in {"logo", "icon", "motion", "tagline"}:
        return
    group = logo.PROJECTS / item["id"]
    try:
        history = brand_history(group, cache)
    except HistoryConflict:
        return  # describe 已逐件标为无法核对
    versions = {f["version"] for f in files}
    issues = {}
    # 与导出一样区分从未提供和原件丢失。只用本品牌已有的 HEAD 和暂存区清点结果。
    if kind == "logo":
        folder = group.parent / "releases"
        expected = {path for tree in history for path in tree if path.parent.name == "layouts"
                    and path.parent.parent.parent == folder and logo.is_layout_file(path.name)}
    else:
        names = next(names for k, _, _, names in GROUPS if k == kind)
        expected = {group / version / name for version in versions for name in names
                    if name == names[0] or any(group / version / name in tree for tree in history)}
        selected = next((f["version"] for f in files if f["selected"]), "")
        md = group / f"{kind}.md"
        if selected and not _selection_confirmed(md, selected, history):
            issues[selected] = [f"{_path(md)} 未能核实选定稿 {selected} 的选定记录和决策"]
    for path in sorted(expected - {logo.PROJECTS / f["path"] for f in files if not f.get("missing")}):
        version = path.parent.parent.name if kind == "logo" else path.parent.name
        if version in versions:
            issues.setdefault(version, []).append(f"{_path(path)} 原稿缺失或无法核对")
    if not issues:
        return
    for messages in issues.values():
        item["warnings"].extend(messages)
        warnings.extend(messages)
    for f in files:
        if f["version"] in issues:
            f.update(version_issue=True, selected=False, released=bool(f.get("historical")))
    if versions <= issues.keys():
        item["state"] = "issue"
    elif item.get("state") == "released" and not any(f["selected"] and f["released"] for f in files):
        del item["state"]


def _cover(group: Path, family: bool) -> dict:
    item = _item(group, "cover", group.name, "家族封面" if family else "品牌封面")
    platforms = covers.platforms_by_id()
    targets, live, source = [], [], ""
    try:
        cfg = covers.cover_cfg(group)
        c, st = cfg["cover"], cfg["state"]
        item["title"] = _title(c.get("title"), group.name)
        if family:
            members, releases = c.get("members"), c.get("releases")
            if (not isinstance(members, list) or not isinstance(releases, dict) or len(members) < 2 or
                    not all(isinstance(m, str) and logo.SLUG_RE.fullmatch(m) and isinstance(releases.get(m), str)
                            and logo.RELEASE_RE.fullmatch(releases[m]) for m in members) or len(set(members)) != len(members)):
                raise logo.LogoError("成员或发布无效")
            item["tags"].extend(members)
            source = " ".join(f"{m}:{releases[m]}" for m in members)
        elif "members" not in c:
            source = c["release"]
        else:
            raise logo.LogoError("品牌封面登记无效")
        if any(t not in platforms for t in c["platforms"]) or (st["status"] == "live") != bool(st["live_on"]):
            raise logo.LogoError("平台无效")
        targets = c["platforms"]
        live = st["live_on"] if st["status"] == "live" else []
        item.update(status=st["status"], live_on=live, platforms=targets,
                    state={"live": "released", "archived": "archived", "draft": "draft"}[st["status"]])
        if st.get("readme"):
            item["tags"].append("首页头图")
    except (logo.LogoError, OSError):
        item["warnings"].append(f"{_path(group)}/cover.toml 无法核实封面登记")
    files = covers.design_files(group)
    for ratio in covers.needed_ratios(targets):
        if group / f"{ratio}.svg" not in files:
            item["warnings"].append(f"{_path(group)} 缺少画幅稿 {ratio}.svg")
    for path in files:
        ratio, dark = covers.design_ratio(path)
        ids = [t for t in targets if platforms[t]["ratio"] == ratio]
        tags = ids + [platforms[t]["name"] for t in ids]
        _add(item, path, "", ratio + (" · 深色" if dark else ""), any(t in live for t in ids), source, tags,
             frame=ratio)
    item["files"].sort(key=lambda f: (not f["selected"], ".dark.svg" in f["path"]))
    return item


def _references(folder: Path, category: str):
    # 只列成对登记的图片，提示词、来源说明及使用条款仍留在各自的登记文件中。
    pairs = {}
    for f in sorted(folder.glob("*")):
        if re.fullmatch(r"\d{3}-[a-z0-9-]+", f.stem) and f.suffix in logo.CONCEPT_SUFFIXES | {".md"} and f.is_file():
            pairs.setdefault(f.stem, []).append(f)
    for stem, files in pairs.items():
        item = _item(folder / stem, "reference", f"{category} {stem}", category)
        item["state"] = "reference"
        images = [f for f in files if f.suffix != ".md"]
        if len(images) == 1 and len(files) == 2:
            _add(item, images[0], "", category)
        else:
            item["warnings"].append(f"{item['id']} 图片与登记说明没有一一对应")
        yield item


def _owners(project: str | None):
    # 只查一个对象时不使用 all_projects、all_series 或 Family，避免顺带读取其他项目及系列。
    for family, root, cfg in ((False, logo.PROJECTS, "project.toml"), (True, logo.PROJECTS / "_series", "series.toml")):
        if project is not None:
            if project.startswith("series:") != family:
                continue
            slugs = [project.removeprefix("series:")]
        else:
            slugs = sorted(f.name for f in root.iterdir()) if root.is_dir() else []
        for slug in slugs:
            if not logo.SLUG_RE.fullmatch(slug) or (not family and slug == "inbox"):
                continue
            path = root / slug / cfg
            if not path.parent.is_symlink() and not path.is_symlink() and path.is_file():
                yield family, path


def collect(project: str | None = None, *, cache=None) -> tuple[list[dict], list[str]]:
    """由 CLI 选仓并核实目录结构后调用。一个对象的登记损坏不影响其他对象。"""
    items, warnings = [], []
    cache = {} if cache is None else cache
    for family, path in _owners(project):
        folder, slug = path.parent, path.parent.name
        owner = "series:" + slug if family else slug
        issue = ""
        name, state, sid = slug, {}, ""
        try:
            cfg = logo.load_toml(path)
            meta = cfg["series" if family else "project"]
            if not isinstance(meta, dict) or meta.get("id" if family else "slug") != slug:
                raise logo.LogoError("登记与目录不符")
            name = _title(meta.get("name"), slug)
            if not family:
                state = cfg["state"]
                if not isinstance(state, dict) or not all(isinstance(state.get(k), str) and
                        (not state[k] or regex.fullmatch(state[k])) for k, regex in
                        (("selected_version", logo.VERSION_ID_RE), ("current_release", logo.RELEASE_RE))):
                    raise logo.LogoError("选定字段无效")
                sid = cfg["series"].get("id") if isinstance(cfg.get("series"), dict) else ""
        except (logo.LogoError, KeyError, OSError):
            state = {}
            issue = f"{_path(path)} 无法核实项目或系列配置"
            warnings.append(issue)
        try:
            head, index = brand_history(path, cache)
        except HistoryConflict:
            head, index = {}, {}
            warnings.append(f"{owner} 无法核对已提交和已暂存的原稿")
        found = []
        try:
            if not family:
                p = logo.Project(slug)
                # 派生稿分组也要找回工作树缺失的目录，复用本次项目实例的两份清点结果。
                p.committed_artwork = {f for f in head if f.suffix in {".toml", ".svg"}}
                p._indexed_artwork = {f for f in index if f.suffix in {".toml", ".svg"}}
                mark = _logo(p, state, name, head)
                warnings.extend(mark.get("notices", []))
                if mark["files"] or mark["warnings"]:
                    found.append(mark)
                for kind, groups, versions, names in GROUPS:
                    for group in groups(p):
                        found.append(_derived(kind, group, versions, names))
                found.extend(_references(folder / "concepts", "概念图"))
            for group in logo.project_subdirs(folder / "covers", covers.COVER_DIR_RE):
                found.append(_cover(group, family))
                found.extend(_references(group / "assets", "封面素材"))
        except (logo.LogoError, OSError):
            warnings.append(f"{owner} 部分原稿无法读取，请核对登记与文件")
        for item in found:
            item.update(project=owner, name=name)
            if cache.get(folder) is not None:
                for file in item["files"]:
                    original = logo.PROJECTS / file["path"]
                    if original not in index and original not in head:
                        file["untracked"] = True
            if issue:
                item["warnings"].append(issue)
                item["state"] = "issue"
                for file in item["files"]:
                    file["selected"] = False
            if isinstance(sid, str) and logo.SLUG_RE.fullmatch(sid):
                item["tags"].append("series:" + sid)
            warnings.extend(item["warnings"])
            if item["kind"] != "logo":
                warnings.extend(item.get("notices", []))
            items.append(item)
    return items, warnings
