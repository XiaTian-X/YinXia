"""为视觉资产补检索信息和固定引用。原有品牌记录仍决定选定、发布和生效状态。"""
from __future__ import annotations

from collections import Counter, defaultdict
import hashlib
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import logo

LOG = "_visual/links.jsonl"
PIN = {"id", "uid", "version", "path", "sha256", "dependencies"}
TARGET = {"work", "episode", "frame", "cut"}
DESCRIPTION = {"tags", "summary", "work", "episode", "state"}
DIGEST = re.compile("[a-f0-9]{64}")


def _text(value):
    return isinstance(value, str) and len(value) <= 500 and value == value.strip() and (not value or value.isprintable())


def _unique(pairs):
    row = dict(pairs)
    if len(row) != len(pairs):
        raise ValueError
    return row


def _verify(row):
    if not isinstance(row, dict):
        raise ValueError
    op = row.get("op")
    if op not in ("link", "unlink", "describe"):
        raise ValueError
    fields = PIN | (DESCRIPTION if op == "describe" else TARGET)
    extra = {"previous", "selections"} if op == "describe" else set()
    if set(row) - extra != fields | {"op"} or not all(_text(row[key]) for key in fields - {"tags", "dependencies"}):
        raise ValueError
    path, ident = row["path"], row["id"]
    if (not path or not ident or not logo.path_allowed(path, "projects") or
            not path.endswith((".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg")) or
            not DIGEST.fullmatch(row["sha256"]) or (row["episode"] and not row["work"])):
        raise ValueError
    if path.startswith("_visual/"):
        if not re.fullmatch("[0-9a-f]{32}", row["uid"]) or not logo.VISUAL_ORIGINAL.fullmatch(path):
            raise ValueError
    elif row["uid"] or re.match(r"^[a-z0-9-]+/latest/", path):
        raise ValueError
    # 从原件路径反推设计身份和稿号，防止把同名前缀或别的画幅当成目标。
    parts = path.split("/")
    if parts[0] == "_visual":
        identity, version = "/".join(parts[:-2]), parts[-2]
    elif parts[-2] in {"concepts", "assets"}:
        if op != "describe":
            raise ValueError
        identity, version = path.rsplit(".", 1)[0], ""
    elif len(parts) >= 4 and parts[-3] == "covers":
        identity, version = "/".join(parts[:-1]), ""
    elif parts[1] in {"icons", "taglines", "motions"}:
        identity, version = "/".join(parts[:-2]), parts[-2]
    elif parts[1] == "directions":
        identity, version = parts[0] + "/logo", parts[2][0] + "-" + parts[3]
    elif parts[1] == "releases":
        identity, version = parts[0] + "/logo", parts[2]
    else:
        raise ValueError
    if (ident, row["version"]) != (identity, version):
        raise ValueError
    deps = row["dependencies"]
    if not isinstance(deps, dict) or not all(_text(k) and _text(v) and DIGEST.fullmatch(v) for k, v in deps.items()):
        raise ValueError
    if op == "describe":
        for key in extra & row.keys():
            if not _text(row[key]) or not DIGEST.fullmatch(row[key]):
                raise ValueError
        if "selections" in row and (not row["uid"] or row["state"] not in STOPPED):
            raise ValueError
        if (row["state"] not in ("", "active", "archived", "disabled") or not isinstance(row["tags"], list)
                or any(not _text(t) or not t for t in row["tags"]) or (row["uid"] and row["work"])):
            raise ValueError
    elif not row["work"]:
        raise ValueError


STOPPED = {"disabled", "archived"}


def _scope_matches(owner, row):
    """作品专用设计可在本作品复用；已指定分集时还须同集。"""
    return (not owner.get("work") or (owner["work"] == row["work"] and
            (not owner.get("episode") or owner["episode"] == row["episode"])))


def _permitted_at_link(previous, row):
    return previous.get("state") not in STOPPED and _scope_matches(previous, row)


