"""独立视觉原件。每稿记录随文件冻结，选稿按画幅与静动分别追加。"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import tempfile
import uuid
import xml.etree.ElementTree as ET
from datetime import date
from pathlib import Path

import gif_check
import importer
import logo

KINDS = ("icon", "mark", "motion", "cover", "illustration", "template")
FORMATS = ("svg", "png", "jpg", "webp", "gif")
VERSION = re.compile(r"v(?:[0-9]{3}|[1-9][0-9]{3,})")
IDENTITY = ("uid", "key", "kind", "work", "episode")
RECORD = {*IDENTITY, "title", "tags", "aliases", "frame", "version", "origin", "rights",
          "format", "motion", "sha256", "date"}
LOG = "selections.jsonl"


def _line(value, field: str, *, empty=False) -> str:
    if (not isinstance(value, str) or not empty and not value or value != value.strip() or len(value) > 500
            or not value.isprintable()):
        raise logo.LogoError(f"{field} 须为单行文字（最长 500 字）")
    return value


def _json(raw: bytes) -> dict:
    def unique(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError
        return result

    try:
        result = json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
        if isinstance(result, dict):
            return result
    except (ValueError, RecursionError):
        pass
    raise logo.LogoError("记录须为无重复键的 UTF-8 JSON 对象")


def _encode(row: dict) -> bytes:
    return (json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n").encode()


def _date(value) -> None:
    try:
        if date.fromisoformat(_line(value, "date")).isoformat() == value:
            return
    except ValueError:
        pass
    raise logo.LogoError("日期格式应为 YYYY-MM-DD")


def _validate(r: dict, key: str, version: str) -> None:
    if (r.keys() != RECORD or r["key"] != key or r["version"] != version or r["kind"] not in KINDS
            or r["format"] not in FORMATS or type(r["motion"]) is not bool
            or not re.fullmatch("[0-9a-f]{32}", _line(r["uid"], "uid"))
            or not re.fullmatch("[0-9a-f]{64}", _line(r["sha256"], "sha256"))):
        raise logo.LogoError("原件记录字段、身份或版本无效")
    _date(r["date"])
    for field in ("title", "origin", "rights", "work", "episode", "frame"):
        _line(r[field], field, empty=field in ("work", "episode", "frame"))
    if re.match(r"^(?:[~/\\]|[A-Za-z]:[/\\]|file:)", r["origin"], re.I):
        raise logo.LogoError("来源请用简短说明或公开地址，不填写本机文件路径")
    if not r["work"] and (r["episode"] or r["kind"] == "cover"):
        raise logo.LogoError("封面和分集须指定所属作品 --work")
    for field in ("tags", "aliases"):
        if not isinstance(r[field], list):
            raise logo.LogoError(f"{field} 应为文字列表")
        for word in r[field]:
            _line(word, field)


def _svg(data: bytes) -> bool:
    """仅接受可离线使用的矢量图。没有品牌色板，颜色从原件取，不套用品牌项目。"""
    import motions
    text = data.decode("utf-8-sig")
    if importer.ENTITY_RE.search(text) or re.search(r"<\?(?!xml\s)", text, re.I):
        raise logo.LogoError("SVG 不支持实体、文档类型或处理指令")
    if re.match(r"<\?xml\s[^>]*encoding\s*=\s*['\"](?!utf-8['\"])", text, re.I):
        raise logo.LogoError("请提供 UTF-8 编码的 SVG")
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        raise logo.LogoError("SVG 不是完整的 XML")
    allowed = {"svg", "g", "defs", "path", "polygon", "polyline", "rect", "circle", "ellipse", "line",
               "title", "desc", "style", "use", "symbol", "pattern", "marker", "mask", "clipPath",
               "linearGradient", "radialGradient", "stop", *motions.ANIM_TAGS}
    motion = False
    for el in root.iter():
        tag = motions.local(el.tag)
        if tag not in allowed or el.tag != f"{{{logo.SVG_NS}}}{tag}":
            raise logo.LogoError("SVG 含不支持的元素，请只用矢量图形和已转曲文字")
        motion |= tag in motions.ANIM_TAGS
        for attr, value in el.attrib.items():
            if motions.local(attr).lower() in ("base", "src") or "\\" in value:
                raise logo.LogoError("禁止外部地址与转义样式")
        css = "".join(el.itertext()) if tag == "style" else el.get("style", "")
        if css and (len(el) and tag == "style" or re.search(r"\\|@|/\*|image(?:-set)?\s*\(", css, re.I)
                    or logo.animated_style(css) or logo.external_css(css)):
            raise logo.LogoError("请使用本地静态样式或支持的 SMIL 动画")
    errors = []
    logo.check_svg(Path("source.svg"), {c.upper() for c in logo.HEX_IN_TEXT_RE.findall(text)},
                   errors, [], animated=motion, data=data)
    if errors:
        raise logo.LogoError("SVG 画布、颜色、属性或引用不合规，请核对 viewBox、六位十六进制颜色与外部资源")
    if motion and motions.smil_problems(text):
        raise logo.LogoError("动画不符合支持的 SMIL 子集，请查看 motion rules")
    return motion


def _inspect(data: bytes, fmt: str, notes: list[str] | None = None) -> bool:
    """按稿件实际内容判定静动，扩展名不能选择任意解码器。入库时用 notes 收集要请用户看图的提醒。"""
    import covers
    if not data or len(data) > gif_check.MAX_BYTES:
        raise logo.LogoError("原件须为非空文件且不超过 32 MiB")
    if fmt == "gif":
        info = gif_check._inspect(data)
        return info["decoded_frames"] > 1
    if importer.sniff(data) != fmt:
        raise logo.LogoError("文件内容与扩展名不符")
    if fmt == "svg":
        return _svg(data)
    # PNG、JPEG、WebP 限单帧。显式指定解码器，拒绝容错读取的截断图片，附带信息不规范不影响画面。
    if fmt in ("png", "webp"):
        for name, pos, end in covers.image_chunks(data, fmt):
            if (name in (b"acTL", b"fcTL", b"fdAT", b"ANIM", b"ANMF")
                    or name == b"VP8X" and pos + 8 < end and data[pos + 8] & 2):
                raise logo.LogoError("动态原件请用 GIF 或 SMIL SVG")
    try:
        size, extra, problem = covers.decode_picture(data, fmt, "-limit", "width", str(importer.MAX_SIDE),
                                                     "-limit", "height", str(importer.MAX_SIDE), timeout=20)
    except subprocess.TimeoutExpired:
        size, extra, problem = [], False, "解码超时"
    except FileNotFoundError:
        raise logo.LogoError("核对 PNG、JPEG、WebP 需要 magick")
    if problem or len(size) != 2 or min(size) <= 0 or size[0] * size[1] > importer.MAX_PIXELS:
        reason = f"。解码器提示：{problem}" if problem else ""
        raise logo.LogoError(f"图片尺寸过大或无法完整解码，请核对原件{reason}")
    if extra and notes is not None:
        notes.append(covers.EXTRA_BYTES)
    return False


def _names(folder: Path, staged: bool) -> set[str]:
    if staged:
        prefix = folder.relative_to(logo.PROJECTS).as_posix() + "/"
        return {p[len(prefix):].split("/")[0] for p in logo.staged_project_paths() if p.startswith(prefix)}
    if folder.is_symlink() or not folder.is_dir():
        raise logo.LogoError("应为实际目录")
    return {p.name for p in folder.iterdir() if p.name != ".DS_Store"}


def _history() -> dict:
    """按短名一次清点两棵树。路径丢失时仍可查出原稿，工作区新增稿不必先暂存。"""
    head = logo.git("ls-tree", "-rz", "HEAD", "--", "_visual/", check=False, repo="projects")
    if head.returncode and not logo.git("rev-parse", "--verify", "HEAD", check=False, repo="projects").returncode:
        raise logo.LogoError("无法核对已提交的视觉原件，请检查设计仓库")
    index = logo.git("ls-files", "--stage", "-z", "--", "_visual/", repo="projects")
    history = {}
    for side, tree in enumerate((head, index)):
        for entry in filter(None, tree.stdout.decode().split("\0")):
            meta, path = entry.split("\t", 1)
            if not (logo.VISUAL_ORIGINAL.fullmatch(path) or
                    path.endswith("/" + LOG) and logo.VISUAL_RECORD.fullmatch(path)):
                continue
            _, key, name = path.split("/", 2)
            mode, middle, end = meta.split()
            # ls-tree 返回「模式 类型 对象」，ls-files 返回「模式 对象 暂存阶段」。
            oid = middle if side else end
            if mode not in ("100644", "100755") or side and end != "0":
                oid = ""  # 非普通文件或未解决的合并
            history.setdefault(key, {}).setdefault(name, [None, None])[side] = oid
    return history


def _blob(ref: str) -> bytes:
    result = logo.git("cat-file", "blob", ref, check=False, repo="projects")
    if result.returncode:
        raise logo.LogoError("缺少暂存的记录或原件")
    return result.stdout


def _read(path: Path, staged: bool) -> bytes:
    # 暂存区检查只按仓内路径读索引，不解析工作树中可能已经变动的路径。
    return _blob(":" + path.relative_to(logo.PROJECTS).as_posix()) if staged else gif_check._snapshot(path)


def _matches_blob(data: bytes, oid: str) -> bool:
    """比较刚读到的原始字节，不依赖 git diff 的时间戳缓存或文本转换。"""
    h = hashlib.new("sha1" if len(oid) == 40 else "sha256", usedforsecurity=False)
    h.update(f"blob {len(data)}\0".encode())
    h.update(data)
    return h.hexdigest() == oid


def _load(folder: Path, staged: bool, history=None) -> dict:
    """坏稿不参与选择，也不把另一稿的状态套上去。"""
    version = folder.name
    files = _names(folder, staged)
    raw = _read(folder / "record.json", staged)
    record = _json(raw)
    _validate(record, folder.parent.name, version)
    source = "source." + record["format"]
    if files != {"record.json", source}:
        raise logo.LogoError("须有且仅有一份原件和一份记录")
    data = _read(folder / source, staged)
    if history:
        for name, content in (("record.json", raw), (source, data)):
            old, indexed = history.get(f"{version}/{name}", (None, None))
            if (old is not None and old != indexed
                    or indexed is not None and not _matches_blob(content, indexed)):
                raise logo.LogoError("已提交或暂存的原件或记录有改动，请先核实旧稿")
    if hashlib.sha256(data).hexdigest() != record["sha256"]:
        raise logo.LogoError("原件与登记摘要不符")
    if _inspect(data, record["format"]) != record["motion"]:
        raise logo.LogoError("原件的静动与记录不符")
    record["record_sha256"] = hashlib.sha256(raw).hexdigest()
    return record


def _decision(record: dict) -> dict:
    return {k: record[k] for k in ("uid", "version", "frame", "motion", "sha256", "record_sha256")}


def _selected(log: bytes, records: dict, entries, ignored) -> set[str]:
    import asset_links
    if not log or not log.endswith(b"\n"):
        raise logo.LogoError("选定记录缺失或末行不完整")
    current = {}
    for event, usable in asset_links.choice_order(log, entries, _json):
        _date(event.pop("date", None))
        _line(event.pop("decision", None), "决策依据")
        marker = event.pop("description_index", 0)  # 旧记录没有注记序号
        if type(marker) is not int or marker < 0:
            raise logo.LogoError("选定记录的注记序号无效")
        if "description_basis" in event and not re.fullmatch(
                r"[0-9a-f]{64}", _line(event.pop("description_basis"), "选稿注记依据")):
            raise logo.LogoError("选定记录的注记依据无效")
        record = records.get(_line(event.get("version"), "选定版本"))
        if not record or type(event.get("motion")) is not bool or event != _decision(record):
            raise logo.LogoError("选定记录与稿号、画幅或原件依据不符")
        slot = record["frame"], record["motion"]
        if usable:
            current[slot] = record["version"]
            ignored.discard(slot)
        else:
            ignored.add(slot)
    return set(current.values())


def _read_item(folder: Path, staged=False, history=None, *, entries, ignored) -> tuple[dict, set, bytes | None, list[str]]:
    names = _names(folder, staged)
    problems = []
    records = {}
    raw = None
    selected = set()
    for version in sorted(names - {LOG}, key=lambda s: (len(s), s)):
        if not VERSION.fullmatch(version) or version == "v000":
            problems.append("有不合规的版本名或额外文件")
            continue
        try:
            record = _load(folder / version, staged, history)
            if records:
                first = next(iter(records.values()))
                if any(record[k] != first[k] for k in IDENTITY):
                    raise logo.LogoError("与原设计身份、类别或归属不符")
            records[version] = record
        except (logo.LogoError, OSError, ValueError, OverflowError, RecursionError) as e:
            problems.append(f"{version} " + (str(e) if isinstance(e, logo.LogoError) else "原件或记录无法核对"))
    if not records:
        problems.append("没有可核实的稿件")
    elif any(v != f"v{n:03d}" for n, v in enumerate(records, 1)):
        problems.append("稿号不连续，请从 v001 起核对各版原件和记录")
    if LOG in names:
        try:
            raw = _read(folder / LOG, staged)
            selected = _selected(raw, records, entries, ignored)
        except (logo.LogoError, OSError, ValueError, RecursionError):
            problems.append("选定依据无法核对，请检查记录与对应原件")
    return records, selected, raw, problems


def _history_issue(history, records, raw, *, additions=None, base=None) -> str:
    """索引须保留 HEAD，工作区须保留索引。只追加的选稿记录逐级比较原始前缀。"""
    for name, (old, indexed) in history.items():
        if name == LOG:
            continue
        version, file = name.split("/")
        if (not indexed or old is not None and old != indexed or version not in records
                or file not in ("record.json", "source." + records[version]["format"])):
            return f"{version} 已提交或已暂存的原件或记录有改动或缺失，请先核实旧稿"
    prefix = b""
    if LOG in history:
        old, indexed = history[LOG]
        try:
            if not indexed or old == "" or not raw:
                raise logo.LogoError("缺少选稿记录")
            index = raw if _matches_blob(raw, indexed) else _blob(indexed)
            if old:
                prefix = index if old == indexed else _blob(old)
            if (not index.endswith(b"\n") or old and not prefix.endswith(b"\n")
                    or not raw.startswith(index) or not index.startswith(prefix)):
                raise logo.LogoError("选稿历史不完整")
        except logo.LogoError:
            return "已有选定历史缺失或被改写，请先核实原记录"
    if additions is not None and raw and raw != prefix:
        additions[base] = raw[len(prefix):]
    return ""


def _prior_record(key: str, history) -> dict | None:
    """整项缺失时只用原登记标识待核项，不从历史补出可选文件。"""
    for name, pair in sorted(history.items()):
        if name.endswith("/record.json"):
            for oid in filter(None, pair):
                try:
                    record = _json(_blob(oid))
                    _validate(record, key, name.split("/")[0])
                    return record
                except (logo.LogoError, ValueError, RecursionError):
                    pass
    return None


def _scan(staged: bool, warnings=None) -> tuple[list[dict], list[str]]:
    import asset_links
    additions = {}
    root = logo.PROJECTS / "_visual"
    history = _history()
    present = _names(root, staged) if staged or root.exists() or root.is_symlink() else set()
    items, issues = [], []
    try:
        descriptions = asset_links.selection_context(staged)
    except (OSError, ValueError, RecursionError, logo.LogoError):
        descriptions = {}
        issues.append("无法核对设计注记与选稿先后")
    owners = {}
    for key in sorted((present - {"links.jsonl"}) | history.keys()):
        if not logo.SLUG_RE.fullmatch(key):
            issues.append("_visual 下有不合规的短名或额外文件")
            continue
        base = f"_visual/{key}"
        prior = history.get(key, {})
        ignored = set()
        try:
            records, selected, raw, problems = _read_item(root / key, staged, prior,
                                                          entries=descriptions.get(base, []), ignored=ignored)
        except (logo.LogoError, OSError):
            records, selected, raw, problems = {}, set(), None, ["不是可读的资产目录"]
        issue = _history_issue(prior, records, raw, additions=additions, base=base)
        if issue:
            problems.append(issue)
        if problems:
            selected.clear()
        issues.extend(f"{base} {p}" for p in problems)
        if ignored:
            (issues if warnings is None else warnings).append(
                f"{base} 已忽略与停用或注记顺序不符的选稿，沿用此前有效决定。请核实后再选稿")
        last = next(reversed(records.values())) if records else _prior_record(key, prior)
        if not last:
            continue
        files = []
        for r in reversed(records.values()):
            v = r["version"]
            files.append(dict(path=f"{base}/{v}/source.{r['format']}", version=v, label=r["frame"],
                              selected=v in selected, motion=r["motion"], sha256=r["sha256"], source=r["origin"],
                              title=r["title"], record_sha256=r["record_sha256"],
                              tags=[r["title"], *r["tags"], *r["aliases"]], rights=r["rights"]))
            if f"{v}/source.{r['format']}" not in prior:
                files[-1]["untracked"] = True
        files.sort(key=lambda f: not f["selected"])
        item = dict(id=base, title=last["title"], uid=last["uid"], kind=last["kind"], project=last["work"],
                    work=last["work"], episode=last["episode"], shared=not last["work"], files=files,
                    rights=last["rights"] if all(f["rights"] == last["rights"] for f in files) else "各稿不同，请逐稿核对",
                    warnings=problems)
        if last["uid"] in owners:
            other = owners[last["uid"]]
            issue = f"{base} 与 {other['id']} 的设计身份重复"
            issues.append(issue)
            other["warnings"].append(issue)
            other["state"] = "issue"
            other["history_issue"] = True
            problems.append(issue)
        if problems:
            item["state"] = "issue"
            item["history_issue"] = True
        owners[last["uid"]] = item
        items.append(item)
    invalid = asset_links.selection_issues(staged, additions)
    issues.extend(invalid.values())
    for item in items:
        if item["id"] in invalid:
            item["warnings"].append(invalid[item["id"]])
            item.update(state="issue", history_issue=True)
        if item.get("history_issue"):
            for file in item["files"]:
                file["selected"] = False
    return items, issues


def collect() -> tuple[list[dict], list[str]]:
    return _scan(False)


def check(errors: list[str], warnings: list[str], staged: bool) -> None:
    _, issues = _scan(staged, warnings)
    errors.extend(issues)


def _open(key: str, *, ignored=None):
    import asset_catalog
    import asset_links
    asset_catalog.require_workspace()
    if not logo.SLUG_RE.fullmatch(key):
        raise logo.LogoError("设计短名只能用小写英文、数字和短横线，不接受路径")
    folder = logo.PROJECTS / "_visual" / key
    if folder.parent.is_symlink() or folder.is_symlink():
        raise logo.LogoError("请使用实际的资产目录")
    prior = _history().get(key, {})
    if not folder.exists():
        if prior:
            raise logo.LogoError("已有稿件或记录缺失，请先核对并恢复")
        return folder, {}, set(), None
    try:
        entries = asset_links.selection_context(only="_visual/" + key)["_visual/" + key]
    except (ValueError, RecursionError):
        raise logo.LogoError("无法核对设计注记与选稿先后")
    records, selected, log, problems = _read_item(folder, history=prior, entries=entries,
                                                 ignored=set() if ignored is None else ignored)
    additions = {}
    if issue := _history_issue(prior, records, log, additions=additions, base="_visual/" + key):
        raise logo.LogoError(f"_visual/{key} {issue}")
    if problems:
        raise logo.LogoError(f"_visual/{key} {problems[0]}")
    if invalid := asset_links.selection_issues(False, additions):
        raise logo.LogoError(next(iter(invalid.values())))
    # 身份在首稿固定。只读其他项的首稿登记，不重复解码全仓的图片。
    uid = records["v001"]["uid"]
    for other in folder.parent.glob("*/v001/record.json"):
        if other.parent.parent == folder:
            continue
        try:
            duplicate = _json(_read(other, False)).get("uid") == uid
        except (logo.LogoError, OSError):
            continue
        if duplicate:
            raise logo.LogoError("存在相同设计身份的其他短名，请核对原件后再操作")
    return folder, records, selected, log


def _source(path: Path) -> tuple[bytes, str, bool]:
    import repositories
    fmt = path.suffix.lower().lstrip(".")
    if fmt == "jpeg":
        fmt = "jpg"
    if fmt not in FORMATS or path.is_symlink() or any(
            p.is_symlink() for p in path.absolute().parents if p.is_relative_to(logo.INBOX)):
        raise logo.LogoError("请提供 SVG、PNG、JPEG、WebP 或 GIF 原文件，不使用链接")
    actual = path.resolve()
    roots = {logo.PROJECTS, *repositories.paths().values()}
    if any(actual.is_relative_to(root) for root in roots) and not actual.is_relative_to(logo.INBOX):
        raise logo.LogoError("不能复制设计仓内的稿件，请按原编号引用。品牌外稿请走 import")
    try:
        data = gif_check._snapshot(path)
        notes = []
        motion = _inspect(data, fmt, notes)
    except (OSError, ValueError, OverflowError, RecursionError):
        raise logo.LogoError("无法核实原件，请提供完整、可读且不超过 32 MiB 的普通文件")
    for note in notes:
        print(f"⚠ {path.name}: {note}")
    return data, fmt, motion


def _words(spec, old):
    if spec is None:
        return old
    return list(dict.fromkeys(s.strip() for s in re.split("[,，]", spec) if s.strip()))


def cmd_add(a) -> None:
    folder, records, _, _ = _open(a.key)
    prev = next(reversed(records.values()), {})
    if not prev and not (a.shared or a.work is not None):
        raise logo.LogoError("请指定 --shared 或 --work，只有明确共享的设计才记为共享")
    work = "" if a.shared else a.work if a.work is not None else prev.get("work", "")
    if a.work == "":
        raise logo.LogoError("作品名不能为空")
    data, fmt, motion = _source(a.file)
    last = next((v for v in reversed(records.values()) if v["frame"] == a.frame and v["motion"] == motion), None)
    # 同槽的新稿沿用该槽最后一稿。新槽只沿用首稿标题与通用首稿的检索词。
    first = next(iter(records.values()), {})
    defaults = last or ({} if first.get("frame") else first)
    number = int(prev["version"][1:]) + 1 if prev else 1
    version = f"v{number:03d}"
    r = dict(uid=prev.get("uid") or uuid.uuid4().hex, key=a.key, version=version, date=logo.today(),
             kind=a.kind or prev.get("kind"), title=a.title if a.title is not None else (last or first).get("title"),
             work=work, episode=a.episode if a.episode is not None else prev.get("episode", ""), frame=a.frame,
             tags=_words(a.tags, defaults.get("tags", [])), aliases=_words(a.aliases, defaults.get("aliases", [])),
             origin=a.origin, rights=a.rights)
    if not r["kind"] or not r["title"]:
        raise logo.LogoError("新设计须提供 --kind 与 --title")
    if prev and any(prev[k] != r[k] for k in IDENTITY):
        raise logo.LogoError("不能改变原设计的类型或归属。复用请固定引用，独立设计请另取短名")
    r.update(format=fmt, motion=motion, sha256=hashlib.sha256(data).hexdigest())
    _validate(r, a.key, version)
    # 最新同画幅、同静动类型的原件和登记内容均相同才是重试。保留有意恢复旧图的稿次。
    if last and all(last[k] == r[k] for k in RECORD - {"version", "date"}):
        print(f"已保存 _visual/{a.key}/{last['version']}/source.{fmt}，未重复入库")
        return
    # 已持设计仓锁。先在同一文件系统备齐两份内容，最后一次改名发布完整版本。
    root = folder.parent
    new_root = not root.exists()
    root.mkdir(exist_ok=True)
    created = False
    try:
        with tempfile.TemporaryDirectory(prefix=".add-", dir=root) as td:
            temp = Path(td)
            (temp / "record.json").write_bytes(_encode(r))
            (temp / f"source.{fmt}").write_bytes(data)
            if folder.is_symlink() or (folder / version).exists():
                raise logo.LogoError("目标已变化，请重新核对")
            if not prev:
                folder.mkdir()
                created = True
            temp.rename(folder / version)
    except BaseException:
        for directory, own in ((folder, created), (root, new_root)):
            try:
                if own:
                    directory.rmdir()  # 仅移除本次新建的空目录
            except OSError:
                pass
        raise
    print(f"已保存 _visual/{a.key}/{version}/source.{fmt}  SHA-256 {r['sha256']}")


def cmd_select(a) -> None:
    import asset_links
    ignored = set()
    folder, records, selected, raw = _open(a.key, ignored=ignored)
    if a.version not in records:
        raise logo.LogoError("请指定已核实的稿号，例如 v001")
    decision = _line(a.decision, "决策依据")
    marker, basis = asset_links.ensure_selectable(a.key, records)
    record = records[a.version]
    if a.version in selected and (record["frame"], record["motion"]) not in ignored:
        print(f"已选定 {a.key}/{a.version}，未重复追加")
        return
    event = dict(_decision(record), date=logo.today(), decision=decision,
                 description_index=marker, description_basis=basis)

    def verify():
        if (_load(folder / a.version, False) != record
                or asset_links.ensure_selectable(a.key, records) != (marker, basis)):
            raise logo.LogoError("选定前稿件发生变化，请重新核对")

    logo.replace_documents({folder / LOG: (raw, (raw or b"") + _encode(event))}, verify_inputs=verify)
    print(f"已选定 {a.key}/{a.version}（{record['frame'] or '通用'}，{'动态' if record['motion'] else '静态'}）")


def register(sub) -> None:
    cmd = sub.add_parser("add", help="保存非品牌设计原件，同一短名自动增加稿次",
                         description="仅收非品牌原件，每版明确来源和许可。品牌外稿使用 import。", allow_abbrev=False)
    cmd.add_argument("key", help="设计短名")
    cmd.add_argument("file", type=Path, help="SVG、PNG、JPEG、WebP 或 GIF 原文件，最多 32 MiB")
    cmd.add_argument("--kind", choices=KINDS, help="新设计必填")
    cmd.add_argument("--title", help="标题，新设计必填")
    group = cmd.add_mutually_exclusive_group()
    group.add_argument("--shared", action="store_true", help="归入共享库，使用时仍须核对许可")
    group.add_argument("--work", help="所属作品，封面必填")
    cmd.add_argument("--episode", help="所属分集")
    cmd.add_argument("--frame", default="", help="本稿画幅，省略为通用")
    cmd.add_argument("--tags", help="关键词，逗号分隔")
    cmd.add_argument("--aliases", help="别名，逗号分隔")
    cmd.add_argument("--origin", required=True, help="本稿来源，不清楚写未知")
    cmd.add_argument("--rights", required=True, help="本稿使用条件，不清楚写未知")
    cmd.set_defaults(fn=cmd_add)
    cmd = sub.add_parser("select", help="仅选定同一画幅及静动类型的原稿，保留旧记录", allow_abbrev=False)
    cmd.add_argument("key", help="设计短名")
    cmd.add_argument("version", help="准确稿号，如 v002")
    cmd.add_argument("--decision", required=True, help="经确认的决策依据，单行，不进入检索结果")
    cmd.set_defaults(fn=cmd_select)
