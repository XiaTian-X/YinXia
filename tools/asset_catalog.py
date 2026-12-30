"""按已选择的设计仓查原件。清单即时重建，画廊只写本机缓存。"""
from __future__ import annotations

import datetime as dt
import json
import re
import unicodedata

import logo
import repositories

KINDS = {"logo": "品牌标志", "icon": "图标", "mark": "标识", "motion": "动效",
         "cover": "封面", "illustration": "插画", "template": "模板", "tagline": "标语图", "reference": "参考素材",
         "unknown": "类型待核"}
STATES = {"selected": "已选定", "released": "已发布", "historical": "历史发布", "draft": "未选定", "reference": "参考素材",
          "issue": "待核对", "archived": "已归档", "disabled": "已停用"}


def require_workspace():
    if repositories.kind(logo.PROJECTS) != "workspace":
        raise logo.LogoError("独立视觉资产只在 workspace 工作区管理")
    gi = logo.PROJECTS / ".gitignore"
    if not gi.is_file() or gi.read_bytes() != logo.visual_ignore():
        raise logo.LogoError(f"先核对设计仓和忽略规则，再用 {logo.cli_prefix()} assets init 启用视觉设计库")


def enable(args):
    if repositories.kind(logo.PROJECTS) != "workspace":
        raise logo.LogoError("single 仓库不启用共享设计库")
    path = logo.PROJECTS / ".gitignore"
    if not logo.known_project_ignore(path):
        raise logo.LogoError("忽略规则缺失或有自定义内容，未更改。请先核对 .gitignore 与系统模板")
    if path.read_bytes() == logo.visual_ignore():
        print("已启用视觉设计库")
        return
    if (logo.PROJECTS / "_visual").exists():
        raise logo.LogoError("保留目录 _visual 已存在。请先核对其中的内容，未更改忽略规则")
    logo.replace_documents({path: (logo.PROJECTS_GITIGNORE_TEMPLATE.read_bytes(), logo.visual_ignore())})
    print("已启用视觉设计库。请在设计仓核对并保存 .gitignore 的改动。")


def check(errors, warnings, staged):
    import visual_library
    import asset_links

    if staged and not any(p.startswith("_visual/") for p in logo.staged_project_paths()):
        return
    if repositories.kind(logo.PROJECTS, staged) != "workspace":
        errors.append("single 仓库不能包含 _visual 独立视觉资产")
        return
    gi = logo.PROJECTS / ".gitignore"
    if (logo.staged_bytes(gi) if staged else gi.read_bytes() if gi.is_file() else None) != logo.visual_ignore():
        errors.append("核对 _visual/ 所在设计仓的 .gitignore，须包含视觉设计库模板")
        return
    visual_library.check(errors, warnings, staged)
    asset_links.check(errors, warnings, staged)


def register(cmd):
    import visual_library

    cmd.description = "查找当前设计仓已创建的设计（含未选稿）。查找不更改设计或选定状态。"
    sub = cmd.add_subparsers(dest="assets_cmd", required=True)
    sub.add_parser("init", help="在工作区的标准 .gitignore 追加独立资产规则，无需另建品牌").set_defaults(fn=enable)
    visual_library.register(sub)
    for action, helptext in (("find", "按名称、标签、用途或稿号查找"), ("show", "查看单项的所有稿件、原件和引用"),
                             ("gallery", "在本机生成可筛选画廊、Markdown 清单和 JSON 索引")):
        parser = sub.add_parser(action, help=helptext, allow_abbrev=False)
        parser.set_defaults(fn=query)
        parser.add_argument("--json", action="store_true", help="用 JSON 返回结果")
        parser.add_argument("--project", help="只查指定品牌短名或 series:系列短名，不查共享库")
        if action == "show":
            parser.add_argument("id", help="完整设计键或独立设计的短名")
            continue
        parser.add_argument("query", nargs="*", help="多个检索词须同时满足")
        parser.add_argument("--kind", choices=KINDS, help="设计类型")
        parser.add_argument("--work", help="作品归属或引用的作品名。追查失效引用时加 --state issue")
        parser.add_argument("--episode", help="分集引用，沿用作品原编号")
        parser.add_argument("--frame", help="精确匹配引用目标画幅、原稿画幅或版式标签")
        parser.add_argument("--cut", help="精确匹配引用目标的剪辑版")
        parser.add_argument("--linked", action="store_true", help="只查有效引用，排除仅归属于该作品的稿件")
        parser.add_argument("--shared", action="store_true", help="工作区共享设计，不代表许可")
        parser.add_argument("--state", choices=STATES)
        parser.add_argument("--version", help="稿号或发布号")
        parser.add_argument("--form", choices=("static", "motion"))
        parser.add_argument("--format", choices=("svg", "png", "jpg", "webp", "gif"))
        parser.add_argument("--sort", choices=("relevance", "title", "recent"), default="relevance")
        parser.add_argument("--tag", action="append", default=[], help="按标签查找，可以重复指定")
        parser.add_argument("--limit", type=int, help="只返回前几项")
    import asset_links
    asset_links.register(sub)