def _events(blob):
    if blob and not blob.endswith(b"\n"):
        raise ValueError("记录末尾不完整")
    for line in blob.decode("utf-8").splitlines():
        row = json.loads(line, object_pairs_hook=_unique)
        _verify(row)
        yield row


def _link_key(row):
    return tuple(row[k] for k in ("id", "work", "episode", "frame", "cut", "path", "sha256"))


def _records(blob, visit=None):
    links, descriptions = {}, {}
    for index, row in enumerate(_events(blob)):
        if visit:
            visit(index, row, descriptions.get(row["id"], {}))
        if row["op"] == "describe":
            descriptions[row["id"]] = row
        else:
            key = _link_key(row)
            if row["op"] == "link":
                if key in links and row != links[key]:
                    raise ValueError("相同原件的依赖发生变化，请核实并先解除旧引用")
                links[key] = row
            elif key in links and dict(row, op="link") == links[key]:
                del links[key]
            else:
                raise ValueError("找不到对应引用")
    return list(descriptions.values()) + list(links.values())


def _read(staged=False):
    path = logo.PROJECTS / LOG
    if staged:
        return logo.staged_bytes(path) or b""
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise logo.LogoError("设计引用须为普通文件")
    blob = path.read_bytes() if path.exists() else b""
    head = logo.head_bytes(path) or b""
    index = logo.staged_bytes(path) or b""
    if not index.startswith(head) or not blob.startswith(index):
        raise logo.LogoError("设计引用历史已缺失或有改动，请先恢复原记录")
    return blob


def _same(row, file):
    return (file is not None and not file.get("missing") and file["version"] == row["version"]
            and file.get("sha256") == row["sha256"] and file.get("dependencies", {}) == row["dependencies"])


def _basis(previous):
    """同一设计的前一条注记含自己的前序依据。与其他设计的提交顺序无关。"""
    raw = json.dumps(previous, ensure_ascii=False, sort_keys=True).encode()
    return hashlib.sha256(raw).hexdigest()


def _selection_digest(ident, staged=False, before=None):
    """只核对停用前的完整选稿前缀，允许恢复后继续追加。"""
    import gif_check

    path = logo.PROJECTS / ident / "selections.jsonl"
    if staged:
        raw = logo.staged_bytes(path) or b""
    else:
        raw = gif_check._snapshot(path) if path.exists() or path.is_symlink() else b""
    digest = hashlib.sha256()
    for line in raw.splitlines(keepends=True):
        event = json.loads(line, object_pairs_hook=_unique)
        marker = event.get("description_index", 0) if isinstance(event, dict) else None
        if type(marker) is not int or marker < 0:
            raise ValueError
        if before is not None and marker >= before:
            break
        digest.update(line)
    return digest.hexdigest()


def _conflicts(blob, prior, staged=False, prefix=""):
    """旧版已提交注记原样保留。分支带来的整行旧状态不能充当本次恢复。"""
    previous, counts, issues = {}, Counter(), {}
    first = prior.count(b"\n")
    for i, row in enumerate(_events(blob)):
        if row["op"] != "describe" or not row["path"].startswith(prefix):
            continue
        key = row["id"]
        counts[key] += 1
        if i >= first or "previous" in row:
            if row.get("previous") != _basis(previous.get(key, {})):
                issues[key] = f"{key} 注记与前次记录不符，请保留分支差异，核对停用和归属后重新登记"
            elif i >= first and row["uid"] and row["state"] in STOPPED:
                try:
                    digest = _selection_digest(key, staged, before=counts[key])
                except (ValueError, OSError, RecursionError, logo.LogoError):
                    digest = None
                if not digest or digest != row.get("selections"):
                    issues[key] = f"{key} 停用或归档前的选稿记录不一致，请核实后将选稿与注记一起暂存提交"
        previous[key] = row
    return issues


def _is_cover(row):
    path = Path(row["path"])
    return not row["uid"] and path.parent.parent.name == "covers" and path.suffix == ".svg"


