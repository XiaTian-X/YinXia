"""设计仓库看板与首页的联动写入。预览不写入仓库或缓存。"""
from __future__ import annotations

import difflib
import hashlib
import json
import os
import stat
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import logo


def _digest(data: bytes | None) -> str | None:
    return hashlib.sha256(data).hexdigest() if data is not None else None


def _read(path: Path) -> bytes | None:
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(info.st_mode):
        raise logo.LogoError(f"{logo.rel(path)} 不是普通文件，已停止生成")
    return path.read_bytes()


def _inputs(board_only: bool) -> dict[str, str | None]:
    """绑定影响排版的本地输入，包括不改变可见文字的配置改动和目录增删。"""
    repo = logo.PROJECTS
    home = not board_only and logo.readme_config() is not None
    result = {}

    def track(path: Path) -> bytes | None:
        data = _read(path)
        result[path.relative_to(repo).as_posix()] = _digest(data)
        return data

    files = [repo / "repository.toml"]
    if home:
        import cards
        import covers
        result["fonts"] = _digest(_read(logo.FONTS_TOML))
    # 列表查询会跳过坏记录。写入时不能因此从成品中悄悄移除一个系列或品牌。
    for d in (repo / "_series").glob("*/"):
        meta = d / "series.toml"
        if not isinstance(logo.load_toml(meta).get("series"), dict):
            raise logo.LogoError(f"{logo.rel(meta)} 缺少 [series]")
        files.append(meta)
    for d in repo.iterdir():
        if (d.name != "inbox" and logo.SLUG_RE.fullmatch(d.name)
                and ((d / "brief.md").exists() or (d / "releases").is_dir())
                and not (d / "project.toml").is_file()):
            raise logo.LogoError(f"{logo.rel(d)} 缺少 project.toml")
    for p in logo.all_projects():
        files.append(p.toml_path)
        for direction in p.directions():
            result[direction.relative_to(repo).as_posix()] = "dir"
        state = p.cfg.get("state")
        if not isinstance(state, dict) or not isinstance(p.cfg.get("project"), dict):
            raise logo.LogoError(f"{logo.rel(p.toml_path)} 缺少 [project] 或 [state]")
        rid = state.get("current_release", "")
        if not isinstance(rid, str) or (rid and not logo.RELEASE_RE.fullmatch(rid)):
            raise logo.LogoError(f"{logo.rel(p.toml_path)} 的 current_release 无效")
        # 和 latest 共用选定与源稿核对。track 同时绑定每份封面配置、设计稿及其引用的源文件。
        card = home and cards.files(p, track)
        if card:
            if "cover-platforms" not in result:
                result["cover-platforms"] = _digest(_read(covers.PLATFORMS_TOML))
        if home and rid:
            import icons
            release = p.release_dir(rid)
            if track(release / "release.md") is None:
                raise logo.LogoError(f"{logo.rel(release)} 缺少发布记录 release.md")
            if card:
                track(release / "guide.md")  # 信息表中主版的显示高度取自指南的最小宽度
            layouts = release / "layouts"
            if not (layouts / "primary.svg").is_file():
                raise logo.LogoError(f"{logo.rel(layouts)} 缺少主版 primary.svg")
            files.extend(layouts.glob("*.svg"))
            files.extend((p.dir / "latest").glob("*.svg"))
            import motions
            import taglines
            # 选定配置和稿件通过同一读取器校验并绑定，不能把空稿或损坏的 XML 写进首页。
            for _, version in icons.selected_icons(p, read=track) + motions.selected_motions(p, read=track):
                logo.checked_asset_release(version, read=track)
            taglines.selected_taglines(p, read=track)
            # 与成品共用读取路径，把跨发布、跨版本的全部用字依据纳入预览摘要。
            taglines.effective(p, layouts, track)
    for f in files:
        track(f)
    return result


def _git(*args: str) -> bytes:
    r = logo.git(*args, repo="projects", check=False)
    if r.returncode:
        raise logo.LogoError("无法核对设计仓库的 Git 记录，已停止生成")
    return r.stdout


def _history(paths: list[Path]) -> tuple[str, dict[str, str | None], set[str]]:
    names = [p.name for p in paths]
    # 仅检查目标文件，不能用暂存过、带生成注释或已提交来证明其来源。
    entries = _git("ls-files", "--stage", "-z", "--", *names).split(b"\0")
    tracked = set()
    for entry in filter(None, entries):
        meta, name = entry.split(b"\t", 1)
        if not meta.endswith(b" 0"):
            raise logo.LogoError(f"{name.decode()} 存在未解决的合并冲突，已停止生成")
        tracked.add(name.decode())
    head = logo.git("rev-parse", "--verify", "HEAD", repo="projects", check=False)
    committed = {}
    if head.returncode == 0:
        for name in _git("ls-tree", "--name-only", "-z", "HEAD", "--", *names).decode().split("\0"):
            if name:
                committed[name] = _digest(_git("show", f"HEAD:{name}"))
    return head.stdout.decode().strip(), committed, tracked