def normalize(value):
    return unicodedata.normalize("NFKC", value).lower()


def _words(*parts):
    return normalize(" ".join(str(v) for v in parts if v))


def target_name(link):
    fields = (link["work"], link["episode"], link["frame"] and "画幅 " + link["frame"],
              link["cut"] and "剪辑版 " + link["cut"])
    return " · ".join(filter(None, fields))


def _index(item):
    files = item["files"]
    item.setdefault("tags", [])
    item.setdefault("links", [])
    item.setdefault("state", "reference" if item["kind"] == "reference" else
                    "selected" if any(f["selected"] for f in files) else "draft")
    item["updated"] = max((f.get("updated", "") for f in files), default="")
    common_title = "" if item.get("uid") and files else item["title"]
    item["search"] = _words(item["id"], item.get("uid"), common_title, item["kind"], KINDS[item["kind"]],
                            item.get("project") if not item.get("uid") else "", item.get("name"),
                            item.get("summary"), *item["tags"], "共享" if item.get("shared") else "")
    item["owner_search"] = _words(item.get("work"), item.get("episode"))
    for link in item["links"]:
        link["search"] = _words(link["work"], link["episode"], link["frame"], link["cut"])
    for f in files:
        f["search"] = _words(f["path"], f["version"], f["label"], *f.get("tags", []), f.get("size"),
                             *f.get("colors", []), "动态 动效 动画" if f["motion"] else "静态")


def collect(project=None):
    import asset_sources
    import asset_links
    import asset_previews
    import visual_library

    if project is not None and (project == "inbox" or not re.fullmatch(r"(?:series:)?[a-z0-9]+(?:-[a-z0-9]+)*", project)):
        raise logo.LogoError("请指定品牌短名或 series:系列短名")
    cache = {}
    items, warnings = asset_sources.collect(project, cache=cache)
    visual = (logo.PROJECTS / "_visual").exists()
    enabled = repositories.visual_enabled(logo.PROJECTS)
    if visual and not enabled:
        warnings.append("未启用视觉设计库，已跳过 _visual。请核实仓库模式及忽略规则")
    if not project and enabled:
        visual, issues = visual_library.collect()
        items.extend(visual)
        warnings.extend(issues)
    for item in items:
        for file in item["files"]:
            asset_previews.describe(file, warnings, cache=cache)
        current = item.get("state") == "released" and any(
            f["selected"] and f["path"].endswith("/primary.svg") and f.get("source")
            for f in item["files"])
        for file in item["files"]:
            file["released"] = bool(file.get("historical") or (file["selected"] and
                (item.get("state") == "released" and item["kind"] == "cover" or
                 current and file["version"].startswith("r"))))
        if item.get("warnings") or any(f.get("missing") for f in item["files"]):
            item["state"] = "issue"
        asset_sources.check_versions(item, warnings, cache)
    unresolved = asset_links.enrich(items, warnings, project) if enabled else []
    for item in items:
        _index(item)
    return {"repository": logo.REPOSITORY_ID, "generated": dt.datetime.now().isoformat(" ", timespec="seconds"),
            "items": items, "warnings": list(dict.fromkeys(warnings)), "unresolved": unresolved}


def one(data, key):
    hits = [i for i in data["items"] if key in (i["id"], i.get("uid")) or i["id"] == "_visual/" + key]
    if len(hits) != 1:
        raise logo.LogoError("设计不存在或无法唯一定位，请用 assets find 核实设计键与当前仓库")
    return hits[0]


def file_state(item, file):
    if file.get("version_issue") and not file.get("historical"):
        return "issue"
    if item["state"] == "issue" and item["kind"] == "logo" and file.get("released"):
        return "historical" if file.get("historical") else "released"
    if item["state"] not in {"selected", "draft", "released"}:
        return item["state"]
    if file.get("historical"):
        return "historical"
    return "released" if file.get("released") else "selected" if file.get("selected") else "draft"


def _eligible(item, file, args):
    if args.form and file.get("motion") != (args.form == "motion"):
        return False
    if args.version and args.version != file.get("version"):
        return False
    if args.format and args.format != file.get("path", "").rsplit(".", 1)[-1].lower().replace("jpeg", "jpg"):
        return False
    tags = {normalize(t) for t in item["tags"] + file.get("tags", [])}
    return all(normalize(t) in tags for t in args.tag)