def _cover_available(row, staged=False, commit=None):
    if not _is_cover(row):
        return True
    import covers

    def historical(path):
        spec = commit + ":" + path.relative_to(logo.PROJECTS).as_posix()
        result = logo.git("cat-file", "blob", spec, repo="projects", check=False)
        return None if result.returncode else result.stdout

    try:
        read = historical if commit else logo.staged_bytes if staged else None
        cfg = covers.cover_cfg(logo.PROJECTS / Path(row["path"]).parent, read)
        return cfg["state"]["status"] != "archived"
    except (logo.LogoError, OSError):
        return False


def _introduced(indices, first):
    """查出日志中指定行进入本分支的提交。历史不全或曾经改写时，不从现状倒推出当时的状态。"""
    if not indices:
        return {}
    shallow = logo.git("rev-parse", "--is-shallow-repository", repo="projects", check=False)
    boundary = b""
    if shallow.stdout.strip() != b"false":
        roots = logo.git("rev-list", "--first-parent", "--max-parents=0", "HEAD", repo="projects", check=False)
        if roots.returncode or not roots.stdout:
            return {}
        boundary = roots.stdout.strip()
    # 只追加的共享日志按第一父新增行数定位，不扫描其他项目的封面或设计目录。
    history = logo.git("log", "--first-parent", "--diff-merges=first-parent", "--no-renames",
                       "--no-ext-diff", "--no-textconv", "--no-notes", "--format=%H", "--numstat",
                       "HEAD", "--", LOG, repo="projects", check=False)
    end, commit, origins = first, "", {}
    for line in history.stdout.splitlines() if not history.returncode else ():
        if not line:
            continue
        if re.fullmatch(rb"[0-9a-f]{40,64}", line):
            if line == boundary:
                break
            commit = line.decode()
            continue
        stat = line.split(b"\t")
        if not commit or len(stat) != 3 or not stat[0].isdigit() or stat[1:] != [b"0", LOG.encode()]:
            break  # 日志曾改写，不能靠行数猜测更早的引用
        start = end - int(stat[0])
        if start < 0:
            break
        for index in range(start, end):
            if index in indices:
                origins[index] = commit
        if len(origins) == len(indices):
            break
        end = start
    return origins


def _cover_conflicts(rows, positions, first, staged=False):
    """只验证仍有效的封面引用。重放或快进可能没有经过合并钩子，要核对该行进入本分支时的封面状态。"""
    pending, rejected = {}, set()
    for row in rows:
        index = positions.get(_link_key(row)) if row["op"] == "link" else None
        if index is None:
            continue
        if index < first:
            pending[index] = row
        elif not _cover_available(row, staged):
            rejected.add(_link_key(row))
    known = {}
    origins = _introduced(pending, first)
    for index, row in pending.items():
        commit = origins.get(index)
        key = (commit, row["id"])
        if key not in known:
            known[key] = commit and _cover_available(row, commit=commit)
        if not known[key]:
            rejected.add(_link_key(row))
    return rejected


