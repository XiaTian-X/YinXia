"""提示资产的本机核查。只保存个人选择和授权指纹，不接管作品或设计记录。"""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import re
import stat
import tempfile
from pathlib import Path

import gif_check

# XiaTian-X/GuiXia 正式发布的 docs/special/releases/standard/video-notice/0.1.0/release.json
# 及其中 files["standard.json"]。两种摘要不可互换。只读数据，不执行外部脚本。
REFERENCE = {
    "id": "video-notice", "version": "0.1.0",
    "source_commit": "41e0b034c66816241d8df79305bc080adb7d7ad0",
    "manifest_sha256": "9050c9d350cc392958fe5474933fcd4aafdfee9678dbd2bb81ab24dd957604b9",
}
RULES_SHA256 = "4b68cc247ec06abc25009bd3e49f8cfd67349d5527de214c77e54cbc04550f1a"
HEX = re.compile("[0-9a-f]{64}")


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("重复字段")
    return result


def _digest(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def _local(path):
    """只绑定本机用户的实际目录，不在设置中保存主机名或绝对路径。"""
    home = path.parent.parent.resolve()
    info = home.stat()
    return _digest([os.getuid(), str(home), info.st_dev, info.st_ino, getattr(info, "st_birthtime", None)])


def _file_id(stream):
    info = os.fstat(stream.fileno())
    return _digest([info.st_dev, info.st_ino, getattr(info, "st_birthtime", None)])


class _SettingsChanged(ValueError):
    """读取期间设置已变，不能沿用旧决定或当作初次使用。"""


def _read(path):
    # 只在首次打开时允许设置不存在。读取期间不占写锁，撤销可立即替换原件。
    try:
        parent = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except FileNotFoundError:
        return {"default": None, "grants": {}}
    try:
        directory = os.fstat(parent)
        try:
            fd = os.open(path.name, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW, dir_fd=parent)
        except FileNotFoundError:
            return {"default": None, "grants": {}}
    finally:
        os.close(parent)

    with os.fdopen(fd, "rb") as stream:
        before = os.fstat(fd)
        if not stat.S_ISREG(before.st_mode):
            raise ValueError("本机设置须为普通文件")
        data = _parse_settings(stream)
        try:
            same_dir = os.path.samestat(directory, path.parent.lstat())
            after = path.lstat()
        except FileNotFoundError as error:
            raise _SettingsChanged from error
        if (not same_dir or not os.path.samestat(before, after) or before.st_size != after.st_size
                or before.st_mtime_ns != after.st_mtime_ns or before.st_ctime_ns != after.st_ctime_ns):
            raise _SettingsChanged
        return data


def _parse_settings(stream):
    file_id = _file_id(stream)
    data = json.loads(stream.read(), object_pairs_hook=_unique)
    if (not isinstance(data, dict) or set(data) - {"default", "grants", "default_stamp", "file_id"}
            or not {"default", "grants"} <= data.keys()
            or ("file_id" in data and not HEX.fullmatch(str(data["file_id"])))
            or ("default_stamp" in data and not re.fullmatch("[0-9a-f]{64}:[0-9a-f]{32}", str(data["default_stamp"])))
            or data["default"] not in (None, REFERENCE) or not isinstance(data["grants"], dict)):
        raise ValueError("无法识别本机设置")
    for key, grant in data["grants"].items():
        if not HEX.fullmatch(key) or (grant is not None and
                (not isinstance(grant, str) or not re.fullmatch(
                    r"(?:off:[0-9a-f]{32}|[0-9a-f]{64}:[0-9a-f]{32}(?::[0-9a-f]{64})?)", grant))):
            raise ValueError("无法识别本机授权")
    # 副本的文件标识改变时只保留偏好、旧任务指纹及撤销标记。无法识别原件整体回滚。
    if data.get("file_id") != file_id:
        data.pop("default_stamp", None)
        for key, grant in data["grants"].items():
            if grant and grant.count(":") == 2:
                data["grants"][key] = grant.rsplit(":", 1)[0]
        data["file_id"] = file_id
    return data


def _can_start(state, local):
    return state["default"] is not None and state.get("default_stamp", "").startswith(local + ":")


def _update(path, action, key, fingerprint, expect=None):
    """默认和任务分别核对。每次撤销都更换标记，排队的旧请求不能恢复已撤权限。"""
    before = _read(path)
    local = _local(path)
    if action == "start":
        if not _can_start(before, local):
            return {"status": "disabled"}
    else:
        path.parent.mkdir(mode=0o700, exist_ok=True)
    fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        state = _read(path)
        grants = state["grants"]
        if _local(path) != local or not os.path.samestat(os.fstat(fd), path.parent.lstat()):
            return {"status": "stale"}
        if action in ("on", "start") and before.get("default_stamp") != state.get("default_stamp"):
            return {"status": "stale"}
        if action in ("on", "off"):
            state["default"] = REFERENCE if action == "on" else None
            state["default_stamp"] = local + ":" + os.urandom(16).hex()
        elif action == "revoke":
            grants[key] = "off:" + os.urandom(16).hex()
        else:
            if action == "start" and (not _can_start(state, local) or key in grants):
                return {"status": "not-new" if key in grants else "disabled"}
            current = grants.get(key)
            if current and current.endswith(":" + local):
                if expect is not None:
                    return {"status": "stale"}
                return {"status": "unchanged" if current.split(":")[0] == fingerprint else "conflict"}
            if (key in grants) != (key in before["grants"]) or before["grants"].get(key) != current:
                return {"status": "stale"}
            # 旧格式没有本机绑定。保留历史值，但重新核准前不允许它在任何位置生效。
            if key in grants:
                token = _digest([local, key, fingerprint, current, state["file_id"]])
                if expect is None:
                    return {"status": "confirm-required", "expect": token}
                if expect != token:
                    return {"status": "stale"}
            elif expect is not None:
                return {"status": "stale"}
            grants[key] = ":".join((fingerprint, os.urandom(16).hex(), local))
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
            name = Path(tmp.name)
            try:
                state["file_id"] = _file_id(tmp)
                tmp.write(json.dumps(state, sort_keys=True).encode())
                tmp.flush()
                os.fsync(tmp.fileno())
                os.replace(name, path)
            finally:
                name.unlink(missing_ok=True)
        return {"status": "updated"}
    finally:
        os.close(fd)


def _basis(args):
    if args.independent:
        if args.episode or args.work:
            return "conflict"
        if args.basis is None:
            return "unknown" if args.action == "grant" else None
    elif not args.work or not args.episode or not args.basis:
        return "unknown"
    try:
        ref = json.loads(args.basis, object_pairs_hook=_unique)
    except ValueError:
        return "invalid-reference"
    if not isinstance(ref, dict) or ref.get("id") != REFERENCE["id"]:
        return "unknown"
    if ref.get("version") in ("v0.1-draft.14", "draft.14", "第十四稿"):
        return "legacy"
    if ref.get("version") != REFERENCE["version"]:
        return "unknown"
    return None if ref == REFERENCE else "wrong-source"


def _review(args, subject, still_authorized):
    raw = gif_check._snapshot(args.rules)
    digest = hashlib.sha256(raw).hexdigest()
    if digest != RULES_SHA256:
        return {"status": "wrong-source"}
    # 直接取正式规则的补读要求。只指出本次还要核对什么，不把查到条款当成实看结论。
    followups = json.loads(raw)["reading"]["followups"]
    topics = ["notice", "sensory"]
    if args.ar:
        topics.append("ar")
    if args.ai:
        topics.append("ai")
    pending = {topic: followups[topic] for topic in topics}
    result = dict(status="evidence", subject=subject, standard=REFERENCE, rules_sha256=digest,
                  review_required=pending, limits="只供提示资产核查，不代表设计获准、已交付、入片或销项")
    if args.file is None:
        result["file_check"] = "未验文件，稿号或摘要仅来自委托或任务说明"
    if args.file is not None:
        if not still_authorized():
            return {"status": "not-authorized"}
        gif = gif_check.verify(args.file, args.width, args.height)
        if gif["sha256"] != args.sha256:
            return {"status": "wrong-file" if gif["sha256"] else "unverified"}
        result["gif"] = gif
        if gif["status"] != "pass":
            result["status"] = gif["status"]
    return result


def run(args):
    try:
        return _run(args)
    except _SettingsChanged:
        return {"status": "not-authorized" if args.action == "check" else "stale"}


def _run(args):
    path = Path.home() / ".yinxia" / "notice.json"
    action = args.action
    if action == "status":
        state = _read(path)
        return {"status": "settings", "default": state["default"], "supported": REFERENCE,
                "can_start": _can_start(state, _local(path))}
    if action == "default":
        return _update(path, args.choice, None, None)
    key = _digest(args.task)
    if action == "revoke":
        return _update(path, action, key, None)
    if args.disabled:
        return {"status": "disabled"}
    if reason := _basis(args):
        return {"status": reason}
    if action == "start" and (not args.independent or args.basis is not None):
        return {"status": "conflict"}
    if (not args.revision and not args.sha256) or not args.purpose.strip():
        return {"status": "incomplete"}
    if args.sha256 is not None and not HEX.fullmatch(args.sha256):
        return {"status": "incomplete"}
    if (args.width is not None or args.height is not None) and not (args.width and args.height and args.sha256):
        return {"status": "incomplete"}
    subject = dict(task=args.task, work=args.work, episode=args.episode, asset=args.asset,
                   revision=args.revision, declared_sha256=args.sha256, scope=args.scope,
                   purpose_sha256=hashlib.sha256(args.purpose.encode()).hexdigest())
    fingerprint = _digest([subject, REFERENCE, RULES_SHA256, args.width, args.height, args.ai, args.ar])
    if action != "check":
        return _update(path, action, key, fingerprint, getattr(args, "expect", None))
    if not args.rules or bool(args.file) != bool(args.width):
        return {"status": "incomplete"}
    local = _local(path)
    grant = _read(path)["grants"].get(key)
    if not grant or not grant.endswith(":" + local) or grant.split(":")[0] != fingerprint:
        return {"status": "not-authorized"}

    def still_authorized():
        return _local(path) == local and _read(path)["grants"].get(key) == grant

    result = _review(args, subject, still_authorized)
    # 包括核查中撤销、重新授予同一范围的情形。旧进程不能沿用旧授权。
    if not still_authorized():
        return {"status": "not-authorized"}
    return result


def _command(args):
    try:
        result = run(args)
    except (OSError, ValueError, RecursionError):
        result = {"status": "unverified", "reason": "请核对本机设置、读取条件及指定的规则原件"}
    print(json.dumps(result, ensure_ascii=False))
    if result["status"] not in ("settings", "updated", "unchanged", "evidence"):
        raise SystemExit(1 if result["status"] == "mismatch" else 2)


def _identifier(value):
    if not re.fullmatch(r"[\w-][\w.-]{0,127}", value):
        raise argparse.ArgumentTypeError("请用简短标识，不要填路径")
    return value


def register(cmd):
    cmd.description = "仅用于明确承担视频观众内容提示的设计。按本机授权核查指定对象，不更新作品。"
    cmd.set_defaults(fn=_command)
    actions = cmd.add_subparsers(dest="action", required=True)
    actions.add_parser("status", help="查看支持的规范及独立新任务的默认设置")
    actions.add_parser("default", help="只调整未来新独立任务的默认采用").add_argument("choice", choices=("on", "off"))
    actions.add_parser("revoke", help="立即撤销本机任务的核查授权").add_argument("--task", type=_identifier, required=True)
    for action, help_text in (("start", "按已开启的默认设置首次登记新独立任务的核查范围"),
                              ("grant", "经本人明确同意，允许核查指定对象"),
                              ("check", "只读核查，须有相符的本机授权")):
        parser = actions.add_parser(action, help=help_text, description=help_text, allow_abbrev=False)
        parser.add_argument("--task", type=_identifier, required=True, help="本机唯一任务编号")
        group = parser.add_mutually_exclusive_group(required=True)
        group.add_argument("--work", type=_identifier, help="受托作品引用")
        group.add_argument("--independent", action="store_true", help="独立提示设计")
        parser.add_argument("--episode", type=_identifier, help="受托分集引用")
        parser.add_argument("--basis", help="受托用本集核准的规范引用 JSON。独立任务使用 grant 时须提供原核准引用")
        parser.add_argument("--disabled", action="store_true", help="本次明确停用，不核查或保存")
        parser.add_argument("--asset", type=_identifier, required=True, help="设计对象编号")
        parser.add_argument("--revision", type=_identifier, help="设计稿号")
        parser.add_argument("--purpose", required=True, help="用途与设计要求")
        parser.add_argument("--scope", choices=("design", "preview", "delivery"), required=True, help="委托范围")
        parser.add_argument("--ar", action="store_true", help="涉及 AR 式呈现")
        parser.add_argument("--ai", action="store_true", help="涉及 AI 生成素材")
        parser.add_argument("--sha256", help="约定的文件 SHA-256")
        parser.add_argument("--width", type=gif_check._dimension, help="约定 GIF 画布宽度（像素）")
        parser.add_argument("--height", type=gif_check._dimension, help="约定 GIF 画布高度（像素）")
        if action == "grant":
            parser.add_argument("--expect", help="本人重新核准后，传入同一任务上次 grant 返回的确认值")
        if action == "check":
            parser.add_argument("--rules", type=Path, help="已获准读取的正式 standard.json")
            parser.add_argument("--file", type=Path, help="本次复验的 GIF，须另给摘要和宽高")