def _scope(row, args):
    return ((not args.work or args.work == row.get("work"))
            and (not args.episode or args.episode == row.get("episode")))


def _target(link, args, rest):
    return (_scope(link, args) and (not args.frame or args.frame == link["frame"])
            and (not args.cut or args.cut == link["cut"]) and all(w in link["search"] for w in rest))


def _issues(item, args, words):
    """旧引用只有当时的登记证据。不能借现稿的标签、原件或引用目标来命中。"""
    if args.linked or args.state not in (None, "issue"):
        return []
    result = []
    for n, link in enumerate(item["links"]):
        if link["valid"]:
            continue
        common = _words(link["id"], link["uid"], link["path"], link["version"])
        if not _target(link, args, [w for w in words if w not in common]):
            continue
        old = link if link["uid"] else dict(link, motion=item["kind"] == "motion")
        if _eligible({"tags": []}, old, args):
            result.append(n)
    return result


def _history_item(item, issues):
    """失效引用只携带登记时能核对的字段。标题、许可和检索注记可能都已换稿。"""
    links = [item["links"][n] for n in issues]
    key = item["id"]
    kind = item["kind"] if all(link["uid"] == item.get("uid", "") for link in links) else "unknown"
    old = dict(id=key, title=key, kind=kind, project="" if links[0]["uid"] else item["project"],
               state="issue", files=[], links=links, link_issue=True, history_only=True,
               matched_issues=list(range(len(links))))
    _index(old)
    return old


def _missing_items(data):
    """原设计整个缺失时，只从已核对过结构的旧记录还原可知字段。"""
    known = {i["id"] for i in data["items"]}
    missing = {}
    for link in data["unresolved"]:
        key = link["id"]
        if link["op"] != "link" or key in known:
            continue
        parts = key.split("/")
        if link["uid"]:
            kind, project = "unknown", ""
        else:
            kind = "logo" if len(parts) == 2 else parts[-2].removesuffix("s")
            project = "series:" + parts[1] if parts[0] == "_series" else parts[0]
        item = missing.setdefault(key, dict(id=key, title=key, kind=kind, project=project, state="issue",
                                            files=[], links=[], link_issue=True, history_only=True))
        item["links"].append(dict(link, valid=False, candidates=0))
    for item in missing.values():
        _index(item)
        yield item


def _match(item, file, args, words):
    state = file_state(item, file)
    # 对象、文件的公共词可以复用，余下各词必须落在同一次引用或同一个归属上。
    common = item["search"] + " " + file.get("search", "")
    rest = [w for w in words if w not in common]
    owner = bool(not args.linked and not args.cut and _scope(item, args)
                 and (not args.frame or args.frame in (file.get("frame"), file.get("label")))
                 and all(w in item["owner_search"] for w in rest))
    links = [n for n, link in enumerate(item["links"])
             if link["valid"] and link["path"] == file.get("path") and _target(link, args, rest)]
    reason = ""
    pinned = bool(links and (args.work or args.episode or args.linked or args.frame or args.cut or not owner))
    if pinned:
        reason = "本集引用" if args.episode else "作品引用" if args.work else "固定引用"
    elif owner and (args.work or args.episode):
        reason = "归属本集" if args.episode else "归属作品"
    if any(item["links"][n]["candidates"] > 1 for n in links):
        reason = (reason + " · " if reason else "") + "多稿候选"
    file.update(matched_links=links, matched_owner=owner, hit_reason=reason, pinned=pinned)
    status = (not args.state or args.state == state or (args.state == "issue" and file.get("version_issue"))
              or (args.state == "released" and state == "historical")
              or (args.state == "selected" and state == "released" and file.get("selected")))
    return bool(status and (owner or links) and _eligible(item, file, args))