def enrich(items, warnings, project):
    by_id = {i["id"]: i for i in items}
    rejected, positions = set(), {}
    prefix = project.replace("series:", "_series/") + "/" if project else ""

    def inspect(index, row, previous):
        if row["op"] == "link" and row["path"].startswith(prefix):
            if _permitted_at_link(previous, row):
                rejected.discard(_link_key(row))
            else:
                rejected.add(_link_key(row))
            if _is_cover(row):
                positions[_link_key(row)] = index

    try:
        blob = _read()
        prior = logo.head_bytes(logo.PROJECTS / LOG) or b""
        first = prior.count(b"\n")
        conflicts = _conflicts(blob, prior, prefix=prefix)
        rows = _records(blob, visit=inspect)
        rejected.update(_cover_conflicts(rows, positions, first))
    except (ValueError, OSError, RecursionError, logo.LogoError):
        warnings.append("设计引用记录无法核实，未采用任何检索注记或引用")
        for item in items:
            item["state"] = "issue"
        return []
    for key, issue in conflicts.items():
        if key in by_id:
            item = by_id[key]
            item.update(state="issue", history_issue=True)
            item["warnings"].append(issue)
            warnings.append(issue)
            if item.get("uid"):
                for file in item["files"]:
                    file["selected"] = False
    unresolved = []
    for row in rows:
        item = by_id.get(row["id"])
        if project and not row["path"].startswith(prefix):
            continue
        file = next((f for f in item["files"] if f["path"] == row["path"]), None) if item else None
        valid = bool(item and not item.get("history_issue") and item.get("uid", "") == row["uid"]
                     and _same(row, file))
        if row["op"] == "link" and valid:
            # 独立稿的归属随原件冻结。品牌注记只限定登记当时的引用，不倒推旧决定。
            valid = (not file.get("version_issue") and (not row["uid"] or _scope_matches(item, row))
                     and _link_key(row) not in rejected)
        if not valid:
            warnings.append(f"{row['id']} 的原件、归属或引用状态有变化，请复核")
            unresolved.append(row)
        if not item:
            continue
        if row["op"] == "link":
            item.setdefault("links", []).append(dict(row, valid=valid))
            if not valid:
                item["link_issue"] = True
        elif not valid:
            item["state"] = "issue"
            item["warnings"].append("原检索注记依据已变化，请核实归属和停用状态后重新登记")
        else:
            item.setdefault("tags", []).extend(row["tags"])
            if row["work"]:
                item.update(work=row["work"], episode=row["episode"])
            if row["summary"]:
                item["summary"] = row["summary"]
            if row["state"] in STOPPED and item.get("state") != "issue":
                item["state"] = row["state"]
    for item in items:
        links = item.get("links", [])
        counts = Counter(_target(link) for link in links if link["valid"])
        for link in links:
            link["candidates"] = counts[_target(link)] if link["valid"] else 0
    return unresolved


def _target(row):
    return (row["work"], row["episode"], row["frame"], row["cut"])


def _descriptions(blob):
    result = defaultdict(list)
    for row in _events(blob):
        if row["op"] == "describe":
            result[row["id"]].append(row)
    return result


def ensure_selectable(key, records):
    """选稿绑定当时的注记次序。先选后停用和先停用再选在同一批提交中也可区分。"""
    try:
        blob = _read()
        _records(blob)
        ident = "_visual/" + key
        prior = logo.head_bytes(logo.PROJECTS / LOG) or b""
        if problem := _conflicts(blob, prior, prefix=ident + "/").get(ident):
            raise logo.LogoError(problem)
        entries = _descriptions(blob)[ident]
    except (OSError, ValueError, RecursionError):
        raise logo.LogoError("设计注记无法核对，请先检查原记录")
    if entries:
        row = entries[-1]
        record = records.get(row["version"])
        if (not record or record["uid"] != row["uid"] or record["sha256"] != row["sha256"]
                or row["dependencies"] != {"record.json": record["record_sha256"]}):
            raise logo.LogoError("请先核对原设计和注记")
        if row["state"] in STOPPED:
            raise logo.LogoError("已停用或归档，请核准后用 assets describe 恢复再选稿")
    return len(entries), _basis(entries[-1] if entries else {})


def selection_context(staged=False, only=None):
    """仅为旧格式的停用决定从当时的提交补查选稿前缀，不修改原日志或注记依据。"""
    blob = _read(staged)
    result, legacy = defaultdict(list), {}
    for n, row in enumerate(_events(blob)):
        if row["op"] != "describe" or not row["uid"] or only and row["id"] != only:
            continue
        result[row["id"]].append(row)
        if row["state"] in STOPPED and "selections" not in row:
            legacy[n] = row
    if legacy:
        first = (logo.head_bytes(logo.PROJECTS / LOG) or b"").count(b"\n")
        origins = _introduced(legacy, first)
        for index, row in legacy.items():
            # 找不到原提交时保持待核，不能用今天的选稿替代。
            row["selections"] = None
            if commit := origins.get(index):
                path = row["id"] + "/selections.jsonl"
                tree = logo.git("ls-tree", "-z", commit, "--", path, repo="projects", check=False)
                if tree.returncode:
                    continue
                data = b""
                if tree.stdout:
                    log = logo.git("cat-file", "blob", f"{commit}:{path}", repo="projects", check=False)
                    if log.returncode:
                        continue
                    data = log.stdout
                row["selections"] = hashlib.sha256(data).hexdigest()
    return result