@dataclass
class Plan:
    before: dict[Path, bytes | None]
    after: dict[Path, bytes | None]
    conflicts: list[str]
    receipt: dict
    inputs: dict[str, str | None]
    token: str
    warnings: list[str]


def _plan(board_only: bool) -> Plan:
    board, readme = logo.PROJECTS_MD, logo.README_MD
    paths = [board] if board_only else [board, readme]
    before = {p: _read(p) for p in paths}
    inputs = _inputs(board_only)
    after = {board: logo.build_index().encode()}
    warnings: list[str] = []
    if not board_only:
        text = logo.build_readme(warnings)
        after[readme] = text.encode() if text is not None else None
    head, committed, tracked = _history(paths)
    # CACHE 由 repositories.bind 按设计仓库隔离。保留最近一次生成及已核实
    # 的 HEAD 摘要，允许暂存前多次生成，也允许 Git 恢复到已知的旧结果。
    # 仓库身份只认路径与 .git 的 inode：同一路径换了仓库（重新克隆、替换）inode 会变。
    # 不记磁盘设备号 st_dev，它在系统重启、重新挂载后可能变化，会让已核实的记录失效。
    marker = (logo.PROJECTS / ".git").stat()
    identity = [str(logo.PROJECTS), marker.st_ino]
    cache = logo.load_cache(logo.CACHE / "index-outputs.json")
    stored = cache.get("repository")
    # 兼容旧记录 [路径, 设备号, inode]：路径与 inode 相同即为同一仓库，写回时改为新格式。
    if not (isinstance(stored, list) and len(stored) in (2, 3) and [stored[0], stored[-1]] == identity):
        cache = {}
    cache["repository"] = identity
    receipt = cache.copy()
    conflicts = []
    for path, new in after.items():
        if new is None:  # 未启用首页，不接管现有文件或将其登记为可信
            continue
        name = path.name
        known = cache.get(name)
        if not isinstance(known, dict):
            known = {}
        old = _digest(before[path])
        tip = committed.get(name)
        # 刚克隆的空仓库也可以逐字节重建并核实初始看板。
        empty_board = path == board and before[path] == logo.render_index([], []).encode()
        verified = tip if tip and (tip in (known.get("last"), known.get("head")) or
                                   (empty_board and tip == old and not known)) else None
        if before[path] != new:
            if old is None:
                if known or tip or name in tracked:
                    conflicts.append(f"{name} 原有文件缺失，请核实删除意图")
            elif old != known.get("last") and old != verified:
                conflicts.append(f"{name} 存在未确认的改动或无法核实上次生成结果")
        receipt[name] = {"last": _digest(new), "head": verified}
    files = {p.name: [_digest(before[p]), _digest(after[p])] for p in paths}
    key = [identity, head, sorted(tracked), files, inputs, cache]
    token = hashlib.sha256(json.dumps(key, sort_keys=True).encode()).hexdigest()
    return Plan(before, after, conflicts, receipt, inputs, token, warnings)


def _describe(plan: Plan, preview: bool) -> None:
    for warning in plan.warnings:
        print(f"⚠ {warning}")
    for path, new in plan.after.items():
        old = plan.before[path]
        if new is None:
            if old is not None:
                print(f"⚠ {logo.rel(path)} 不再生成（repository.toml 没有 [readme]），保留原文件")
            continue
        action = "不变" if old == new else "新增" if old is None else "更新"
        print(f"{action}：{logo.rel(path)}")
        if preview and old != new:
            a = (old or b"").decode("utf-8", "backslashreplace").splitlines(keepends=True)
            b = new.decode().splitlines(keepends=True)
            for line in difflib.unified_diff(a, b, fromfile=path.name, tofile=path.name):
                print(line.rstrip("\n").replace("\r", "\\r").replace("\x1b", "\\x1b"))
                if not line.endswith("\n"):
                    print("（行尾无换行）")
    if preview:
        for reason in plan.conflicts:
            print(f"⚠ {reason}")
        print(f"预览摘要：{plan.token}")


def _replace(path: Path, expected: bytes | None, content: bytes) -> None:
    """临时文件与目标同盘。首次创建用排他链接，避免覆盖刚出现的文件。"""
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=".index-")
    tmp = Path(name)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(content)
        if expected is not None:
            tmp.chmod(path.lstat().st_mode & 0o777)
        if _read(path) != expected:
            raise logo.LogoError(f"{path.name} 在生成期间变化，请重新预览")
        if expected is None:
            # 新文件沿用 mkstemp 的私有权限，不绕过严格的 umask。
            os.link(tmp, path)
        else:
            os.replace(tmp, path)
    finally:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            print(f"⚠ 请手动清理临时文件 {logo.rel(tmp)}")


def _identity(path: Path) -> tuple[int, int, int]:
    info = path.lstat()
    return info.st_dev, info.st_ino, info.st_mode


