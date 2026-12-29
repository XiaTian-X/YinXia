"""本地设计仓库登记与选择；登记表不进入公开系统仓库。"""
from __future__ import annotations

import json
import hashlib
import fcntl
import functools
import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path

import logo

REGISTRY = logo.ROOT / ".yinxia" / "repositories.toml"
REPOSITORIES = logo.ROOT / "repositories"
KINDS = ("workspace", "single")
CACHE_SYSTEM_DIRS = {"_series", "_assets", "downloads", "handoff", "import", "imported", "repositories"}  # 系统写入的缓存顶层目录
CACHE_PROJECT_DIRS = {"compare", "covers", "preview"}  # 系统在 .cache/<项目>/ 下写入的目录
CACHE_LINK_FIX = ("请删除该链接；临时 Python 虚拟环境可放在 .cache/<名称>/ 或 .cache/<项目>/<名称>/，"
                  "名称不要与项目或系统缓存目录相同")
REGISTRY_FIX = "请修复该文件，或删除它后用 ./logo repo add <名称> <路径> 重新登记（设计文件不受影响）；./logo --repo default 仍可使用"


def registry_locked(fn):
    """登记、切换和移除共用锁，避免并发读改写丢失另一个会话的登记。"""
    @functools.wraps(fn)
    def locked(a):
        REGISTRY.parent.mkdir(parents=True, exist_ok=True)
        with REGISTRY.with_suffix(".lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            return fn(a)
    return locked


def registry() -> dict:
    try:
        data = logo.load_toml(REGISTRY) if REGISTRY.exists() else {}
    except logo.LogoError as e:
        raise logo.LogoError(f"{e}；{REGISTRY_FIX}")
    active, entries = data.get("active", "default"), data.get("repositories", {})
    if not isinstance(active, str) or not isinstance(entries, dict):
        raise logo.LogoError(f"本地仓库登记表格式错误；{REGISTRY_FIX}")
    for name, value in entries.items():
        if name == "default" or not logo.SLUG_RE.fullmatch(name) or not isinstance(value, str) or not value:
            raise logo.LogoError(f"本地仓库登记无效：{name!r}；{REGISTRY_FIX}")
    return {"active": active, "repositories": entries}


def paths(data: dict | None = None) -> dict[str, Path]:
    data = data if data is not None else registry()
    return {"default": (logo.ROOT / "projects").resolve(), **{
        name: (logo.ROOT / value).expanduser().resolve() if not value.startswith("~") else Path(value).expanduser().resolve()
        for name, value in data["repositories"].items()}}


def save(data: dict) -> None:
    q = lambda value: json.dumps(value, ensure_ascii=False)
    text = "# 本机仓库登记，由 ./logo repo 管理，不提交 Git\n"
    text += f"active = {q(data['active'])}\n\n[repositories]\n"
    text += "".join(f"{name} = {q(value)}\n" for name, value in sorted(data["repositories"].items()))
    logo.write_atomic(REGISTRY, text)


def kind(path: Path, staged: bool = False) -> str:
    meta = path / "repository.toml"
    raw = logo.staged_bytes(meta) if staged else None
    if raw is not None:
        try:
            data = tomllib.loads(raw.decode("utf-8"))
        except (UnicodeError, tomllib.TOMLDecodeError) as e:
            raise logo.LogoError(f"{logo.rel(meta)} 格式错误：{e}")
    elif meta.exists():
        data = logo.load_toml(meta)
    else:
        return "workspace"  # 兼容现有 projects/ 仓库
    section = data.get("repository", {})
    value = section.get("kind") if isinstance(section, dict) else None
    if value not in KINDS:
        raise logo.LogoError(f"{logo.rel(meta)}: [repository] kind 须为 workspace 或 single")
    return value


def git_root(path: Path) -> bool:
    if not (path / ".git").exists() or (path / ".git").is_symlink():
        return False
    r = subprocess.run(["git", "-C", str(path), "rev-parse", "--show-toplevel"], capture_output=True, text=True,
                       env=logo.git_env(path))
    return r.returncode == 0 and Path(r.stdout.strip()).resolve() == path.resolve()


def validate_location(path: Path, existing: dict[str, Path], *, exclude: str | None = None) -> None:
    path = path.resolve()
    if path == logo.ROOT or path in logo.ROOT.parents:
        raise logo.LogoError("设计仓库不能是系统仓库或其父目录")
    if logo.ROOT in path.parents and path != logo.ROOT / "projects" and path.parent != REPOSITORIES:
        raise logo.LogoError("系统目录内的设计仓库须放在 repositories/<仓库名>/；projects/ 保留给 default")
    for name, other in existing.items():
        if name == exclude:
            continue
        other = other.resolve()
        if path == other or path in other.parents or other in path.parents:
            raise logo.LogoError(f"仓库路径与 {name} 重复或嵌套")
    if git_root(path):
        def common(p: Path) -> Path:
            r = subprocess.run(["git", "-C", str(p), "rev-parse", "--git-common-dir"],
                               capture_output=True, text=True, check=True, env=logo.git_env(p))
            return (p / r.stdout.strip()).resolve()
        shared = common(path)
        if common(logo.ROOT) == shared:
            raise logo.LogoError("设计仓库不能与系统共用 Git 数据目录")
        for name, other in existing.items():
            if name != exclude and git_root(other) and common(other) == shared:
                raise logo.LogoError(f"设计仓库不能与 {name} 共用 Git 数据目录")


def select(selector: str | None = None, hook_path: str | None = None) -> tuple[str, Path]:
    # 提交钩子从 Git 的实际工作目录选择，不受另一个会话切换 active 的影响。
    if hook_path is not None:
        path = Path(hook_path).expanduser().resolve()
        try:
            entries = paths()
        except logo.LogoError:
            entries = {}  # 登记文件损坏时，钩子仍独立保护正在提交的仓库
        own = next((name for name, value in entries.items() if value.resolve() == path), None)
        validate_location(path, entries, exclude=own)
        if not git_root(path):
            raise logo.LogoError("提交钩子的工作目录不是独立设计仓库")
        # 默认仓库保持旧缓存位置，其他仓库即使登记丢失仍按路径隔离检查。
        if path == (logo.ROOT / "projects").resolve():
            return "default", path
        return "hook-" + hashlib.sha256(str(path).encode()).hexdigest()[:16], path
    if selector == "default":
        path = (logo.ROOT / "projects").resolve()
        try:
            entries = paths()
        except logo.LogoError:
            entries = {}
        validate_location(path, entries, exclude="default")
        if ((path / ".git").exists() or (path / ".git").is_symlink()) and not git_root(path):
            raise logo.LogoError("default 路径不是独立设计仓库")
        return "default", path
    data = registry()
    name = selector or data["active"]
    entries = paths(data)
    if name not in entries:
        raise logo.LogoError(f"仓库未登记：{name}（./logo repo list 查看；./logo repo use default 恢复默认）")
    path = entries[name].resolve()
    validate_location(path, entries, exclude=name)
    if (name != "default" or (path / ".git").exists() or (path / ".git").is_symlink()) and not git_root(path):
        raise logo.LogoError(f"仓库 {name} 不存在或不是独立 Git 仓库：{path}")
    return name, path


def validate_tree(path: Path) -> None:
    """设计资料不能通过符号链接或嵌套仓库把读写转到另一个仓库。
    根目录的 inbox/ 存放待确认的外部文件，不进 Git，导入时逐个把关，其内容不影响整个仓库。"""
    if path.is_symlink():
        raise logo.LogoError(f"{path}: 不允许符号链接")
    for directory, dirs, files in os.walk(path, followlinks=False):
        parent = Path(directory)
        for name in dirs + files:
            child = parent / name
            if parent == path and name == ".git":
                continue
            if child.is_symlink():
                raise logo.LogoError(f"{logo.rel(child)}: 设计仓库内不允许符号链接；请删除或移到仓库之外")
            if name == ".git":
                raise logo.LogoError(f"{logo.rel(parent)}: 设计仓库内不允许嵌套 Git 仓库；请删除或移到仓库之外")
        if parent == path:
            dirs[:] = [name for name in dirs if name not in (".git", "inbox")]


def scratch_venv(path: Path) -> bool:
    """系统不会写入的临时 Python 虚拟环境：其自带的符号链接不构成跨仓库写入风险。"""
    is_project = lambda name: (logo.PROJECTS / name / "project.toml").exists()
    if path.parent == logo.CACHE:
        allowed = path.name not in CACHE_SYSTEM_DIRS and not is_project(path.name)
    else:
        allowed = (path.parent.parent == logo.CACHE and is_project(path.parent.name)
                   and path.name not in CACHE_PROJECT_DIRS)
    marker = path / "pyvenv.cfg"
    return allowed and not path.is_symlink() and marker.is_file() and not marker.is_symlink()


def validate_cache() -> None:
    for path in (logo.CACHE, *logo.CACHE.parents):
        if path == logo.ROOT:
            break
        if path.is_symlink():
            raise logo.LogoError(f"{path}: 缓存目录不允许符号链接，避免跨仓库写入；请改回普通目录")
    if logo.CACHE.exists() and not logo.CACHE.is_dir():
        raise logo.LogoError(f"{logo.rel(logo.CACHE)}: 应为缓存目录，现在是文件；请删除或改名")
    for directory, dirs, files in os.walk(logo.CACHE, followlinks=False):
        parent = Path(directory)
        # default 的旧缓存根与命名仓库缓存共用 .cache，不检查其他仓库的缓存。
        dirs[:] = [name for name in dirs if name != ".git" and not scratch_venv(parent / name) and not (
            parent == logo.CACHE and logo.REPOSITORY_ID == "default" and name == "repositories")]
        for name in dirs + files:
            if (parent / name).is_symlink():
                raise logo.LogoError(f"{parent / name}: 缓存目录不允许符号链接，避免跨仓库写入；{CACHE_LINK_FIX}")


def configure(selector: str | None = None, hook_path: str | None = None) -> None:
    name, path = select(selector, hook_path)
    bind(name, path)


def bind(name: str, path: Path) -> None:
    """绑定命令上下文；管理命令无需先打开默认设计仓库。"""
    logo.REPOSITORY_ID, logo.PROJECTS = name, path
    logo.PROJECTS_MD = path / "PROJECTS.md"
    logo.README_MD = path / "README.md"
    location = hashlib.sha256(str(path).encode()).hexdigest()[:16]
    logo.CACHE = logo.ROOT / ".cache" if name == "default" else logo.ROOT / ".cache" / "repositories" / name / location
    logo.HISTORY_CACHE = logo.CACHE / "history-check.json"
    logo.STRUCTURE_CACHE = logo.CACHE / "structure-cache.json"
    logo.INBOX = logo.ROOT / "inbox" if name == "default" else path / "inbox"


def setup_data_repository(path: Path) -> None:
    if (path / "_visual").exists() and not visual_enabled(path):
        raise logo.LogoError("已有 _visual 目录与仓库模式或启用规则不符，未接管。请先核实来源")
    path.mkdir(parents=True, exist_ok=True)
    if not (path / ".git").exists():
        logo.run(["git", "-C", str(path), "init", "-q"])
    if not git_root(path):
        raise logo.LogoError(f"不是独立 Git 仓库：{path}")
    ignore = path / ".gitignore"
    extended = ignore.is_file() and ignore.read_bytes().endswith((logo.TEMPLATES / "visual.gitignore").read_bytes())
    wanted = logo.visual_ignore() if extended else logo.PROJECTS_GITIGNORE_TEMPLATE.read_bytes()
    if not ignore.exists() or ignore.read_bytes() != wanted:
        ignore.write_bytes(wanted)
        print(f"已写入 {logo.rel(ignore)}（白名单模板），请在该设计仓库提交")
    hook = os.path.relpath(logo.ROOT / ".githooks" / "projects", path)
    logo.run(["git", "-C", str(path), "config", "core.hooksPath", hook])


def brand_files(path: Path) -> list[Path]:
    return [p for p in path.glob("*/project.toml") if p.parent.name != "inbox"]


def visual_enabled(path: Path) -> bool:
    ignore = path / ".gitignore"
    return kind(path) == "workspace" and ignore.is_file() and ignore.read_bytes() == logo.visual_ignore()


def check_layout(path: Path, value: str) -> list[str]:
    projects = brand_files(path)
    errors = []
    tracked = subprocess.run(["git", "-C", str(path), "ls-files", "--", "inbox/project.toml"], capture_output=True,
                             text=True, env=logo.git_env(path)).stdout
    if tracked.strip():  # 收件箱里未提交的外部文件不算品牌
        errors.append("inbox 是收件箱保留目录，不能用作品牌项目目录")
    if value == "single":
        if len(projects) > 1:
            errors.append("single 仓库最多容纳一个品牌项目")
        if (path / "_series").exists() or any("series" in logo.load_toml(p) for p in projects):
            errors.append("single 仓库只管理独立品牌；系列请放在 workspace 仓库")
    return errors


def check_selected(errors: list[str], staged: bool = False) -> None:
    try:
        value = kind(logo.PROJECTS, staged)
        errors.extend(check_layout(logo.PROJECTS, value))
        if staged and value == "single":
            paths_ = logo.projects_paths("ls-files", "-z", "--cached")
            if sum(bool(re.fullmatch(r"[^/]+/project\.toml", p)) for p in paths_) > 1:
                errors.append("单品牌仓库（single）最多容纳一个独立品牌。暂存区包含多个品牌项目，请核对准备提交的内容。")
            if any(p.startswith("_series/") for p in paths_):
                errors.append("single 仓库暂存区不能包含系列记录")
            for path_ in paths_:
                if re.fullmatch(r"[^/]+/project\.toml", path_):
                    raw = logo.staged_bytes(logo.PROJECTS / path_)
                    try:
                        cfg = tomllib.loads(raw.decode("utf-8")) if raw is not None else {}
                    except (UnicodeError, tomllib.TOMLDecodeError):
                        errors.append(f"暂存区 {path_} 不是有效 TOML")
                        continue
                    if "series" in cfg:
                        errors.append("single 仓库暂存区不能登记品牌系列关系")
    except logo.LogoError as e:
        errors.append(str(e))


def cmd_list(a) -> None:
    data = registry()
    items = []
    for name, path in paths(data).items():
        try:
            value = kind(path)
            error = "" if git_root(path) else ("未启用（projects/ 不存在；需要时 ./logo --repo default setup）"
                                               if name == "default" else "尚未初始化或路径已失效")
        except logo.LogoError as e:
            value, error = "?", str(e)
        items.append({"id": name, "path": str(path), "kind": value, "active": name == data["active"],
                      "projects": len(brand_files(path)), "error": error})
    if a.json:
        print(json.dumps({"active": data["active"], "repositories": items}, ensure_ascii=False, indent=2))
    else:
        for item in items:
            print(f"{'*' if item['active'] else ' '} {item['id']} · {item['kind']} · {item['projects']} 个品牌 · {item['path']}"
                  + (f" · {item['error']}" if item['error'] else ""))


@registry_locked
def cmd_new(a) -> None:
    data = registry()
    if a.id == "default" or not logo.SLUG_RE.fullmatch(a.id) or a.id in paths(data):
        raise logo.LogoError("仓库名须为未使用的小写英文/数字/短横线；default 已保留")
    path = REPOSITORIES / a.id
    validate_location(path, paths(data))
    if path.exists():
        raise logo.LogoError(f"目录 {path} 已存在，未覆盖。如果这里已有设计仓库，请用 ./logo repo add 登记。")
    setup_data_repository(path)
    logo.write_new(path / "repository.toml", f'[repository]\nkind = "{a.kind}"\n')
    data["repositories"][a.id] = path.relative_to(logo.ROOT).as_posix()
    save(data)
    logo.run([sys.executable, str(logo.ROOT / "tools" / "logo.py"), "--repo", a.id, "index"])
    print(f"已创建 {a.kind} 仓库 {a.id} → {logo.rel(path)}")
    print(f"选择本次命令：./logo --repo {a.id} status；设为默认：./logo repo use {a.id}")
    print(f"初始 repository.toml、.gitignore 与 PROJECTS.md 尚未提交，请在该仓库配置提交身份后保存")


@registry_locked
def cmd_add(a) -> None:
    data = registry()
    if a.id == "default" or not logo.SLUG_RE.fullmatch(a.id) or a.id in paths(data):
        raise logo.LogoError("仓库名非法、已登记或被保留")
    path = Path(a.path).expanduser().resolve()
    validate_location(path, paths(data))
    if not git_root(path):
        raise logo.LogoError("只能登记已有的独立 Git 仓库，不能把其子目录当作仓库")
    validate_tree(path)
    tracked = subprocess.run(["git", "-C", str(path), "ls-files", "-z"], capture_output=True, text=True,
                             check=True, env=logo.git_env(path)).stdout.split("\0")
    bad = [p for p in tracked if p and not logo.path_allowed(p, "projects")]
    if bad or (path / "project.toml").exists():
        raise logo.LogoError("已有仓库不符合设计仓库结构（品牌资料应在 <slug>/ 内），拒绝修改")
    errors = check_layout(path, kind(path))
    if errors:
        raise logo.LogoError("；".join(errors))
    setup_data_repository(path)
    data["repositories"][a.id] = logo.rel(path)
    save(data)
    print(f"已登记 {a.id} → {path}；Git 历史与设计文件保留。请先用 ./logo --repo {a.id} index --preview 核对差异，再按需生成并运行 check。")


@registry_locked
def cmd_use(a) -> None:
    select(a.id)
    data = registry()
    data["active"] = a.id
    save(data)
    print(f"默认设计仓库已切换为 {a.id}（只影响本机未指定 --repo 的操作）")


@registry_locked
def cmd_forget(a) -> None:
    data = registry()
    if a.id not in data["repositories"]:
        raise logo.LogoError("该仓库未登记，或是不可移除的 default")
    del data["repositories"][a.id]
    if data["active"] == a.id:
        data["active"] = "default"
    save(data)
    print(f"已取消本机登记：{a.id}；仓库目录、设计文件与 Git 历史均保留")


def all_repositories(a) -> None:
    if getattr(a, "slug", None) or getattr(a, "staged", False) or (a.cmd == "check" and a.scope != "all"):
        raise logo.LogoError("--all-repos 不能与项目名、--staged 或 --scope 同时使用")
    results, failed = [], False
    if a.cmd == "check":
        r = subprocess.run([sys.executable, str(logo.ROOT / "tools/logo.py"), "--repo", "default", "check", "--scope", "system"],
                           cwd=logo.ROOT, capture_output=True, text=True)
        print("[系统仓库]\n" + r.stdout + r.stderr, end="")
        failed |= r.returncode != 0
    for name, path in paths().items():
        if name == "default" and not (path / ".git").exists():
            continue
        command = [sys.executable, str(logo.ROOT / "tools/logo.py"), "--repo", name, a.cmd]
        if a.cmd == "check":
            command += ["--scope", "projects"]
        elif a.json:
            command.append("--json")
        r = subprocess.run(command, cwd=logo.ROOT, capture_output=True, text=True)
        item = {"repository": name, "path": str(path)}
        if r.returncode:
            failed = True
            item["error"] = (r.stdout + r.stderr).strip()
        elif a.cmd == "status" and a.json:
            item.update(json.loads(r.stdout))
        results.append(item)
        if a.cmd == "check":
            print(f"[设计仓库 {name}]\n" + r.stdout + r.stderr, end="")
        elif not a.json:
            if name == "default" or "error" in item:  # 其他仓库的正常输出已带仓库名和路径。
                print(f"[设计仓库 {name}] {path}")
            if "error" in item:
                print("✗ " + item["error"])
            else:  # 使用与单仓一致的提示，保留 --json 的原有格式。
                print(r.stdout, end="")
    if a.cmd == "status" and a.json:
        print(json.dumps({"repositories": results}, ensure_ascii=False, indent=2))
    elif not results:
        print("没有已初始化的设计仓库，请运行 ./logo setup 或 ./logo repo new")
    if failed:
        raise SystemExit(1)


def register(sub) -> None:
    s = sub.add_parser("repo", help="设计仓库：登记、创建、选择；支持单品牌和多品牌工作区")
    s.set_defaults(fn=cmd_list, json=False)
    ss = s.add_subparsers(dest="repo_action")
    p = ss.add_parser("list", help="列出本机登记的设计仓库")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_list)
    p = ss.add_parser("new", help="在 repositories/<名称>/ 新建独立设计仓库")
    p.add_argument("id")
    p.add_argument("--kind", choices=KINDS, default="workspace")
    p.set_defaults(fn=cmd_new)
    p = ss.add_parser("add", help="登记已有设计仓库并配置钩子，不迁移设计历史")
    p.add_argument("id")
    p.add_argument("path")
    p.set_defaults(fn=cmd_add)
    for command, fn in (("use", cmd_use), ("forget", cmd_forget)):
        p = ss.add_parser(command, help="切换默认仓库" if command == "use" else "取消本机登记，保留目录与历史")
        p.add_argument("id")
        p.set_defaults(fn=fn)