def _usable(event, entries, minimum):
    marker = event.get("description_index", 0)
    return (type(marker) is int and minimum <= marker <= len(entries)
            and (not marker or entries[marker - 1]["state"] not in STOPPED)
            and ((not marker and "description_basis" not in event)
                 or event.get("description_basis") == _basis(entries[marker - 1] if marker else {})))


def choice_order(log, entries, parse):
    """停用时保存的摘要界定了此前已有的决定。重放到该前缀之后的旧决定不能随恢复而生效。"""
    stops = {row["selections"]: n for n, row in enumerate(entries, 1) if "selections" in row}
    digest = hashlib.sha256()
    minimum = 0
    for line in log.splitlines(keepends=True):
        minimum = max(minimum, stops.pop(digest.hexdigest(), 0))
        digest.update(line)
        event = parse(line)
        valid = _usable(event, entries, minimum)
        if valid:
            minimum = event.get("description_index", 0)
        yield event, valid
    stops.pop(digest.hexdigest(), None)
    if stops:
        raise logo.LogoError("停用时的选稿依据与原记录不符")


def selection_issues(staged, additions):
    """旧选稿不倒推失效。只核新增决定，不能借旧的活动状态跨过已提交的停用。"""
    if not additions:
        return {}
    issues = {}
    try:
        baseline = _descriptions(logo.head_bytes(logo.PROJECTS / LOG) or b"")
        latest = _descriptions(_read(staged))
        for ident, added in additions.items():
            entries = latest[ident]
            # 补标签等普通注记可先于早已做出的选择单独提交。只有已提交的
            # 停用或归档才使旧状态不再能证明本次选择，恢复后须有更新的依据。
            minimum = max((n for n, row in enumerate(baseline[ident], 1)
                           if row["state"] in STOPPED), default=0)
            for line in added.splitlines():
                event = json.loads(line, object_pairs_hook=_unique)
                if not _usable(event, entries, minimum):
                    issues[ident] = (f"{ident} 新选稿缺少当时可用的清单状态，请保留未提交的差异，"
                                     "按 README 的“恢复选稿记录”核对后再处理")
                    break
                minimum = event.get("description_index", 0)
    except (OSError, ValueError, RecursionError, AttributeError, logo.LogoError):
        return {ident: f"{ident} 无法复核选稿时的清单状态，请核对注记与决定记录" for ident in additions}
    return issues


def _matches_original(row, staged, cache):
    from asset_previews import snapshot
    try:
        raw, deps = snapshot(row["path"], staged=staged, cache=cache)
        if hashlib.sha256(raw).hexdigest() != row["sha256"] or deps != row["dependencies"]:
            return False
        if row["uid"]:
            cfg = logo.PROJECTS / Path(row["path"]).with_name("record.json")
            record = json.loads(logo.staged_bytes(cfg) if staged else cfg.read_bytes(), object_pairs_hook=_unique)
            return (record["uid"] == row["uid"] and record["version"] == row["version"]
                    and (row["op"] != "link" or _scope_matches(record, row)))
        return True
    except (OSError, ValueError, KeyError, TypeError, ET.ParseError, logo.LogoError):
        return False


