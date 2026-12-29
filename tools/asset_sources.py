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
         historical_sha=None) -> None:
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
    item["files"].append(file)


def _release_tree(p: logo.Project) -> dict[Path, str]:
    """只清点本项目的一次 HEAD，不把暂存的新发布、追加版式当成历史稿。"""
    if not logo.projects_repo_ready():
        return {}
    tree = logo.git("ls-tree", "-rz", "HEAD", "--", f"{p.slug}/releases/", f"{p.slug}/decisions/",
                    check=False, repo="projects")
    if tree.returncode:
        if not logo.git("rev-parse", "--verify", "HEAD", check=False, repo="projects").returncode:
            raise logo.LogoError("无法核对发布历史")
        return {}
    blobs = {}
    for entry in filter(None, tree.stdout.decode().split("\0")):
        meta, name = entry.split("\t", 1)
        mode, _, oid = meta.split()
        if mode in ("100644", "100755"):
            blobs[logo.PROJECTS / name] = oid
    return blobs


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


def _logo(p: logo.Project, state: dict, name: str) -> dict:
    item = _item(p.dir / "logo", "logo", f"{name} Logo", "品牌标志")
    selected, current = state.get("selected_version"), state.get("current_release")
    releases = p.releases()
    try:
        blobs = _release_tree(p) if any(rd.name != current for rd in releases) else {}
    except (OSError, logo.LogoError, UnicodeError):
        blobs = {}
        item.setdefault("notices", []).append(f"{p.slug} 无法读取历史发布记录")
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
        _add(item, path, "", ratio + (" · 深色" if dark else ""), any(t in live for t in ids), source, tags)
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


def collect(project: str | None = None) -> tuple[list[dict], list[str]]:
    """由 CLI 选仓并核实目录结构后调用。一个对象的登记损坏不影响其他对象。"""
    items, warnings = [], []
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
        found = []
        try:
            if not family:
                p = logo.Project(slug)
                mark = _logo(p, state, name)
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