def filter_items(data, args):
    if args.limit is not None and args.limit < 1:
        raise logo.LogoError("--limit 须为正整数")
    for name in ("work", "episode", "frame", "cut", "version", "tag"):
        v = getattr(args, name)
        if any(not s.strip() or s != s.strip() for s in (v if isinstance(v, list) else [v]) if s is not None):
            raise logo.LogoError(f"--{name} 请填写完整值，不留首尾空格")
    query = normalize(" ".join(args.query)).strip()
    words = query.split()
    matches = []
    history = args.state == "issue"
    scoped = args.work or args.episode or args.cut or args.frame
    missing = list(_missing_items(data)) if not args.linked and args.state in (None, "issue") else []
    for item in data["items"] + missing:
        if (args.kind and item["kind"] != args.kind) or (args.shared and not item.get("shared")):
            continue
        if item.get("link_issue"):
            issues = item["matched_issues"] = _issues(item, args, words)
            if item.get("history_only") or history and (issues or scoped or item["state"] != "issue"):
                if not issues:
                    continue
                item = _history_item(item, issues)
                if history:
                    matches.append(item)
                elif args.assets_cmd == "gallery":
                    data.setdefault("orphan_issues", []).append(item)
                continue
        files = item["files"]
        for f in files:
            f["matched"] = _match(item, f, args, words)
        files.sort(key=lambda f: not f["pinned"])
        if args.sort == "recent":
            files.sort(key=lambda f: f.get("updated", ""), reverse=True)
        first = next((f for f in files if f["matched"]), None)
        if first and first.get("title"):
            item["title"] = first["title"]
        if first and words and not scoped and not args.linked and any(
                link["valid"] and link["path"] != first["path"] for link in item["links"]):
            item["pin_hint"] = "另有固定稿，请用 --work、--episode 和 --linked 查原引用，实际采用待核。"
        if first or (not files and _match(item, {}, args, words)):
            matches.append(item)

    def order(i):
        title = normalize(i["title"])
        exact = query and query in (title, normalize(i["id"]), normalize(i["id"].split("/")[-1]))
        first = next((f for f in i["files"] if f["matched"]), {})
        return (i["state"] in {"disabled", "archived"}, not first.get("pinned"),
                not exact, i["kind"] == "reference", not first.get("selected"), title, i["id"])

    matches.sort(key=order)
    if args.sort == "title":
        matches.sort(key=lambda i: normalize(i["title"]))
    if args.sort == "recent":
        matches.sort(key=lambda i: max((f.get("updated", "") for f in i["files"] if f["matched"]),
                                       default=""), reverse=True)
    data["sort"] = args.sort
    data["total"] = len(matches)
    data["items"] = matches[:args.limit]
    if history or args.linked or scoped:
        def identity(link):
            return tuple(link[k] for k in ("id", "path", "sha256", "work", "episode", "frame", "cut"))
        shown = {item["id"] for item in data["items"] if not item.get("history_only")}
        pins = {identity(i["links"][n]) for i in data["items"] for n in i.get("matched_issues", [])}
        data["unresolved"] = [l for l in data["unresolved"] if
                              (identity(l) in pins if l["op"] == "link" else l["id"] in shown)]


def query(args):
    data = collect(getattr(args, "project", None))
    if args.assets_cmd == "show":
        data["items"] = [one(data, args.id)]
        data["total"] = 1
    else:
        filter_items(data, args)
    if args.assets_cmd == "gallery":
        import asset_previews
        result = asset_previews.publish(data)
        if args.json:
            print(json.dumps(result, ensure_ascii=False))
        else:
            print(f"画廊（{len(data['items'])} 项）：{result['html']}\n清单：{result['markdown']}\n索引：{result['json']}")
            for msg in data["warnings"]:
                print(f"⚠ {msg}")
    elif args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        print(f"{data['repository']} · {data['total']} 项匹配，显示 {len(data['items'])} 项")
        for item in data["items"]:
            files = [f for f in item["files"] if f.get("matched", True)]
            owner = () if item.get("history_only") else (
                item.get("name") or item.get("project"), item.get("work"), item.get("episode"))
            count = f"{len(item['links'])} 条原引用待核" if item.get("history_only") else f"{len(files)} 份匹配"
            print(f"\n{item['id']}  {item['title']}  {KINDS[item['kind']]} · {count}  "
                  + " ".join(dict.fromkeys(filter(None, owner))))
            for f in files if args.assets_cmd == "show" else files[:1]:
                title = f.get("title", "") if f.get("title") != item["title"] else ""
                parts = (STATES[file_state(item, f)], f.get("hit_reason"), f["version"], title, f["label"], f["path"],
                         "仅本地（未跟踪）" if f.get("untracked") else "")
                print("  " + "  ".join(filter(None, parts)))
                if args.assets_cmd == "show":
                    print(f"    SHA-256 {f.get('sha256') or '待核对'}  {f.get('size', '')}  {f.get('rights', '')}")
            if item.get("pin_hint"):
                print("  " + item["pin_hint"])
            matched = {n for f in files for n in f.get("matched_links", [])} | set(item.get("matched_issues", []))
            for n, link in enumerate(item["links"]):
                if args.assets_cmd != "show" and n not in matched:
                    continue
                label = "待复核" if not link["valid"] else "多稿候选" if link["candidates"] > 1 else "引用"
                target = (target_name(link), link["version"], link["path"])
                print("  " + label + "  " + "  ".join(filter(None, target)))
                if not link["valid"]:
                    print("    原件 SHA-256 " + link["sha256"])
        for msg in data["warnings"]:
            print(f"⚠ {msg}")