def check(errors, warnings, staged):
    try:
        blob = _read(staged)
        prior = logo.head_bytes(logo.PROJECTS / LOG) or b""
        if not blob.startswith(prior):
            raise ValueError
        first = prior.count(b"\n")
        additions = []
        positions = {}
        cache = {}
        errors.extend(_conflicts(blob, prior, staged).values())

        def verify_new(index, row, previous):
            if row["op"] == "link" and _is_cover(row):
                positions[_link_key(row)] = index
            if index < first or row["op"] == "unlink":
                return
            additions.append(row)
            if not _matches_original(row, staged, cache):
                errors.append(f"{row['path']} 与新增设计引用不符，请核对原件、依赖与作品归属")
            if row["op"] == "link":
                if (not _permitted_at_link(previous, row)
                        or previous and not _matches_original(previous, staged, cache)):
                    errors.append(f"{row['id']} 新增引用时已停用、归档或归属无法核对")
            elif previous.get("state") in STOPPED and not row["state"]:
                errors.append(f"{row['id']} 恢复时须明确指定清单状态")

        # 先逐行核实新增历史，再只对仍然生效的旧记录报告变更。
        rows = _records(blob, visit=verify_new)
        rejected = _cover_conflicts(rows, positions, first, staged)
        for row in rows:
            if row["op"] == "link" and _link_key(row) in rejected:
                if positions[_link_key(row)] >= first:
                    errors.append(f"{row['id']} 新增引用时封面已归档或无法核对")
                else:
                    warnings.append(f"{row['id']} 原引用建立时封面已归档或无法核对，请核实后解除对应引用")
            if row not in additions and not _matches_original(row, staged, cache):
                warnings.append(f"{row['path']} 与原有设计引用不符，请核对")
    except (OSError, ValueError, RecursionError, logo.LogoError):
        errors.append(f"{LOG} 记录不完整或格式有误，请核对原件")


def _append(old, row):
    new = old + (json.dumps(row, sort_keys=True, ensure_ascii=False) + "\n").encode()
    try:
        _records(new)
    except (ValueError, RecursionError):
        raise logo.LogoError("请核对名称、标签及引用。使用单行短文本，分集须同时指定作品。")
    path = logo.PROJECTS / LOG
    def verify():
        if row["op"] != "unlink":
            from asset_previews import snapshot
            try:
                raw, deps = snapshot(row["path"])
                if hashlib.sha256(raw).hexdigest() != row["sha256"] or deps != row["dependencies"]:
                    raise ValueError
                if "selections" in row and row["selections"] != _selection_digest(row["id"]):
                    raise ValueError
                if row["op"] == "link" and not _cover_available(row):
                    raise ValueError
            except (OSError, ValueError, ET.ParseError, logo.LogoError):
                raise logo.LogoError("写入前原件或素材有变化，请重新核对")
    path.parent.mkdir(exist_ok=True)
    logo.replace_documents({path: (old or None, new)}, verify_inputs=verify)