@contextmanager
def _refresh_latest(before: dict[Path, bytes | None], after: dict[Path, bytes | None]):
    """同一目录内备齐新稿，给原件留硬链接。磁盘满时也无需重写旧稿即可恢复。"""
    changes = [p for p in after if after[p] != before[p]]
    if not changes:
        yield
        return
    changes.sort(key=lambda p: after[p] is None)  # 最后删除旧副本
    with tempfile.TemporaryDirectory(dir=changes[0].parent, prefix=".latest-") as tmp:
        backups, prepared = {}, {}
        originals, replacements = {}, {}
        for i, path in enumerate(changes):
            if before[path] is not None:
                backups[path] = Path(tmp) / f"old-{i}"
                os.link(path, backups[path], follow_symlinks=False)
                originals[path] = _identity(backups[path])
            if after[path] is not None:
                fd, name = tempfile.mkstemp(dir=tmp)
                with os.fdopen(fd, "wb") as f:
                    f.write(after[path])
                    f.flush()
                    os.fsync(f.fileno())  # 延迟分配失败也要在替换旧稿前发现
                prepared[path] = Path(name)
                if path in originals:
                    prepared[path].chmod(originals[path][2] & 0o777)
                replacements[path] = _identity(prepared[path])

        written = []
        try:
            for path in changes:
                if (_read(path) != before[path] or
                        (path in originals and _identity(path) != originals[path])):
                    raise logo.LogoError(f"{path.name} 在更新期间变化，请核对后重试")
                written.append(path)
                if path not in prepared:
                    path.unlink()
                elif path not in backups:
                    os.link(prepared[path], path)
                else:
                    os.replace(prepared[path], path)
            yield
        except BaseException as error:
            failed = []
            for path in reversed(written):
                try:
                    actual = _read(path)
                    if actual == before[path]:
                        continue
                    # 同内容也可能来自其他程序，只有本次写入且未被改动的文件可以撤回。
                    if (actual != after[path] or
                            (path in replacements and _identity(path) != replacements[path])):
                        failed.append(logo.rel(path))
                    elif path not in backups:
                        path.unlink()
                    elif path not in prepared:
                        os.link(backups[path], path)
                    else:
                        os.replace(backups[path], path)
                except (OSError, logo.LogoError):
                    failed.append(logo.rel(path))
            if failed:
                raise logo.LogoError(f"写入失败，以下文件无法安全恢复，请人工核对：{'、'.join(failed)}") from error
            raise


@contextmanager
def replace_group(before: dict[Path, bytes | None], after: dict[Path, bytes | None], *, remove_obsolete=False):
    """调用者持有目录锁。仅刷新固定副本时删除过时文件，默认保留未启用的输出。"""
    if remove_obsolete:
        with _refresh_latest(before, after):
            yield
        return
    written = []
    try:
        for path, new in after.items():
            if new is not None and before[path] != new:
                written.append(path)
                _replace(path, before[path], new)
        yield
    except BaseException as error:
        failed = []
        for path in reversed(written):
            try:
                old = before[path]
                actual = _read(path)
                if actual == old:  # 替换前已失败，原件还在
                    continue
                if actual != after[path]:
                    failed.append(logo.rel(path))  # 不覆盖并发编辑
                elif old is None:
                    path.unlink()
                else:
                    _replace(path, after[path], old)
            except (OSError, logo.LogoError):
                failed.append(logo.rel(path))
        if failed:
            raise logo.LogoError(f"写入失败，以下文件无法安全恢复，请人工核对：{'、'.join(failed)}") from error
        raise


def _apply(plan: Plan, board_only: bool) -> None:
    if _plan(board_only) != plan:
        raise logo.LogoError("生成输入或目标已变化，请重新预览")
    with replace_group(plan.before, plan.after):
        if _inputs(board_only) != plan.inputs:
            raise logo.LogoError("生成期间输入已变化，请重新预览")
        if any(_read(p) != data for p, data in plan.after.items() if data is not None):
            raise logo.LogoError("生成期间目标已变化，请重新预览")
        cache = logo.CACHE / "index-outputs.json"
        if logo.load_cache(cache) != plan.receipt:
            logo.write_atomic(cache, json.dumps(plan.receipt, sort_keys=True))


def generate(*, preview=False, confirm=None, board_only=False) -> None:
    with logo.project_lock():
        if board_only and logo.PROJECTS_MD.exists():
            return  # setup 仅初始化缺少的看板
        plan = _plan(board_only)
        _describe(plan, preview)
        if preview:
            return
        hint = f"请先运行 {logo.cli_prefix()} index --preview 查看差异"
        if confirm is not None and confirm != plan.token:
            raise logo.LogoError(f"确认摘要失效，未写入。{hint}")
        if plan.conflicts and confirm is None:
            raise logo.LogoError("；".join(plan.conflicts) + f"，未写入。{hint}，保留或迁移原文，"
                                 "仅在确认替换后使用 index --confirm <预览摘要>")
        _apply(plan, board_only)