def change(a):
    from asset_catalog import collect, one, require_workspace

    require_workspace()
    old = _read()
    try:
        rows = _records(old)
    except (ValueError, RecursionError):
        raise logo.LogoError(f"无法核实 {LOG}，请先检查现有记录")
    target = {key: getattr(a, key, "") for key in TARGET}
    if a.assets_cmd == "unlink":
        hits = [r for r in rows if r["op"] == "link" and r["id"] == a.id and
                all(r[k] == v for k, v in target.items()) and r["path"] == a.file and r["sha256"] == a.sha256]
        if len(hits) != 1:
            raise logo.LogoError("请核对原引用的完整设计键、文件、摘要和目标")
        _append(old, dict(hits[0], op="unlink"))
        print("已解除指定的设计引用，未删除设计")
        return
    item = one(collect(), a.id)
    if item.get("history_issue"):
        raise logo.LogoError("原件或选稿历史有变化，请先核对和恢复：" + "、".join(item["warnings"]))
    if a.assets_cmd == "link":
        if not (a.version or a.file):
            raise logo.LogoError("请明确指定原件或稿号")
        if item["kind"] == "reference" or item.get("state") in ("archived", "disabled", "issue"):
            raise logo.LogoError("参考素材、已停用、归档或待核对的设计不能直接引用")
        if not _scope_matches(item, target):
            raise logo.LogoError("此项有指定作品或分集，请核对范围。跨作品复用应选择共享设计")
        hits = [f for f in item["files"] if (not a.version or f["version"] == a.version)
                and (not a.file or f["path"] == a.file)]
        if len(hits) != 1:
            raise logo.LogoError("没有唯一原件，请用 assets show 核对后以 --file 指定具体画幅或版式")
        file = hits[0]
        if file.get("version_issue"):
            raise logo.LogoError("本稿的原件或选定依据待核对，请先核实并恢复")
        if a.sha256 is not None and a.sha256 != file.get("sha256"):
            raise logo.LogoError("原件摘要已改变，请重新核对")
        fields = target
    else:
        if any(f.get("missing") for f in item["files"]):
            raise logo.LogoError("原件或登记有变化，请先核对和恢复")
        if item.get("uid") and (a.work is not None or a.episode is not None):
            raise logo.LogoError("独立设计的归属在入库时确定，不能通过检索注记更改")
        last = next((r for r in rows if r["id"] == item["id"] and r["op"] == "describe"), {})
        previous = last
        if last and not any(_same(last, f) and last["path"] == f["path"] and last["uid"] == item.get("uid", "")
                            for f in item["files"]):
            if a.state is None or (last["work"] and a.work is None) or (last["episode"] and a.episode is None):
                raise logo.LogoError("原件已变化，请重核并明确指定 --state 及原有作品、分集范围")
            last = {}
        fields = {k: getattr(a, k) if getattr(a, k) is not None else last.get(k, [] if k == "tags" else "")
                  for k in DESCRIPTION}
        if a.tags is not None:
            fields["tags"] = list(dict.fromkeys(t.strip() for t in re.split("[,，]", a.tags) if t.strip()))
        if not any(getattr(a, k) is not None for k in DESCRIPTION):
            raise logo.LogoError("请指定要更新的标签、用途、归属或清单状态")
        file = next(iter(item["files"]), {})
    if not file.get("sha256") or file.get("missing"):
        raise logo.LogoError("没有可核对的原件")
    row = dict(op=a.assets_cmd, id=item["id"], uid=item.get("uid", ""), version=file["version"],
               path=file["path"], sha256=file["sha256"], dependencies=file.get("dependencies", {}), **fields)
    multiple = row["op"] == "link" and any(
        link["valid"] and _target(link) == _target(row) and link["path"] != row["path"]
        for link in item["links"])
    if multiple:
        print("同一目标有多稿候选，请核对具体原件，未认定采用稿。")
    if row["op"] == "describe":
        if all(previous.get(k) == v for k, v in row.items()):
            print("已存在相同记录，没有重复写入")
            return
        row["previous"] = _basis(previous)
        if row["uid"] and row["state"] in STOPPED:
            row["selections"] = _selection_digest(row["id"])
    elif row in rows:
        if not any(r["valid"] and all(r[k] == v for k, v in row.items()) for r in item["links"]):
            raise logo.LogoError("原引用已失效，请核准后先解除旧引用，再重新引用")
        print("已存在相同记录，没有重复写入")
        return
    if row["op"] == "link" and any(r["op"] == "link" and all(
            r[k] == row[k] for k in TARGET | {"id", "path", "sha256"}) for r in rows):
        raise logo.LogoError("这份原件的依赖或身份已变化，请核实并先解除旧引用")
    _append(old, row)
    print(f"已记录 {item['id']} 的{'固定引用（不代表实际采用）' if a.assets_cmd == 'link' else '检索注记'}")


def register(sub):
    p = sub.add_parser("describe", help="补充检索标签、用途、原有品牌资产所属作品或清单状态")
    p.add_argument("id")
    for name in ("tags", "summary", "work", "episode"):
        p.add_argument("--" + name)
    p.add_argument("--state", choices=("active", "archived", "disabled"))
    p.set_defaults(fn=change)
    for name, helptext in (("link", "固定某部作品引用的具体设计原件"), ("unlink", "按原记录解除引用")):
        p = sub.add_parser(name, help=helptext)
        p.add_argument("id", help="设计键")
        for field in sorted(TARGET):
            p.add_argument("--" + field, required=field == "work", default="")
        if name == "link":
            g = p.add_mutually_exclusive_group(required=True)
            g.add_argument("--version")
            g.add_argument("--file", help="原件的仓内相对路径")
        else:
            p.add_argument("--file", required=True)
        p.add_argument("--sha256", required=name == "unlink")
        p.set_defaults(fn=change)
