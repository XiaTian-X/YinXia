#!/usr/bin/env python3
"""印夏 YìnXià 命令行工具。

所有项目操作（新建、出版本、发布、导出、检查）都通过本脚本完成，
以保证目录结构、命名、追溯记录和不可变规则始终一致。

用法：./logo <命令> [参数]，运行 ./logo -h 查看全部命令。
"""
from __future__ import annotations

import argparse
import datetime as dt
import functools
import hashlib
import html
import json
import math
import os
import re
import shlex
import shutil
import struct
import subprocess
import sys
import sysconfig
import tempfile
import threading
import tomllib
import unicodedata
import urllib.parse
import zipfile
import xml.etree.ElementTree as ET
from contextlib import contextmanager, nullcontext
from pathlib import Path

from svgstyles import (COLOR_ATTRS, HEX_IN_TEXT_RE, animated_style, attribute_colors, external_css, mask_css, paint_color,
                       recolor_text, strip_external_css, style_color_spans, style_colors, svg_colors, svg_reference_errors)

# ./logo 以脚本方式运行本文件（__main__）；登记为 logo，使 covers.py 的 import logo 拿到同一份模块
sys.modules.setdefault("logo", sys.modules[__name__])

# ---------------------------------------------------------------------------
# 路径与常量
# ---------------------------------------------------------------------------
SYSTEM_NAME_ZH = "印夏"
SYSTEM_NAME_PINYIN = "YìnXià"
SYSTEM_DISPLAY_NAME = f"{SYSTEM_NAME_ZH} {SYSTEM_NAME_PINYIN}"
SYSTEM_NAME_ASCII = "YinXia"  # 仓库名、交接协议和 Skill ID 使用稳定的 ASCII 标识
ROOT = Path(__file__).resolve().parent.parent
REPOSITORY_ID = "default"
STAGED_CHECK = False  # 提交检查时，设计配置以将提交的暂存区内容为准
STAGED_SYSTEM = False  # 系统仓库提交检查时，系统配置（config/、字体登记与授权）以暂存区内容为准
PROJECTS = ROOT / "projects"  # 当前选中的独立设计仓库；CLI 解析后、业务模块导入前绑定
INBOX = ROOT / "inbox"
TEMPLATES = ROOT / "templates"
CONFIG = ROOT / "config"
TARGETS_TOML = CONFIG / "logo-targets.toml"
CACHE = ROOT / ".cache"
FONTS_DIR = ROOT / "assets" / "fonts"
FONTS_TOML = FONTS_DIR / "fonts.toml"
PROJECTS_MD = PROJECTS / "PROJECTS.md"
README_MD = PROJECTS / "README.md"  # 设计仓库首页：repository.toml 有 [readme] 时由 ./logo index 生成

SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"
ET.register_namespace("", SVG_NS)
ET.register_namespace("xlink", XLINK_NS)

SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
VERSION_ID_RE = re.compile(r"^([A-Z])-v(\d{3})$")
RELEASE_RE = re.compile(r"^r(\d+)$")
CONCEPT_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp"}
LICENSE_REVIEW_NAME = "LICENSE-REVIEW.md"  # 非开源字体的授权复核记录，放在字体目录内
LICENSE_REVIEW_REQUIRED = ("允许用于 Logo / 商标", "允许转曲（文字转路径）")
FONT_BINARY_RE = re.compile(r"\.(otf|ttf|ttc|woff2?)$", re.I)  # 字体文件不进 Git
HEX6_RE = re.compile(r"^#[0-9A-F]{6}$")
STAGES = ["briefing", "exploring", "iterating", "releasing", "delivered", "paused"]
STATE_KEYS = ["stage", "selected_direction", "selected_version", "current_release"]
# CSS 中指向外部资源的 url(...)（url(#id) 引用文档内元素，允许）与 @import
EXTERNAL_CSS_RE = re.compile(r"""url\((?!\s*['"]?#)|@import""", re.I)
FORBIDDEN_TAGS = {
    "text": "文字必须转为路径（使用 ./logo outline）",
    "tspan": "文字必须转为路径（使用 ./logo outline）",
    "textPath": "文字必须转为路径（使用 ./logo outline）",
    "image": "禁止内嵌位图",
    "script": "禁止脚本",
    "foreignObject": "禁止 foreignObject",
}

# 不可变（提交后禁止修改/删除）与只追加文件的路径规则（相对项目仓库根目录）
VISUAL_KEY = r"_visual/[a-z0-9]+(?:-[a-z0-9]+)*"
VISUAL_ORIGINAL = re.compile(
    rf"^{VISUAL_KEY}/v[0-9]{{3,}}/(?:record\.json|source\.(?:svg|png|jpe?g|webp|gif))$"
)
VISUAL_RECORD = re.compile(rf"^(?:{VISUAL_KEY}/selections|_visual/links)\.jsonl$")
FROZEN_PATTERNS = [
    VISUAL_ORIGINAL,
    re.compile(r"^[^/]+/directions/[^/]+/v\d{3}/logo\.svg$"),
    re.compile(r"^[^/]+/releases/r\d+/layouts/[^/]+\.svg$"),
    re.compile(r"^[^/]+/concepts/\d{3}-[^/]+\.(png|jpe?g|webp)$"),
    re.compile(r"^[^/]+/covers/[^/]+/assets/\d{3}-[^/]+\.(png|jpe?g|webp)$"),  # 封面素材登记后不可替换
    re.compile(r"^_series/[^/]+/covers/[^/]+/assets/\d{3}-[^/]+\.(png|jpe?g|webp)$"),  # 家族封面素材同样
    re.compile(r"^[^/]+/icons/[^/]+/v\d{3}/(icon|small)\.svg$"),  # 应用图标版本
    re.compile(r"^[^/]+/motions/[^/]+/v\d{3}/motion\.svg$"),  # 动态标志版本
    re.compile(r"^[^/]+/taglines/[^/]+/v\d{3}/tagline(?:\.dark)?\.svg$"),  # 独立标语图版本（含深色版）
]

APPEND_ONLY_PATTERNS = [
    VISUAL_RECORD,
    re.compile(r"^[^/]+/directions/[^/]+/v\d{3}/notes\.md$"),
    re.compile(r"^[^/]+/directions/[^/]+/direction\.md$"),
    re.compile(r"^[^/]+/releases/r\d+/(release|guide)\.md$"),
    re.compile(r"^[^/]+/decisions/[^/]+\.md$"),
    re.compile(r"^[^/]+/concepts/[^/]+\.md$"),
    re.compile(r"^[^/]+/covers/[^/]+/cover\.md$"),
    re.compile(r"^[^/]+/covers/[^/]+/assets/[^/]+\.md$"),
    re.compile(r"^_series/[^/]+/series\.md$"),
    re.compile(r"^_series/[^/]+/covers/[^/]+/cover\.md$"),
    re.compile(r"^_series/[^/]+/covers/[^/]+/assets/[^/]+\.md$"),
    re.compile(r"^[^/]+/icons/[^/]+/icon\.md$"),
    re.compile(r"^[^/]+/icons/[^/]+/v\d{3}/notes\.md$"),
    re.compile(r"^[^/]+/motions/[^/]+/motion\.md$"),
    re.compile(r"^[^/]+/motions/[^/]+/v\d{3}/notes\.md$"),
    re.compile(r"^[^/]+/taglines/[^/]+/tagline\.md$"),
    re.compile(r"^[^/]+/taglines/[^/]+/v\d{3}/notes\.md$"),
]

# 系统仓库允许提交的文件（相对仓库根目录，精确到目录与文件类型）；与 .gitignore 的白名单保持一致
SYSTEM_FILE_PATTERNS = [re.compile(p) for p in (
    r"\.gitignore", r"AGENTS\.md", r"CLAUDE\.md", r"README\.md", r"logo",
    r"LICENSE\.md", r"PROJECT-RIGHTS\.md", r"THIRD-PARTY\.md",
    r"\.agents/skills/[a-z0-9-]+/[A-Za-z0-9_./-]+\.(md|py|sh|toml|json)",
    r"\.claude/settings\.json", r"\.claude/(commands|agents|skills)/[A-Za-z0-9_./-]+\.md",
    r"\.githooks/pre-commit", r"\.githooks/projects/pre-(?:merge-)?commit",
    r"assets/fonts/fonts\.toml", r"assets/fonts/[a-z0-9-]+/(LICENSE|OFL)[A-Za-z0-9_.-]*\.(txt|md)",
    r"config/[a-z0-9-]+\.toml",
    r"templates/[a-z0-9-]+\.(md|svg|toml|gitignore)",
    r"tools/[a-z0-9_]+\.py", r"tools/requirements\.txt",
    r"tests/[a-z0-9_]+\.py",
)]
# 项目仓库根目录允许的文件；项目目录内的文件见 PROJECT_FILE_PATTERNS，系列记录见 SERIES_FILE_RE
PROJECTS_ROOT_FILES = {"PROJECTS.md", "README.md", "LICENSE.md", ".gitignore", "repository.toml"}
SERIES_FILE_RE = re.compile(r"_series/([a-z0-9]+(?:-[a-z0-9]+)*)/(.+)")  # 系列目录内：series.toml/md 与家族封面

# 密钥与凭据：文件名特征，以及内容特征（私钥、各平台访问令牌）
SECRET_NAME_RE = re.compile(
    r"^(\.env(\..+)?|.*\.(pem|key|p12|pfx|jks|keystore|gpg|crt|cer|der|csr|p7b|p7c)"
    r"|id_(rsa|dsa|ecdsa|ed25519).*|\.git-credentials|auth\.json|service[-_]account.*\.json"
    r"|\.netrc|\.npmrc|\.pypirc)$", re.I)
# 仅用于系统仓库：项目仓库的文件名来自用户输入（如 001-secret-garden.md），按关键词判断会误伤
SECRET_KEYWORD_RE = re.compile(r"credential|secret", re.I)
PROJECTS_GITIGNORE_TEMPLATE = TEMPLATES / "projects.gitignore"


def visual_ignore() -> bytes:
    return PROJECTS_GITIGNORE_TEMPLATE.read_bytes() + (TEMPLATES / "visual.gitignore").read_bytes()


def known_project_ignore(path: Path) -> bool:
    if not path.is_file():
        return False
    data = path.read_bytes()
    return data == PROJECTS_GITIGNORE_TEMPLATE.read_bytes() or data == visual_ignore()


TRANSIENT_DIRS = {".cache", ".venv", "node_modules", "__pycache__", ".pytest_cache", ".mypy_cache",
                  ".ruff_cache", ".tox", ".idea", ".vscode", ".ssh", ".aws", ".gnupg"}
TRANSIENT_NAME_RE = re.compile(r"(?:~$|\.(?:swp|swo|tmp|temp|bak|orig|log|part)(?:\.|$))", re.I)
SECRET_CONTENT_RE = re.compile("|".join((
    r"-----BEGIN (?:(?:[A-Z]+ )*PRIVATE KEY|PGP PRIVATE KEY BLOCK|CERTIFICATE)-----",
    r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b",           # AWS Access Key（含临时凭据）
    r"\bgh[pousr]_[A-Za-z0-9]{36,}",              # GitHub token
    r"\bgithub_pat_[A-Za-z0-9_]{60,}",            # GitHub fine-grained token
    r"\bsk-ant-[A-Za-z0-9_-]{20,}",               # Anthropic API key
    r"\bsk-(?:proj-)?[A-Za-z0-9_-]{32,}",          # OpenAI 风格 API key
    r"\bxox[abprs]-[A-Za-z0-9-]{10,}",            # Slack token
    r"\bAIza[0-9A-Za-z_-]{35}",                   # Google API key
    # 非固定前缀的长凭据：敏感字段中的明文字符串（环境变量表达式不匹配）。
    r'''(?i:\b(?:api[_-]?key|access[_-]?token|refresh[_-]?token|client[_-]?secret|(?:aws[_-]?)?secret[_-]?access[_-]?key)\b["']?\s*[:=]\s*["'][A-Za-z0-9_./+=-]{16,}["'])''',
)))
PROJECT_FILE_PATTERNS = [re.compile(p) for p in (
    r"project\.toml",
    r"brief\.md",
    r"(concepts|directions|decisions|releases)/\.gitkeep",
    r"concepts/\d{3}-[a-z0-9-]+\.(md|png|jpe?g|webp)",
    r"directions/[A-Z]-[a-z0-9-]+/direction\.md",
    r"directions/[A-Z]-[a-z0-9-]+/v\d{3}/(logo\.svg|notes\.md)",
    r"decisions/\d{3}-[a-z0-9-]+\.md",
    r"releases/r\d+/(release|guide)\.md",
    r"releases/r\d+/layouts/[a-z0-9.-]+\.svg",
    r"covers/\.gitkeep",
    r"covers/\d{3}-[a-z0-9-]+/cover\.(toml|md)",
    r"covers/\d{3}-[a-z0-9-]+/(?:[0-9.]+x[0-9.]+|readme(?:-narrow)?(?:\.dark)?)\.svg",  # 首页头图画幅另可有深色稿
    r"covers/\d{3}-[a-z0-9-]+/assets/\d{3}-[a-z0-9-]+\.(md|png|jpe?g|webp)",
    r"latest/[a-z0-9.-]+-latest\.svg",  # 当前发布的固定地址副本，由 ./logo latest 生成
    r"icons/\d{3}-[a-z0-9-]+/icon\.(toml|md)",  # 应用图标，由 ./logo icon 管理
    r"icons/\d{3}-[a-z0-9-]+/v\d{3}/(icon\.svg|small\.svg|notes\.md)",
    r"motions/\d{3}-[a-z0-9-]+/motion\.(toml|md)",  # 动态标志，由 ./logo motion 管理
    r"motions/\d{3}-[a-z0-9-]+/v\d{3}/(motion\.svg|notes\.md)",
    r"taglines/\d{3}-[a-z0-9-]+/tagline\.(toml|md)",  # 独立标语图，由 ./logo tagline 管理
    r"taglines/\d{3}-[a-z0-9-]+/v\d{3}/(tagline\.svg|tagline\.dark\.svg|notes\.md)",  # 深色版供封面深色稿使用
)]

# 项目文档与其模板（用于检测未填写的模板占位）
DOC_TEMPLATES = [
    (re.compile(r"^[^/]+/brief\.md$"), "brief.md"),
    (re.compile(r"^[^/]+/directions/[^/]+/direction\.md$"), "direction.md"),
    (re.compile(r"^[^/]+/directions/[^/]+/v\d{3}/notes\.md$"), "version-notes.md"),
    (re.compile(r"^[^/]+/releases/r\d+/release\.md$"), "release.md"),
    (re.compile(r"^[^/]+/releases/r\d+/guide\.md$"), "release-guide.md"),
    (re.compile(r"^[^/]+/decisions/\d{3}-[^/]+\.md$"), "decision.md"),
    (re.compile(r"^[^/]+/concepts/\d{3}-[^/]+\.md$"), "concept.md"),
    (re.compile(r"^[^/]+/covers/[^/]+/cover\.md$"), "cover.md"),
    (re.compile(r"^[^/]+/covers/[^/]+/assets/\d{3}-[^/]+\.md$"), "cover-asset.md"),
    (re.compile(r"^[^/]+/icons/[^/]+/icon\.md$"), "icon.md"),
    (re.compile(r"^[^/]+/icons/[^/]+/v\d{3}/notes\.md$"), "icon-notes.md"),
    (re.compile(r"^[^/]+/motions/[^/]+/motion\.md$"), "motion.md"),
    (re.compile(r"^[^/]+/motions/[^/]+/v\d{3}/notes\.md$"), "motion-notes.md"),
    (re.compile(r"^[^/]+/taglines/[^/]+/tagline\.md$"), "tagline.md"),
    (re.compile(r"^[^/]+/taglines/[^/]+/v\d{3}/notes\.md$"), "tagline-notes.md"),
    # 系列规则按架构使用不同模板，同一路径匹配多个模板时合并检测
    (re.compile(r"^_series/[^/]+/series\.md$"), "series-unified.md"),
    (re.compile(r"^_series/[^/]+/series\.md$"), "series-endorsed.md"),
    (re.compile(r"^_series/[^/]+/series\.md$"), "series-independent.md"),
    (re.compile(r"^_series/[^/]+/covers/[^/]+/cover\.md$"), "cover.md"),  # 家族封面
    (re.compile(r"^_series/[^/]+/covers/[^/]+/assets/\d{3}-[^/]+\.md$"), "cover-asset.md"),
]
OUTLINE_FONT_RE = re.compile(r"<!--\s*outline:\s*font=([A-Za-z0-9_-]+)")  # ./logo outline 写入的来源注释
DECISION_REF_RE = re.compile(r"decisions/(\d{3}-[a-z0-9-]+\.md)")
CONCEPT_REF_RE = re.compile(r"concepts/(\d{3}-[a-z0-9-]+\.md)")

# 单色/反白版结构检查：只看图形内部（离轮廓 2px 以上）的颜色分界线——外轮廓任何配色都会保留，不能算数。
# 非彩色版保留的内部分界线不足彩色版的 STRUCTURE_MIN_RATIO 时提醒。标定（256px 渲染）：
# cat-dog 各版本单色化后 0%；正确修复（次色留白）100%；单色 Logo、acme 等无内部结构的跳过。
STRUCTURE_MIN_RATIO = 0.6
STRUCTURE_MIN_INTERIOR = 150  # 彩色版内部分界线少于此像素数视为没有内部结构（如同色图形重叠的抗锯齿接缝）
STRUCTURE_RENDER_SIZE = 256
STRUCTURE_CACHE = CACHE / "structure-cache.json"
HISTORY_CACHE = CACHE / "history-check.json"  # 项目仓库历史扫描结果（按 HEAD 缓存）
MODE_NAMES = {"color": "彩色", "mono": "单色", "reversed": "反白"}
STRUCTURE_PALETTE_HINT = "在 [color_modes.mono] 中把部分颜色映射为 #FFFFFF、在 [color_modes.reversed] 中映射为 #000000，作为留白保留细节"

RELEASE_LAYOUT_CHECKLIST = "\n".join((
    "- [ ] `primary.svg`（必需：主版）",
    "- [ ] `icon.svg`（可选：纯图形版，用于小尺寸与图标类目标；缺省时用 primary）",
    "- [ ] `horizontal.svg` / `wordmark-cn.svg` / `wordmark-en.svg` / `wordmark-pinyin.svg`（可选：带文字的组合版）",
    "- [ ] `slogan.svg`（可选：标志与标语的组合版，标语须在下方“标语”一节登记）",
    "- [ ] `tagline.svg`（可选：只有标语、不含标志的排版，用登记的字体转曲，标语须在下方“标语”一节登记）",
    "- App 图标、网站图标与头像不放在发布里：用 ./logo icon 单独设计（没有时导出按标志自动排版）",
))

# Logo 资产：标志版式（svg 目标与单色结构检查的对象）与按需生成的目标
LOGO_LAYOUTS = ("primary", "icon", "horizontal", "wordmark-cn", "wordmark-en", "wordmark-pinyin", "slogan", "tagline")
SLOGAN_LAYOUTS = {"slogan": "标语组合版", "tagline": "仅标语版式"}  # 须与 release.md 登记的标语一致
MANUAL_LAYOUTS = ("app-icon", "avatar")  # 旧发布中的手工覆盖：已冻结的照常使用，新发布改用 ./logo icon
LAYOUT_NAMES_HINT = "可用：" + "、".join(LOGO_LAYOUTS) + " 及 <标志版式>.<配色>.svg"
TARGET_NAMES = ("svg", "favicon", "ios", "android", "avatar", "motion")
LEGACY_PROFILE_TARGETS = {"general": "svg", "favicon": "favicon", "ios": "ios", "android": "android",
                          "social": "avatar"}  # 旧写法 [export] profiles 的换算

# release.md 头部字段（模板写法 “- **基于**: A-v001”）到元数据键名的映射
RELEASE_META_KEYS = {"基于": "based_on", "日期": "date", "based_on": "based_on", "date": "date"}


class LogoError(Exception):
    """可预期的用户错误，直接打印信息并以非零状态退出。"""


def cli_prefix() -> str:
    if REPOSITORY_ID.startswith("hook-"):
        return "./logo --repo-path " + shlex.quote(str(PROJECTS))
    if REPOSITORY_ID != "default":
        return "./logo --repo " + REPOSITORY_ID
    import repositories
    try:
        active = repositories.registry()["active"]
    except LogoError:
        active = "?"
    return "./logo" if active == "default" else "./logo --repo default"


def index_hint() -> str:
    """品牌原稿和选定记录变动后，提示先核对差异再刷新。"""
    cli = cli_prefix()
    return f"先运行 {cli} index --preview 核对首页和看板，再运行 {cli} index 更新并一起提交。"


def scope_hint(text: str) -> str:
    """仅用于静态提示。含路径或用户输入的消息在构造时用 cli_prefix()，保留原文。"""
    return re.sub(r"\./logo(?!\s+--repo(?:-path)?\b)(?=\s|$)", lambda _: cli_prefix(), text)


def projects_git_prefix() -> str:
    return "git -C " + shlex.quote(rel(PROJECTS))


def project_hooks_path() -> str:
    return os.path.relpath(ROOT / ".githooks" / "projects", PROJECTS)


# ---------------------------------------------------------------------------
# 通用工具
# ---------------------------------------------------------------------------
def today() -> str:
    return dt.date.today().isoformat()


def rel(p: Path) -> str:
    try:
        return p.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return str(p)


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run(cmd: list[str], capture: bool = False) -> str:
    try:
        env = git_env(Path(cmd[cmd.index("-C") + 1])) if cmd[0] == "git" and "-C" in cmd else None
        r = subprocess.run(cmd, check=True, capture_output=True, text=True, env=env)
    except FileNotFoundError:
        raise LogoError(f"找不到命令：{cmd[0]}，请先安装")
    except subprocess.CalledProcessError as e:
        raise LogoError(f"命令失败：{' '.join(cmd)}\n{e.stderr.strip()}")
    return r.stdout if capture else ""


def append_text(path: Path, text: str) -> None:
    """原字节不动，包括 CRLF 和末尾空行；只追加新的 UTF-8 记录。"""
    # series sync 会整份替换 series.md。评审、骨架和导入须先拿同一把锁再打开文件，
    # 避免追加到已被替换的旧文件。其他记录由各自的命令管理锁，不重复获取。
    lock = project_lock() if path.name == "series.md" else nullcontext()
    with lock, path.open("ab") as stream:
        stream.write(text.encode("utf-8"))


def load_toml(p: Path) -> dict:
    try:
        if STAGED_CHECK and p.resolve().is_relative_to(PROJECTS):
            raw = staged_bytes(p)
            if raw is None:
                raise LogoError(f"暂存区缺少配置：{rel(p)}")
            return tomllib.loads(raw.decode("utf-8"))
        if STAGED_SYSTEM and is_system_config(p):
            raw = system_staged_bytes(p)
            if raw is None:
                raise LogoError(f"暂存区缺少配置：{rel(p)}")
            return tomllib.loads(raw.decode("utf-8"))
        with p.open("rb") as f:
            return tomllib.load(f)
    except FileNotFoundError:
        raise LogoError(f"文件不存在：{rel(p)}")
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as e:
        raise LogoError(f"{rel(p)} 格式错误：{e}")


def decode_utf8(data: bytes, path: Path) -> str:
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        raise LogoError(f"{rel(path)}: 不是 UTF-8 文本，请改用 UTF-8 重新保存，或从 Git 恢复")


def read_utf8(path: Path) -> str:
    """读取设计资料与系统文本；编码错误时指明是哪个文件，由调用方决定是否影响其他项目。"""
    return decode_utf8(path.read_bytes(), path).replace("\r\n", "\n").replace("\r", "\n")


def template_text(template_name: str) -> str:
    try:
        return read_utf8(TEMPLATES / template_name)
    except FileNotFoundError:
        raise LogoError(f"系统模板缺失：{rel(TEMPLATES / template_name)}，请从 Git 恢复")


def render_template(template_name: str, **values: str) -> str:
    text = template_text(template_name)
    return re.sub(r"\{\{([a-zA-Z_][a-zA-Z0-9_]*)\}\}", lambda m: values.get(m[1], m[0]), text)


def write_new(p: Path, content: str) -> None:
    if p.exists():
        raise LogoError(f"文件已存在，拒绝覆盖：{rel(p)}")
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")


def to_slug(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    if not s:
        raise LogoError(f"无法从 “{text}” 生成英文短名，请使用小写英文/数字/短横线")
    return s


# ---------------------------------------------------------------------------
# 项目模型
# ---------------------------------------------------------------------------
@functools.lru_cache(maxsize=1)
def staged_project_paths() -> frozenset[str]:
    """仅在单次提交检查中复用 Git 的路径清单，包括 commit --only 的临时索引。"""
    raw = git("ls-files", "--cached", "-z", repo="projects").stdout
    return frozenset(path for path in raw.decode("utf-8").split("\0") if path)


def project_subdirs(d: Path, pattern: re.Pattern | None = None) -> list[Path]:
    """提交时从索引中的文件还原直接子目录，避免工作区的增删干扰检查。"""
    if STAGED_CHECK:
        prefix = d.relative_to(PROJECTS).as_posix() + "/"
        dirs = {d / rest.split("/", 1)[0] for path in staged_project_paths()
                if path.startswith(prefix) and "/" in (rest := path[len(prefix):])}
    else:
        dirs = {p for p in d.iterdir() if p.is_dir()} if d.is_dir() else set()
    return sorted(p for p in dirs if pattern is None or pattern.fullmatch(p.name))


def palette_mode_map(cfg: dict, mode: str) -> dict[str, str]:
    """从项目配置取得实际生效的 {原色 HEX: 目标 HEX}，也供系列同步在写入前验证。"""
    pal = {k: v.upper() for k, v in cfg.get("palette", {}).items()}
    if mode == "color":
        return {v: v for v in pal.values()}
    defaults = {"mono": "#000000", "reversed": "#FFFFFF"}
    overrides = {k: v.upper() for k, v in cfg.get("color_modes", {}).get(mode, {}).items()}
    if mode not in defaults and not overrides:
        raise LogoError(f"未知配色模式：{mode}（请在 [color_modes.{mode}] 中定义映射）")
    return {hexv: overrides.get(key, defaults.get(mode, hexv)) for key, hexv in pal.items()}


class Project:
    def __init__(self, slug: str):
        if not SLUG_RE.fullmatch(slug) or slug == "inbox":
            raise LogoError("项目短名必须是小写英文、数字和短横线，不能使用路径或收件箱保留名")
        self.slug = slug
        self.dir = PROJECTS / slug
        exists = staged_bytes(self.dir / "project.toml") is not None if STAGED_CHECK else (self.dir / "project.toml").exists()
        if not exists:
            raise LogoError(f"项目不存在：{slug}（可用 {cli_prefix()} new 创建）")

    # -- 配置 ---------------------------------------------------------------
    @property
    def toml_path(self) -> Path:
        return self.dir / "project.toml"

    @property
    def cfg(self) -> dict:
        return load_toml(self.toml_path)

    @property
    def palette(self) -> dict[str, str]:
        return {k: v.upper() for k, v in self.cfg.get("palette", {}).items()}

    def mode_map(self, mode: str) -> dict[str, str]:
        """返回 {原色 hex: 目标 hex}。"""
        return palette_mode_map(self.cfg, mode)

    @functools.cached_property
    def committed_artwork(self) -> set[Path]:
        """同一项目共用上次提交的配置和原稿清单。工作区丢失的可选稿不能当成从未提供。"""
        if not projects_repo_ready():
            return set()
        folders = [f"{self.slug}/{kind}s/" for kind in ("icon", "motion", "tagline", "release")]
        tree = git("ls-tree", "-r", "--name-only", "-z", "HEAD", "--", *folders, check=False, repo="projects")
        if tree.returncode and not git("rev-parse", "--verify", "HEAD", check=False, repo="projects").returncode:
            raise LogoError(f"无法核对 {self.slug} 已提交的配置和原稿，请先检查设计仓库")
        return {PROJECTS / name for name in tree.stdout.decode().split("\0") if name.endswith((".toml", ".svg"))}

    @functools.cached_property
    def _indexed_artwork(self) -> set[Path]:
        """工作区生成还要识别首次暂存的配置和原稿。仅在当前项目实例中复用清单。"""
        if not projects_repo_ready():
            return set()
        files = git("ls-files", "--cached", "-z", "--", f"{self.slug}/", check=False, repo="projects")
        if files.returncode:
            raise LogoError(f"无法核对 {self.slug} 的暂存记录，请先检查设计仓库")
        return {PROJECTS / name for name in files.stdout.decode().split("\0") if name.endswith((".toml", ".svg"))}

    def optional_artwork(self, path: Path, read=None) -> bytes | None:
        """只在确实未提供原稿时允许自动排版或回退。"""
        read = read or (staged_bytes if STAGED_CHECK else lambda f: f.read_bytes() if f.exists() else None)
        data = read(path)
        if data is None and projects_repo_ready():
            if path in self.committed_artwork or (not STAGED_CHECK and path in self._indexed_artwork):
                raise LogoError(f"缺少已提交或已暂存的原稿 {rel(path)}，请先核对并恢复")
        return data

    def asset_groups(self, kind: str, pattern: re.Pattern) -> list[Path]:
        """工作区整组丢失也要能发现。提交检查按索引枚举，已提交原件的删除另有冻结检查。"""
        folder = self.dir / f"{kind}s"
        groups = set(project_subdirs(folder, pattern))
        if not STAGED_CHECK:
            groups.update(f.parent for f in self.committed_artwork | self._indexed_artwork
                          if f.parent.parent == folder and f.name == f"{kind}.toml" and pattern.fullmatch(f.parent.name))
        return sorted(groups)

    def set_state(self, **updates: str) -> None:
        """在 project.toml 的 [state] 表中更新字段（保留其余内容与注释）。"""
        text = read_utf8(self.toml_path)
        updates = {**updates, "updated": today()}
        m = re.search(r"^\[state\]\s*$", text, re.M)
        if not m:
            raise LogoError("project.toml 缺少 [state] 表")
        start = m.end()
        nxt = re.search(r"^\[", text[start:], re.M)
        end = start + nxt.start() if nxt else len(text)
        section = text[start:end]
        for k, v in updates.items():
            line = f'{k} = "{v}"'
            pat = re.compile(rf"^{re.escape(k)}\s*=.*$", re.M)
            if pat.search(section):
                section = pat.sub(line, section, count=1)
            else:
                section = section.rstrip("\n") + "\n" + line + "\n"
        self.toml_path.write_text(text[:start] + section + text[end:], encoding="utf-8")

    # -- 方向与版本 -----------------------------------------------------------
    def directions(self) -> list[Path]:
        return project_subdirs(self.dir / "directions")

    def direction(self, letter: str) -> Path:
        letter = letter.upper()
        for p in self.directions():
            if p.name.split("-", 1)[0] == letter:
                return p
        raise LogoError(f"方向不存在：{letter}（可用 {cli_prefix()} direction 创建）")

    @staticmethod
    def versions_in(direction_dir: Path) -> list[Path]:
        return project_subdirs(direction_dir, re.compile(r"v\d{3}"))

    def version_dir(self, vid: str) -> Path:
        m = VERSION_ID_RE.match(vid)
        if not m:
            raise LogoError(f"版本号格式应为 A-v001，收到：{vid}")
        p = self.direction(m.group(1)) / f"v{m.group(2)}"
        if not p.exists():
            raise LogoError(f"版本不存在：{vid}")
        return p

    def latest_version_id(self, direction_dir: Path) -> str | None:
        vs = self.versions_in(direction_dir)
        return f"{direction_dir.name.split('-', 1)[0]}-{vs[-1].name}" if vs else None

    # -- 发布 -----------------------------------------------------------------
    def releases(self) -> list[Path]:
        return sorted(project_subdirs(self.dir / "releases", RELEASE_RE), key=lambda p: int(p.name[1:]))

    def no_current_release_text(self) -> str:
        """当前发布可清空，历史发布仍然保留。提交检查按暂存目录判断。"""
        return "未指定当前发布" if self.releases() else "尚未发布"

    def release_dir(self, rid: str) -> Path:
        if not isinstance(rid, str) or not RELEASE_RE.fullmatch(rid):
            raise LogoError(f"发布号格式应为 r1，收到：{rid}")
        p = self.dir / "releases" / rid
        if STAGED_CHECK:
            if not present(p / "release.md", True):
                raise LogoError(f"发布 {rid} 的 release.md 不存在或未暂存")
        elif not p.exists():
            raise LogoError(f"发布不存在：{rid}")
        return p

    def add_font(self, font_id: str) -> bool:
        """把字体写入 project.toml 的 [fonts] used（保留其余内容）；已存在时返回 False。"""
        used = list(self.cfg.get("fonts", {}).get("used", []))
        if font_id in used:
            return False
        line = "used = [" + ", ".join(f'"{x}"' for x in used + [font_id]) + "]"
        text = read_utf8(self.toml_path)
        m = re.search(r"^\[fonts\]\s*$", text, re.M)
        if not m:
            text = text.rstrip("\n") + f"\n\n[fonts]\n{line}\n"
        else:
            nxt = re.search(r"^\[", text[m.end():], re.M)
            end = m.end() + nxt.start() if nxt else len(text)
            section = text[m.end():end]
            used_re = re.compile(r"^used\s*=\s*\[[^\]]*\]", re.M)  # 数组可能跨多行
            if used_re.search(section):
                section = used_re.sub(line, section, count=1)
            else:
                section = "\n" + line + section
            text = text[:m.end()] + section + text[end:]
        self.toml_path.write_text(text, encoding="utf-8")
        return True

    def svg_fonts(self, staged: bool = False) -> dict[str, list[str]]:
        """项目各版本与发布版式中经 outline 转曲的字体 → 出现的文件（依据 outline 注释）。"""
        files = [v / "logo.svg" for d in self.directions() for v in self.versions_in(d)]
        files += [f for rd in self.releases() for f in sorted((rd / "layouts").glob("*.svg"))]
        files += sorted((self.dir / "covers").glob("*/*.svg"))  # 封面中的标题等文字同样计入
        files += sorted((self.dir / "icons").glob("*/v[0-9][0-9][0-9]/*.svg"))  # 应用图标同样计入
        files += sorted((self.dir / "motions").glob("*/v[0-9][0-9][0-9]/motion.svg"))  # 动态标志同样计入
        files += sorted((self.dir / "taglines").glob("*/v[0-9][0-9][0-9]/tagline.svg"))  # 独立标语图同样计入
        import cards  # 延迟导入：cards.py 依赖本模块
        files += [f for f in sorted((self.dir / "latest").glob(f"{self.slug}-card*-latest.svg"))
                  if cards.is_card(self.slug, f.name)]  # 展示卡里的标语同样计入
        found: dict[str, list[str]] = {}
        for f in files:
            if not f.exists():
                continue
            data = staged_bytes(f) if staged else f.read_bytes()
            if data is None:  # 未暂存，不在这次提交中
                continue
            text = data.decode("utf-8", errors="ignore")
            for fid in sorted(set(OUTLINE_FONT_RE.findall(text))):
                found.setdefault(fid, []).append(rel(f))
        return found

    def concept_ref(self, ref: str) -> str:
        """把 001 / 001-mountain 解析为 concepts/001-mountain.md，概念图未登记时报错。"""
        m = re.fullmatch(r"(\d{3})(-[a-z0-9-]+)?", ref)
        hits = sorted((self.dir / "concepts").glob(f"{m.group(1)}-*.md")) if m else []
        hits = [h for h in hits if not m.group(2) or h.stem == ref]
        if len(hits) != 1:
            raise LogoError(f"概念图未登记：{ref}（先用 {cli_prefix()} concept 登记，再用编号引用）")
        return f"concepts/{hits[0].name}"

    def release_root_version(self, rid: str) -> str:
        """沿 based_on 链（r3 → r2 → A-v004）找到发布最终基于的设计版本。"""
        seen = set()
        cur = rid
        while RELEASE_RE.fullmatch(cur):
            if cur in seen:
                raise LogoError(f"发布 {rid} 的 based_on 存在循环引用")
            seen.add(cur)
            based = load_release_meta(self.release_dir(cur)).get("based_on", "")
            if not based:
                raise LogoError(f"releases/{cur}/release.md 缺少“基于”字段")
            if RELEASE_RE.fullmatch(based) and int(based[1:]) >= int(cur[1:]):
                raise LogoError(f"releases/{cur} 只能基于更早的发布，收到：{based}")
            cur = based
        version = self.version_dir(cur)
        if STAGED_CHECK and staged_bytes(version / "logo.svg") is None:
            raise LogoError(f"版本 {cur} 的 logo.svg 没有暂存")
        return cur

    # -- 目标解析（预览用）-------------------------------------------------------
    def resolve_target(self, target: str) -> Path:
        if VERSION_ID_RE.match(target):
            return self.version_dir(target) / "logo.svg"
        m = re.fullmatch(r"(r\d+)/(.+?)(\.svg)?", target)
        if m:
            p = self.release_dir(m.group(1)) / "layouts" / f"{m.group(2)}.svg"
            if not p.exists():
                raise LogoError(f"版式不存在：{rel(p)}")
            return p
        p = Path(target)
        if p.exists():
            return p
        raise LogoError(f"无法识别的目标：{target}（支持 A-v001、r1/icon 或文件路径）")


def all_projects() -> list[Project]:
    if STAGED_CHECK:
        # 先取短名再排序，与工作区一致：按完整路径排时 “foo-bar/” 会排在 “foo/” 前面，看板就对不上。
        return [Project(slug) for slug in sorted(path.split("/")[0] for path in staged_project_paths()
                                                 if re.fullmatch(r"[^/]+/project\.toml", path))]
    if not PROJECTS.exists():
        return []
    return [Project(p.name) for p in sorted(PROJECTS.iterdir()) if p.name != "inbox" and (p / "project.toml").exists()]


# ---------------------------------------------------------------------------
# SVG 工具
# ---------------------------------------------------------------------------
SVG_NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")


def svg_viewbox(root: ET.Element, where: str) -> tuple[float, float, float, float]:
    """读取 SVG 画布。原点可为负，宽高必须为正，两个逗号之间不能省略数值。"""
    raw = root.get("viewBox", "").strip(" \t\r\n")
    if not raw:
        raise LogoError(f"{where}: 缺少 viewBox")
    fields = re.split(r"[ \t\r\n]*,[ \t\r\n]*|[ \t\r\n]+", raw)
    if len(fields) != 4 or not all(SVG_NUMBER.fullmatch(s) for s in fields):
        raise LogoError(f"{where}: viewBox 须由四个数字组成，依次为横坐标、纵坐标、宽、高")
    x, y, width, height = map(float, fields)
    if not all(math.isfinite(v) for v in (x, y, width, height)) or width <= 0 or height <= 0:
        raise LogoError(f"{where}: viewBox 须为有限数值，宽和高都须大于零")
    return x, y, width, height


# 校验诊断也出现在 status 和 handoff 的 JSON 里。保留原诊断，只在检查报告中展开说明。
ROOT_SIZE_ISSUE = "根元素不要写死 width/height，只用 viewBox"


def validate_svg_canvas(root: ET.Element, where: str) -> tuple[float, float, float, float]:
    """原稿、固定副本和首页使用同样的画布约束，内嵌的 viewBox 也须有效。"""
    if root.tag != f"{{{SVG_NS}}}svg":
        raise LogoError(f"{where}: 根元素必须是带 xmlns 的 <svg>")
    if "width" in root.attrib or "height" in root.attrib:
        raise LogoError(f"{where}: {ROOT_SIZE_ISSUE}")
    box = svg_viewbox(root, where)
    for el in root.iter():
        if el is not root and "viewBox" in el.attrib:
            svg_viewbox(el, f"{where} <{el.tag.split('}')[-1]}>")
    return box


def check_svg_canvas(svg: Path, data: bytes) -> None:
    """使用实际读取的原稿或暂存内容检查画布，避免坏稿进入选定和首页。"""
    try:
        root = ET.fromstring(data)
    except (ET.ParseError, LookupError, ValueError) as e:
        raise LogoError(f"{rel(svg)}: XML 解析失败：{e}") from e
    validate_svg_canvas(root, rel(svg))


def recolor_svg(src: Path, mapping: dict[str, str]) -> str:
    return recolor_text(read_utf8(src), mapping)


def layout_mode_text(p: Project, ldir: Path, name: str, mode: str, read=None) -> str:
    """某版式在某配色下的 SVG 文本：优先使用手工覆盖文件 name.mode.svg，否则按色板自动换色。"""
    override = ldir / f"{name}.{mode}.svg"
    read = read or (staged_bytes if STAGED_CHECK else lambda f: f.read_bytes() if f.is_file() else None)
    if mode != "color" and (data := read(override)) is not None:
        return decode_utf8(data, override)
    base = ldir / f"{name}.svg"
    if (data := read(base)) is None:
        raise LogoError(f"缺少版式 {rel(base)}")
    return recolor_text(decode_utf8(data, base), p.mode_map(mode))


def load_targets() -> dict:
    return load_toml(TARGETS_TOML)


def project_targets(p: Project) -> list[str]:
    """项目声明的生成目标：[export] targets；旧写法 profiles 自动换算（general→svg，social→avatar）。"""
    ex = p.cfg.get("export", {})
    if "targets" in ex:
        names = list(ex["targets"])
    else:
        names = [LEGACY_PROFILE_TARGETS[x] for x in ex.get("profiles", []) if x in LEGACY_PROFILE_TARGETS]
    unknown = [t for t in names if t not in TARGET_NAMES]
    if unknown:
        raise LogoError(f"[export] targets 含未知目标：{', '.join(unknown)}（可选：{', '.join(TARGET_NAMES)}）")
    return [t for t in TARGET_NAMES if t in names]


def release_logo_layouts(ldir: Path) -> list[str]:
    """发布中存在的标志版式（svg 目标与单色结构检查的对象），按固定顺序。"""
    return [n for n in LOGO_LAYOUTS if (ldir / f"{n}.svg").exists()]


def latest_name(slug: str, layout: str, mode: str) -> str:
    """latest/ 中的文件名：<slug>-<版式>[-<配色>]-latest.svg，彩色省略配色名。"""
    return f"{slug}-{layout}{'' if mode == 'color' else '-' + mode}-latest.svg"


def release_svgs(p: Project, ldir: Path, read=None):
    """固定副本与 SVG 导出共用版式、配色和缺件判断。提交检查可传入暂存区读取函数。"""
    import taglines
    for name in LOGO_LAYOUTS:
        if name == "tagline":
            if hit := taglines.mode_texts(p, ldir, read):
                for mode, data in hit[0].items():
                    yield name, mode, data
            continue
        path = ldir / f"{name}.svg"
        base = p.optional_artwork(path, read)
        if base is None:
            continue
        for mode in p.cfg.get("color_modes", {}).get("modes", ["color"]):
            override = ldir / f"{name}.{mode}.svg"
            data = p.optional_artwork(override, read) if mode != "color" else None
            if data is None:
                data = recolor_text(decode_utf8(base, path), p.mode_map(mode)).encode("utf-8")
            else:
                decode_utf8(data, override)
            yield name, mode, data


def latest_files(p: "Project", ldir: Path, read=None) -> dict[str, bytes]:
    """固定副本包括发布版式、生效标语、选定的应用图标和动态标志，以及首页展示卡。"""
    read = read or (lambda f: f.read_bytes() if f.exists() else None)
    out = {latest_name(p.slug, name, mode): data for name, mode, data in release_svgs(p, ldir, read)}
    import icons  # 延迟导入：icons.py 依赖本模块
    import motions  # 延迟导入：motions.py 依赖本模块
    for kind, choices in (("icon", icons.selected_icons(p, read=read)),
                          ("motion", motions.selected_motions(p, read=read))):
        for group, vdir in choices:
            checked_asset_release(vdir, STAGED_CHECK, read)
            svg = vdir / f"{kind}.svg"
            data = read(svg)
            if data is None:
                raise LogoError(f"缺少选定稿 {rel(svg)}")
            errors: list[str] = []
            if kind == "motion":
                check_svg(svg, motions.svg_palette(p), errors, [], animated=True, data=data)
                errors.extend(f"{rel(svg)}: {msg}" for msg in
                              motions.smil_problems(decode_utf8(data, svg), motions.motion_palette(p)))
            else:
                check_svg(svg, icons.icon_palette(p), errors, [], data=data)
            if errors:
                raise LogoError("选定稿未通过检查：\n  " + "\n  ".join(dict.fromkeys(errors)))
            out[latest_name(p.slug, f"{kind}-{group.name}", "color")] = data
    import cards  # 延迟导入：cards.py 依赖本模块
    out.update(cards.files(p, read))  # 设为首页头图的封面（宣传资料）：设计稿去掉参考线
    return out


def is_layout_file(name: str) -> bool:
    """文件名是否为系统认识的发布版式：标志版式、app-icon / avatar 手工覆盖、标志版式的配色覆盖 name.mode.svg。
    其他文件（如旧发布里的 cover-*.svg）生成时会被忽略。"""
    if not name.endswith(".svg"):
        return False
    stem = name[:-4]
    if stem in LOGO_LAYOUTS or stem in MANUAL_LAYOUTS:
        return True
    m = re.fullmatch(r"(.+)\.([a-z]+)", stem)
    return bool(m and m.group(1) in LOGO_LAYOUTS)


def mark_layout(ldir: Path, read=None) -> str:
    """图标类目标所用的图形：icon.svg，缺省时用主版 primary.svg。"""
    path = ldir / "icon.svg"
    has_icon = read(path) is not None if read else path.exists()
    return "icon" if has_icon else "primary"


def compose_svg(src_text: str, content: float, background: str | None, canvas: int = 1000) -> str:
    """把源 SVG 装进方形外框：可选铺满底色，图形等比缩放进居中、边长为 content 比例的方框。"""
    root = ET.fromstring(src_text)
    svg_viewbox(root, "自动排版源 SVG")
    inner = canvas * content
    off = (canvas - inner) / 2
    for k, v in (("x", off), ("y", off), ("width", inner), ("height", inner)):
        root.set(k, fmt_num(v))
    root.set("preserveAspectRatio", "xMidYMid meet")
    outer = ET.Element(f"{{{SVG_NS}}}svg", {"viewBox": f"0 0 {canvas} {canvas}"})
    if background:
        ET.SubElement(outer, f"{{{SVG_NS}}}rect", {"width": str(canvas), "height": str(canvas), "fill": background})
    outer.append(root)
    return ET.tostring(outer, encoding="unicode")


def solid_svg(color: str, canvas: int = 100) -> str:
    return (f'<svg xmlns="{SVG_NS}" viewBox="0 0 {canvas} {canvas}">'
            f'<rect width="{canvas}" height="{canvas}" fill="{color}"/></svg>')


def icon_mode(p: Project) -> str:
    """自动排版图标里图形的配色（[export] icon_mode，兼容旧名 android_foreground_mode）。"""
    ex = p.cfg.get("export", {})
    return ex.get("icon_mode") or ex.get("android_foreground_mode") or "color"


def app_icon_text(p: Project, ldir: Path) -> str:
    """App 图标（iOS / Google Play / Android 旧版 / Apple 触控）：选定的应用图标 → 旧发布的 app-icon.svg → 自动排版。"""
    import icons  # 延迟导入：icons.py 依赖本模块
    return icons.source(p, ldir, "app")[0]


def avatar_text(p: Project, ldir: Path) -> str:
    """头像：选定的应用图标 → 旧发布的 avatar.svg → 品牌底色铺满、图形缩进圆形安全区。"""
    import icons  # 延迟导入：icons.py 依赖本模块
    return icons.source(p, ldir, "avatar")[0]


def android_foreground_text(p: Project, ldir: Path, mode: str) -> str:
    """Android 自适应图标前景层 / 单色层：透明画布，图形缩放到中心 adaptive_safe_ratio 区域。"""
    ap = load_targets()["android"]
    name = mark_layout(ldir, p.optional_artwork)
    text = layout_mode_text(p, ldir, name, mode, read=p.optional_artwork)
    return compose_svg(text, ap["adaptive_safe_ratio"], None)


def render_text(svg_text: str, out: Path, size: int | None = None, background: str | None = None,
                resources: Path | None = None, width: int | None = None, height: int | None = None) -> Path:
    """把 SVG 文本渲染为 PNG（只用 resvg，输出可重复、不含时间等元数据）：
    给 size 时适配进 size×size，否则按 width / height。"""
    with tempfile.TemporaryDirectory() as td:
        svg = Path(td) / "s.svg"
        svg.write_text(svg_text, encoding="utf-8")
        if size:
            return render(svg, out, size, size, background, resources)
        return render(svg, out, width, height, background, resources)


def write_ico(pngs: list[Path], out: Path) -> Path:
    """把多张 PNG 打包为 .ico（ICO 允许直接内嵌 PNG），不依赖外部工具。"""
    data = [f.read_bytes() for f in pngs]
    entries, offset = b"", 6 + 16 * len(data)
    for d in data:
        w, h = struct.unpack(">II", d[16:24])
        entries += struct.pack("<BBBBHHII", w % 256, h % 256, 0, 0, 1, 32, len(d), offset)
        offset += len(d)
    out.write_bytes(struct.pack("<HHH", 0, 1, len(data)) + entries + b"".join(data))
    return out


def avatar_safe_warning(layout: Path, av: dict) -> str | None:
    """检查手工头像（旧发布的 avatar.svg 或头像用途的应用图标）的图形是否超出圆形安全区（自动排版的头像天生合规）。"""
    if not layout.exists():
        return None
    try:
        stripped = strip_element_by_id(layout, "background")
    except ET.ParseError:
        return None  # XML 错误已由 check_svg 报告
    if stripped is None:
        return f"{rel(layout)} 没有 id=\"background\" 的底色元素，无法做圆形安全区检查"
    import icons
    with tempfile.TemporaryDirectory() as td:
        png = icons.render_square(stripped, Path(td) / "fg.png", 400)
        val = alpha_outside_circle(png, av["safe_radius_ratio"])
    if val > 0.05:
        return f"{rel(layout)} 图形超出圆形安全区（半径 {av['safe_radius_ratio']}），在圆形裁切下可能被切掉"
    return None


def target_warnings(p: Project, ldir: Path, targets: list[str] | None = None) -> list[str]:
    """检查本次导出目标；手动检查默认使用项目声明的目标。"""
    import icons  # 延迟导入：icons.py 依赖本模块
    if targets is None:
        targets = project_targets(p)
    out = []
    if set(targets) & {"favicon", "ios", "android", "avatar"}:
        try:
            app_background(p)
        except LogoError as e:
            out.append(str(e))
            return out
    uses = {u for t in targets for u in icons.TARGET_USES.get(t, ())}
    designed = {use for use in ("app", "avatar") if use in uses and icons.selected(p, use)}
    if set(targets) & {"ios", "android", "favicon"} and "app" not in designed and (ldir / "app-icon.svg").exists():
        if (w := app_icon_transparency_warning(ldir / "app-icon.svg")):
            out.append(w)
    if "avatar" in targets and "avatar" not in designed and \
            (w := avatar_safe_warning(ldir / "avatar.svg", load_targets()["avatar"])):
        out.append(w)
    auto = [(n, f) for n, use, f, ts in (("app-icon", "app", app_icon_text, {"ios", "android", "favicon"}),
                                         ("avatar", "avatar", avatar_text, {"avatar"}))
            if set(targets) & ts and use not in designed and not (ldir / f"{n}.svg").exists()]
    mode = icon_mode(p)
    users = [n for n, _ in auto] + (["Android 前景层"] if "android" in targets and "app" not in designed else [])
    if users and mode != "color":  # 自动排版用非彩色图形时，图形在该配色下是否糊成一块
        mark = mark_layout(ldir)
        if (w := structure_warning(f"{rel(ldir)}: 自动排版的 {'、'.join(users)}（icon_mode={mode}）",
                                   lambda m: layout_mode_text(p, ldir, mark, m), ["color", mode],
                                   f"可改 [export] icon_mode = \"color\"，或提供 {mark}.{mode}.svg / app-icon.svg 手工覆盖")):
            out.append(w)
    for name, make in auto:
        if interior_edge_pixels(make(p, ldir)) < STRUCTURE_MIN_INTERIOR:
            out.append(f"{rel(ldir)}: 自动排版的 {name} 中图形与底色几乎无法区分（icon_mode={icon_mode(p)}，"
                       f"app_background={app_background(p)}）；请换 [export] icon_mode 或 app_background，"
                       f"或提供 {name}.svg 手工覆盖")
    if "android" in targets and "app" not in designed:
        with tempfile.TemporaryDirectory() as td:
            fg = render_text(android_foreground_text(p, ldir, icon_mode(p)), Path(td) / "fg.png",
                             load_targets()["android"]["adaptive_size"])
            if (w := android_safe_warning(fg, load_targets()["android"])):
                out.append(f"{rel(ldir)}: {w}")
    out.extend(release_structure_warnings(p, ldir, targets))
    return out


def release_structure_warnings(p: Project, ldir: Path, targets: list[str]) -> list[str]:
    """检查发布中各标志版式（及 Android 单色层所用图形）的单色/反白结构；内容相同的版式只检查一次。"""
    modes = p.cfg.get("color_modes", {}).get("modes", ["color"])
    checks = {n: modes for n in release_logo_layouts(ldir)}
    if "android" in targets:
        fg = mark_layout(ldir)
        checks[fg] = sorted(set(checks.get(fg, [])) | {"color", "mono"})  # Android 13+ 主题图标使用单色层
    groups: dict[tuple, list[str]] = {}  # 内容与配色模式都相同的版式合并为一组，只检查一次
    for name, ms in checks.items():
        key = (tuple(ms), tuple(layout_mode_text(p, ldir, name, m) for m in ms))
        groups.setdefault(key, []).append(name)
    out = []
    for (ms, _), names in groups.items():
        first = names[0]
        label = rel(ldir / f"{first}.svg") + (f"（同内容：{'、'.join(names[1:])}）" if names[1:] else "")
        hint = f"可提供 {first}.mono.svg / {first}.reversed.svg 等手工配色文件，或{STRUCTURE_PALETTE_HINT}"
        if (w := structure_warning(label, lambda m, n=first: layout_mode_text(p, ldir, n, m), list(ms), hint)):
            out.append(w)
    return out


def app_background(p: Project) -> str:
    """App 图标类产物的品牌底色（[export] app_background，兼容旧名 android_background），须为色板中的色名。"""
    ex = p.cfg.get("export", {})
    key = ex.get("app_background") or ex.get("android_background")
    if not key:
        raise LogoError("[export] 缺少 app_background（填色板中的色名，用作 App 图标、头像与 Android 背景层的底色）")
    if key not in p.palette:
        raise LogoError(f"[export] app_background 必须是色板中的色名，当前：{key!r}")
    return p.palette[key]


def app_icon_transparency_warning(svg: Path) -> str | None:
    """手工 App 图标应自带铺满的不透明底色；有透明像素时返回提醒。"""
    with tempfile.TemporaryDirectory() as td:
        png = render_fit(svg, Path(td) / "a.png", 256)
        min_alpha = float(run(["magick", str(png), "-alpha", "extract", "-format", "%[fx:minima]", "info:"],
                              capture=True).strip() or 1)
    if min_alpha < 0.99:
        return (f"{rel(svg)} 含透明区域：iOS/Google Play 图标须不透明，导出时会用 app_background 铺底；"
                "建议在版式中自带铺满画布的底色，或删除它改用自动排版")
    return None


def android_safe_warning(png: Path, ap: dict) -> str | None:
    """前景图形超出官方 66dp 安全区（108dp 画布内的中心圆）时返回提醒。"""
    ratio = ap.get("adaptive_safe_zone", 66 / 108)
    if alpha_outside_circle(png, ratio) > 0.05:
        return f"Android 自适应图标前景超出 {round(ratio * 108)}dp 安全区，在部分启动器的遮罩下会被裁切"
    return None


def write_atomic(path: Path, text: str) -> None:
    """先写临时文件再整体替换：并发读写（如并行测试）时不会读到写了一半的文件。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


_project_locks = threading.local()


@contextmanager
def project_lock():
    """锁定设计仓目录。同一命令内的文档替换、记录追加复用外层锁。"""
    import fcntl
    key = (os.getpid(), PROJECTS)
    held = getattr(_project_locks, "held", set())
    if key in held:
        yield
        return
    fd = os.open(PROJECTS, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        _project_locks.held = held | {key}
        yield
    finally:
        _project_locks.held = held
        os.close(fd)


def replace_documents(changes: dict[Path, tuple[bytes, bytes]], *, verify_inputs=None) -> None:
    """配置和只追加记录一起更新。记录按原始字节追加，发生错误时恢复已替换的文件。"""
    import indexing
    before = {path: old for path, (old, _) in changes.items()}
    after = {path: new for path, (_, new) in changes.items()}
    with project_lock():
        if verify_inputs is not None:
            verify_inputs()
        for path, (old, new) in changes.items():
            if path.suffix == ".md" and not new.startswith(old):
                raise LogoError(f"{rel(path)} 只允许在末尾追加内容")
            if indexing._read(path) != old:
                raise LogoError(f"{rel(path)} 在操作期间发生变化，请重新核对")
        with indexing.replace_group(before, after):
            if any(indexing._read(path) != data for path, data in after.items()):
                raise LogoError("写入期间有文件变化，请重新核对")


def load_cache(path: Path) -> dict:
    """读取可再生成的 JSON 缓存：缺失、损坏或类型不对都当作没有缓存。"""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save_cache(path: Path, data: dict) -> None:
    """写入缓存；写不进去只是下次重新计算，不影响当前命令。"""
    try:
        write_atomic(path, json.dumps(data, ensure_ascii=False))
    except OSError:
        pass


def cached(key_text: str, compute):
    """按内容哈希缓存可 JSON 序列化的计算结果（渲染类检查用，内容不变时不重复渲染）。"""
    key = hashlib.sha256(key_text.encode("utf-8")).hexdigest()
    cache = load_cache(STRUCTURE_CACHE)
    if key not in cache:
        cache[key] = compute()
        save_cache(STRUCTURE_CACHE, cache)
    return cache[key]


def interior_edge_pixels(svg_text: str) -> float:
    """渲染后统计图形内部的颜色分界像素数（排除外轮廓附近 2px），结果按内容哈希缓存。"""
    return cached(f"v2|{STRUCTURE_RENDER_SIZE}|{svg_text}", lambda: _interior_edge_pixels(svg_text))


def _interior_edge_pixels(svg_text: str) -> float:
    with tempfile.TemporaryDirectory() as td:
        svg = Path(td) / "s.svg"
        svg.write_text(svg_text, encoding="utf-8")
        png = render_fit(svg, Path(td) / "s.png", STRUCTURE_RENDER_SIZE)
        # 颜色边缘：逐通道对称梯度（两侧都计），取最大值后二值化；
        # 内部掩膜：不透明区域向内收缩 2px，去掉外轮廓及抗锯齿造成的环；两者相乘后计数
        val = float(run(["magick", str(png),
                         "(", "-clone", "0", "-alpha", "off", "-separate", "-morphology", "Edge", "Diamond:1",
                         "-evaluate-sequence", "max", "-threshold", "12%", ")",
                         "(", "-clone", "0", "-alpha", "extract", "-threshold", "50%",
                         "-morphology", "Erode", "Disk:2", ")",
                         "-delete", "0", "-compose", "multiply", "-composite",
                         "-format", "%[fx:mean*w*h]", "info:"], capture=True).strip() or 0)
    return val


def structure_warning(label: str, mode_text, modes: list[str], fix_hint: str) -> str | None:
    """比较彩色版与各非彩色版的分界线；有配色模式保留不足 STRUCTURE_MIN_RATIO 时返回一条提醒。

    mode_text(mode) 返回该配色下的 SVG 文本（与导出相同的逻辑，含手工覆盖文件）。
    """
    color = interior_edge_pixels(mode_text("color"))
    if color < STRUCTURE_MIN_INTERIOR:
        return None  # 没有可丢失的内部结构
    lost = []
    for mode in modes:
        if mode == "color":
            continue
        ratio = min(interior_edge_pixels(mode_text(mode)) / color, 1.0)
        if ratio < STRUCTURE_MIN_RATIO:
            lost.append(f"{MODE_NAMES.get(mode, mode)}版约 {ratio:.0%}")
    if not lost:
        return None
    return (f"{label}：非彩色版只保留了彩色版部分细节（{'、'.join(lost)}），图形可能糊成一块；{fix_hint}")


def strip_element_by_id(src: Path, element_id: str) -> str | None:
    tree = ET.parse(src)
    root = tree.getroot()
    for parent in root.iter():
        for child in list(parent):
            if child.get("id") == element_id:
                parent.remove(child)
                return ET.tostring(root, encoding="unicode")
    return None


def render(svg: Path, out: Path, width: int | None = None, height: int | None = None,
           background: str | None = None, resources: Path | None = None) -> Path:
    """渲染 SVG 为 PNG；同时给出宽高时按比例适配到该框内。resources 为相对路径素材（如封面照片）的查找目录。"""
    out.parent.mkdir(parents=True, exist_ok=True)
    cmd = ["resvg", str(svg), str(out)]
    if resources:
        cmd += ["--resources-dir", str(resources.resolve())]
    if width:
        cmd += ["-w", str(width)]
    if height:
        cmd += ["-h", str(height)]
    if background:
        cmd += ["--background", background]
    run(cmd)
    return out


def render_fit(svg: Path, out: Path, box: int, background: str | None = None) -> Path:
    return render(svg, out, box, box, background)


def alpha_outside_circle(png: Path, radius_ratio: float) -> float:
    """返回圆形安全区之外的最大不透明度（0~1）。radius_ratio 是相对于内切圆半径的比例。"""
    w, h = (int(x) for x in run(["magick", "identify", "-format", "%w %h", str(png)], capture=True).split())
    cx, cy, r = w / 2, h / 2, min(w, h) / 2 * radius_ratio
    with tempfile.TemporaryDirectory() as td:
        mask = Path(td) / "mask.png"
        run(["magick", "-size", f"{w}x{h}", "xc:white", "-fill", "black",
             "-draw", f"circle {cx},{cy} {cx},{cy + r}", str(mask)])
        val = run(["magick", str(png), "-alpha", "extract", str(mask), "-compose", "multiply",
                   "-composite", "-format", "%[fx:maxima]", "info:"], capture=True)
    return float(val.strip() or 0)


# ---------------------------------------------------------------------------
# 命令：new / direction / version / concept / decision / release / state
# ---------------------------------------------------------------------------
def cmd_new(a) -> None:
    slug = a.slug
    if not projects_repo_ready():
        raise LogoError(missing_repo_hint())
    import repositories
    if repositories.kind(PROJECTS) == "single":
        if all_projects():
            raise LogoError("single 仓库最多容纳一个品牌项目；请新建另一个仓库或使用 workspace 模式")
        if a.series or a.role:
            raise LogoError("single 仓库只管理独立品牌；系列请放在 workspace 仓库")
    if not SLUG_RE.fullmatch(slug):
        raise LogoError("项目短名只能使用小写英文、数字和短横线，例如 acme 或 green-tea")
    if slug == "inbox":
        raise LogoError("inbox 是收件箱保留目录，不能作为品牌项目短名")
    d = PROJECTS / slug
    if d.exists():
        raise LogoError(f"项目已存在：{rel(d)}")
    import series  # 延迟导入：series.py 依赖本模块
    if bool(a.series) != bool(a.role):
        raise LogoError("--series 与 --role 须同时给出（独立项目两者都不填）")
    master = series.check_join(a.series, a.role, slug) if a.series else None  # 先校验，避免留下半成品
    targets = [x.strip() for x in (a.targets or "svg,favicon").split(",") if x.strip()]
    unknown = [x for x in targets if x not in TARGET_NAMES]
    if unknown or not targets:
        raise LogoError(f"--targets 含未知目标：{', '.join(unknown) or '（空）'}（可选：{', '.join(TARGET_NAMES)}）")
    targets = [x for x in TARGET_NAMES if x in targets]
    kind, rules = series.describe(a.series, a.role)
    vals = {"name": a.name or slug, "slug": slug, "date": today()}
    toml_vals = {k: json.dumps(v, ensure_ascii=False)[1:-1] for k, v in vals.items()}
    toml = render_template("project.toml", **toml_vals).replace(
        'targets = ["svg", "favicon"]', "targets = [" + ", ".join(f'"{x}"' for x in targets) + "]")
    if master:
        toml = series.inherit_from(toml, master)
    if a.series:
        rid = master.cfg["state"]["current_release"] if master else None
        toml = toml.rstrip("\n") + "\n\n" + series.series_section(a.series, a.role, rid)
    write_new(d / "project.toml", toml)
    write_new(d / "brief.md", render_template("brief.md", project_type=kind, series_rules=rules,
                                              targets="、".join(targets), **vals))
    for sub in ("concepts", "directions", "decisions", "releases"):
        (d / sub).mkdir(parents=True, exist_ok=True)
        (d / sub / ".gitkeep").touch()
    print(f"已创建项目：{rel(d)}（{kind}）")
    if master:
        print(f"色板与配色模式已继承母品牌 {master.slug}（{master.cfg['state']['current_release']}）")
    print(f"下一步：按需求访谈填完 {rel(d / 'brief.md')}"
          + ("" if master else " 与 project.toml 中的色板") + f"，经用户确认后再 {cli_prefix()} direction 开始设计")


def cmd_direction(a) -> None:
    p = Project(a.slug)
    d = create_direction(p, a.letter, a.name, a.title)
    print(f"已创建方向：{rel(d)}")


def create_direction(p: Project, letter: str, name: str, title: str | None = None) -> Path:
    """新建方向（含需求访谈门槛）；./logo direction 与 ./logo import 共用。"""
    letter = check_new_direction(p, letter)
    d = p.dir / "directions" / f"{letter}-{to_slug(name)}"
    write_new(d / "direction.md", render_template(
        "direction.md", letter=letter, name=name, title=title or name, date=today()))
    (p.dir / "directions" / ".gitkeep").unlink(missing_ok=True)
    if p.cfg["state"].get("stage") == "briefing":
        p.set_state(stage="exploring")
    return d


def check_new_direction(p: Project, letter: str) -> str:
    """新建方向前的全部检查（不写入）：字母合法且未占用、需求访谈与系列规则已完成。返回大写字母。"""
    letter = letter.upper()
    if not re.fullmatch(r"[A-Z]", letter):
        raise LogoError("方向编号必须是单个大写字母，例如 A")
    if any(d.name.split("-", 1)[0] == letter for d in p.directions()):
        raise LogoError(f"方向 {letter} 已存在")
    brief = p.dir / "brief.md"
    holes = document_issues(f"{p.slug}/brief.md", read_utf8(brief)) if brief.exists() else ["缺少 brief.md"]
    if holes:  # 先问清楚再设计：需求访谈的结果写进 brief.md 并经用户确认后才能开始
        raise LogoError(f"{rel(brief)} 还有 {len(holes)} 处缺失或未填写（如“{holes[0]}”）；"
                        "请先完成需求访谈（logo-workflow 技能第 0 步）并经用户确认，再开始设计")
    import series  # 延迟导入：series.py 依赖本模块
    if (holes := series.rules_holes(p)):  # 系列成员：系列层面的访谈（系列规则）也须先完成
        sid = series.membership(p)["id"]
        raise LogoError(f"系列规则 {series.rules_path(sid)} 还有 {len(holes)} 处未填写（如“{holes[0]}”）；"
                        "请先与用户确定系列规则，再开始设计系列成员")
    return letter


def cmd_version(a) -> None:
    p = Project(a.slug)
    ddir = p.direction(a.direction)
    if a.from_master and (a.based_on or a.blank):
        raise LogoError("--from-master 不能与 --from / --blank 同时使用")
    if a.from_master:
        import series  # 延迟导入：series.py 依赖本模块
        base_svg, base = series.master_start(p)
    else:
        base = a.based_on or (None if a.blank else p.latest_version_id(ddir))
        base_svg = p.version_dir(base) / "logo.svg" if base else None  # 先校验，避免留下半成品目录
    inspired = p.concept_ref(a.inspired_by) if a.inspired_by else "无"
    svg = read_utf8(base_svg) if base_svg else template_text("blank.svg")
    vid, vdir = create_version(p, ddir, svg, base or "（无，全新起稿）", inspired)
    print(f"已创建版本：{vid} → {rel(vdir)}")
    print("提示：完成 logo.svg 和 notes.md 后再提交。提交后不能改动或删除 logo.svg，notes.md 只能在末尾追加记录。")


def create_version(p: Project, ddir: Path, svg_text: str, based_on: str, inspired: str) -> tuple[str, Path]:
    """在方向下新建下一个版本（logo.svg 与 notes.md），推进阶段；./logo version 与 ./logo import 共用。"""
    letter = ddir.name.split("-", 1)[0]
    existing = p.versions_in(ddir)
    num = int(existing[-1].name[1:]) + 1 if existing else 1
    vid, vdir = f"{letter}-v{num:03d}", ddir / f"v{num:03d}"
    vdir.mkdir(parents=True)
    (vdir / "logo.svg").write_text(svg_text, encoding="utf-8")
    write_new(vdir / "notes.md", render_template(
        "version-notes.md", id=vid, based_on=based_on, inspired_by=inspired, direction=ddir.name, date=today()))
    stage = p.cfg["state"].get("stage")
    if stage in ("briefing", "exploring", "delivered") and p.cfg["state"].get("selected_direction"):
        p.set_state(stage="iterating")
    return vid, vdir


@project_lock()
def cmd_concept(a) -> None:
    p = Project(a.slug)
    src = Path(a.image)
    if not src.exists():
        raise LogoError(f"图片不存在：{src}")
    if src.suffix.lower() not in CONCEPT_SUFFIXES:
        raise LogoError(f"概念图只支持 {', '.join(sorted(CONCEPT_SUFFIXES))}，收到：{src.suffix}")
    stem, dst = register_concept(p, src, a.name, a.prompt, a.tool)
    print(f"已登记概念图：{rel(dst)}（提示词记录于 {stem}.md）")


def md_fence(text: str, lang: str = "text") -> str:
    """多行内容放进 Markdown 代码块：围栏比内容里最长的反引号串更长，内容无法提前闭合代码块。"""
    run = max((len(m) for m in re.findall(r"`+", text)), default=0)
    fence = "`" * max(3, run + 1)
    return f"{fence}{lang}\n{text}\n{fence}"


def md_inline(text: str, limit: int = 300) -> str:
    """单行展示外部来源的文字：合并为一行、限制长度、用行内代码包起来（定界符比内容中的反引号串更长），
    不会被当成标题、列表或其他 Markdown 结构。"""
    s = " ".join(str(text).split())
    if len(s) > limit:
        s = s[:limit] + "…"
    if not s:
        return "（空）"
    run = max((len(m) for m in re.findall(r"`+", s)), default=0)
    fence = "`" * (run + 1)
    pad = " " if run else ""
    return f"{fence}{pad}{s}{pad}{fence}"


def image_pair_errors(files: list[Path], staged: bool) -> list[str]:
    """以同一目录的完整文件清单核对双向配对。编号也用于引用，不能指向两组文件。"""
    groups: dict[str, list[Path]] = {}
    numbers: dict[str, str] = {}
    errors = []
    for path in sorted(files):
        if not re.match(r"^\d{3}-", path.name) or path.suffix.lower() not in CONCEPT_SUFFIXES | {".md"}:
            continue
        groups.setdefault(path.stem, []).append(path)
    hint = "，请将图片和说明一起暂存" if staged else "，请先核对并恢复原文件"
    for stem, paths in groups.items():
        other = numbers.setdefault(stem[:3], stem)
        if other != stem:
            errors.append(f"{rel(paths[0])}: 编号 {stem[:3]} 与 {other} 重复")
        images = [f for f in paths if f.suffix.lower() in CONCEPT_SUFFIXES]
        if len(images) == 1 and images[0].with_suffix(".md") in paths:
            continue
        reason = "缺少同名图片" if not images else (f"缺少 {stem}.md" if len(images) == 1 else "同名图片不止一份")
        errors.append(f"{rel(paths[0])}: 图片和登记说明没有一一对应，{reason}{hint}")
    return errors


def next_image_number(directory: Path) -> int:
    """只读核对图片、说明和已登记的文件。导入新方向时先确认仍可编号。"""
    files = directory.iterdir() if directory.exists() else ()
    present = {f.name for f in files if re.match(r"^\d{3}-", f.name)}
    if projects_repo_ready() and directory.is_relative_to(PROJECTS):
        prefix = directory.relative_to(PROJECTS).as_posix() + "/"
        known = (projects_paths("ls-files", "-z", "--", prefix)
                 | projects_paths("ls-tree", "-r", "--name-only", "-z", "HEAD", "--", prefix))
        missing = sorted(Path(path).name for path in known
                         if re.match(r"^\d{3}-", Path(path).name) and not (PROJECTS / path).is_file())
        if missing:
            raise LogoError(f"{rel(directory)} 缺少已登记的 {missing[0]}，请先核对并恢复原文件")
    if issues := image_pair_errors([directory / name for name in present], False):
        raise LogoError(issues[0])
    number = max((int(f[:3]) for f in present), default=0) + 1
    if number > 999:
        raise LogoError(f"{rel(directory)} 的三位编号已用完，请先核对登记记录")
    return number


@project_lock()
def register_image_pair(directory: Path, src: Path, name: str, make_record) -> tuple[str, Path]:
    """概念图和封面素材共用编号规则。持锁检查两侧，图片与说明均只允许首次创建。"""
    slug = to_slug(name)
    number = next_image_number(directory)
    directory.mkdir(exist_ok=True)
    stem = f"{number:03d}-{slug}"
    dst = directory / (stem + src.suffix.lower())
    data = src.read_bytes()
    record = make_record(stem, dst, hashlib.sha256(data).hexdigest()).encode("utf-8")
    # 先在同盘备齐文件。排他链接不会覆盖抢先出现的同名文件，回滚只移除自己的链接。
    with tempfile.TemporaryDirectory(dir=directory, prefix=".register-") as tmp:
        pairs = [(Path(tmp) / dst.name, dst), (Path(tmp) / (stem + ".md"), directory / (stem + ".md"))]
        for (temp, _), content in zip(pairs, (data, record)):
            temp.write_bytes(content)
        try:
            for temp, target in pairs:
                try:
                    os.link(temp, target)
                except FileExistsError as e:
                    raise LogoError(f"文件已存在，拒绝覆盖：{rel(target)}") from e
        except BaseException:
            for temp, target in reversed(pairs):
                try:
                    if os.path.samestat(temp.stat(), target.lstat()):
                        target.unlink()
                except FileNotFoundError:
                    pass
            raise
    return stem, dst


def register_concept(p: Project, src: Path, name: str, prompt: str, tool: str, extra: str = "") -> tuple[str, Path]:
    """登记概念图（图片与同名 .md），extra 追加在记录末尾。"""
    def make_record(stem, dst, digest):
        return render_template("concept.md", id=stem, image=dst.name, prompt_block=md_fence(prompt),
                               tool=tool, date=today(), sha256=digest) + extra

    cdir = p.dir / "concepts"
    result = register_image_pair(cdir, src, name, make_record)
    (cdir / ".gitkeep").unlink(missing_ok=True)
    return result


def cmd_decision(a) -> None:
    p = Project(a.slug)
    ddir = p.dir / "decisions"
    nums = [int(m.group(1)) for f in ddir.glob("*.md") if (m := re.match(r"(\d{3})-", f.name))]
    num = max(nums, default=0) + 1
    f = ddir / f"{num:03d}-{to_slug(a.name)}.md"
    write_new(f, render_template("decision.md", num=f"{num:03d}", title=a.title or a.name, date=today()))
    (ddir / ".gitkeep").unlink(missing_ok=True)
    print(f"已创建决策记录：{rel(f)}")


def release_ids(p: Project, paths) -> set[str]:
    """仅提取本项目发布目录名。兼容旧编号，分配新号时按整数计入占用。"""
    prefix = f"{p.slug}/releases/"
    return {rid for path in paths if path.startswith(prefix)
            and RELEASE_RE.fullmatch(rid := path[len(prefix):].partition("/")[0])}


def next_release_id(p: Project) -> str:
    """工作树、暂存区与本地可见历史共同占号，撤下或回退不回收。"""
    if not projects_repo_ready():
        raise LogoError(f"设计仓库 {REPOSITORY_ID} 未初始化，无法核对发布号")
    env = {**git_env(PROJECTS), "GIT_NO_LAZY_FETCH": "1", "GIT_ALLOW_PROTOCOL": ""}

    def local_git(*args: str) -> bytes:
        try:
            result = subprocess.run(["git", "-C", str(PROJECTS), *args], capture_output=True, env=env)
        except OSError as e:
            raise LogoError(f"无法核对 {p.slug} 的发布号：{e}") from e
        if result.returncode:
            raise LogoError(f"无法核对 {p.slug} 的发布号：git {args[0]} 失败，{result.stderr.decode(errors='replace').strip()}")
        return result.stdout

    if local_git("rev-parse", "--is-shallow-repository").strip() == b"true":
        print(f"⚠ 当前是浅克隆，仅能核对 {p.slug} 的本地可见发布号，请在发布前核对完整历史。")
    prefix = f"{p.slug}/releases/"
    staged = local_git("ls-files", "--cached", "-z", "--", prefix)
    # --all 包含 HEAD、分支与标签；--reflog 涵盖本地回退前的提交。按路径查看每个父提交，保留合并时撤下的号。
    history = local_git("log", "--all", "--reflog", "--full-history", "-m", "--root", "--no-renames",
                        "--no-show-signature", "--format=", "--name-only", "-z", "--", prefix)
    used = {rd.name for rd in p.releases()}
    for raw in (staged, history):
        used.update(release_ids(p, raw.decode("utf-8", errors="surrogateescape").split("\0")))
    return f"r{max((int(rid[1:]) for rid in used), default=0) + 1}"


def guide_name(p: Project, name: str) -> str:
    """指南沿用首页的品牌补充名。仅核对本品牌，不依赖其他品牌或首页布局。"""
    meta = PROJECTS / "repository.toml"
    cfg = load_toml(meta).get("readme", {}) if meta.exists() else {}
    names = cfg.get("names", {}) if isinstance(cfg, dict) else {}
    if not isinstance(names, dict) or not isinstance(names.get(p.slug, ""), str):
        raise LogoError(f"{rel(meta)}: [readme.names] 须为项目短名到补充名的映射")
    extra = names.get(p.slug, "")
    if extra.strip():
        readme_plain_text(extra, f"{rel(meta)} [readme.names] {p.slug}")
    return readme_label(name, extra)


def cmd_release(a) -> None:
    p = Project(a.slug)
    rid = next_release_id(p)
    rdir = p.dir / "releases" / rid
    layouts = rdir / "layouts"
    src = a.based_on
    project = p.cfg.get("project")
    name = project.get("name") if isinstance(project, dict) else None
    if not isinstance(name, str) or not display_line(name):
        raise LogoError(f"{rel(p.toml_path)}: [project] 缺少有效的 name，无法起草指南")
    guide = render_template("release-guide.md", id=rid, name=markdown_text(guide_name(p, name)))
    skipped: list[str] = []
    if RELEASE_RE.fullmatch(src):
        root_version = p.release_root_version(src)
        # 只继承版式；guide.md 为只追加文件，新发布重新起稿，避免误继承。
        # 系统不认识的文件（如旧发布中的 cover-*.svg，封面已改由 ./logo cover 管理）不继承
        layouts.mkdir(parents=True)
        for f in sorted((p.release_dir(src) / "layouts").glob("*.svg")):
            if is_layout_file(f.name) and f.stem not in MANUAL_LAYOUTS:
                shutil.copyfile(f, layouts / f.name)
            else:
                skipped.append(f.name)
    elif VERSION_ID_RE.match(src):
        version_svg = p.version_dir(src) / "logo.svg"  # 校验存在
        import series  # 延迟导入：series.py 依赖本模块
        series.release_gate(p, src)  # 系列子品牌：须先通过系列评审
        root_version = src
        layouts.mkdir(parents=True)
        if version_svg.exists():
            shutil.copyfile(version_svg, layouts / "primary.svg")  # 主版以定稿版本起稿
    else:
        raise LogoError("--from 需要版本号（A-v004）或发布号（r1）")
    release_text = render_template("release.md", id=rid, based_on=src, date=today(), layouts=RELEASE_LAYOUT_CHECKLIST)
    if RELEASE_RE.fullmatch(src):  # 标语随发布冻结：沿用指定发布的主标语和副标语，提交前可以改
        prev = p.release_dir(src)
        for key, value in {**read_release_slogan(prev), **read_release_subslogan(prev)}.items():
            release_text = re.sub(rf"^- \*\*{key}\*\*：（.*）$", lambda _: f"- **{key}**：{value}", release_text,
                                  count=1, flags=re.M)
    write_new(rdir / "release.md", release_text)
    write_new(rdir / "guide.md", guide)
    (p.dir / "releases" / ".gitkeep").unlink(missing_ok=True)
    # 发布即确认定稿：选定方向/版本与发布的来源保持一致（唯一事实来源仍是 project.toml）
    p.set_state(stage="releasing", current_release=rid,
                selected_direction=root_version.split("-")[0], selected_version=root_version)
    print(f"已创建发布：{rid} → {rel(rdir)}（定稿版本：{root_version}）")
    if skipped:
        manual = [f for f in skipped if f[:-4] in MANUAL_LAYOUTS]
        if manual:
            print(f"未继承 {src} 中的 {', '.join(manual)}：App 图标与头像已改由 {cli_prefix()} icon 管理，"
                  f"可用 {cli_prefix()} icon adopt {p.slug} {src} <app-icon|avatar> 转入")
        if (other := [f for f in skipped if f not in manual]):
            print(f"未继承 {src} 中不属于 Logo 版式的文件：{', '.join(other)}（封面请用 {cli_prefix()} cover 管理）")
    if VERSION_ID_RE.match(src) and (layouts / "primary.svg").exists():
        print(f"已用 {src}/logo.svg 起稿主版 layouts/primary.svg：提交前可调整（如留白），提交后冻结")
    print(f"其余版式可选（见 release.md 清单）。完成后用 {cli_prefix()} preview {p.slug} {rid} 查看各版式")
    if (p.dir / "latest").exists():
        print(f"版式完成后运行 {cli_prefix()} latest {p.slug} 更新 latest/，与发布一起提交")


def cmd_state(a) -> None:
    p = Project(a.slug)
    updates = {}
    for item in a.assignments:
        if "=" not in item:
            raise LogoError(f"格式应为 key=value：{item}")
        k, v = item.split("=", 1)
        if k not in STATE_KEYS:
            raise LogoError(f"不支持的字段：{k}（可选：{', '.join(STATE_KEYS)}）")
        if k == "stage" and v not in STAGES:
            raise LogoError(f"stage 可选值：{', '.join(STAGES)}")
        if v:
            if k == "selected_version":
                p.version_dir(v)
            elif k == "current_release":
                p.release_dir(v)
            elif k == "selected_direction":
                v = p.direction(v).name.split("-", 1)[0]
        updates[k] = v
    if "selected_version" in updates and updates["selected_version"] and "selected_direction" not in updates:
        updates["selected_direction"] = updates["selected_version"].split("-")[0]  # 方向随版本自动对齐
    merged = {**p.cfg["state"], **updates}
    sd, sv = merged.get("selected_direction"), merged.get("selected_version")
    if updates and sd and sv and sv.split("-")[0] != sd:
        raise LogoError(f"selected_version {sv} 不属于 selected_direction {sd}")
    if updates and merged.get("stage") in ("releasing", "delivered") and not merged.get("current_release"):
        raise LogoError("releasing / delivered 阶段必须有 current_release；请先创建发布")
    if not updates:
        st = p.cfg["state"]
        for k in STATE_KEYS + ["updated"]:
            print(f"{k} = {st.get(k, '')}")
        return
    p.set_state(**updates)
    print("已更新：" + ", ".join(f"{k}={v}" for k, v in updates.items()))


# ---------------------------------------------------------------------------
# 命令：outline（文字转路径）
# ---------------------------------------------------------------------------
def load_fonts() -> list[dict]:
    if not STAGED_SYSTEM and not FONTS_TOML.exists():
        return []
    return load_toml(FONTS_TOML).get("font", [])


def label_font_args() -> list[str]:
    """拼图标注用的中文字体（magick 的默认字体没有中文）：取已下载、校验通过的中文登记字体；都没有时用默认字体。"""
    for fid in ("source-han-sans-sc-bold", "lxgw-wenkai-medium"):
        try:
            f = find_font(fid)
        except LogoError:
            continue
        if font_status(f) == "已就绪":
            return ["-font", str(FONTS_DIR / f["file"])]
    return []


def find_font(font_id: str) -> dict:
    for f in load_fonts():
        if f.get("id") == font_id:
            return f
    ids = ", ".join(f.get("id", "?") for f in load_fonts()) or "（无）"
    raise LogoError(f"字体未登记：{font_id}。已登记：{ids}")


# Logo 文字默认只开不改变字形的特性：字距（kern）及 HarfBuzz 的必需特性（ccmp、locl、mark、mkmk 等）照常；
# 会替换字形的连字与上下文替换默认关闭，需要时用 --features 开启（如 calt、ss02、cv05）
DEFAULT_FEATURES = {"kern": True, "liga": False, "clig": False, "calt": False, "dlig": False}
FEATURE_RE = re.compile(r"^([+-]?)([A-Za-z0-9]{4})(?:=(\d+))?$")
LANG_RE = re.compile(r"^[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8})*$")  # BCP 47 语言标签（如 zh-Hans、en-US）


def parse_features(spec: str | None, no_kern: bool = False) -> dict[str, bool | int]:
    """--features 写法：tag 开启、-tag 关闭、tag=N 选第 N 个替代（如 cv05=2），逗号分隔。"""
    feats: dict[str, bool | int] = dict(DEFAULT_FEATURES)
    for item in filter(None, (x.strip() for x in (spec or "").split(","))):
        m = FEATURE_RE.match(item)
        if not m:
            raise LogoError(f"无法识别的排版特性：{item!r}（写法如 calt、-kern、ss02、cv05=2）")
        sign, tag, num = m.groups()
        feats[tag] = int(num) if num else sign != "-"
    if no_kern:
        feats["kern"] = False
    return feats


def shape_text(font_path: Path, text: str, features: dict, lang: str | None = None,
               font_number: int = 0) -> list[tuple[int, int, int, int, int]]:
    """用 HarfBuzz 排版，返回 [(字形编号, 字符序号, x 前进量, x 偏移, y 偏移)]，单位为字体单位。"""
    try:
        import uharfbuzz as hb
    except ImportError:
        raise LogoError(f"缺少 uharfbuzz，请先运行 {cli_prefix()} setup")
    face = hb.Face(hb.Blob.from_file_path(str(font_path)), font_number)
    font = hb.Font(face)
    buf = hb.Buffer()
    buf.add_codepoints([ord(c) for c in text])  # 按码位加入：cluster 即字符序号（若用 add_utf8 则是字节偏移）
    buf.guess_segment_properties()
    if lang:
        buf.language = lang
    hb.shape(font, buf, features)
    return [(i.codepoint, i.cluster, pos.x_advance, pos.x_offset, pos.y_offset)
            for i, pos in zip(buf.glyph_infos, buf.glyph_positions)]


def harfbuzz_version() -> str:
    import uharfbuzz as hb
    return hb.version_string()


def fmt_num(v: float) -> str:
    s = f"{v:.2f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def outline_text(font_id: str, text: str, size: float, tracking: float = 0.0, features: dict | None = None,
                 lang: str | None = None) -> tuple[str, str, tuple, float]:
    """按登记字体把文字转成路径：返回 (outline 注释, 路径数据 d, 边界 (x0, y0, x1, y1), 前进宽度)。
    基线在 y=0；字体须已下载、校验通过，非开源字体须通过授权复核。"""
    try:
        from fontTools.pens.boundsPen import BoundsPen
        from fontTools.pens.svgPathPen import SVGPathPen
        from fontTools.pens.transformPen import TransformPen
        from fontTools.ttLib import TTFont
    except ImportError:
        raise LogoError(f"缺少 fonttools，请先运行 {cli_prefix()} setup")
    entry = find_font(font_id)
    if entry.get("tier") != "open-source":  # 与 check 的授权准入一致：未通过复核的字体不能转曲
        problems = license_review_errors(entry)
        if problems:
            raise LogoError(f"字体 {font_id} 不是开源字体，授权复核未通过，不能用于 Logo 转曲：{problems[0]}")
    path = FONTS_DIR / entry["file"]
    if not path.exists():
        raise LogoError(f"字体文件未下载：{rel(path)}，请运行 ./logo fonts fetch {font_id}")
    if sha256_file(path) != entry.get("sha256"):
        raise LogoError(f"字体校验值不匹配：{rel(path)}，文件可能被替换或修改")
    features = features or {}
    if lang and not LANG_RE.match(lang):  # 会写进 SVG 注释，须是合法的语言标签
        raise LogoError(f"--lang 须为语言标签（如 zh-Hans、zh-Hant、en），收到：{lang!r}")
    font_number = entry.get("font_number", 0)
    glyphs = shape_text(path, text, features, lang, font_number)
    missing = sorted({text[cl] for gid, cl, *_ in glyphs if gid == 0}, key=text.index)
    if missing:  # HarfBuzz 用 .notdef（空框）代替字体里没有的字
        raise LogoError(f"字体 {font_id} 不包含这些字符：{''.join(missing)}")
    font = TTFont(path, fontNumber=font_number)
    gs = font.getGlyphSet()
    order = font.getGlyphOrder()
    scale = size / font["head"].unitsPerEm
    pen = SVGPathPen(gs, ntos=fmt_num)
    bpen = BoundsPen(gs)
    x = 0.0
    for gid, _cluster, x_adv, x_off, y_off in glyphs:
        t = (scale, 0, 0, -scale, x + x_off * scale, -y_off * scale)  # HarfBuzz 的 y 向上，SVG 的 y 向下
        gs[order[gid]].draw(TransformPen(pen, t))
        gs[order[gid]].draw(TransformPen(bpen, t))
        x += x_adv * scale
        if x_adv:  # 零宽字形（组合附加符号）后不加字间距，免得符号与字母分开
            x += tracking
    d = pen.getCommands()
    bounds = bpen.bounds or (0, 0, 0, 0)
    safe_text = text.replace("--", "‐‐")  # XML 注释中不允许出现 “--”
    feat_str = ",".join(f"{k}={int(v)}" for k, v in sorted(features.items()))
    comment = (f"<!-- outline: font={font_id} size={size} tracking={tracking} "
               f"shaper=harfbuzz-{harfbuzz_version()} features={feat_str} lang={lang or 'auto'} "
               f"text=\"{safe_text}\" "
               f"bbox={','.join(fmt_num(b) for b in bounds)} advance={fmt_num(x)} -->")
    return comment, d, bounds, x


def glyph_spans(font_id: str, text: str, size: float, tracking: float = 0.0, features: dict | None = None,
                lang: str | None = None) -> list[tuple[int, float, float]]:
    """与 outline_text 相同的排版下，每个字形 (字符序号, 起点 x, 前进后的 x)，基线起点为 0（注音按它对齐每个字）。"""
    outline_text(font_id, text, size, tracking, features, lang)  # 字体下载、校验与授权检查同转曲
    entry = find_font(font_id)
    path = FONTS_DIR / entry["file"]
    font_number = entry.get("font_number", 0)
    from fontTools.ttLib import TTFont
    scale = size / TTFont(path, fontNumber=font_number)["head"].unitsPerEm
    out, x = [], 0.0
    for _gid, cluster, x_adv, _x_off, _y_off in shape_text(path, text, features or {}, lang, font_number):
        out.append((cluster, x, x + x_adv * scale))
        x += x_adv * scale
        if x_adv:
            x += tracking
    return out


def cmd_outline(a) -> None:
    if a.svg:
        validate_svg_output(Path(a.svg), a.project)
    if not HEX6_RE.match(a.fill.upper()):
        raise LogoError("--fill 必须是 6 位十六进制颜色，且应在项目色板中")
    if a.project:
        p = Project(a.project)
        if a.fill.upper() not in set(p.palette.values()):
            raise LogoError(f"--fill {a.fill.upper()} 不在 {a.project} 的色板中")
    else:
        print("⚠ 未指定 --project，无法校验填充色是否在色板中", file=sys.stderr)
    features = parse_features(a.features, a.no_kern)
    comment, d, bounds, _ = outline_text(a.font, a.text, a.size, a.tracking, features, a.lang)
    path_el = f'<path fill="{a.fill.upper()}" d="{d}"/>'
    if a.svg:
        pad = a.size * 0.1
        x0, y0, x1, y1 = bounds
        vb = f"{fmt_num(x0 - pad)} {fmt_num(y0 - pad)} {fmt_num(x1 - x0 + 2 * pad)} {fmt_num(y1 - y0 + 2 * pad)}"
        out = Path(a.svg)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(f'<svg xmlns="{SVG_NS}" viewBox="{vb}">\n  {comment}\n  {path_el}\n</svg>\n',
                       encoding="utf-8")
        print(f"已输出：{out}")
    else:
        print(comment)
        print(path_el)
    if a.project and Project(a.project).add_font(a.font):
        print(f"已将字体 {a.font} 写入 {a.project} 的 [fonts] used", file=sys.stderr)


def validate_svg_output(path: Path, project: str | None) -> None:
    """显式输出路径也不能跨设计仓库写入或覆盖已提交的冻结资料。"""
    import repositories
    dest = path.resolve()
    roots = set(repositories.paths().values()) | {PROJECTS}
    for root in roots:
        root = root.resolve()
        if not dest.is_relative_to(root):
            continue
        if root != PROJECTS.resolve():
            raise LogoError("SVG 输出不能写入另一个设计仓库；请显式选择对应仓库")
        relative = dest.relative_to(root).as_posix()
        if project and not dest.is_relative_to(root / Project(project).slug):
            raise LogoError("SVG 输出路径与 --project 指定的项目不一致")
        if any(pt.match(relative) for pt in FROZEN_PATTERNS + APPEND_ONLY_PATTERNS):
            if git("cat-file", "-e", f"HEAD:{relative}", repo="projects", check=False).returncode == 0:
                raise LogoError("SVG 输出不能覆盖已冻结或只追加的文件，请创建新版本")
        return
    if dest.is_relative_to(ROOT) and not dest.is_relative_to(CACHE):
        raise LogoError("SVG 临时输出请放在当前仓库的 .cache 缓存目录或系统目录之外")


def font_status(entry: dict) -> str:
    fp = FONTS_DIR / entry["file"]
    if not fp.exists():
        return "未下载"
    return "已就绪" if sha256_file(fp) == entry.get("sha256") else "校验不符"


def fetch_font(entry: dict) -> str:
    """从 download_url 下载（压缩包取 archive_member），校验 sha256 后写入 assets/fonts/。"""
    dest = FONTS_DIR / entry["file"]
    if font_status(entry) == "已就绪":
        return "已就绪，跳过"
    url = entry["download_url"]
    cache = CACHE / "downloads" / Path(urllib.parse.urlparse(url).path).name
    if not cache.exists():
        cache.parent.mkdir(parents=True, exist_ok=True)
        part = cache.with_name(cache.name + ".part")
        print(f"下载 {url} …")
        run(["curl", "-sSL", "--fail", "-o", str(part), url])
        part.rename(cache)
    member = entry.get("archive_member")
    try:
        if member:
            with zipfile.ZipFile(cache) as z:
                data = z.read(member)
        else:
            data = cache.read_bytes()
    except (zipfile.BadZipFile, KeyError) as e:
        cache.unlink(missing_ok=True)
        raise LogoError(f"[{entry['id']}] 下载内容无法读取（{e}），已删除缓存，请重试")
    if hashlib.sha256(data).hexdigest() != entry.get("sha256"):
        cache.unlink(missing_ok=True)
        raise LogoError(f"[{entry['id']}] 下载文件的 sha256 与 fonts.toml 不符，已拒绝并删除缓存")
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    part.write_bytes(data)
    part.rename(dest)
    return f"已下载并校验 → {rel(dest)}"


def cmd_fonts(a) -> None:
    """字体登记、下载与授权复核；列表的“使用”汇总所有已登记设计仓库（当前仓库写项目名，其他写 仓库/项目）。"""
    fonts = load_fonts()
    if a.ids:
        known = {f.get("id") for f in fonts}
        unknown = [i for i in a.ids if i not in known]
        if unknown:
            raise LogoError(f"字体未登记：{', '.join(unknown)}")
        fonts = [f for f in fonts if f.get("id") in a.ids]
    if a.action == "review":
        if len(fonts) != 1 or not a.ids:
            raise LogoError("用法：./logo fonts review <字体 id>")
        f = fonts[0]
        dest = license_review_path(f)
        write_new(dest, render_template("font-license-review.md", id=f["id"], family=f.get("family", ""),
                                        weight=f.get("weight", "")))
        print(f"已创建授权复核：{rel(dest)}（填写后由 check 校验；两项“允许”须为“是”）")
        return
    if a.action == "fetch":
        for f in fonts:
            print(f"{f['id']}: {fetch_font(f)}")
        return
    usage: dict[str, set[str]] = {}
    if projects_repo_ready():
        for p in all_projects():
            for fid in set(p.cfg.get("fonts", {}).get("used", [])) | set(p.svg_fonts()):
                usage.setdefault(fid, set()).add(p.slug)
    import repositories
    for name in other_ready_repos():  # 其他设计仓库按已声明的 [fonts] used 统计（check 会核对它与 SVG 一致）
        for toml in repositories.brand_files(repositories.paths()[name]):
            try:
                used = load_toml(toml).get("fonts", {}).get("used", [])
            except LogoError:
                continue
            for fid in used if isinstance(used, list) else []:
                usage.setdefault(fid, set()).add(f"{name}/{toml.parent.name}")
    for f in fonts:
        used = ", ".join(sorted(usage.get(f["id"], set()))) or "—"
        print(f"{f['id']:<28} {f.get('family', '')} {f.get('weight', '')}  [{font_status(f)}]  使用：{used}")


# ---------------------------------------------------------------------------
# 命令：preview / compare
# ---------------------------------------------------------------------------
def luminance(hexv: str) -> float:
    r, g, b = (int(hexv[i:i + 2], 16) / 255 for i in (1, 3, 5))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def dark_background(p: Project) -> str:
    """反白预览用的深色底：色板中最深的颜色，不够深时退回 #111111。"""
    darkest = min(p.palette.values(), key=luminance, default="#111111")
    return darkest if luminance(darkest) < 0.25 else "#111111"


def make_preview_sheet(p: Project, mode_text, out: Path) -> Path:
    """mode_text(mode) 返回该配色下的 SVG 文本（与导出使用同一套逻辑）。"""
    with tempfile.TemporaryDirectory() as td:
        t = Path(td)
        variants = {}
        for mode in ("color", "mono", "reversed"):
            f = t / f"{mode}.svg"
            f.write_text(mode_text(mode), encoding="utf-8")
            variants[mode] = f
        cells = []
        for mode, bg in (("color", "white"), ("mono", "white"), ("reversed", dark_background(p))):
            png = render_fit(variants[mode], t / f"{mode}.png", 440)
            cell = t / f"cell-{mode}.png"
            run(["magick", str(png), "-background", bg, "-gravity", "center", "-extent", "520x520", str(cell)])
            cells.append(cell)
        smalls = []
        for size, zoom in ((16, 8), (32, 4), (64, 2)):
            png = render_fit(variants["color"], t / f"s{size}.png", size)
            cell = t / f"cell-s{size}.png"
            run(["magick", str(png), "-filter", "point", "-resize", f"{zoom * 100}%", "-background", "white",
                 "-gravity", "center", "-extent", "520x200", str(cell)])
            smalls.append(cell)
        # 第三行结构自查：剪影（只看外轮廓）、眯眼（模糊后看主要形状）、水平镜像、旋转 180°（找意外的形象）
        base = render_fit(variants["color"], t / "base.png", 300)
        checks = []
        for name, ops in (("silhouette", ["-alpha", "extract", "-negate"]),
                          ("squint", ["-background", "white", "-flatten", "-blur", "0x6"]),
                          ("mirror", ["-background", "white", "-flatten", "-flop"]),
                          ("rotate", ["-background", "white", "-flatten", "-rotate", "180"])):
            cell = t / f"cell-{name}.png"
            run(["magick", str(base), *ops, "-background", "white", "-gravity", "center",
                 "-extent", "390x360", str(cell)])
            checks.append(cell)
        rows = [t / "row1.png", t / "row2.png", t / "row3.png"]
        for row, group in zip(rows, (cells, smalls, checks)):
            run(["magick", *map(str, group), "+append", str(row)])
        out.parent.mkdir(parents=True, exist_ok=True)
        run(["magick", *map(str, rows), "-background", "#DDDDDD", "-splice", "0x4", "-append", "+repage", str(out)])
    return out


def cmd_preview(a) -> None:
    p = Project(a.slug)
    if RELEASE_RE.fullmatch(a.target):
        rdir = p.release_dir(a.target)
        layouts = sorted((rdir / "layouts").glob("*.svg"))
        if not layouts:
            raise LogoError(f"{a.target} 还没有任何版式")
        ldir = rdir / "layouts"
        items = [(f.stem, read_utf8(f), None) for f in layouts if f.stem.split(".")[0] in LOGO_LAYOUTS]
        import icons  # 延迟导入：icons.py 依赖本模块
        try:  # 附上导出时 App 图标与头像实际用的图形（选定的应用图标、旧的手工覆盖或自动排版）
            for use in ("app", "avatar"):
                text, origin = icons.source(p, ldir, use)
                items.append((f"{use}（{icons.describe(origin)}）", text, use))
        except LogoError as e:
            print(f"⚠ 无法预览 App 图标与头像：{e}")
        with tempfile.TemporaryDirectory() as td:
            cells = []
            for i, (label, text, use) in enumerate(items):
                png = Path(td) / f"{i}.png"
                if use:
                    icons.render_square(text, png, 360, padding=app_background(p) if use == "app" else None)
                else:
                    render_text(text, png, 360)
                cell = Path(td) / f"cell-{i}.png"
                run(["magick", str(png), "-background", "white", "-gravity", "center",
                     "-extent", "400x400", str(cell)])
                cells.append(cell)
            out = CACHE / p.slug / "preview" / f"{a.target}-sheet.png"
            out.parent.mkdir(parents=True, exist_ok=True)
            run(["magick", "montage", *map(str, cells), "-tile", "4x", "-geometry", "+6+6",
                 "-background", "#DDDDDD", str(out)])
        print(f"预览：{rel(out)}")
        print("顺序（从左到右、从上到下）：" + ", ".join(label for label, _, _ in items))
        return
    svg = p.resolve_target(a.target)
    label = a.target.replace("/", "_")
    if svg.parent.name == "layouts" and RELEASE_RE.fullmatch(svg.parent.parent.name):
        def mode_text(mode: str) -> str:  # 发布版式：与导出一致，优先使用 name.mode.svg 覆盖文件
            return layout_mode_text(p, svg.parent, svg.stem, mode)
    else:
        def mode_text(mode: str) -> str:
            return recolor_svg(svg, p.mode_map(mode))
    out = make_preview_sheet(p, mode_text, CACHE / p.slug / "preview" / f"{label}.png")
    print(f"预览：{rel(out)}")
    print("第一行：彩色 / 单色 / 反白；第二行：16px×8、32px×4、64px×2 放大查看小尺寸效果；"
          "第三行：剪影 / 眯眼（模糊）/ 水平镜像 / 旋转 180°")
    modes = p.cfg.get("color_modes", {}).get("modes", ["color", "mono", "reversed"])
    if (w := structure_warning(a.target, mode_text, modes,
                               f"可{STRUCTURE_PALETTE_HINT}，或在发布时提供 <版式>.mono.svg")):
        print(f"⚠ {w}")


def cmd_compare(a) -> None:
    p = Project(a.slug)
    ids = a.ids or [vid for d in p.directions() if (vid := p.latest_version_id(d))]
    if not ids:
        raise LogoError("没有可对比的版本")
    mode = a.mode
    bg = dark_background(p) if mode == "reversed" else "white"
    with tempfile.TemporaryDirectory() as td:
        cells = []
        for vid in ids:
            svg = p.version_dir(vid) / "logo.svg"
            text = read_utf8(svg) if mode == "color" else recolor_svg(svg, p.mode_map(mode))
            png = render_text(text, Path(td) / f"{vid}.png", 400)
            cell = Path(td) / f"cell-{vid}.png"
            run(["magick", str(png), "-background", bg, "-gravity", "center", "-extent", "460x460", str(cell)])
            cells.append(cell)
        out = CACHE / p.slug / "compare" / f"{'_'.join(ids)}{'' if mode == 'color' else '-' + mode}.png"
        out.parent.mkdir(parents=True, exist_ok=True)
        run(["magick", "montage", *map(str, cells), "-tile", f"{min(len(cells), 4)}x", "-geometry", "+6+6",
             "-background", "#DDDDDD", str(out)])
    print(f"对比图：{rel(out)}" + ("" if mode == "color" else f"（{mode} 配色）"))
    print("顺序（从左到右、从上到下）：" + ", ".join(ids))


# ---------------------------------------------------------------------------
# 命令：export
# ---------------------------------------------------------------------------
def resvg_version() -> str:
    return run(["resvg", "--version"], capture=True).strip()


def export_release(p: Project, rid: str | None) -> tuple[str, Path, str]:
    """解析并校验要导出的发布：返回 (发布号, 版式目录, 定稿版本)。"""
    rid = rid or p.cfg["state"].get("current_release")
    if not rid:
        raise LogoError("未指定发布号，且 project.toml 中没有 current_release")
    rdir = p.release_dir(rid)
    ldir = rdir / "layouts"
    root_version = p.release_root_version(rid)  # 追溯链不完整时拒绝导出
    if not (ldir / "primary.svg").exists():
        raise LogoError(f"{rid} 缺少主版 primary.svg")
    errors: list[str] = []
    for f in sorted(ldir.glob("*.svg")):
        check_svg(f, layout_palette(p, f, set(p.palette.values())), errors, [])
        errors.extend(layout_slogan_problems(f))
    if errors:
        raise LogoError("版式未通过检查：\n  " + "\n  ".join(errors))
    return rid, ldir, root_version


def build_target(p: Project, ldir: Path, target: str, out: Path) -> None:
    """在 out 目录中生成一个目标的全部文件。"""
    import icons  # 延迟导入：icons.py 依赖本模块
    out.mkdir(parents=True)
    t = load_targets()
    slug = p.slug
    if target == "svg":
        for name, mode, data in release_svgs(p, ldir):
            (out / f"{slug}-{name}-{mode}.svg").write_bytes(data)
    elif target == "favicon":
        fp = t["favicon"]
        mark, small = icons.source(p, ldir, "favicon")[0], icons.small_source(p, ldir)
        pngs = {s: icons.render_square(small if s <= 32 else mark, out / f"favicon-{s}.png", s) for s in fp["sizes"]}
        write_ico([pngs[s] for s in fp["ico_sizes"]], out / "favicon.ico")
        icons.render_square(app_icon_text(p, ldir), out / "apple-touch-icon.png", fp["apple_touch_size"], app_background(p))
    elif target == "ios":
        for s in t["ios"]["sizes"]:
            icons.render_square(app_icon_text(p, ldir), out / f"AppIcon-{s}.png", s, app_background(p))  # 不透明
    elif target == "android":
        ap, bg = t["android"], app_background(p)
        icon = app_icon_text(p, ldir)
        for dens, s in ap["mipmap"].items():
            icons.render_square(icon, out / f"mipmap-{dens}" / "ic_launcher.png", s, padding=bg)
        icons.render_square(icon, out / f"play-store-{ap['play_store_size']}.png", ap["play_store_size"], bg)
        size = ap["adaptive_size"]
        back, fore, mono = icons.android_layers(p, ldir)
        icons.render_square(back, out / "adaptive" / "ic_launcher_background.png", size, padding=bg)
        icons.render_square(fore, out / "adaptive" / "ic_launcher_foreground.png", size)
        icons.render_square(mono, out / "adaptive" / "ic_launcher_monochrome.png", size)
    elif target == "avatar":
        av = avatar_text(p, ldir)
        for s in t["avatar"]["sizes"]:
            icons.render_square(av, out / f"{slug}-avatar@{s}.png", s)
    elif target == "motion":
        import motions  # 延迟导入：motions.py 依赖本模块
        motions.build_target(p, out)
    else:
        raise LogoError(f"未知目标：{target}")


def short_head(repo: str) -> str:
    """系统仓库或项目仓库当前提交的短哈希（尚无提交时为空），写入导出记录用于追溯。"""
    r = git("rev-parse", "--short", "HEAD", check=False, repo=repo)
    return r.stdout.decode().strip() if r.returncode == 0 else ""


def _delivery_files(folder: Path):
    """逐层读取，不能让 rglob 忽略目录读取错误，把漏项的清单当作有效交付。"""
    for path in folder.iterdir():
        if path.is_file():
            yield path
        elif path.is_dir():
            yield from _delivery_files(path)
        else:
            raise LogoError(f"无法核对交付文件 {rel(path)}")


GUIDE_APPENDIX = "\n\n---\n\n## 附录：色板（自动生成）\n\n"


def _guide_source(path: Path) -> tuple[str, str]:
    """校验与导出共用一次读取。排版统一换行，来源摘要保留原始字节。"""
    data = path.read_bytes()
    return decode_utf8(data, path).replace("\r\n", "\n").replace("\r", "\n"), hashlib.sha256(data).hexdigest()


def _guide_body(p: Project, guide: str) -> str:
    # 只补全旧模板的首行。已定稿的全名、自定义标题、原文引用和追加勘误保持原样。
    title, sep, body = guide.partition("\n")
    project = p.cfg.get("project")
    name = project.get("name") if isinstance(project, dict) else None
    # 旧模板直接插入原名，新模板转义 Markdown。没有可靠原名时保留既有标题。
    if isinstance(name, str) and display_line(name) and title in (
            f"# {name} - 品牌视觉规范指南", f"# {markdown_text(display_line(name))} - 品牌视觉规范指南"):
        full_name = guide_name(p, name)
        if full_name != display_line(name):
            return f"# {markdown_text(full_name)} - 品牌视觉规范指南" + sep + body
    return guide


def dist_guide_issue(p: Project, rid: str, *, project_only: bool = False) -> str | None:
    """核对已有交付目录里的指南和来源。旧清单没有来源摘要，只比较去掉生成说明与附录的正文。"""
    base = f"dist/{rid}"
    folder = p.dir / base
    if not folder.exists():
        return None
    manifest, guide = folder / "manifest.json", folder / "guide.md"
    for path in (manifest, guide):
        if not path.is_file():
            return f"{base} 缺少 {path.name}，无法核对导出指南"
    try:
        record = json.loads(read_utf8(manifest))
        if (not isinstance(record, dict) or record.get("project") != p.slug or record.get("release") != rid
                or not isinstance(record.get("files"), dict)):
            return f"{base}/manifest.json 的项目、发布号或文件记录有误，无法核对导出指南"
        data = guide.read_bytes()
        if record["files"].get("guide.md") != hashlib.sha256(data).hexdigest():
            return f"{base}/guide.md 与 manifest.json 中的文件摘要不一致"
        source, digest = _guide_source(p.dir / "releases" / rid / "guide.md")
        if "guide_source_sha256" in record:
            recorded = record["guide_source_sha256"]
            if not isinstance(recorded, str) or not re.fullmatch(r"[0-9a-f]{64}", recorded):
                return f"{base}/manifest.json 的指南来源摘要格式有误，无法核对导出指南"
            matches = recorded == digest
        else:
            text = decode_utf8(data, guide).replace("\r\n", "\n").replace("\r", "\n")
            header, _, content = text.partition("\n\n")
            body, sep, _ = content.rpartition(GUIDE_APPENDIX)
            if not header.startswith("<!-- 由 ./logo export 生成") or not sep:
                return f"{base}/guide.md 无法识别旧版导出指南的正文"
            if project_only and body != source:
                return f"{base}/guide.md 旧版导出正文不同，需获准核对仓库补充名后再判断"
            matches = body == source or body == _guide_body(p, source)
    except (OSError, ValueError, LogoError) as e:
        return f"{base} 无法核对导出指南与清单 manifest.json（{e}）"
    if not matches:
        return f"{base}/guide.md 已过期，与 releases/{rid}/guide.md 不一致"
    return None


def write_dist_extras(p: Project, rid: str, rdir: Path, root_version: str, dist: Path, build: Path,
                      built: list[str], sources: dict[str, dict], guide_source: tuple[str, str]) -> dict:
    """在暂存目录备齐指南和清单。新目标从暂存目录取摘要，保留目标只核对原件，不解析当前选定稿。"""
    import icons  # 延迟导入：icons.py 依赖本模块
    original, digest = guide_source
    guide = _guide_body(p, original)
    sources_note = f"{rel(rdir / 'guide.md')} 与 project.toml"
    if guide != original:
        sources_note += "（标题按 repository.toml 中的品牌补充名生成）"
    pal_rows = "\n".join(f"| {k} | `{v}` | {', '.join(str(int(v[i:i + 2], 16)) for i in (1, 3, 5))} |"
                         for k, v in p.palette.items())
    font_ids = layout_font_ids(rdir / "layouts")
    fonts = {f["id"]: f for f in load_fonts()} if font_ids else {}
    font_part = ("\n## 附录：标志所用字体（自动生成）\n\n" + "\n".join(font_line(fid, fonts) for fid in font_ids)
                 + "\n\n标志中的文字已转为图形；字体的授权不延伸到标志本身。\n") if font_ids else ""
    slogan = {**read_release_slogan(rdir), **read_release_subslogan(rdir)}
    font_part = ("\n## 附录：标语（自动生成）\n\n" + "\n".join(f"- {k}：{slogan_html(v)}" for k, v in slogan.items())
                 + f"\n\n以发布记录 {rel(rdir / 'release.md')} 为准，随发布冻结。\n" if slogan else "") + font_part
    (build / "guide.md").write_text(
        f"<!-- 由 ./logo export 生成；内容来源：{sources_note} -->\n\n"
        + guide
        + GUIDE_APPENDIX + f"| 色名 | HEX | RGB |\n|---|---|---|\n{pal_rows}\n"
        + "\n印刷用的 CMYK、专色色值需按实际印刷工艺与色彩配置确定，不能由 RGB 直接换算。\n" + font_part, encoding="utf-8")

    try:
        previous = json.loads((dist / "manifest.json").read_text(encoding="utf-8"))
        old, old_files = previous.get("targets", {}), previous.get("files", {})
    except (FileNotFoundError, ValueError, AttributeError):
        old, old_files = {}, {}
    old = old if isinstance(old, dict) else {}  # 旧格式（目标列表）没有逐目标来源
    old_files = old_files if isinstance(old_files, dict) else {}
    origin = {
        "git_head": short_head("projects"),  # 项目仓库：设计内容的版本
        "system_head": short_head("system"),  # 系统仓库：生成它的工具版本
        "renderer": resvg_version(),          # 渲染器版本：重新生成出现像素差异时据此排查
    }
    hashes = {"guide.md": sha256_file(build / "guide.md")}
    targets = {}
    for target in TARGET_NAMES:
        root = build if target in built else dist
        if target not in built and not (root / target).is_dir():
            continue
        current_files = {f.relative_to(root).as_posix(): sha256_file(f) for f in _delivery_files(root / target)}
        hashes.update(current_files)
        if target not in built:
            previous_files = {name: sha for name, sha in old_files.items() if name.startswith(target + "/")}
            retained = old.get(target)
            intact = isinstance(retained, dict) and current_files == previous_files
            targets[target] = retained if intact else dict.fromkeys(origin)
            continue
        used = {u: sources[u] for u in icons.TARGET_USES.get(target, ())}
        if target == "motion":
            import motions  # 延迟导入：motions.py 依赖本模块
            used = motions.export_sources(p)
        elif target == "svg":
            import taglines  # 延迟导入：taglines.py 依赖本模块
            used = taglines.export_sources(p, rdir / "layouts")
        targets[target] = {**origin, "sources": used} if used else origin
    manifest = {
        "project": p.slug,
        "repository": REPOSITORY_ID,
        "release": rid,
        "based_on": load_release_meta(rdir).get("based_on", ""),
        "design_version": root_version,
        "guide_source_sha256": digest,
        "targets": targets,
        "files": dict(sorted(hashes.items())),
    }
    (build / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return manifest


def _install_export(dist: Path, build: Path, targets: list[str]) -> None:
    """同盘切换，最后放入清单。只移动点名的目录和两份附属文件，出错时按相反顺序归还原件。"""
    names = [*targets, "guide.md", "manifest.json"]
    for name in names:
        path = dist / name
        if not path.exists():
            continue
        if not (path.is_dir() if name in targets else path.is_file()):
            raise LogoError(f"{rel(path)} 的类型与交付物不符，请先移开")
        if name not in targets:
            (build / name).chmod(path.stat().st_mode & 0o777)
    backup = Path(tempfile.mkdtemp(dir=dist.parent, prefix=f".old-{dist.name}-"))
    undo = []

    def move(src: Path, dst: Path) -> None:
        # 先登记逆操作，连 rename 已生效才收到的中断也能回退。
        undo.append((dst, src))
        src.rename(dst)

    try:
        if not dist.exists():
            move(build, dist)
        else:
            for name in names:
                path = dist / name
                if path.exists():
                    move(path, backup / name)
                move(build / name, path)
    except BaseException as e:
        failures = []
        for src, dst in reversed(undo):
            try:
                if not dst.exists():  # 正向移动未生效时，原件仍在原位。
                    src.replace(dst)
                elif src.exists():
                    failures.append(f"{rel(dst)} 已出现其他内容，未覆盖")
            except OSError as problem:
                failures.append(str(problem))
        if failures:
            raise LogoError(f"导出失败（{e}），未完全恢复原件，备份保留在 {rel(backup)}：{'；'.join(failures)}") from e
        shutil.rmtree(backup, ignore_errors=True)
        raise
    shutil.rmtree(backup, ignore_errors=True)


def cmd_export(a) -> None:
    p = Project(a.slug)
    if a.list:
        declared = project_targets(p)
        for t in TARGET_NAMES:
            print(f"{t:<8} {'已声明' if t in declared else '—'}")
        return
    rid, ldir, root_version = export_release(p, a.release)
    rdir = ldir.parent
    if not (rdir / "guide.md").exists():
        raise LogoError(f"{rid} 缺少 guide.md（交付物的一部分）")
    guide_source = _guide_source(rdir / "guide.md")
    holes = document_issues(f"{p.slug}/releases/{rid}/guide.md", guide_source[0])
    if holes:
        path = (rdir / "guide.md").resolve().relative_to(PROJECTS.resolve()).as_posix()
        committed = git("cat-file", "-e", f"HEAD:{path}", check=False, repo="projects").returncode == 0
        fix = (f"guide.md 已提交、只能追加，请 {cli_prefix()} release {p.slug} --from {rid} 新建发布并在提交前填完"
               if committed else "请先填完再导出（guide.md 提交后只能追加）")
        raise LogoError(f"{rid}/guide.md 是交付物的一部分，还有 {len(holes)} 处未填写（如“{holes[0]}”）。{fix}")
    for ref in set(DECISION_REF_RE.findall(release_md_text(rdir))):
        if issue := decision_content_issue(p.dir / "decisions" / ref, False):
            raise LogoError(f"{rid}/release.md {issue}")
    targets = list(dict.fromkeys(a.targets or project_targets(p)))
    unknown = [t for t in targets if t not in TARGET_NAMES]
    if unknown:
        raise LogoError(f"未知目标：{', '.join(unknown)}（可选：{', '.join(TARGET_NAMES)}）")
    if not targets:
        raise LogoError(f"没有要生成的目标：在 [export] targets 中声明，或在命令中点名，如 {cli_prefix()} export {p.slug} ios")
    import icons  # 延迟导入：icons.py 依赖本模块
    import motions  # 延迟导入：motions.py 依赖本模块
    dist = p.dir / "dist" / rid
    # 与选定配置的写入共用仓库锁，避免渲染中途换稿，或另一个部分导出覆盖本次清单。
    with project_lock():
        icons.validate_selected(p, targets)
        motions.validate_selected(p, targets)
        sources = icons.export_sources(p, ldir, targets)
        committed = projects_paths("ls-tree", "-r", "--name-only", "-z", "HEAD")
        warnings = target_warnings(p, ldir, targets) + release_doc_warnings(p, rid, committed, guide_source[0])
        dist.parent.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=dist.parent, prefix=f".build-{rid}-", ignore_cleanup_errors=True) as td:
            build = Path(td) / "new"
            for t in targets:
                build_target(p, ldir, t, build / t)
            manifest = write_dist_extras(p, rid, rdir, root_version, dist, build, targets, sources, guide_source)
            _install_export(dist, build, targets)
    print(f"已生成 {', '.join(targets)} → {rel(dist)}（{rid} ← {root_version}；目录内共 {len(manifest['files'])} 个文件，不提交）")
    for use, origin in sources.items():
        print(f"  {use}（{icons.USES[use]}）← {icons.describe(origin)}")
        if "auto" in origin:
            print(f"⚠ {use} 本次按标志自动排版。已有图标请检查是否选定。需要新建时运行 {cli_prefix()} icon new {p.slug} <英文短名> --uses {use}")
    for w in warnings:
        print(f"⚠ {w}")


@project_lock()
def cmd_latest(a) -> None:
    """把当前发布的标志版式（各配色）写入 <slug>/latest/，供外部用固定地址引用；需与发布一起提交。"""
    import indexing
    p = Project(a.slug)
    rid, ldir, root_version = export_release(p, None)
    files = latest_files(p, ldir)
    import cards  # 延迟导入：cards.py 依赖本模块
    d = p.dir / "latest"
    d.mkdir(exist_ok=True)
    removed = sorted(f.name for f in d.glob("*-latest.svg") if f.name not in files and f.is_file())
    after = {d / name: data for name, data in files.items()}
    after.update({d / name: None for name in removed})
    before = {path: indexing._read(path) for path in after}
    changed = [name for name, data in files.items() if before[d / name] != data]
    for path, data in before.items():
        if data is not None and data != after[path] and (not path.stat().st_mode & 0o222 or not os.access(path, os.W_OK)):
            raise LogoError(f"{rel(path)} 不可写，未更新固定副本。请核对文件权限")
    with indexing.replace_group(before, after, remove_obsolete=True):
        if any(indexing._read(path) != data for path, data in after.items()):
            raise LogoError("更新期间固定副本发生变化，请核对后重试")
    print(f"latest/ 已对齐 {rid}（← {root_version}）：共 {len(files)} 个文件，更新 {len(changed)} 个"
          + (f"，删除 {', '.join(removed)}" if removed else "") + f" → {rel(d)}")
    print("请与发布一起提交；外部可引用 " + f"{p.slug}/latest/{latest_name(p.slug, 'primary', 'color')}")
    base, note = latest_url_base()
    print(f"\n供其他项目 README 参考。{note}。")
    print(f"引用前请核对 {p.slug}/releases/{rid}/guide.md 中的尺寸要求、实际显示宽度、使用许可和署名。")
    print("```html")
    print("\n".join(latest_snippet(p, p.release_dir(rid), set(files), base)))
    print("```")
    if (card := cards.snippet(p, set(files), base)):
        print(f"\n展示卡（{cards.PROMO_NOTE}；窄屏与深色自动切换，与首页头图相同）：\n```html")
        print("\n".join(card))
        print("```")


GITHUB_ORIGIN_RE = re.compile(r"^(?:https://github\.com/|git@github\.com:|ssh://git@github\.com/)"
                              r"([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?/?$")


def latest_url_base() -> tuple[str, str]:
    """引用片段的地址前缀：设计仓库是 GitHub 远程时用当前分支的 raw 地址，否则用仓库内相对路径。"""
    origin = git("remote", "get-url", "origin", check=False, repo="projects")
    branch = git("symbolic-ref", "--short", "HEAD", check=False, repo="projects")
    m = GITHUB_ORIGIN_RE.match(origin.stdout.decode().strip()) if origin.returncode == 0 else None
    if m and branch.returncode == 0:
        name = branch.stdout.decode().strip()
        return (f"https://raw.githubusercontent.com/{m.group(1)}/{m.group(2)}/{name}/",
                f"地址指向 {m.group(1)}/{m.group(2)} 的 {name} 分支，推送 latest/ 后生效")
    return "", "设计仓库没有 GitHub 远程或不在分支上，片段用仓库内相对路径，引用前换成读者能访问的地址"


def snippet_height(rdir: Path, reversed_available: bool, default: int = 120, read=read_utf8) -> tuple[int, int | None]:
    """主版的显示高度：默认 default，指南规定的最小宽度更大时按比例放大。返回 (高度, 最小宽度)。
    只采纳当前指南中明确的主标志像素下限。印刷、图标、建议值均不当作下限。"""
    try:
        # 工作区读取会转换换行，暂存文件按原字节解码。两处必须按同一规则识别续行。
        guide = read(rdir / "guide.md").replace("\r\n", "\n").replace("\r", "\n")
        guide = re.sub(r"<!--[\s\S]*?-->", "", guide)
        # 同一字段允许缩进续写。重复下限或涉及尺寸的补充与勘误需人工核实。
        guide = re.sub(r"(?m)^([ \t]*-\s+\*\*最小尺寸\*\*[：:])[ \t]*\n[ \t]+(?=主标志宽度)", r"\1", guide)
        fields = brief_fields(guide)
        hints = fields.get("留白与最小尺寸", {}).get("最小尺寸", [])
        if len(hints) != 1 or guide.count("主标志宽度不小于") != 1:
            return default, None
        if re.search(r"(?ms)^#{2,3} [^\n]*(?:勘误|更正|修订|补充).*?(?:最小尺寸|主标志宽度|最小宽度|宽度下限)", guide):
            return default, None
        match = re.match(r"^主标志宽度不小于\s*([1-9][0-9]{0,5})\s*px(?=$|[\s（(，,。；;])", hints[0], re.I)
        if not match:
            return default, None
        minimum = int(match[1])
        layouts = rdir / "layouts"
        sources = [layouts / "primary.svg"]
        dark = layouts / "primary.reversed.svg"
        if reversed_available and dark.is_file():
            sources.append(dark)
        height = default
        for source in sources:
            _, _, w, h = svg_viewbox(ET.fromstring(read(source)), rel(source))
            height = max(height, math.ceil(minimum * h / w))
        return height, minimum
    except (OSError, LogoError, ET.ParseError, OverflowError, ValueError):
        # 指南可能尚未填写，或旧项目没有可读的尺寸字段。不能因此阻断固定副本更新。
        return default, None


def latest_snippet(p: Project, rdir: Path, files: set[str], base: str) -> list[str]:
    """“标志 + 标语”的 HTML 片段：居中的主版（有反白版时深色模式自动切换），其下是仅标语版式，
    没有时用登记的标语文字；没有标语时只有标志。"""
    try:
        cfg = readme_config() or {}
    except LogoError:
        cfg = {}
    names = cfg.get("names", {}) if isinstance(cfg.get("names", {}), dict) else {}
    name = readme_label(p.cfg.get("project", {}).get("name", p.slug), str(names.get(p.slug, "")))
    slogan = read_release_slogan(rdir)

    def picture(layout: str, alt: str, height: int) -> list[str]:
        url = lambda mode: f"{base}{p.slug}/latest/{latest_name(p.slug, layout, mode)}"  # noqa: E731
        img = f'<img src="{url("color")}" alt="{html.escape(alt)}" height="{height}">'
        if latest_name(p.slug, layout, "reversed") not in files:
            return [f"  {img}"]
        return ["  <picture>", f'    <source media="(prefers-color-scheme: dark)" srcset="{url("reversed")}">',
                f"    {img}", "  </picture>"]
    height, minimum = snippet_height(rdir, latest_name(p.slug, "primary", "reversed") in files)
    size_note = (f"主标志实际显示宽度至少为 {minimum}px。更换发布后请重新核对。"
                 if minimum is not None else "主标志最小宽度未能自动确定，请按当前使用指南调整示例尺寸。")
    out = [f"<!-- {size_note} -->", '<p align="center">', *picture("primary", name, height), "</p>"]
    if latest_name(p.slug, "tagline", "color") in files:
        out += ['<p align="center">', *picture("tagline", next(iter(slogan.values()), "标语"), 40), "</p>"]
    elif slogan:
        out += ['<p align="center">' + "<br>".join(slogan_html(v) for v in slogan.values()) + "</p>"]
    return out


def cmd_render(a) -> None:
    """按需生成单张图：任意标志版式（或 app-icon / avatar 的排版结果）、配色与尺寸。"""
    p = Project(a.slug)
    rid, ldir, _ = export_release(p, a.release)
    name = a.layout
    if name in ("app-icon", "avatar") and a.mode:
        raise LogoError(f"{name} 的配色由 [export] icon_mode 决定（手工覆盖时按文件原样），--mode 不适用")
    if name in MANUAL_LAYOUTS:
        import icons
        use = icons.ADOPT_USES[name]
        icons.validate_uses(p, [use])
        text = icons.source(p, ldir, use)[0]
    elif name == "tagline":
        import taglines  # 延迟导入：taglines.py 依赖本模块
        hit = taglines.mode_texts(p, ldir, only_mode=a.mode or "color")
        if not hit or (a.mode or "color") not in hit[0]:
            raise LogoError(f"{rid} 没有生效的标语图（{cli_prefix()} tagline list {p.slug} 查看）" if not hit else
                            f"配色 {a.mode} 不在 [color_modes] modes 中")
        text = hit[0][a.mode or "color"].decode("utf-8")
    elif name in LOGO_LAYOUTS and p.optional_artwork(ldir / f"{name}.svg") is not None:
        text = layout_mode_text(p, ldir, name, a.mode or "color", read=p.optional_artwork)
    else:
        raise LogoError(f"{rid} 没有版式 {name}（可选：{', '.join(release_logo_layouts(ldir) + ['app-icon', 'avatar'])}）")
    mode = a.mode or "color"
    out_dir = p.dir / "dist" / "render" / rid  # 不放进交付目录 dist/<发布号>/，manifest 只登记交付物
    out_dir.mkdir(parents=True, exist_ok=True)
    if a.format == "svg":
        out = out_dir / f"{p.slug}-{name}-{mode}.svg"
        out.write_text(text, encoding="utf-8")
    else:
        out = out_dir / f"{p.slug}-{name}-{mode}@{a.size}.png"
        if name in ("app-icon", "avatar"):
            import icons
            icons.render_square(text, out, a.size, padding=app_background(p) if name == "app-icon" else None)
        else:
            render_text(text, out, a.size)
    print(f"已生成：{rel(out)}（不提交）")


SLOGAN_FIELDS = ("中文", "拼音", "英文")  # release.md “标语”一节的字段，随发布冻结；显示与起稿都按中 / 拼 / 英
OUTLINE_TEXT_RE = re.compile(r'<!--\s*outline:[^>]*?\btext="([^"]*)"')


# 副标语：可选、最多一条，随发布冻结；只作文字用（首页信息表、使用指南、宣传文案），不进标语图，
# 也不参与标语图核对、起稿与跟进判断，所以不并入 SLOGAN_FIELDS。
SUBSLOGAN_FIELDS = ("副标语", "副标语拼音")


def slogan_values(text: str, key: str) -> list[str]:
    """“标语”一节某个字段登记的文字；写“无”、留空或仍是模板提示的不计。"""
    return [v for v in brief_fields(text).get("标语", {}).get(key, []) if v and v != "无" and not v.startswith("（")]


def release_slogan(text: str) -> dict[str, str]:
    """release.md 的“标语”一节 {中文/拼音/英文: 文字}（按中 / 拼 / 英排列）；写“无”、留空或仍是模板提示的项不计。"""
    return {key: values[0] for key in SLOGAN_FIELDS if (values := slogan_values(text, key))}


def release_subslogan(text: str) -> dict[str, str]:
    """release.md 登记的副标语 {副标语/副标语拼音: 文字}；没有副标语（含旧发布没有这两个字段）时为空。"""
    out = {key: values[0] for key in SUBSLOGAN_FIELDS if (values := slogan_values(text, key))}
    return out if "副标语" in out else {}


def subslogan_warnings(text: str, where: str) -> list[str]:
    """副标语的登记与写法：最多一条，拼音须有对应的副标语；空格与标点规则同主标语，句数不必与主标语相同。只提醒。"""
    out = []
    if (n := len(slogan_values(text, "副标语"))) > 1:
        out.append(f"{where}: 登记了 {n} 条副标语，最多一条，只有第一条生效")
    if slogan_values(text, "副标语拼音") and not slogan_values(text, "副标语"):
        out.append(f"{where}: 只登记了副标语拼音、没有副标语，不会显示")
    return out + slogan_style_warnings(release_subslogan(text), where)


def release_md_text(rdir: Path, read=None) -> str:
    """发布的 release.md 全文；read(path) 返回文本（提交检查时读暂存区），文件不存在时为空。"""
    f = rdir / "release.md"
    if read is None and STAGED_CHECK:
        return decode_utf8(staged_bytes(f) or b"", f)
    try:
        return (read(f) if read else (read_utf8(f) if f.exists() else "")) or ""
    except FileNotFoundError:
        return ""


def read_release_slogan(rdir: Path, read=None) -> dict[str, str]:
    """读取发布的标语；文件不存在时为空。"""
    return release_slogan(release_md_text(rdir, read))


def read_release_subslogan(rdir: Path, read=None) -> dict[str, str]:
    """读取发布的副标语；文件不存在或没有登记时为空。"""
    return release_subslogan(release_md_text(rdir, read))


SLOGAN_SIGNS = str.maketrans("‐‑‒–−⁄∕", "-----//")
SLOGAN_NUMBER_END = r"(?![\d%]|[./:-]\d)"


def _slogan_signs(text: str) -> str:
    # 数学负号有明确含义，即使与数值之间有排版空格也不能按分句横线处理。
    text = re.sub(r"−\s+(?=\.?\d)", "−", unicodedata.normalize("NFKD", text))
    return text.translate(SLOGAN_SIGNS)


def slogan_numeric_text(text: str) -> str:
    """统一数值中的异体符号。逐字转曲时，分隔符可以自成一条记录。"""
    # 跨语言分隔先识别中文破折号，再将数值内部的破折号统一为区间横线。
    text = _slogan_signs(text).replace("—", "-")
    text = re.sub(r"(?<=\d)\s*([/:])\s*(?=\d)", r"\1", text)
    # 保留符号前的空白，避免把 xia4 -5 的正文负数串入上一音节的声调。
    text = re.sub(r"(?<=\d)(\s*)([.-])\s+(?=\d)", r"\1\2", text)
    text = re.sub(r"\.\n(?=\d)", ".", text)
    text = re.sub(r"([+-])\n(?=\.?\d)", r"\1", text)
    return re.sub(r"(?<=\d)\s+%", "%", text)


def slogan_letters(text: str, *, pinyin: bool = False) -> str:
    """忽略空白、普通标点和组合声调符号。只在拼音中兼容 Xia4 一类数字声调。"""
    # 先去组合符，lü4 才能识别成数字声调。空白要保留到声调处理之后，xià 4 里的数字是正文。
    text = slogan_words(text)
    if pinyin:
        text = re.sub(r"(?<=[a-zA-Z])[0-5]" + SLOGAN_NUMBER_END, "", text)
    return text.replace(" ", "")


def slogan_key(text: str, *, pinyin: bool = False) -> str:
    return slogan_letters(text, pinyin=pinyin).casefold()


def slogan_words(text: str) -> str:
    """消除组合符，分隔符统一为一个空格，保留大小写和影响数值的符号。"""
    text = slogan_numeric_text(text)
    chars = []
    for i, c in enumerate(text):
        category = unicodedata.category(c)[0]
        if category == "M":
            continue
        left, right = text[i - 1:i].isdecimal(), text[i + 1:i + 2].isdecimal()
        numeric = ((c in ".-" and right) or (c in "/:" and left and right) or (c == "%" and left)
                   or (c == "-" and text[i + 1:i + 2] == "." and text[i + 2:i + 3].isdecimal()))
        chars.append(" " if category in "PZC" and not numeric else c)
    return " ".join("".join(chars).split())


def slogan_outline_key(text: str) -> str:
    """转曲记录中保留分隔，区分 ye4 24 的声调和数字。多条记录之间另用换行。"""
    return slogan_words(text).casefold()


def pinyin_pattern(text: str) -> str:
    """按登记的音节接受连写、逐字转曲和音节末尾的数字声调；独立的数字原样核对。"""
    tones = {"\u0304": "1", "\u0301": "2", "\u030c": "3", "\u0300": "4"}
    # 旧发布可能连写带调拼音。在两个调号之间，按下一音节的声母切开，如 yìnxià → yìn xià。
    marks = "[" + "".join(tones) + "]"
    initial = r"(?:[zcs]h|[bpmfdtnlgkhjqxrzcswy])"  # 只有 zh/ch/sh 是双字母声母，Shànghǎi 的 g 属于上一音节
    text = re.sub(rf"({marks}[a-z]*?)(?={initial}[aeiou\u0308]+{marks})", r"\1 ",
                  slogan_numeric_text(text), flags=re.I)
    parts = []
    syllable = r"[a-zA-Z\u0300-\u036f]+(?:[0-5]" + SLOGAN_NUMBER_END + ")?"
    for token in re.findall(syllable + r"|[+-]?\.?\d+(?:[./:-]\d+)*%?|.", text):
        key = slogan_key(token, pinyin=True)
        if not key:
            continue
        part = r"\s?".join(map(re.escape, key))
        if "a" <= key[-1] <= "z":
            tone = token[-1] if token[-1].isdigit() else next((tones[c] for c in token if c in tones), "[0-5]")
            part += rf"(?:{tone}{SLOGAN_NUMBER_END})?"
        parts.append(part)
    return r"\s?".join(parts)


def slogan_pattern(slogan: dict[str, str]) -> re.Pattern:
    """在 slogan_outline_key 的结果中匹配。数字不能只匹配一部分，也不能当成上一行的声调。"""
    parts = []
    for field, value in slogan.items():
        key = slogan_key(value, pinyin=field == "拼音")
        if not key:
            continue
        pattern = pinyin_pattern(value) if field == "拼音" else r"\s?".join(map(re.escape, key))
        parts.append((len(key), pattern))
    if not parts:
        return re.compile(r"(?!)")
    field = "(?:" + "|".join(pattern for _, pattern in sorted(parts, reverse=True)) + ")"
    # 同一行的下一句也可以用数字开头，须能从该数字开始匹配完整字段。
    next_field = rf"(?: |(?<!\d))(?=\d){field}{SLOGAN_NUMBER_END}"
    boundary = rf"(?:(?![./: -]?\d|%)|(?={next_field}))"
    return re.compile(r"(?<![\d.+-])(?<!\d[/: ])" + field + boundary)


def slogan_case_warnings(slogan: dict[str, str], svg_text: str, where: str) -> list[str]:
    """标语图里的拼音与登记的拼音只差大小写（slogan_key 不分大小写，查不出来）。只提醒；英文可以有意排成全大写，不查。"""
    key = slogan_letters(slogan.get("拼音", ""), pinyin=True)
    outlined = slogan_letters(" ".join(OUTLINE_TEXT_RE.findall(svg_text)), pinyin=True)
    if key and key not in outlined and key.casefold() in outlined.casefold():
        return [f"{where}: 标语图里拼音的大小写与登记的“{slogan['拼音']}”不一致；还没提交的按登记的写法重新转曲，"
                f"已冻结的在下一个版本改正（独立标语图用 {cli_prefix()} tagline version <项目> <编号> --draft 重新起稿）"]
    return []


SLOGAN_SEP = "  "  # 标语两句之间：2 个半角空格（中、拼、英一致），不用标点
CLAUSE_PUNCT_RE = re.compile(r"[，、；。]|[,;.](?=\s|$)")  # 分句与句末标点（拼音的隔音符 ’、连字符 - 不算）


def slogan_style_warnings(slogan: dict[str, str], where: str) -> list[str]:
    """标语的纯文字规范：两句之间用 2 个半角空格、不加标点，各项（中、拼、英，或副标语与它的拼音）句数一致。只提醒。"""
    out, counts = [], {}
    for field, text in slogan.items():
        if (m := CLAUSE_PUNCT_RE.search(text)):
            out.append(f"“{field}”用了标点“{m.group(0)}”分句")
        odd = [m.group(0) for m in re.finditer(r"\s+", text) if not (
            m.group(0) == SLOGAN_SEP or (m.group(0) == " " and (  # 中文里 1 个空格只用于与西文、数字之间
                field not in ("中文", "副标语") or re.match(r"[A-Za-z0-9]", text[m.end():m.end() + 1] or "")
                or re.match(r"[A-Za-z0-9]", text[m.start() - 1:m.start()] or ""))))]
        if odd:
            out.append(f"“{field}”的空白不规范（{'、'.join(repr(w) for w in dict.fromkeys(odd))}）")
        counts[field] = len(re.split(r" {2,}", text.strip()))
    if len(set(counts.values())) > 1:
        out.append("各项的句数对不上（" + "、".join(f"{k} {v} 句" for k, v in counts.items()) + "）")
    if not out:
        return []
    return [f"{where}: 标语不合规范：{'；'.join(out)}。规范是两句之间用 2 个半角空格、不加标点"
            f"（如“不止为正  习以成常”），出下一个发布时按规范登记，已冻结的发布不用改"]


def slogan_html(text: str) -> str:
    """标语放进 HTML（首页、引用片段、使用指南）：连续空格保留宽度（浏览器会把连续空格合成一个）。"""
    return re.sub(r" {2,}", lambda m: "&nbsp;" * (len(m.group(0)) - 1) + " ", html.escape(text, quote=False))


def lockup_number_mismatch(slogan: dict[str, str], parts: list[tuple[str, bool]], brands: set[str]) -> str:
    """组合版允许另放品牌名。检查相邻的转曲记录，不能让一种语言的命中掩盖另一种语言的旧数字。"""
    def words(key):
        return re.sub(r"[\d./:%+-]", "", key)

    expected = {words(slogan_key(v)) for v in slogan.values()}
    matched = {words(key) for key, hit in parts if hit}
    # 拼音恰好匹配英文的字母部分时，仍须核对下一条记录中的英文数字。
    for start in range(len(parts)):
        key = extra = letters = ""
        for i in range(start, len(parts)):
            part, hit = parts[i]
            key += part
            letters += words(part)
            if not hit:
                extra += part
            if not any(v.startswith(letters) for v in expected):
                break
            if not extra or letters not in expected or key in brands or extra in brands:
                continue
            # 另有同文的完整标语时，只有字母的品牌名不能算成漏写数字。
            if re.search(r"\d", extra) or letters not in matched:
                return key
    return ""


def _separate_slogan_fields(slogan: dict[str, str], raw: str) -> str:
    """数字之间的分隔符也可能用于分隔两种语言。只拆开两侧都能完整命中的不同字段。"""
    if len(slogan) < 2:
        return raw
    raw = _slogan_signs(raw)
    boundary = (r"(?<=\d)\s+[-/:—]\s+(?=\.?\d)"
                r"|(?P<compact>(?<=\S)\s*[:/—]\s*(?=\.?\d))"
                r"|(?<=\w)(?=[.+-]\d)")
    if not re.search(boundary, raw):
        return raw
    patterns = {field: slogan_pattern({field: value}) for field, value in slogan.items()}

    def separate(m):
        left = slogan_outline_key(raw[:m.start()])
        right = slogan_outline_key(raw[m.end():])
        for field, pattern in patterns.items():
            # ying2ye4/24 hours 中的 4 是声调。正文数字间紧贴的 /、:、— 则可能是
            # 分数、时间或区间，即使两边数字各自命中一个字段，也不能拆开。
            if m["compact"] and left[-1:].isdigit():
                if field != "拼音" or slogan_key(slogan[field], pinyin=True)[-1:].isdigit():
                    continue
            # 跨语言的破折号即使单独转曲也不补作负号。分开后仍按登记值核对正负。
            if re.search(pattern.pattern + r"\Z", left) and any(
                    other != field and (candidate.match(right) or ("—" in m[0] and candidate.match("-" + right)))
                    for other, candidate in patterns.items()):
                return "\n"
        return m[0]

    return re.sub(boundary, separate, raw)


def slogan_parts(slogan: dict[str, str], svg_text: str, brands: set[str]) -> list[tuple[str, bool]]:
    """完整命中的字段单列，其余按转曲记录和品牌名分开，保留相邻关系。"""
    raw = _separate_slogan_fields(slogan, "\n".join(OUTLINE_TEXT_RE.findall(svg_text)))
    raw = slogan_numeric_text(raw)
    outlined = "\n".join(key for text in raw.splitlines() if (key := slogan_outline_key(text)))
    pattern = slogan_pattern(slogan)
    # 品牌可分行、逐字转曲或紧贴标语，先识别完整名称。把品牌数字与标语数字分开，
    # 使其不影响标语开头和结尾的数字边界。标语内部的品牌仍可由完整字段匹配。
    if brands:
        names = "|".join(r"\s?".join(map(re.escape, name)) for name in sorted(brands, key=len, reverse=True))
        label = rf"({names})(?:®|tm)?"
        # 完整命中的字段保持原样。例如品牌为 Yin 时，不拆开 yin4xia4 的音节和声调。
        inside = {i for m in pattern.finditer(outlined) for i in range(m.start() + 1, m.end())}

        def separate(m):
            if m.start() in inside or m.end() in inside:
                return m[0]
            return "\n" + "".join((m[1] or m[2]).split()) + "\n"

        outlined = re.sub(rf"(?<!\w){label}|{label}(?!\w)", separate, outlined)
        outlined = "\n".join(line.strip() for line in outlined.splitlines() if line.strip())
    parts = []
    while outlined:
        m = pattern.search(outlined)
        if m and brands:
            # 例如 Open 24 中的 24 本身也是登记的中文标语。不可抽走这个 24，
            # 将剩下的 Open 误判为另一条写漏数字的英文标语。
            start = outlined.rfind("\n", 0, m.start()) + 1
            line = outlined[start:].partition("\n")[0]
            if line in brands and (m.start() != start or len(m[0]) < len(line)):
                end = start + len(line)
                parts.extend((word, False) for word in outlined[:end].split())
                outlined = outlined[end:]
                continue
        before = outlined[:m.start()] if m else outlined
        parts.extend((word, False) for word in before.split())
        if not m:
            break
        parts.append((slogan_key(m[0]), True))
        outlined = outlined[m.end():]
    return parts


def slogan_problems(slogan: dict[str, str], svg_text: str, where: str, layout: str = "slogan", *,
                    brand: str = "", previous: dict[str, str] | None = None, sources=()) -> list[str]:
    """标语版式须有登记的标语。仅标语版式还不能有其他文字。sources 从近到远提供基础稿的登记和原文。"""
    kind = SLOGAN_LAYOUTS[layout]
    if not slogan:
        return [f"{where}: 有{kind}，但 release.md 的“标语”一节没有登记标语"]
    brands = set()
    if layout == "slogan" and brand:
        # 双语品牌可以只使用中文名或西文名。保留西文名自带的数字（如 Studio 54）。
        import taglines
        names = [brand, *taglines.HAN_RE.split(brand), "".join(taglines.HAN_RE.findall(brand))]
        brands = {key for name in names if (key := slogan_key(name))}
    parts = slogan_parts(slogan, svg_text, brands)
    if not parts:
        return [f"{where}: 没有转曲记录，无法核对标语；文字请用 {cli_prefix()} outline 转曲"]
    if not any(hit for _, hit in parts):
        return [f"{where}: 转曲的文字与登记的标语（{' / '.join(slogan.values())}）对不上"]
    rest = "".join(key for key, hit in parts if not hit)
    if "拼音" in slogan:
        # YinXia4 也能读作带声调的拼音。只追溯每一代实际沿用的完整片段，重新起稿不继承。
        current = {slogan_key(v) for k, v in slogan.items() if k != "拼音"}
        inherited = {key for key, hit in parts if hit and any(c.isdigit() for c in key)} - current
        if previous:
            sources = [(previous, svg_text)]
        if inherited:
            for old, originals in sources:
                # 同一次发布可有多种配色，逐份读取，不能将不同稿件的文字串成一句。
                if isinstance(originals, str):
                    originals = (originals,)
                inherited.intersection_update(key for text in originals
                                              for key, hit in slogan_parts(old, text, brands) if hit)
                if not inherited:
                    break
                for field, value in old.items():
                    if field != "拼音" and slogan_key(value) in inherited:
                        return [f"{where}: 原稿的{field}标语“{value}”与当前登记的数字对不上"]
    if layout == "tagline" and rest:
        return [f"{where}: 仅标语版式只放登记的标语，转曲文字中另有“{rest}”；标志或品牌名请放在 slogan.svg"]
    if rest and (wrong := lockup_number_mismatch(slogan, parts, brands)):
        return [f"{where}: 转曲文字“{wrong}”中的数字与登记的标语对不上"]
    return []


def layout_slogan_problems(svg: Path) -> list[str]:
    """基础版式和手工配色覆盖使用同一份发布登记，交付与提交检查共用。"""
    layout = svg.stem.partition(".")[0]
    if layout not in SLOGAN_LAYOUTS or not is_layout_file(svg.name):
        return []
    text = decode_utf8(staged_bytes(svg) or b"", svg) if STAGED_CHECK else read_utf8(svg)
    brand = load_toml(svg.parents[3] / "project.toml").get("project", {}).get("name", "") if layout == "slogan" else ""
    rd = svg.parent.parent
    slogan = read_release_slogan(rd)

    def sources():
        source = load_release_meta(rd).get("based_on", "")
        if not RELEASE_RE.fullmatch(source):
            return
        seen = {rd.name}
        p = Project(svg.parents[3].name)
        # 新增配色可沿用旧版任一配色。历史文件名要按当时实际的版式取，不能依赖当前的模式列表。
        known = p.committed_artwork | p._indexed_artwork if projects_repo_ready() else set()
        while RELEASE_RE.fullmatch(source) and source not in seen:
            seen.add(source)
            base = rd.parent / source
            ldir = base / "layouts"
            files = {path for path in known if path.parent == ldir}
            if not STAGED_CHECK:
                files.update(ldir.glob(f"{layout}*.svg"))
            originals = []
            for old in sorted(files):
                if old.stem.partition(".")[0] != layout or not is_layout_file(old.name):
                    continue
                data = p.optional_artwork(old)
                if not data or not data.strip():
                    raise LogoError(f"原稿 {rel(old)} 缺失或为空")
                originals.append(decode_utf8(data, old))
            if not originals:
                break
            record = release_md_text(base)
            if not record.strip():
                raise LogoError(f"缺少 {rel(base / 'release.md')} 的标语登记")
            yield release_slogan(record), originals
            source = load_release_meta(base).get("based_on", "")

    try:
        return slogan_problems(slogan, text, rel(svg), layout, brand=brand, sources=sources())
    except LogoError as e:
        return [f"{rel(svg)}: 无法核对原稿数字，{e}"]


def load_release_meta(rdir: Path) -> dict:
    """解析 release.md 头部字段，兼容 “- **基于**: A-v001” 与 “- based_on: A-v001” 两种写法。"""
    meta = {}
    for line in release_md_text(rdir).splitlines():
        m = re.match(r"^-\s+\**\s*([^*:：]+?)\s*\**\s*[:：]\s*(.*)$", line)
        if m and m.group(1) in RELEASE_META_KEYS:
            meta.setdefault(RELEASE_META_KEYS[m.group(1)], m.group(2).strip().strip("`"))
    return meta


# ---------------------------------------------------------------------------
# 命令：check
# ---------------------------------------------------------------------------
def check_color_value(val: str, palette: set[str], where: str, errors: list[str]) -> None:
    v = paint_color(val)
    if not v and val.strip():
        return
    if v == "none":
        return
    if HEX6_RE.match(v.upper()):
        if v.upper() not in palette:
            errors.append(f"{where}: 颜色 {v} 未在项目色板中登记")
        return
    errors.append(f"{where}: 颜色 “{v}” 不合规（只允许色板中的 6 位十六进制、none 或 url(#…)）")


def is_system_config(path: Path) -> bool:
    """系统提交检查要按暂存区读取的系统文件：config/ 下的配置与 assets/fonts/ 下的登记、授权文本。"""
    p = path.resolve()
    return p.is_relative_to(CONFIG.resolve()) or p.is_relative_to(FONTS_DIR.resolve())


def system_staged_bytes(path: Path) -> bytes | None:
    """系统仓库暂存区中的文件内容；不在暂存区时返回 None。"""
    r = git("show", f":{path.resolve().relative_to(ROOT.resolve()).as_posix()}", check=False)
    return r.stdout if r.returncode == 0 else None


def system_text(path: Path) -> str | None:
    """读取系统文件：系统提交检查时取暂存区，否则取工作区；不存在时返回 None。"""
    if STAGED_SYSTEM and is_system_config(path):
        raw = system_staged_bytes(path)
        return decode_utf8(raw, path) if raw is not None else None
    return read_utf8(path) if path.exists() else None


def head_bytes(path: Path) -> bytes | None:
    """选中设计仓库的上次提交内容，未提交过时返回 None。"""
    r = git("show", f"HEAD:{path.relative_to(PROJECTS).as_posix()}", check=False, repo="projects")
    return r.stdout if r.returncode == 0 else None


def staged_bytes(path: Path) -> bytes | None:
    """返回文件在 Git 暂存区中的内容；不在暂存区时返回 None。"""
    r = git("show", f":{path.resolve().relative_to(PROJECTS).as_posix()}", check=False, repo="projects")
    return r.stdout if r.returncode == 0 else None


def present(path: Path, staged: bool) -> bool:
    """文件是否在将要提交的内容中（staged，以暂存区为准）或工作区中。被引用、被要求的文件都按它判断。"""
    return path.relative_to(PROJECTS).as_posix() in staged_project_paths() if staged else path.is_file()


def staged_dir(d: Path) -> bool:
    """设计仓库中的目录是否有文件在暂存区（即属于将提交的内容）。"""
    prefix = d.relative_to(PROJECTS).as_posix() + "/"
    return any(path.startswith(prefix) for path in staged_project_paths())


ASSET_RELEASE_RE = re.compile(r"^- \*\*(?:依据的标志发布|标语登记于)\*\*[:：]\s*(r\d+)\s*$", re.M)
ASSET_BASE_RE = re.compile(r"^- \*\*基于\*\*[:：][ \t]*(v\d{3})[ \t]*\r?$", re.M)
ASSET_LAYOUT_RE = re.compile(r"^- \*\*基于\*\*[:：][ \t]*标志 (r\d+) 的 ([\w.-]+\.svg)(?:（|[ \t]*\r?$)", re.M)


def asset_release(text: str) -> str:
    """从派生稿的初始说明中读取依据，追加的评审不参与。"""
    hit = ASSET_RELEASE_RE.search(text.partition("\n## ")[0])
    return hit[1] if hit else ""


def asset_version_release(vdir: Path, read=None) -> str:
    """选定、校验和导出都按版本初建时登记的发布追溯。"""
    notes = vdir / "notes.md"
    if read is not None or STAGED_CHECK:
        data = (read or staged_bytes)(notes)
        return asset_release(decode_utf8(data, notes)) if data is not None else ""
    return asset_release(read_utf8(notes)) if notes.is_file() else ""


def asset_config(group: Path, kind: str, read=None, *, use: str | None = None) -> dict:
    """显式空串才表示未选定。缺字段、无效版本号和不可读的配置不能当成回退指令。"""
    path = group / f"{kind}.toml"
    if read is None:
        cfg = load_toml(path)
    else:
        data = read(path)
        if data is None:
            raise LogoError(f"缺少配置 {rel(path)}")
        try:
            cfg = tomllib.loads(decode_utf8(data, path))
        except tomllib.TOMLDecodeError as e:
            raise LogoError(f"{rel(path)} 格式错误：{e}") from e
    if use and isinstance(cfg.get(kind), dict):
        uses = cfg[kind].get("uses")
        if isinstance(uses, list) and use not in uses:
            return cfg  # 图标用途能明确排除时，不解析本次不使用的选定版本
    if not isinstance(cfg.get(kind), dict) or not isinstance(cfg.get("state"), dict):
        raise LogoError(f"{rel(path)} 缺少 [{kind}] 或 [state]")
    selected = cfg["state"].get("selected")
    if not isinstance(selected, str) or (selected and not re.fullmatch(r"v\d{3}", selected)):
        raise LogoError(f"{rel(path)} 的 selected 缺失或无效")
    return cfg


def selected_asset(group: Path, kind: str, cfg: dict, read=None, exists=None) -> Path | None:
    selected = cfg["state"]["selected"]
    if not selected:
        return None
    vdir = group / selected
    svg = vdir / f"{kind}.svg"
    if exists is not None and not exists(svg):
        raise LogoError(f"缺少选定稿 {rel(svg)}")
    if read is None:
        read = staged_bytes if STAGED_CHECK else lambda f: f.read_bytes() if f.is_file() else None
    data = read(svg)
    if data is None:
        raise LogoError(f"缺少选定稿 {rel(svg)}")
    check_svg_canvas(svg, data)
    return vdir


def checked_asset_release(vdir: Path, staged: bool = False, read=None) -> str:
    """沿初建时明确引用的较早版本逐级核对，返回选定稿自身的发布，跟进不改变原始依据。"""
    reader = read or (staged_bytes if staged else lambda f: f.read_bytes() if f.is_file() else None)

    @functools.lru_cache(maxsize=4)  # 上一步核对过的基稿说明，下一步按同一份字节继续追溯
    def load(path: Path) -> bytes | None:
        if staged and not present(path, True):
            return None
        try:
            return reader(path)
        except OSError as e:
            raise LogoError(f"{rel(path)}: 无法读取制作依据（{e.strerror}）") from e

    source = vdir
    while True:
        notes = source / "notes.md"
        data = load(notes)
        if data is None:
            raise LogoError(f"{rel(notes)}: 缺少版本说明" + ("或未暂存" if staged else ""))
        text = decode_utf8(data, notes)
        problems = asset_source_issues(notes, text, staged, exists=lambda f: load(f) is not None)
        if problems:
            raise LogoError(f"{rel(notes)}: {'、'.join(problems)}")
        if source == vdir:
            release = asset_release(text)
        base = ASSET_BASE_RE.search(text.partition("\n## ")[0])
        if not base:
            return release
        source = vdir.parent / base[1]  # asset_source_issues 已检查编号严格递减


def decision_content_issue(decision: Path, staged: bool) -> str:
    """新引用也须复核历史决策的正文，允许只追加补齐原来的空文件。"""
    if not present(decision, staged):
        return f"引用的决策记录不存在 decisions/{decision.name}" + ("（或未暂存）" if staged else "")
    try:
        text = decode_utf8(staged_bytes(decision) or b"", decision) if staged else read_utf8(decision)
    except LogoError as e:
        return str(e)
    problems = document_issues(decision.relative_to(PROJECTS).as_posix(), text)
    return f"{rel(decision)}: 决策记录未填完（{problems[0]}）" if problems else ""


def check_selection_record(p: Project, md: Path, state: dict, errors: list[str],
                           staged: bool) -> list[tuple[str, str, str]]:
    """核对派生稿状态与追加的决策，返回本次的 (操作、选定版本或切换目的地、决策文件)。"""
    data = staged_bytes(md) if staged else md.read_bytes() if md.exists() else None
    if data is None:
        return []  # 缺失的说明文件由各模块报告
    try:
        text = decode_utf8(data, md)
    except LogoError as e:
        errors.append(str(e))
        return []
    for ref in DECISION_REF_RE.findall(text):
        if not present(p.dir / "decisions" / ref, staged):
            errors.append(f"{rel(md)}: 引用的决策记录不存在 decisions/{ref}" + ("（或未暂存）" if staged else ""))

    try:
        old = tomllib.loads((head_bytes(md.with_suffix(".toml")) or b"").decode("utf-8")).get("state", {})
    except (UnicodeDecodeError, tomllib.TOMLDecodeError):
        old = {}  # 允许修复旧的无效配置
    if not isinstance(old, dict):
        old = {}
    selected = state.get("selected", "")
    prior = head_bytes(md) or b""
    if not data.startswith(prior):
        return []  # 改写历史由 check_immutability 拦截
    # 同一次提交可以选定多次，最后一次操作决定最终状态。跟进意见和普通评审不能替代选定记录。
    added = data[len(prior):].decode("utf-8")
    current = old.get("selected", "")
    release = old.get("release") or asset_release(text)
    pending = old.get("pending", "")
    changes = []
    lines = added.splitlines()
    for i, line in enumerate(lines):
        detail = lines[i + 1] if i + 1 < len(lines) else ""
        follow = re.fullmatch(r"### \d{4}-\d{2}-\d{2} (标志|标语) (r\d+) → (r\d+)：(跟进|不跟进)", line)
        if follow:
            subject, source, target, result = follow.groups()
            if subject != ("标语" if md.stem == "tagline" else "标志") or release != source:
                errors.append(f"{rel(md)}: 跟进记录的来源与此前依据的发布 {release} 不一致")
            for rid in (source, target):
                if not present(p.dir / "releases" / rid / "release.md", staged):
                    errors.append(f"{rel(md)}: 跟进的发布 {rid} 不存在或未暂存")
            if not re.fullmatch(r"- \*\*用户意见\*\*[:：]\s*\S.*", detail):
                errors.append(f"{rel(md)}: 跟进 {target} 须记录用户意见")
            release = target
            pending = target if result == "跟进" else ""
            continue
        event = re.fullmatch(r"### \d{4}-\d{2}-\d{2} (取消选定|选定) (v\d{3})(?:，改用 (.+)|，改用发布版式)?", line)
        if not event:
            continue
        action, version, destination = event.groups()
        if not detail.startswith("- **决策**") or not (ref := DECISION_REF_RE.search(detail)):
            errors.append(f"{rel(md)}: “{action} {version}”须引用决策记录")
        else:
            changes.append((action, destination or version, ref[1]))
            decision = p.dir / "decisions" / ref[1]
            if present(decision, staged) and (issue := decision_content_issue(decision, staged)):
                errors.append(f"{rel(md)}: {issue}")
        if action == "取消选定" and current != version:
            errors.append(f"{rel(md)}: 取消选定的 {version} 与原选定版本 {current or '无'} 不一致")
        if action == "选定":
            vdir = md.parent / version
            notes = vdir / "notes.md"
            if not present(vdir / f"{md.stem}.svg", staged) or not present(notes, staged):
                errors.append(f"{rel(md)}: 选定 {version} 的图稿或说明不存在或未暂存")
            else:
                try:
                    based = checked_asset_release(vdir, staged)
                    if pending and based == pending:
                        pending = ""
                except LogoError as e:
                    errors.append(str(e))
        current = version if action == "选定" else ""
    if release != state.get("release", "") or pending != state.get("pending", ""):
        errors.append(f"{rel(md)}: 跟进记录与配置中的发布或待跟进状态不一致，请一起核对配置、用户意见和选定记录")
    if current != selected:
        action = f"选定 {selected}" if selected else f"取消选定 {current}"
        errors.append(f"{rel(md)}: 缺少与配置相符的“{action}”记录和决策引用，请一起核对说明、配置和决策文件"
                      + ("的暂存内容" if staged else ""))
    elif not staged and selected and not changes and re.fullmatch(r"v\d{3}", selected):
        try:
            checked_asset_release(md.parent / selected)
        except LogoError as e:
            errors.append(str(e))
    return changes


ANIMATION_TAGS = ("animate", "animateTransform", "animateMotion", "animateColor", "set", "discard")


def check_svg(path: Path, palette: set[str], errors: list[str], warnings: list[str],
              staged: bool = False, animated: bool = False, *, data: bytes | None = None) -> None:
    """检查 SVG 规范。staged=True 时检查暂存区，否则可传入本次生成实际读取的原稿字节。
    animated=True 用于动态标志母版：允许动画元素（是否在支持的子集内由 motions 模块检查）；静态 SVG 不允许任何动画。"""
    r = rel(path)
    if staged:
        data = staged_bytes(path)
    if staged and data is None:
        errors.append(f"{r}: 没有暂存，不在这次提交中")
        return
    try:
        root = ET.fromstring(data) if data is not None else ET.parse(path).getroot()
    except (ET.ParseError, LookupError, ValueError) as e:
        errors.append(f"{r}: XML 解析失败：{e}")
        return
    try:
        validate_svg_canvas(root, r)
    except LogoError as e:
        errors.append(str(e))
    errors.extend(svg_reference_errors(root, r))
    for el in root.iter():
        tag = el.tag.split("}")[-1]
        if tag in FORBIDDEN_TAGS:
            errors.append(f"{r}: <{tag}> {scope_hint(FORBIDDEN_TAGS[tag])}")
        if not animated and (tag in ANIMATION_TAGS or (tag == "style" and animated_style("".join(el.itertext())))
                             or animated_style(el.get("style", ""))):
            errors.append(f"{r}: <{tag}> 静态 SVG 不能含动画；动态标志请用 {cli_prefix()} motion 单独管理")
        for attr, val in el.attrib.items():
            name = attr.split("}")[-1]
            if name.lower().startswith("on"):
                errors.append(f"{r}: <{tag} {name}> 禁止事件属性（等同脚本）")
            elif (external_css(val) if name == "style" else EXTERNAL_CSS_RE.search(val)):
                errors.append(f"{r}: <{tag} {name}> 禁止引用外部资源")
            elif name == "href" and not val.startswith("#"):
                errors.append(f"{r}: 禁止外部引用 {val}")
            elif not (tag in ANIMATION_TAGS and name == "fill"):  # 动画的 fill 是 freeze/remove
                for prop, v in attribute_colors(name, val):
                    check_color_value(v, palette, f"{r} <{tag} {prop}>", errors)
        if tag == "style" and el.text:
            if external_css(el.text):
                errors.append(f"{r}: <style> 禁止 @import 或引用外部资源")
            for prop, v in style_colors(el.text):
                check_color_value(v, palette, f"{r} <style {prop}>", errors)


def layout_palette(p: Project, f: Path, palette: set[str]) -> set[str]:
    """版式允许的颜色：色板；手工配色文件 name.mode.svg 另可使用该模式的映射色与黑白（单色/反白版本来就是黑白）。"""
    m = re.fullmatch(r"(.+)\.([a-z]+)", f.stem)
    if not m or m.group(2) == "color":
        return palette
    try:
        return palette | set(p.mode_map(m.group(2)).values()) | {"#000000", "#FFFFFF"}
    except LogoError:
        return palette  # 未知配色模式，由覆盖文件检查报错


def legacy_config(cfg: dict) -> list[str]:
    """project.toml 中已被取代的旧写法及迁移建议（旧写法仍兼容，只提醒）。"""
    out = []
    if "layouts" in cfg:
        out.append("[layouts] 已不起作用，可删除（生成时以发布中实际存在的版式为准）")
    ex = cfg.get("export", {})
    if "profiles" in ex:
        if "targets" in ex:
            out.append("[export] profiles 已被 targets 取代，可删除")
        else:
            names = [LEGACY_PROFILE_TARGETS[x] for x in ex["profiles"] if x in LEGACY_PROFILE_TARGETS]
            out.append("[export] profiles 改为 targets = [" + ", ".join(
                f'"{n}"' for n in TARGET_NAMES if n in names) + "]")
    for old, new in (("android_background", "app_background"), ("android_foreground_mode", "icon_mode")):
        if old in ex:
            out.append(f"[export] {old} 改名为 {new}" + ("（新名已存在，旧名可删除）" if new in ex else ""))
    return out


def release_doc_warnings(p: Project, rid: str, committed: set[str], guide_text: str | None = None) -> list[str]:
    """已提交的发布文档（只追加，不能改写）是否可交付、可追溯。尚未提交的由 check_new_docs 检查，这里跳过。

    - guide.md 留有模板占位：export 会拒绝，追加也补不上，只能新建发布；
    - release.md 没有引用决策记录：追溯链缺“决策依据”，可补写决策后在末尾追加引用。
    """
    out = []
    rdir = p.release_dir(rid)
    base = f"{p.slug}/releases/{rid}"
    guide = rdir / "guide.md"
    if f"{base}/guide.md" in committed and present(guide, STAGED_CHECK):
        if guide_text is None:
            guide_text = decode_utf8(staged_bytes(guide) or b"", guide) if STAGED_CHECK else read_utf8(guide)
        holes = document_issues(f"{base}/guide.md", guide_text)
        if holes:
            out.append(f"{rel(guide)}: 发布 {rid} 无法导出，guide.md 已提交但还有 {len(holes)} 处未填写（{holes[0]}）。"
                       f"请 {cli_prefix()} release {p.slug} --from {rid} 新建发布，并在提交前填完 guide.md")
    rmd = rdir / "release.md"
    if f"{base}/release.md" in committed and present(rmd, STAGED_CHECK):
        refs = DECISION_REF_RE.findall(release_md_text(rdir))
        if not refs:
            out.append(f"{rel(rmd)}: 发布 {rid} 没有引用决策记录，追溯链缺少“决策依据”；"
                       f"可用 {cli_prefix()} decision {p.slug} <短名> 补写决策，再在 release.md 末尾追加引用 decisions/NNN-*.md")
        for ref in refs:
            decision = p.dir / "decisions" / ref
            if not present(decision, STAGED_CHECK):
                out.append(f"{rel(rmd)}: 引用的决策记录不存在 decisions/{ref}")
            else:
                text = decode_utf8(staged_bytes(decision) or b"", decision) if STAGED_CHECK else read_utf8(decision)
                if problems := document_issues(f"{p.slug}/decisions/{ref}", text):
                    out.append(f"{rel(decision)}: 发布 {rid} 的决策记录未填完（{problems[0]}）")
    return out


def check_concepts(p: Project, staged: bool, errors: list[str]) -> None:
    """不依赖方向是否引用过概念图。分开暂存时只读取 Git 中的说明和图片。"""
    folder = p.dir / "concepts"
    if staged:
        prefix = f"{p.slug}/concepts/"
        files = [PROJECTS / f for f in staged_project_paths() if f.startswith(prefix)]
    else:
        files = [f for f in folder.glob("*") if f.is_file()]
    errors.extend(image_pair_errors(files, staged))
    paths = set(files)
    for image in sorted(paths):
        record = image.with_suffix(".md")
        if image.suffix.lower() not in CONCEPT_SUFFIXES or record not in paths:
            continue
        data = staged_bytes(record) if staged else record.read_bytes()
        # 只认最初登记的字段，提示词和后续评审记录中也可能出现同名字段。
        header = re.split(r"(?m)^##\s", decode_utf8(data or b"", record), maxsplit=1)[0]
        names = re.findall(r"(?m)^- \*\*图片\*\*[:：](.*)$", header)
        digests = re.findall(r"(?mi)^- \*\*SHA256\*\*[:：](.*)$", header)
        if len(names) != 1 or names[0].strip() not in {image.name, f"`{image.name}`"}:
            errors.append(f"{rel(record)}: 登记的图片文件名与 {image.name} 不符")
        if staged:
            raw = staged_bytes(image)
            actual = hashlib.sha256(raw).hexdigest() if raw is not None else None
        else:
            actual = sha256_file(image)
        if len(digests) != 1 or digests[0].strip().lower() != actual:
            errors.append(f"{rel(image)}: 概念图内容与登记的 SHA256 不符，请核对原件和说明")


def check_project(p: Project, errors: list[str], warnings: list[str], staged: bool = False) -> None:
    try:
        cfg = p.cfg
    except LogoError as e:
        errors.append(str(e))
        return
    r = rel(p.toml_path)
    # 提交检查以暂存区为准：工作区里有、却没暂存的文件不会进入提交，不能拿来充数
    indexed = staged_project_paths() if staged else set()

    def present(f: Path) -> bool:
        return f.relative_to(PROJECTS).as_posix() in indexed if staged else f.exists()

    def included(d: Path) -> bool:
        """目录是否属于将提交的内容（暂存区里有它的文件）；手动检查时总是检查。"""
        prefix = d.relative_to(PROJECTS).as_posix() + "/"
        return not staged or any(x.startswith(prefix) for x in indexed)

    if not present(p.dir / "brief.md"):
        errors.append(f"{rel(p.dir / 'brief.md')}: 项目简报不存在" + ("或未暂存" if staged else ""))
    check_concepts(p, staged, errors)
    for sect in ("project", "state", "palette"):
        if sect not in cfg:
            errors.append(f"{r}: 缺少 [{sect}]")
    pal = cfg.get("palette", {})
    for k, v in pal.items():
        if not HEX6_RE.match(str(v).upper()):
            errors.append(f"{r}: 色板 {k} = {v!r} 不是 6 位十六进制")
    vals = [str(v).upper() for v in pal.values()]
    if len(vals) != len(set(vals)):
        warnings.append(f"{r}: 色板中存在重复色值，配色模式映射可能产生歧义")
    if (legacy := legacy_config(cfg)):
        warnings.append(f"{r}: 使用了旧写法（仍兼容）：{'；'.join(legacy)}")
    st = cfg.get("state", {})
    stage = st.get("stage")
    if stage not in STAGES:
        errors.append(f"{r}: stage 必须是 {', '.join(STAGES)} 之一")
    valid = set()
    for key, fn in (("selected_direction", p.direction), ("selected_version", p.version_dir),
                    ("current_release", p.release_dir)):
        if st.get(key):
            try:
                if not included(fn(st[key])):
                    raise LogoError(f"{st[key]} 没有暂存，不在这次提交中")
                valid.add(key)
            except LogoError as e:
                errors.append(f"{r}: {key} 无效：{e}")

    # 状态之间必须互相一致（R5：唯一事实来源不能自相矛盾）
    sel_dir, sel_ver, cur_rel = st.get("selected_direction"), st.get("selected_version"), st.get("current_release")
    if {"selected_direction", "selected_version"} <= valid and sel_ver.split("-")[0] != sel_dir:
        errors.append(f"{r}: selected_version {sel_ver} 不属于 selected_direction {sel_dir}")
    if stage in ("releasing", "delivered") and not cur_rel:
        errors.append(f"{r}: 阶段为 {stage}，但没有 current_release")

    font_ids = {f.get("id") for f in load_fonts()}
    declared = cfg.get("fonts", {}).get("used", [])
    for fid in declared:
        if fid not in font_ids:
            errors.append(f"{r}: 使用了未登记的字体 {fid}")
    actual = p.svg_fonts(staged)
    for fid, files in sorted(actual.items()):
        if fid not in font_ids:
            errors.append(f"{files[0]}: 转曲所用字体 {fid} 未在 fonts.toml 登记")
        elif fid not in declared:
            errors.append(f"{r}: SVG 中用字体 {fid} 转曲（如 {files[0]}），但 [fonts] used 未声明")
    for fid in declared:
        if fid in font_ids and fid not in actual:
            warnings.append(f"{r}: [fonts] used 声明了 {fid}，但没有 SVG 用它转曲（依据 outline 生成的注释判断）")
    palette = set(vals)
    for d in p.directions():
        if not included(d):  # 整个方向都没暂存：不在这次提交中
            continue
        if not re.fullmatch(r"[A-Z]-[a-z0-9-]+", d.name):
            errors.append(f"{rel(d)}: 方向目录应命名为 A-name")
        if not present(d / "direction.md"):
            errors.append(f"{rel(d)}: 缺少 direction.md" + ("（未暂存）" if staged else ""))
        for v in p.versions_in(d):
            if not included(v):
                continue
            for need in ("logo.svg", "notes.md"):
                if not present(v / need):
                    errors.append(f"{rel(v)}: 缺少 {need}" + ("（未暂存）" if staged else ""))
            if present(v / "logo.svg"):
                check_svg(v / "logo.svg", palette, errors, warnings, staged)

    modes = cfg.get("color_modes", {}).get("modes", ["color"])
    release_versions: dict[str, str] = {}
    committed = projects_paths("ls-tree", "-r", "--name-only", "-z", "HEAD")  # 已提交（冻结/只追加生效）的文件
    # 暂存后即使删除工作树中的目录，仍按将提交的路径检查。旧号只读兼容，无须更改历史。
    ids = release_ids(p, indexed) if staged else {rd.name for rd in p.releases()}
    for rid in sorted(ids - release_ids(p, committed)):
        if not re.fullmatch(r"r[1-9][0-9]*", rid):
            (errors if staged else warnings).append(
                f"{p.slug}/releases/{rid}: 新发布号须为小写 r 加无前导零的正整数，例如 r1")
    for rid in sorted(ids, key=lambda r: (int(r[1:]), r)):
        rd = p.dir / "releases" / rid
        if not staged and not STAGED_SYSTEM and (issue := dist_guide_issue(p, rid)):
            warnings.append(f"{p.slug}/{issue}。交付前请核对并按需重新导出，例如 {cli_prefix()} export {p.slug} svg --release {rid}")
        for name in ("release.md", "guide.md"):
            if not present(rd / name):
                base = f"{p.slug}/releases/{rid}"
                if name == "guide.md" and f"{base}/release.md" in committed and f"{base}/guide.md" not in committed:
                    warnings.append(f"{rel(rd)}: 旧发布缺少 guide.md，补齐前不能导出该发布")
                else:
                    errors.append(f"{rel(rd)}: 缺少 {name}" + ("（未暂存）" if staged else ""))
        try:
            release_versions[rd.name] = p.release_root_version(rd.name)
        except LogoError as e:
            errors.append(f"{rel(rd)}: 无法追溯到这次发布所依据的设计稿，原因是 {e}")
        ldir = rd / "layouts"
        if not present(ldir / "primary.svg"):
            errors.append(f"{rel(ldir)}: 缺少主版 primary.svg（发布唯一必需的版式）" + ("（未暂存）" if staged else ""))
        unknown: dict[str, list[str]] = {"frozen": [], "new": [], "staged": []}
        for f in sorted(ldir.glob("*.svg")) if ldir.exists() else []:
            if not present(f):  # 未暂存的文件不会提交
                continue
            check_svg(f, layout_palette(p, f, palette), errors, warnings, staged)
            if f.stem in MANUAL_LAYOUTS and f.relative_to(PROJECTS).as_posix() not in committed:
                msg = (f"{rel(f)}: 新发布不再接受 {f.name}；App 图标与头像请用 {cli_prefix()} icon new {p.slug} … 单独设计"
                       "（已提交的旧文件照常使用）")
                (errors if staged else warnings).append(msg)
                continue
            if not is_layout_file(f.name):
                path = f.relative_to(PROJECTS).as_posix()
                kind = "frozen" if path in committed else "new" if not staged else "staged" if path in indexed else ""
                if kind:
                    unknown[kind].append(f.name)
                continue
            m = re.fullmatch(r"(.+)\.([a-z]+)", f.stem)  # 手工配色覆盖文件 name.mode.svg
            if m:
                base, mode = m.groups()
                if not present(ldir / f"{base}.svg"):
                    errors.append(f"{rel(f)}: 覆盖文件没有对应的基础版式 {base}.svg")
                if mode == "color" or mode not in modes:
                    errors.append(f"{rel(f)}: 覆盖文件的配色 {mode} 不在 [color_modes] modes 中（color 不可覆盖）")
            new = f.relative_to(PROJECTS).as_posix() not in committed
            for msg in layout_slogan_problems(f):
                (errors if staged and new else warnings).append(msg)  # 新标语版式提交时必须与登记的标语一致
        if rd.name == cur_rel:  # 标语纯文字规范：只对当前发布提醒，冻结的旧发布不报
            rmd = rd / "release.md"
            text = (decode_utf8(staged_bytes(rmd) or b"", rmd) if staged else
                    (read_utf8(rmd) if rmd.exists() else ""))
            warnings.extend(slogan_style_warnings(release_slogan(text), rel(rmd)))
            warnings.extend(subslogan_warnings(text, rel(rmd)))
            import taglines  # 延迟导入：taglines.py 依赖本模块
            try:
                warnings.extend(taglines.case_warnings(p, ldir, staged_bytes if staged else None))
            except LogoError:
                pass  # 标语图本身的问题由 check_taglines 报告
        hint = f"不是系统认识的版式（{LAYOUT_NAMES_HINT}），生成时会被忽略"
        if unknown["frozen"] and rd.name == cur_rel:  # 已冻结无法删除；只对当前发布提醒
            warnings.append(f"{rel(ldir)}: {', '.join(unknown['frozen'])} {hint}；"
                            f"已冻结，{cli_prefix()} release {p.slug} --from {rd.name} 不会继承")
        if unknown["new"]:
            warnings.append(f"{rel(ldir)}: {', '.join(unknown['new'])} {hint}；提交时会被拦截，请改名或删除（封面请用 {cli_prefix()} cover）")
        if unknown["staged"]:
            errors.append(f"{rel(ldir)}: {', '.join(unknown['staged'])} {hint}；请改名或删除（封面请用 {cli_prefix()} cover）")

    if cur_rel in release_versions:
        root = release_versions[cur_rel]
        if sel_ver and sel_ver != root:
            used = [rid for rid, version in release_versions.items() if version == sel_ver]
            if used:
                warnings.append(f"{r}: 选定版本 {sel_ver} 曾用于 {'、'.join(used)}。"
                                f"当前发布 {cur_rel} 基于 {root}，请核对选定版本和当前发布。")
            else:
                warnings.append(f"{r}: 选定版本 {sel_ver} 尚未发布（当前发布 {cur_rel} 基于 {root}）。"
                                f"确认定稿后运行 {cli_prefix()} release {p.slug} --from {sel_ver}")
        ldir = p.release_dir(cur_rel) / "layouts"
        try:
            if (ldir / "primary.svg").exists():
                warnings.extend(target_warnings(p, ldir))
        except LogoError as e:
            warnings.append(f"{rel(ldir)}: 无法完成版式检查：{e}")
        warnings.extend(release_doc_warnings(p, cur_rel, committed))

    check_latest(p, cur_rel if cur_rel in release_versions else None, errors, staged, indexed, committed)
    import cards  # 延迟导入：cards.py 依赖本模块
    cards.check_cards(p, errors, warnings, staged)

    if sel_ver and "selected_version" in valid and (cur_rel not in release_versions
                                                    or release_versions[cur_rel] != sel_ver):
        svg = p.version_dir(sel_ver) / "logo.svg"
        try:
            w = structure_warning(f"{rel(svg)}（选定版本 {sel_ver}）", lambda m: recolor_svg(svg, p.mode_map(m)),
                                  modes, f"可{STRUCTURE_PALETTE_HINT}")
            if w:
                warnings.append(w)
        except LogoError as e:
            warnings.append(f"{rel(svg)}: 无法完成单色结构检查：{e}")

    import covers  # 延迟导入：covers.py 依赖本模块
    covers.check_covers(p, errors, warnings, staged)
    import icons  # 延迟导入：icons.py 依赖本模块
    icons.check_icons(p, errors, warnings, staged)
    import motions  # 延迟导入：motions.py 依赖本模块
    motions.check_motions(p, errors, warnings, staged)
    import taglines  # 延迟导入：taglines.py 依赖本模块
    taglines.check_taglines(p, errors, warnings, staged)
    import importer  # 延迟导入：importer.py 依赖本模块
    importer.terms_warnings(p, warnings)

    if (p.dir / "final").exists():
        warnings.append(f"{rel(p.dir / 'final')}: 交付物已改为按需生成到 dist/（不提交），旧的 final/ 可以删除")


def check_latest(p: "Project", cur_rel: str | None, errors: list[str], staged: bool,
                 indexed: set[str], committed: set[str]) -> None:
    """latest/ 存在时必须与当前发布逐字节一致（由 ./logo latest 生成），提交时以暂存区为准。"""
    d = p.dir / "latest"
    prefix = d.relative_to(PROJECTS).as_posix() + "/"
    if staged:
        names = {x[len(prefix):] for x in indexed if x.startswith(prefix)}
        read = staged_bytes
    else:
        names = {f.name for f in d.iterdir() if f.is_file()} if d.is_dir() else set()
        read = lambda f: f.read_bytes() if f.exists() else None
    if not names:
        if any(x.startswith(prefix) for x in committed):
            errors.append(f"{rel(d)}: 已提交的固定地址全部缺失，请核对外部引用，运行 {cli_prefix()} latest {p.slug} 恢复")
        return
    fix = f"运行 {cli_prefix()} latest {p.slug} 更新后与发布一起提交"
    if not cur_rel:
        errors.append(f"{rel(d)}: 项目还没有当前发布，latest/ 无从对应；删除 latest/ 或先发布")
        return
    try:
        expected = latest_files(p, p.release_dir(cur_rel) / "layouts", read)
    except LogoError as e:
        errors.append(f"{rel(d)}: 无法核对 latest/：{e}")
        return
    missing = sorted(set(expected) - names)
    extra = sorted(names - set(expected))
    stale = sorted(n for n in set(expected) & names if read(d / n) != expected[n])
    import cards  # 延迟导入：cards.py 依赖本模块
    if any(cards.is_card(p.slug, n) for n in missing + extra + stale):
        fix += f"（展示卡来自设为首页头图的封面，{cli_prefix()} cover select --readme 选定，设计稿改了要重新生成）"
    if missing or extra or stale:
        parts = ([f"缺少 {', '.join(missing)}"] if missing else []) + \
                ([f"多余 {', '.join(extra)}"] if extra else []) + \
                ([f"内容与发布不一致 {', '.join(stale)}"] if stale else [])
        errors.append(f"{rel(d)}: 与当前发布 {cur_rel}（含选定的应用图标、动态标志、标语图与展示卡）不一致（{'；'.join(parts)}）；{fix}")


def license_review_path(entry: dict) -> Path:
    return FONTS_DIR / Path(entry["file"]).parent / LICENSE_REVIEW_NAME


def license_review_errors(entry: dict) -> list[str]:
    """非开源字体的授权复核：文件存在、模板填完、两项“允许”均为“是”。"""
    f = license_review_path(entry)
    for path in (f, TEMPLATES / "font-license-review.md"):
        if path.resolve() != path:
            return [f"{rel(path)}: 授权复核不跟随符号链接"]
    text = system_text(f)
    if text is None:
        return [f"非开源字体须有授权复核 {rel(f)}（./logo fonts review {entry.get('id')} 创建）"]
    lines = {ln.strip() for ln in text.splitlines()}
    holes = [ph for ph in template_placeholders("font-license-review.md") if ph in lines]
    if holes:
        return [f"{rel(f)} 还有 {len(holes)} 处模板占位未填写（如“{holes[0]}”）"]
    out = []
    for label in LICENSE_REVIEW_REQUIRED:
        m = re.search(rf"^\s*-\s*\*\*{re.escape(label)}\*\*\s*[:：]\s*(\S*)", text, re.M)
        if not m or not m.group(1).startswith("是"):
            out.append(f"{rel(f)}：“{label}”须为“是”，否则不得使用该字体")
    return out


def check_fonts(errors: list[str], warnings: list[str]) -> None:
    """检查字体登记表（使用情况由各项目的 [fonts] used 与 SVG 内容推导，不在此登记）。"""
    if not STAGED_SYSTEM and not FONTS_TOML.is_file():
        errors.append(f"系统字体登记缺失：{rel(FONTS_TOML)}")
        return
    try:
        fonts = load_fonts()
    except LogoError as e:
        errors.append(str(e))
        return
    seen = set()
    for f in fonts:
        fid = f.get("id", "?")
        where = f"fonts.toml [{fid}]"
        if any(not isinstance(f.get(k, ""), str) or
               not (FONTS_DIR / f.get(k, "")).resolve().is_relative_to(FONTS_DIR)
               for k in ("file", "license_file")):
            errors.append(f"{where}: 字体和授权文件须位于 assets/fonts/ 内")
            continue
        if fid in seen:
            errors.append(f"{where}: id 重复")
        seen.add(fid)
        for key in ("id", "family", "weight", "file", "license", "license_file", "tier",
                    "official_url", "download_url", "sha256", "retrieved_on"):
            if not f.get(key):
                errors.append(f"{where}: 缺少字段 {key}")
        if f.get("tier") not in ("open-source", "free-commercial"):
            errors.append(f"{where}: tier 必须是 open-source 或 free-commercial")
        if f.get("tier") == "free-commercial" and f.get("file"):
            errors.extend(f"{where}: {e}" for e in license_review_errors(f))
        if f.get("file"):
            fp = FONTS_DIR / f["file"]
            if not fp.exists():
                warnings.append(f"{where}: 字体文件未下载，运行 ./logo fonts fetch {fid}")
            elif f.get("sha256") and sha256_file(fp) != f["sha256"]:
                errors.append(f"{where}: sha256 与文件不符")
        if f.get("license_file") and system_text(FONTS_DIR / f["license_file"]) is None:
            errors.append(f"{where}: 授权文件不存在")


def spec_warnings(name: str, item: dict) -> list[str]:
    """单个规格条目的依据检查：official 须有官方来源，common/generic 须写明依据；均按年复核。"""
    if item.get("generic"):
        return []  # 通用比例，不对应具体平台
    out = []
    limit = dt.date.today() - dt.timedelta(days=365)
    basis = item.get("basis", "official")
    if basis not in ("official", "common", "generic"):
        out.append(f"导出规格 {name} 的 basis 只能是 official、common 或 generic")
    v = item.get("verified_on", "")
    if basis != "official":
        if not item.get("verify_note"):
            out.append(f"导出规格 {name} 采用{'通用' if basis == 'common' else '泛用'}规格，须在 verify_note 中写明依据")
        if not v:
            out.append(f"导出规格 {name} 缺少复核日期 verified_on")
        elif dt.date.fromisoformat(v) < limit:
            out.append(f"导出规格 {name} 的通用规格超过 12 个月未复核，建议检查平台是否已公布官方规格")
        return out
    if not v:
        note = item.get("verify_note")
        out.append(f"导出规格 {name} 尚未按官方文档核实" + (f"（{note}）" if note else ""))
    elif dt.date.fromisoformat(v) < limit:
        out.append(f"导出规格 {name} 核实已超过 12 个月（{v}），建议复核")
    if not item.get("source"):
        out.append(f"导出规格 {name} 缺少官方规格来源链接 source")
    return out


def profile_warnings() -> list[str]:
    """Logo 目标（iOS / Android / 头像）的规格依据检查；封面平台由 covers.py 检查。"""
    t = load_targets()
    return [w for key in ("ios", "android", "avatar") for w in spec_warnings(key, t[key])]


@functools.lru_cache(maxsize=1)
def incoming_git_index() -> tuple[Path | None, str | None]:
    """记住启动目录的暂存区；git commit --only 的临时 index 必须留给原仓库。"""
    index = os.environ.get("GIT_INDEX_FILE")
    if not index:
        return None, None
    r = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True)
    if r.returncode:
        return None, None
    return Path(r.stdout.strip()).resolve(), str(Path(index).resolve())


def git_env(path: Path) -> dict[str, str]:
    """-C 不覆盖 GIT_DIR 等变量；跨仓库调用须移除定位信息，按归属保留临时 index。"""
    env = os.environ.copy()
    for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE", "GIT_PREFIX",
                "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_SHALLOW_FILE",
                "GIT_GRAFT_FILE", "GIT_IMPLICIT_WORK_TREE", "GIT_CONFIG", "GIT_CONFIG_PARAMETERS",
                "GIT_CONFIG_COUNT", "GIT_NO_REPLACE_OBJECTS", "GIT_REPLACE_REF_BASE"):
        env.pop(key, None)
    for key in list(env):
        if key.startswith(("GIT_CONFIG_KEY_", "GIT_CONFIG_VALUE_")):
            env.pop(key)
    origin, index = incoming_git_index()
    if origin == path.resolve() and index:
        env["GIT_INDEX_FILE"] = index
    return env


def git(*args: str, check: bool = True, repo: str = "system") -> subprocess.CompletedProcess:
    """在系统仓库或当前所选设计仓库中执行 git。"""
    if repo == "projects" and not projects_repo_ready():
        raise LogoError(missing_repo_hint())
    path = PROJECTS if repo == "projects" else ROOT
    return subprocess.run(["git", "-C", str(path), *args], capture_output=True, check=check, env=git_env(path))


def projects_repo_ready() -> bool:
    # 选择仓库和 setup 时已验证真实 Git 根；每次 Git 调用只检测标记，避免重复启动 Git。
    marker = PROJECTS / ".git"
    return marker.exists() and not marker.is_symlink()


def other_ready_repos() -> list[str]:
    """除当前仓库外，已登记且已初始化的设计仓库；登记表损坏时为空（由 repo 命令报告）。"""
    import repositories
    try:
        entries = repositories.paths()
    except LogoError:
        return []
    return [name for name, path in entries.items() if name != REPOSITORY_ID and repositories.git_root(path)]


def missing_repo_hint() -> str:
    """当前设计仓库还没有初始化时的处理办法：已有别的仓库就切换过去（默认仓库可以不用），否则先 setup。"""
    others = other_ready_repos()
    if others:
        return (f"设计仓库 {REPOSITORY_ID}（{rel(PROJECTS)}/）不存在或尚未初始化；用 ./logo repo use {others[0]} 切换本机默认"
                f"（已登记：{'、'.join(others)}），或用 --repo 指定；确实要重新创建时 ./logo --repo {REPOSITORY_ID} setup")
    return f"设计仓库 {rel(PROJECTS)}/ 尚未初始化，请先运行 {cli_prefix()} setup"


def changed_frozen_slogan(old: bytes, new: bytes) -> bool:
    """旧发布只能追加评审，追加不能改变实际登记的主、副标语。"""
    before, after = old.decode("utf-8", "replace"), new.decode("utf-8", "replace")
    return release_slogan(before) != release_slogan(after) or release_subslogan(before) != release_subslogan(after)


def check_immutability(staged: bool, errors: list[str]) -> None:
    """项目仓库中冻结文件与只追加文件的规则（与 HEAD 比较）。"""
    if git("rev-parse", "--verify", "HEAD", check=False, repo="projects").returncode != 0:
        return  # 尚无提交
    diff_args = ["diff", "--name-status", "--no-renames", "-z"] + (["--cached"] if staged else []) + ["HEAD"]
    raw = git(*diff_args, repo="projects").stdout.decode("utf-8")
    parts = [x for x in raw.split("\0") if x]
    changes = list(zip(parts[0::2], parts[1::2]))
    merging = None
    for status, path in changes:
        if status == "A":
            # 手动解决合并时，另一分支已有的品牌记录相对 HEAD 显示为新增。
            if not staged or not path.endswith(".md") or not any(pt.match(path) for pt in APPEND_ONLY_PATTERNS):
                continue
            if merging is None:
                merging = not git("rev-parse", "--verify", "-q", "MERGE_HEAD", check=False, repo="projects").returncode
            if not merging:
                continue
            source = git("show", f"MERGE_HEAD:{path}", check=False, repo="projects")
            if source.returncode:
                continue
        if any(pt.match(path) for pt in FROZEN_PATTERNS):
            action = "删除" if status == "D" else "修改"
            errors.append(f"{rel(PROJECTS)}/{path}: 已冻结的文件被{action}（请新建版本/发布，而不是改动已提交的内容）")
        elif any(pt.match(path) for pt in APPEND_ONLY_PATTERNS):
            if status == "D":
                errors.append(f"{rel(PROJECTS)}/{path}: 只追加文件不能删除")
                continue
            old = source.stdout if status == "A" else git("show", f"HEAD:{path}", repo="projects").stdout
            new = git("show", f":{path}", repo="projects").stdout if staged else (PROJECTS / path).read_bytes()
            if not new.startswith(old):
                errors.append(f"{rel(PROJECTS)}/{path}: 只允许在末尾追加内容，已有内容不能修改")
            elif path.endswith("/release.md"):
                if changed_frozen_slogan(old, new):
                    errors.append(f"{rel(PROJECTS)}/{path}: 主、副标语随发布冻结，不能通过追加评审修改，请新建发布")
                # 只核对本次新增的引用（含恰好在追加处补全的文件名），旧引用不阻断无关评审。
                start = len(old.decode("utf-8", "replace"))
                refs = {m[1] for m in DECISION_REF_RE.finditer(new.decode("utf-8", "replace")) if m.end() > start}
                for ref in sorted(refs):
                    if issue := decision_content_issue(PROJECTS / path.split("/")[0] / "decisions" / ref, staged):
                        errors.append(f"{rel(PROJECTS)}/{path}: {issue}")


def projects_paths(*args: str) -> set[str]:
    """项目仓库中 git 命令（ls-tree / ls-files 等，带 -z）列出的路径；命令失败（如尚无提交）时为空集。"""
    if not projects_repo_ready():
        return set()
    r = git(*args, check=False, repo="projects")
    return {x for x in r.stdout.decode("utf-8").split("\0") if x} if r.returncode == 0 else set()


def check_history(warnings: list[str]) -> None:
    """扫描项目仓库全部历史中违反不可变规则的提交（冻结文件被改/删、只追加文件被改写）。

    钩子只把守下一次提交，用 --no-verify 绕过的提交事后只能从历史里发现；改写历史（amend / rebase）
    无法从本地察觉，需要远程仓库保护。仅完整仓库按 HEAD 与规则缓存，浅克隆加深时 HEAD 可能不变。
    """
    r = git("rev-parse", "--is-shallow-repository", "HEAD", check=False, repo="projects")
    if r.returncode != 0:
        return
    shallow, head = r.stdout.decode().splitlines()
    cacheable = shallow == "false"
    rules = "|".join(pt.pattern for pt in FROZEN_PATTERNS + APPEND_ONLY_PATTERNS)
    key = hashlib.sha256(f"v8-merge-records|{head}|{rules}".encode()).hexdigest()
    cache = load_cache(HISTORY_CACHE) if cacheable else {}
    if cache.get("key") != key or not isinstance(cache.get("found"), list):
        found = []
        log = git("-c", "core.quotePath=false", "log", "-m", "--format=@@%H %P", "--name-status", "--no-renames",
                  "--diff-filter=MDT", head, repo="projects").stdout.decode("utf-8")
        seen = set()
        for line in log.splitlines():
            if line.startswith("@@"):
                commit, *parents = line[2:].split()
                continue
            status, _, path = line.partition("\t")
            if not path or (commit, path) in seen:
                continue
            frozen = any(pt.match(path) for pt in FROZEN_PATTERNS)
            if not frozen and not any(pt.match(path) for pt in APPEND_ONLY_PATTERNS):
                continue
            seen.add((commit, path))  # -m 会为同一合并中的每个父提交分别列出差异
            if status == "D":
                # 仅共享视觉日志允许按本分支状态重新登记，品牌原件和评审仍受保护。
                if VISUAL_RECORD.fullmatch(path) and len(parents) > 1 and not git(
                        "ls-tree", "-z", parents[0], "--", path, repo="projects").stdout:
                    continue
                found.append(f"{commit[:7]} 删除了{'冻结' if frozen else '只追加'}文件 {path}")
                continue
            if frozen and len(parents) == 1:
                found.append(f"{commit[:7]} 修改了冻结文件 {path}")
                continue
            new = git("show", f"{commit}:{path}", repo="projects").stdout
            previous = {}
            # 品牌记录在当前分支原本没有时，仍须保留引入时的原文。
            sources = parents[:1] if VISUAL_RECORD.fullmatch(path) else parents
            for parent in sources:
                blob = git("show", f"{parent}:{path}", check=False, repo="projects")
                if blob.returncode == 0:
                    previous[parent] = blob.stdout
            first = previous.get(parents[0])
            if new == first or ((frozen or first is None) and new in previous.values()):
                continue  # 直接继承不能豁免当前分支已有的追加记录
            if frozen:
                found.append(f"{commit[:7]} 修改了冻结文件 {path}")
            elif any(not new.startswith(old) for old in ([first] if first is not None else previous.values())):
                found.append(f"{commit[:7]} 改写了只追加文件 {path}")
            elif path.endswith("/release.md") and any(changed_frozen_slogan(old, new) for old in previous.values()):
                found.append(f"{commit[:7]} 改变了冻结标语 {path}")
        cache = {"key": key, "found": found}
        if cacheable:
            save_cache(HISTORY_CACHE, cache)
    found = cache["found"]
    if found:
        more = f" 等 {len(found)} 处" if len(found) > 5 else ""
        warnings.append(f"设计仓库历史中有提交违反不可变规则（多半是用 --no-verify 绕过了钩子）：{'；'.join(found[:5])}{more}。"
                        "历史无法自动修复，请确认是否有意为之")


def check_backup(warnings: list[str], *, system_only: bool = False, projects_label: str = "设计") -> None:
    """两个仓库是否有本机之外的备份：没有远程、没有上游或有未推送的提交时提醒（只读本地记录，不访问网络）。"""
    repos = [("system", "系统")]
    if not system_only and projects_repo_ready():
        repos.append(("projects", projects_label))
    for repo, label in repos:
        if git("rev-parse", "--verify", "HEAD", check=False, repo=repo).returncode != 0:
            continue  # 尚无提交
        if not git("remote", check=False, repo=repo).stdout.decode().split():
            warnings.append(f"{label}仓库没有配置远程仓库：请核实备份情况，获准后再配置远程和推送")
            continue
        up = git("rev-parse", "--abbrev-ref", "@{u}", check=False, repo=repo)
        if up.returncode != 0:
            warnings.append(f"{label}仓库当前分支没有设置上游：无法判断是否已备份，请核实目标分支和推送授权")
            continue
        ahead = int(git("rev-list", "--count", "@{u}..HEAD", repo=repo).stdout.decode().strip() or 0)
        if ahead:
            warnings.append(f"{label}仓库有 {ahead} 个提交尚未推送到 {up.stdout.decode().strip()}")


# 已生成但尚未填完的文档仍可能使用旧提示。只匹配完整占位行，不把旧标题或已填写的内容当作缺项。
LEGACY_PLACEHOLDERS = {
    "brief.md": (
        "- **Logo 中的文字**：（要放进标志的名称，如“ACME”“猫狗”；不放文字写“无”）",
        "- **参考图**：（已用 ./logo concept 登记的编号，如 001；没有写“无”）",
        "- **计划的封面平台**：（./logo cover platforms 中的平台 id，如 youtube、xiaohongshu；没有写“无”）",
        "- **核心关键词**：（3–5 个描述品牌性格的形容词，如“可靠、温暖、利落”，设计时转成视觉线索）",
        "- **不喜欢的风格（禁忌）**：（不喜欢的风格，以及要避开的行业常见套路，如金融类的盾牌与上升箭头）",
        "- **中文**：（fonts.toml id，例如 `source-han-sans-sc-bold`；不用写“无”）",
        "- **英文**：（fonts.toml id，例如 `inter`；不用写“无”）",
    ),
    "direction.md": (
        "（图形和字体的初步设想，以及要避开的行业套路）",
    ),
    "concept.md": (
        "（从这张图中我们提取什么元素进入 SVG 矢量化）",
    ),
    "motion-notes.md": (
        "（按 ./logo motion preview 的关键帧与 GIF 逐项写结论：节奏、首尾、小尺寸、深浅底色、是否表达了 motion.md 的动效含义、是否符合系列动效语言（不属于系列写“不适用”）；没检查的写“未检查”）",
    ),
    "motion.md": (
        "（用在哪里：README / 网页、社交平台 GIF、视频片头、App 开场动画；一遍多长、播放一次还是循环）",
    ),
    "cover.md": (
        "- **副标题**：（没有则写“无”）",
        "- **行动号召**：（如“立即订阅”，没有则写“无”）",
    ),
    "release-guide.md": (
        "- **最小尺寸**：",
        "（品牌名在文字中的标准写法：中文、英文或拼音，大小写、连写或分写，如“印夏 Yìn Xià”）",
        "- **商标检索**：（是否做过商标检索与近似查询；没做写“未做，正式使用或注册前须由专业机构检索”）",
    ),
    "release.md": (
        "- **中文**：（随本发布确定的中文标语；没有标语写“无”）",
        "- **拼音**：（带声调的拼音，如 Yìn Xià；没有写“无”）",
        "- **拼音**：（带声调的拼音，逐字分写，如 Yìn xià；标语图按音节注在汉字下方；没有写“无”）",
        "- **拼音**：（带声调的拼音，逐字分写、全部小写，专名首字母大写；标语图按音节注在汉字下方；没有写“无”）",
        "- **英文**：（英文标语；没有写“无”）",
        "- **副标语**：（可选，最多一条，句式不限，用于项目 README、封面文案与宣传，不进标语图；没有写“无”）",
        "- **副标语拼音**：（副标语的拼音，写法同上；没有写“无”）",
        "（为什么发起这个发布，比如完成了 A-v004 并确认定稿，现在需要补全各个导出要求的版式）",
    ),
    "series-endorsed.md": (
        "- **字体**：（fonts.toml id；不用文字写“无”）",
        "- **家族封面**：（是否需要同时展示多个品牌的封面，用在哪些平台；不需要写“不需要”）",
        "- **背书写法**：（如“cat-dog 出品”）",
        "- **位置与比例**：（背书放在子品牌标志的哪个位置、大小比例）",
        "- **共同的一拍**：（子品牌动效须保留的母品牌动作，如“都以母品牌印章落下收尾”；其余可各自设计；暂不做动态标志写“暂不规定”）",
        "- **节奏**：（一遍的时长范围与缓动；暂不规定写“暂不规定”）",
        "- **含义**：（这一拍对整个系列表达什么；暂不规定写“暂不规定”）",
    ),
    "series-independent.md": (
        "（各品牌之间需要刻意区分的地方，避免互相混淆；没有写“无”）",
        "- **家族封面**：（是否需要同时展示多个品牌的封面，用在哪些平台；不需要写“不需要”）",
    ),
    "series-unified.md": (
        "- **主题色分配**：（子品牌可以替换哪个颜色、各子品牌主题色之间如何区分；不换色写“不换色”）",
        "- **家族封面**：（是否需要同时展示多个品牌的封面，用在哪些平台；不需要写“不需要”）",
        "- **共同动作**：（全系列动态标志共用的出场与收尾方式，如“图形缩放弹出、名称上滑淡入，最后停在完整标志”；暂不做动态标志写“暂不规定”）",
        "- **节奏**：（一遍的时长范围与缓动，如“0.8–1.5 秒，先快后慢”；暂不规定写“暂不规定”）",
        "- **含义**：（这套动作对整个系列表达什么；暂不规定写“暂不规定”）",
    ),
}


@functools.lru_cache(maxsize=None)
def template_placeholders(template_name: str) -> tuple[str, ...]:
    """模板中必须被替换的占位行：含（提示）或以冒号结尾的空字段；“追加区”、{{变量}} 行与 > 说明除外。"""
    out, in_append = [], False
    for line in template_text(template_name).splitlines():
        s = line.strip()
        if s.startswith("#"):
            in_append = "追加" in s
            continue
        if not s or in_append or "{{" in s or s.startswith(">"):
            continue  # 空行、追加区、变量行与“>”引用的说明文字都不是占位
        if "（" in s or re.search(r"[:：]$", s):
            out.append(s)
    legacy = LEGACY_PLACEHOLDERS.get(template_name, ())
    if template_name == "brief.md":
        # status 用第一个缺项作例子。旧简报仍按字段在模板中的先后顺序提示。
        by_field = {line.partition("：")[0]: line for line in legacy}
        out = [item for line in out for item in (line, by_field.get(line.partition("：")[0])) if item]
    else:
        out.extend(legacy)
    return tuple(out)


def unfilled_placeholders(path: str, text: str) -> list[str]:
    """返回文档中仍原样保留的模板占位行；path 为相对项目仓库的路径。"""
    lines = {ln.strip() for ln in text.splitlines()}
    holes = [ph for pat, tpl in DOC_TEMPLATES if pat.match(path) for ph in template_placeholders(tpl)]
    return [ph for ph in dict.fromkeys(holes) if ph in lines]


def brief_fields(text: str) -> dict[str, dict[str, list[str]]]:
    """读取简报的二级章节与字段；代码示例、注释中的字段不算实际填写。"""
    sections: dict[str, dict[str, list[str]]] = {}
    section, fence = None, ""
    for line in re.sub(r"<!--[\s\S]*?-->", "", text).splitlines():
        s = line.strip()
        if fence:
            if re.fullmatch(re.escape(fence[0]) + "{" + str(len(fence)) + ",}", s):
                fence = ""
            continue
        if (m := re.match(r"^(`{3,}|~{3,})", s)):
            fence = m.group(1)
            continue
        if s.startswith("## "):
            section = s[3:].strip()
            sections.setdefault(section, {})
        elif section and (m := re.fullmatch(r"-\s+\*\*([^*]+)\*\*\s*[:：]\s*(.*)", s)):
            sections[section].setdefault(m.group(1), []).append(m.group(2).strip())
    return sections


EMPTY_LIST_FIELD = re.compile(r"(?:-|\d+\.)\s+\*\*[^*]+\*\*\s*[:：]")


def _empty_document_fields(lines: list[str]) -> list[str]:
    """决策、指南中的列表字段可以在下一行缩进填写，不能把同级条目或标题当成值。"""
    missing = []
    for i, line in enumerate(lines):
        if not EMPTY_LIST_FIELD.fullmatch(line.strip()):
            continue
        following = lines[i + 1] if i + 1 < len(lines) else ""
        value = following.strip()
        indent = len(following) - len(following.lstrip())
        # 子列表的标记须至少对齐父项正文。略微偏右的同级条目不能填充上一项。
        if marker := re.match(r"(?:[-+*]|\d+[.)])(?:\s+|$)", value):
            nested = indent >= line.index("**")
            value = value[marker.end():]
        else:
            nested = indent > len(line) - len(line.lstrip())
        if nested and value and not re.match(r"^#{1,6}(?:\s|$)", value):
            continue
        missing.append(line.strip())
    return missing


def document_issues(path: str, text: str) -> list[str]:
    """文档占位检查；需求简报额外按当前模板检查必需章节、字段及字段值。"""
    issues = unfilled_placeholders(path, text)
    if re.fullmatch(r"[^/]+/(?:decisions/[^/]+\.md|releases/r\d+/guide\.md)", path):
        body = re.sub(r"<!--[\s\S]*?-->", "", text)
        lines = [line.expandtabs() for line in body.splitlines() if line.strip()]
        content = [line.strip() for line in lines if not re.match(r"^#{1,6}(?:\s|$)", line.strip())]
        # 模板的空字段和追加的自定义字段统一按缩进检查，其他模板提示仍逐行核对。
        issues = [ph for ph in issues if not EMPTY_LIST_FIELD.fullmatch(ph)]
        issues.extend(dict.fromkeys(_empty_document_fields(lines)))
        # 标题、自动日期和模板自带的通用禁用说明不能代替实际填写的内容。
        template = "decision.md" if "/decisions/" in path else "release-guide.md"
        defaults = set(template_text(template).splitlines())
        if not any(line not in defaults and not re.match(r"^- \*\*日期\*\*[:：]", line) for line in content):
            issues.append("缺少正文")
        return issues
    if not re.fullmatch(r"[^/]+/brief\.md", path):
        return issues
    required = brief_fields(template_text("brief.md"))
    # 整行匹配无法覆盖改过缩进、冒号或空格的旧简报。按与当前模板相同的方式核对字段值。
    legacy = brief_fields("## 旧提示\n" + "\n".join(LEGACY_PLACEHOLDERS["brief.md"]))["旧提示"]
    actual = brief_fields(text)
    for section, fields in required.items():
        if section not in actual:
            issues.append(f"缺少章节“{section}”")
            continue
        for field, hints in fields.items():
            values = actual[section].get(field)
            if values is None:
                issues.append(f"{section}：缺少字段“{field}”")
            elif not any(v and v not in hints and v not in legacy.get(field, ()) and not re.search(r"\{\{.*?\}\}", v) for v in values):
                # 原样保留的占位已在 issues 中，避免同一空字段重复计数。
                if not any(f"**{field}**" in issue for issue in issues):
                    issues.append(f"{section}：字段“{field}”未填写")
    return issues


def asset_source_issues(path: Path, text: str, staged: bool, exists=None) -> list[str]:
    """核对派生版本的初始依据，跟进后组配置的发布可以与早期版本不同。"""
    exists = exists or (lambda f: present(f, staged))
    vdir = path.parent
    group = vdir.parent
    kind = group.parent.name.removesuffix("s")
    project = group.parent.parent
    release = asset_release(text)
    issues = []
    if not release:
        issues.append("缺少版本依据的发布")
    elif not exists(project / "releases" / release / "release.md"):
        issues.append(f"版本依据的发布 {release} 不存在" + ("或未暂存" if staged else "")
                      + f"：{rel(project / 'releases' / release / 'release.md')}")
    header = text.partition("\n## ")[0]
    if base := ASSET_BASE_RE.search(header):
        if base[1] >= vdir.name:
            issues.append(f"基于的版本 {base[1]} 必须是本组已有的较早版本" + ("且已暂存" if staged else ""))
        else:
            for name in (f"{kind}.svg", "notes.md"):
                source = group / base[1] / name
                if not exists(source):
                    issues.append(f"基于的版本 {base[1]} 缺少 {rel(source)}" + ("或未暂存" if staged else ""))
    if layout := ASSET_LAYOUT_RE.search(header):
        source = project / "releases" / layout[1] / "layouts" / layout[2]
        if layout[1] != release or not exists(source):
            issues.append(f"起稿版式 {layout[1]}/{layout[2]} 须在依据的发布中" + ("且已暂存" if staged else "")
                          + f"：{rel(source)}")
    return issues


def check_new_docs(staged: bool, errors: list[str], warnings: list[str]) -> None:
    """新增的项目文档必须填完模板占位并引用有效记录；已提交的只追加文档无法再改，只检查新增的。

    staged=True（提交时）违反即报错；否则提醒。brief.md 可随时修改，始终只提醒。
    """
    added = {x for x in git("diff", "--cached", "--no-renames", "--name-only", "--diff-filter=A", "-z", repo="projects")
             .stdout.decode("utf-8").split("\0") if x}
    if not staged:
        added |= {x for x in git("ls-files", "-z", "--others", "--exclude-standard", repo="projects")
                  .stdout.decode("utf-8").split("\0") if x}
    added = {x for x in added if any(pat.match(x) for pat, _ in DOC_TEMPLATES)}  # 只看文档，跳过图片等
    briefs = {f"{p.slug}/brief.md" for p in all_projects()}
    for path in sorted(added | briefs):
        f = PROJECTS / path
        sink = errors if (staged and path not in briefs) else warnings
        try:
            raw = staged_bytes(f) if staged else None  # 提交时只看暂存区，工作区里未暂存的问题不拦截
            if staged and raw is None or not staged and not f.exists():
                continue
            text = decode_utf8(raw, f) if staged else read_utf8(f)
        except LogoError as e:
            (errors if staged else warnings).append(str(e))
            continue
        holes = document_issues(path, text)
        if holes:
            what = "缺失或未填写" if path in briefs or "缺少正文" in holes else "模板占位未填写"
            sink.append(f"{rel(PROJECTS)}/{path}: 还有 {len(holes)} 处{what}（如“{holes[0]}”）")
        if path in briefs or path not in added:
            continue
        slug = path.split("/", 1)[0]
        if re.fullmatch(r"[^/]+/(?:icons|motions|taglines)/[^/]+/v\d{3}/notes\.md", path):
            sink.extend(f"{rel(f)}: {msg}" for msg in asset_source_issues(f, text, staged))
        if re.match(r"^[^/]+/releases/r\d+/release\.md$", path):
            refs = DECISION_REF_RE.findall(text)
            if not refs:
                sink.append(f"{rel(PROJECTS)}/{path}: “决策依据”须引用决策记录 decisions/NNN-*.md（用 {cli_prefix()} decision 创建）")
            for ref in refs:  # 提交时被引用的记录也须在提交中，否则追溯链在历史里是断的
                if issue := decision_content_issue(PROJECTS / slug / "decisions" / ref, staged):
                    sink.append(f"{rel(f)}: {issue}")
        if re.match(r"^[^/]+/directions/[^/]+/v\d{3}/notes\.md$", path):
            for ref in CONCEPT_REF_RE.findall(text):
                if not present(PROJECTS / slug / "concepts" / ref, staged):
                    sink.append(f"{rel(PROJECTS)}/{path}: 灵感来源引用的概念图不存在 concepts/{ref}" + ("（或未暂存）" if staged else ""))


def check_hooks(warnings: list[str], *, system_only: bool = False) -> None:
    """钩子缺失时 git 会静默跳过检查，这里显式提醒。"""
    expected = {"system": (".githooks", ROOT / ".githooks" / "pre-commit")}
    merge = ROOT / ".githooks/projects/pre-merge-commit"
    if not merge.is_file() or not os.access(merge, os.X_OK):
        warnings.append("设计仓库的 pre-merge-commit 钩子缺失或不可执行，请恢复文件和执行权限后再合并视觉资产")
    if not system_only and projects_repo_ready():
        expected["projects"] = (project_hooks_path(), ROOT / ".githooks" / "projects" / "pre-commit")
        gi = PROJECTS / ".gitignore"
        if not known_project_ignore(gi):
            warnings.append(f"{rel(gi)} 与系统模板不一致，运行 {cli_prefix()} setup 更新后在设计仓库提交")
    for repo, (hooks_path, script) in expected.items():
        r = git("config", "core.hooksPath", check=False, repo=repo)
        if r.stdout.decode().strip() != hooks_path or not script.is_file() or not os.access(script, os.X_OK):
            cli = "./logo" if system_only else cli_prefix()
            warnings.append(f"{repo} 仓库的 pre-commit 钩子未启用或缺失，提交不会被检查。请运行 {cli} setup")


def path_allowed(path: str, scope: str) -> bool:
    """path 是否属于 scope（system/projects）仓库规定的目录结构。"""
    parts = path.split("/")
    if any(p.lower() in TRANSIENT_DIRS for p in parts[:-1]) or TRANSIENT_NAME_RE.search(parts[-1]):
        return False  # 即使 git add -f，也不能把缓存、依赖或备份伪装成白名单内的源码/文档
    if scope == "system":
        return any(pt.fullmatch(path) for pt in SYSTEM_FILE_PATTERNS)
    if parts[0] == "inbox":
        return False  # 收件箱中的外部资料未经正式导入，不能强制提交
    if len(parts) == 1:
        return path in PROJECTS_ROOT_FILES
    if parts[0] == "_visual":
        return bool(VISUAL_ORIGINAL.fullmatch(path) or VISUAL_RECORD.fullmatch(path))
    if SLUG_RE.fullmatch(parts[0]):
        return any(pt.fullmatch("/".join(parts[1:])) for pt in PROJECT_FILE_PATTERNS)
    m = SERIES_FILE_RE.fullmatch(path)
    if not m:
        return False
    inner = m.group(2)
    return inner in ("series.toml", "series.md") or (
        inner.startswith("covers/") and any(pt.fullmatch(inner) for pt in PROJECT_FILE_PATTERNS))


def check_secrets(scope: str, staged: bool, errors: list[str]) -> None:
    """拦截疑似密钥/凭据：文件/目录名特征 + 内容特征（含图片元数据等二进制中的明文）。

    staged=True 时只扫描本次提交新增或修改的文件（读暂存区内容）；否则扫描所有已跟踪与未忽略的文件。
    """
    if git("rev-parse", "--git-dir", check=False, repo=scope).returncode != 0:
        return
    prefix = rel(PROJECTS) + "/" if scope == "projects" else ""
    root = PROJECTS if scope == "projects" else ROOT

    def ls(*args: str) -> list[str]:
        return [x for x in git(*args, repo=scope).stdout.decode("utf-8").split("\0") if x]

    if staged:
        paths = ls("diff", "--no-ext-diff", "--no-textconv", "--cached", "--name-only", "--diff-filter=ACMRT", "-z")
    else:
        paths = ls("ls-files", "-z", "--cached", "--others", "--exclude-standard")
    for path in sorted(set(paths)):
        parts = path.split("/")
        if any(SECRET_NAME_RE.match(part) or (scope == "system" and SECRET_KEYWORD_RE.search(part)) for part in parts):
            errors.append(f"{prefix}{path}: 文件或目录名疑似密钥/凭据，禁止提交")
            continue
        if staged:
            data = git("show", f":{path}", check=False, repo=scope).stdout
        else:
            f = root / path
            if scope == "system" and f.resolve() != f:
                errors.append(f"{path}: 系统检查不跟随符号链接")
                continue
            if not f.is_file():
                continue
            data = f.read_bytes()
        # 不按扩展名、NUL 或大小跳过；坏字节用替代字符隔开，避免拼接成假令牌。
        text = data.decode("utf-8", errors="replace")
        m = SECRET_CONTENT_RE.search(text)
        if m:  # 不回显匹配内容，避免把密钥片段打印到终端或日志
            errors.append(f"{prefix}{path}: 第 {text.count(chr(10), 0, m.start()) + 1} 行疑似包含密钥，禁止提交")


def check_stray_files(scope: str, errors: list[str], warnings: list[str]) -> None:
    """拦截目录结构之外的文件（描摹中间件、临时脚本等）。已纳入/暂存的文件报错，未跟踪的文件提醒。"""
    if git("rev-parse", "--git-dir", check=False, repo=scope).returncode != 0:
        return
    prefix = rel(PROJECTS) + "/" if scope == "projects" else ""

    def ls(*args: str) -> set[str]:
        return {x for x in git("ls-files", "-z", *args, repo=scope).stdout.decode("utf-8").split("\0") if x}

    tracked = ls("--cached")
    untracked = ls("--others", "--exclude-standard")
    if scope == "projects":
        if STAGED_CHECK:
            slugs = {path.split("/", 1)[0] for path in tracked if "/" in path}
            for slug in sorted(slugs):
                if SLUG_RE.fullmatch(slug) and f"{slug}/project.toml" not in tracked:
                    errors.append(f"{prefix}{slug}/project.toml: 暂存区缺少项目配置，无法核对项目内容")
        for entry in git("ls-files", "--stage", "-z", repo=scope).stdout.decode("utf-8").split("\0"):
            mode, _, tail = entry.partition(" ")
            if mode in ("120000", "160000"):
                path = tail.partition("\t")[2]
                errors.append(f"{prefix}{path}: 设计资料不能提交符号链接或嵌套 Git 仓库")
    for path in sorted(tracked):
        # 独立视觉稿（含 SVG）由 visual_library 完整读取并核对暂存原件和每稿记录。
        # 旧品牌检查仍需要工作区中的 SVG、TOML，沿用原有要求。
        if (scope == "projects" and STAGED_CHECK and path.endswith((".svg", ".toml"))
                and not VISUAL_ORIGINAL.fullmatch(path) and not (PROJECTS / path).is_file()):
            errors.append(f"{prefix}{path}: 暂存区文件在工作区缺失，无法完整检查；请先从暂存区恢复该文件")
        if scope == "system" and FONT_BINARY_RE.search(path):
            errors.append(f"{path}: 字体文件不应提交到 Git（由 ./logo fonts fetch 下载）")
    for path in sorted(tracked | untracked):
        if not path_allowed(path, scope):
            msg = f"{prefix}{path}: 不在规定的目录结构中（临时文件请放 .cache/，或删除）"
            (errors if path in tracked else warnings).append(msg)


def markdown_text(text: str) -> str:
    """在 Markdown 标题、列表、链接文字或表格内按字面显示。HTML 属性另从原文转义。"""
    text = re.sub(r"([\\`*_\[\]~#])", r"\\\1", html.escape(text, quote=False))
    return text.replace("|", "&#124;")


def display_line(name: str) -> str:
    """旧项目和系列名允许换行，首页和看板标题中只衔接为一行，不修改原记录。"""
    if not isinstance(name, str):
        raise LogoError("项目或系列名称须为字符串")
    return re.sub(r"\r\n|[\x00-\x1f\x7f-\x9f\u2028\u2029]", " ", name).strip()


def index_row(p: Project, role: str | None = None) -> str:
    c = p.cfg
    st = c.get("state", {})
    name = c.get("project", {}).get("name", "")
    if not isinstance(name, str):
        raise LogoError(f"{p.slug}/project.toml 的项目名称须为字符串")
    name = re.sub(r"\r\n|[\r\n\x85\u2028\u2029]", "<br>", markdown_text(name))
    return (f"| [{p.slug}]({p.slug}/brief.md) | " + (f"{role} | " if role else "")
            + f"{name} | "
            f"{st.get('stage', '')} | {len(p.directions())} | {st.get('selected_direction') or '—'} | "
            f"{st.get('selected_version') or '—'} | {st.get('current_release') or '—'} | {st.get('updated', '')} |")


def build_index() -> str:
    """项目看板：独立项目一张表；有系列时每个系列一张表（含角色，母品牌在前）。"""
    import series  # 延迟导入：series.py 依赖本模块
    groups = series.index_groups()
    grouped = {p.slug for _, _, ms in groups for p, _, _ in ms}
    projects = list(all_projects())
    solo = [index_row(p) for p in projects if p.slug not in grouped]
    board = render_index(groups, solo)
    if any(p.cfg.get("state", {}).get("stage") == "releasing" for p in projects):
        board += "\n阶段为 `releasing` 表示项目已创建发布，系统中还没标为“已交付”。\n"
    return board


def render_index(groups: list, solo: list[str]) -> str:
    header = "| 项目 | 名称 | 阶段 | 方向数 | 已选方向 | 已选设计稿 | 当前发布 | 更新 |"
    if not groups and not solo:  # 保持初始空看板逐字节一致，旧仓库首次生成时仍能核实来源。
        header = "| 项目 | 名称 | 阶段 | 方向数 | 选定方向 | 选定版本 | 当前发布 | 更新 |"
    lines = ["# 项目看板", "", "<!-- 由 ./logo index 自动生成，请勿手改 -->", ""]
    if groups and solo:
        lines += ["## 独立项目", ""]
    if solo or not groups:  # 全部项目都在系列中时，不显示空的独立项目表
        lines += [header, "|---|---|---|---|---|---|---|---|"] + (solo or ["| — | 暂无项目 | | | | | | |"])
    else:
        lines.pop()  # 去掉表头前的空行，系列表自带分隔
    for title, note, ms in groups:
        lines += ["", f"## {markdown_text(display_line(title))}", ""]
        if note:
            lines += [note, ""]
        lines += [header.replace("| 项目 |", "| 项目 | 角色 | 所依据的母品牌发布 |"), "|---" * 10 + "|"]
        lines += [index_row(p, f"{role} | {based}") for p, role, based in ms] or ["| — | | | 暂无成员 | | | | | | |"]
    return "\n".join(lines) + "\n"


LICENSE_URLS = {"OFL-1.1": "https://openfontlicense.org", "Apache-2.0": "https://www.apache.org/licenses/LICENSE-2.0"}


def layout_font_ids(ldir: Path, exists=Path.exists, read=read_utf8) -> list[str]:
    """发布版式中转曲文字所用的字体 id（依据 outline 注释，按出现顺序去重）；README 与交付指南共用。"""
    ids: dict[str, None] = {}
    for f in sorted(ldir.glob("*.svg")) if ldir.exists() else []:
        if exists(f):
            for fid in OUTLINE_FONT_RE.findall(read(f)):
                ids[fid] = None
    return list(ids)


def font_line(fid: str, fonts: dict[str, dict]) -> str:
    """字体的 Markdown 列表项：名称（链接官方地址）与授权。"""
    f = fonts.get(fid, {})
    title = " ".join(x for x in (f.get("family"), f.get("weight")) if x) or fid
    lic = f.get("license", "")
    lic_text = f"[{lic}]({LICENSE_URLS[lic]})" if lic in LICENSE_URLS else lic
    line = f"- [{title}]({f['official_url']})" if f.get("official_url") else f"- {title}"
    return line + (f" · {lic_text}" if lic_text else "")


def readme_config() -> dict | None:
    """设计仓库 repository.toml 的 [readme]（提交检查时读暂存区）；没有时返回 None，表示不生成 README。"""
    meta = PROJECTS / "repository.toml"
    raw = staged_bytes(meta) if STAGED_CHECK else (meta.read_bytes() if meta.exists() else None)
    if raw is None:
        return None
    try:
        cfg = tomllib.loads(raw.decode("utf-8")).get("readme")
    except (UnicodeError, tomllib.TOMLDecodeError) as e:
        raise LogoError(f"{rel(meta)} 格式错误：{e}")
    if cfg is None:
        return None
    if not isinstance(cfg, dict) or not isinstance(cfg.get("title"), str) or not cfg["title"].strip():
        raise LogoError(f"{rel(meta)}: [readme] 需要非空的 title")
    readme_plain_text(cfg["title"], f"{rel(meta)} [readme] title")
    if cfg.get("navigation", "thumbnails") not in ("thumbnails", "text"):
        raise LogoError(f"{rel(meta)}: [readme] navigation 只能是 thumbnails 或 text")
    for key in ("description", "notice"):
        if not isinstance(cfg.get(key, ""), str):
            raise LogoError(f"{rel(meta)}: [readme] {key} 须为字符串")
    for key, what in (("names", "项目短名"), ("series", "系列名")):
        table = cfg.get(key, {})
        if not isinstance(table, dict) or not all(isinstance(v, str) for v in table.values()):
            raise LogoError(f"{rel(meta)}: [readme.{key}] 须为 {what} = \"补充名\" 的映射")
        for key_id, value in table.items():
            if value.strip():
                readme_plain_text(value, f"{rel(meta)} [readme.{key}] {key_id}")
    return cfg


def readme_plain_text(value: object, field: str) -> str:
    """校验并返回单行原文，输出时再按上下文转义。"""
    if not isinstance(value, str) or not value.strip() or re.search(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]", value):
        raise LogoError(f"{field} 需要非空的单行文字")
    return value.strip()


def valid_readme_host(parts: urllib.parse.SplitResult) -> bool:
    host = parts.hostname
    if not host:
        return False
    if parts.netloc.startswith("["):
        # urlsplit 已校验方括号中的 IP。网页 URL 仅使用不带接口名的 IPv6。
        return re.fullmatch(r"\[[0-9a-fA-F:.]+\](?::[0-9]*)?", parts.netloc) is not None

    domain = urllib.parse.unquote(host, errors="strict")
    domain = unicodedata.normalize("NFKC", domain).replace("。", ".")
    if re.search(r"[\x00-\x20\x7f%#/:<>?@\[\]\\^|]", domain):
        return False

    # 末段是数字时，浏览器按 IPv4 解析，包括简写和十六进制、八进制写法。
    pieces = domain.lower().removesuffix(".").split(".")
    if not re.fullmatch(r"[0-9]+|0x[0-9a-f]*", pieces[-1]):
        return True
    if len(pieces) > 4:
        return False
    for i, piece in enumerate(pieces):
        if not re.fullmatch(r"0x[0-9a-f]*|0[0-7]*|[1-9][0-9]*", piece):
            return False
        if piece.startswith("0x"):
            value = int(piece[2:] or "0", 16)
        else:
            value = int(piece, 8 if piece.startswith("0") else 10)
        # 前几段各占一个字节，最后一段占余下的字节。
        num_bytes = 5 - len(pieces) if i == len(pieces) - 1 else 1
        if value.bit_length() > num_bytes * 8:
            return False
    return True


def readme_link(item: object, field: str) -> str:
    if not isinstance(item, dict) or item.keys() != {"label", "url"}:
        raise LogoError(f"{field} 需要 label 和 url 两个字段")
    label = html.escape(readme_plain_text(item["label"], f"{field} label"), quote=False)
    url = item["url"]
    error = f"{field} url 需要完整的 HTTP(S) 网页地址，不能含账号密码"
    if not isinstance(url, str) or re.search(r'[\s\x00-\x1f\x7f-\x9f<>"\\]', url):
        raise LogoError(error)
    try:
        parts = urllib.parse.urlsplit(url)
        if parts.scheme not in ("http", "https") or parts.username is not None:
            raise LogoError(error)
        if not valid_readme_host(parts):
            raise LogoError(f"{field} url 的主机名或 IP 地址格式有误")
        _ = parts.port  # 读取时会检查端口格式和范围
    except ValueError as e:
        raise LogoError(error) from e
    return f'<a href="{html.escape(url)}">{label}</a>'  # 首页信息表是 HTML，链接按 HTML 属性转义


def readme_brand_details(cfg: dict, slugs: set[str]) -> tuple[dict[str, str], dict[str, list[tuple[str, str]]]]:
    """取得原件前的提示须在图片上方（Markdown）。普通用途和链接放进下方信息表，为 (标签, HTML) 行。"""
    prompts: dict[str, str] = {}
    details: dict[str, list[tuple[str, str]]] = {}
    for key in ("before_download", "usage", "links"):
        table = cfg.get(key, {})
        section = f"repository.toml [readme.{key}]"
        if not isinstance(table, dict):
            raise LogoError(f"{section} 需要以项目短名为键的表")
        for slug, value in table.items():
            field = f"{section} {slug}"
            if slug not in slugs:
                raise LogoError(f"{field} 不是本仓库的项目短名")
            if key == "before_download":
                if not cfg.get("notice", "").strip():
                    raise LogoError(f"{field} 需要 [readme] notice 提供使用声明或原文入口")
                prompts[slug] = markdown_text(readme_plain_text(value, field))
                continue
            lines = details.setdefault(slug, [])
            if key == "usage":
                lines.append(("用途", html.escape(readme_plain_text(value, field), quote=False)))
            else:
                if not isinstance(value, list):
                    raise LogoError(f"{field} 需要由 label、url 组成的链接数组")
                links = [readme_link(item, f"{field} 第 {i} 项") for i, item in enumerate(value, 1)]
                if links:
                    lines.append(("链接", " · ".join(links)))
    return prompts, details


NOTICE_ASSET_RE = re.compile(r"[a-z0-9-]+/releases/r\d+")  # 使用声明逐项列出授权图样时会引用发布路径
NOTICE_ANCHOR = "yinxia-usage-notice"  # 不依赖 GitHub 为同名标题分配的序号


def download_prompt(text: str) -> str:
    """取得原件前的提示行：提示与“详见使用声明”连成通顺的句子，提示末尾没有句号时补上。"""
    joint = "" if text.endswith(("。", "！", "？")) else " " if text.endswith((".", "!", "?")) else "。"
    return f"> {text}{joint}详见[使用声明](#{NOTICE_ANCHOR})。"


def brand_anchor(slug: str) -> str:
    """品牌的固定锚点：由短名生成，不随展示名或 GitHub 的标题锚点规则变化（品牌导航与系列表都链接到它）。"""
    return f"brand-{slug}"


def info_row(label: str, value: str, rowspan: int = 1) -> str:
    """信息表的一行：左栏为标签（不换行），右栏为已转义的 HTML；rowspan=0 表示与上一行共用标签格。"""
    span = f' rowspan="{rowspan}"' if rowspan > 1 else ""
    head = "" if rowspan == 0 else f"<td nowrap{span}><b>{label}</b></td>"
    return f"<tr>{head}<td>{value}</td></tr>"


def html_table(rows: list[tuple[str, str]]) -> list[str]:
    """两列信息表。各行都是单行，HTML 块中间不会断开。"""
    return ["<table>", *(info_row(k, v) for k, v in rows), "</table>"]


def item_rows(label: str, items: list[str]) -> list[str]:
    """同类成品各占一行（图在上、名称与说明在下），共用左栏的标签格。"""
    return [info_row(label, item, len(items) if i == 0 else 0) for i, item in enumerate(items)]


def readme_item(src: str, name: str, alt: str, notes: list[str]) -> str:
    """信息表中的一个成品：缩略图与名称都链接到原件，下方小字为用途、版本与说明链接。"""
    sub = f"<br><sub>{'<br>'.join(notes)}</sub>" if notes else ""
    return f'<a href="{src}"><img src="{src}" alt="{alt}" height="64"></a><br><a href="{src}">{name}</a>{sub}'


def readme_legacy_anchors(cfg: dict, names: dict[str, str]) -> dict[str, list[str]]:
    """按品牌保留已核实的旧链接，不从现名反推旧拼写或改动展示文字。"""
    table = cfg.get("legacy_anchors", {})
    field = "repository.toml [readme.legacy_anchors]"
    if not isinstance(table, dict):
        raise LogoError(f"{field} 需要以项目短名为键的表")

    # 防止占用生成器的入口。自由 Markdown 还需在发布时核对实际渲染结果。
    def key(text: str) -> str:
        return unicodedata.normalize("NFC", text).casefold()

    fixed = {brand_anchor(slug) for slug in names}
    used = {NOTICE_ANCHOR, "品牌", "系列", "标志所用字体", "使用声明", *fixed}
    for title in (cfg["title"].strip(), *names.values()):
        base = re.sub(r"[^\w -]", "", key(title)).replace(" ", "-")
        if base in fixed:  # GitHub 优先跳到同名标题，品牌导航会跳错
            raise LogoError(f"标题“{title}”的锚点与品牌固定锚点 {base} 相同，请改用其他名称或补充名")
        anchor, n = base, 0
        while anchor in used:
            n += 1
            anchor = f"{base}-{n}"
        used.add(anchor)
    if not table:
        return {}
    for slug, anchors in table.items():
        if slug not in names or not isinstance(anchors, list):
            raise LogoError(f"{field} {slug} 需要本仓库项目短名和旧锚点数组")
        for anchor in anchors:
            if not isinstance(anchor, str) or not re.fullmatch(r"[\w-]+", anchor):
                raise LogoError(f"{field} {slug} 旧锚点只能含文字、数字、下划线或连字符，不含 #")
            if key(anchor) in used or key(anchor).startswith("user-content-"):
                raise LogoError(f"{field} {slug} 旧锚点重复或与现有入口冲突：{anchor}")
            used.add(key(anchor))
    return table


def notice_gaps() -> list[str]:
    """使用声明逐项列出了授权图样（引用了 <品牌>/releases/rN）时，当前发布、选定的应用图标与动态标志里没有被提到的设计成品。
    只是提醒：要不要纳入授权由许可人决定；只写“保留所有权利”之类的简单声明不做核对。"""
    cfg = readme_config()
    notice = (cfg or {}).get("notice", "")
    if not NOTICE_ASSET_RE.search(notice):
        return []
    import icons  # 延迟导入：icons.py 依赖本模块
    import motions  # 延迟导入：motions.py 依赖本模块
    import taglines  # 延迟导入：taglines.py 依赖本模块

    def mentioned(path: str) -> bool:  # 按完整路径比对：xia 不能被 yinxia 冒充，r1 不能被 r10 冒充
        return re.search(rf"(?<![A-Za-z0-9_-]){re.escape(path)}(?![A-Za-z0-9_-])", notice) is not None
    out = []
    for p in all_projects():
        rid = p.cfg.get("state", {}).get("current_release")
        if rid and not mentioned(f"{p.slug}/releases/{rid}"):
            out.append(f"{p.slug} 发布 {rid}")
        for idir in icons.project_icons(p):
            try:
                sel = icons.icon_cfg(idir)["state"].get("selected", "")
            except LogoError:
                continue
            if sel and not mentioned(f"{p.slug}/icons/{idir.name}/{sel}"):
                out.append(f"{p.slug} 应用图标 {idir.name}/{sel}")
        for mdir, vdir in motions.selected_motions(p):
            if not mentioned(f"{p.slug}/motions/{mdir.name}/{vdir.name}"):
                out.append(f"{p.slug} 动态标志 {mdir.name}/{vdir.name}")
        for tdir, vdir in taglines.selected_taglines(p):
            if not mentioned(f"{p.slug}/taglines/{tdir.name}/{vdir.name}"):
                out.append(f"{p.slug} 标语图 {tdir.name}/{vdir.name}")
    return out


def readme_icons(p: Project, exists) -> list[str]:
    """首页信息表中的选定应用图标（每项一格 HTML）：图与名称都链接到 latest/ 固定地址（没有时链接版本文件），
    下方小字为用途（与名称不同时）、选定版本与 icon.md 说明。没有选定的图标时为空。"""
    import icons  # 延迟导入：icons.py 依赖本模块
    shown = []
    for idir in icons.project_icons(p):
        try:
            cfg = icons.icon_cfg(idir)
        except LogoError:
            continue
        c, st = cfg["icon"], cfg["state"]
        svg = idir / st.get("selected", "") / "icon.svg"
        if not st.get("selected") or not exists(svg):
            continue
        latest = p.dir / "latest" / latest_name(p.slug, f"icon-{idir.name}", "color")
        src = (latest if exists(latest) else svg).relative_to(PROJECTS).as_posix()
        uses = "、".join(icons.USES.get(u, u) for u in c.get("uses", []))
        name = readme_plain_text(c.get("title", idir.name), f"{rel(idir)} 名称")
        doc = (idir / "icon.md").relative_to(PROJECTS).as_posix()
        notes = ([] if uses == name else [html.escape(uses, quote=False)]) + [f'{st["selected"]} · <a href="{doc}">说明</a>']
        shown.append(readme_item(src, html.escape(name, quote=False), html.escape(name), notes))
    return shown


def motion_src(p: Project, mdir: Path, vdir: Path, exists) -> str:
    """首页引用动态标志的地址：latest/ 固定地址，没有时用版本文件。"""
    latest = p.dir / "latest" / latest_name(p.slug, f"motion-{mdir.name}", "color")
    return (latest if exists(latest) else vdir / "motion.svg").relative_to(PROJECTS).as_posix()


def readme_hero(cfg: dict, slugs: set[str]) -> dict[str, str]:
    """[readme.hero]：按项目短名指定头图改用哪个选定的动态标志（motion:NNN），未指定的仍用静态主版。"""
    table = cfg.get("hero", {})
    if not isinstance(table, dict):
        raise LogoError("repository.toml [readme.hero] 需要以项目短名为键的表")
    out = {}
    for slug, value in table.items():
        field = f"repository.toml [readme.hero] {slug}"
        if slug not in slugs:
            raise LogoError(f"{field} 不是本仓库的项目短名")
        m = re.fullmatch(r"motion:(\d{3})", value) if isinstance(value, str) else None
        if not m:
            raise LogoError(f"{field} 须写成 \"motion:<编号>\"，如 \"motion:001\"")
        out[slug] = m.group(1)
    return out


def hero_motion(p: Project, number: str, exists) -> tuple[Path, Path]:
    import motions  # 延迟导入：motions.py 依赖本模块
    for mdir, vdir in motions.selected_motions(p, exists):
        if mdir.name[:3] == number:
            return mdir, vdir
    raise LogoError(f"repository.toml [readme.hero] {p.slug} 指定的动态标志 motion:{number} 不存在或尚未选定"
                    f"（{cli_prefix()} motion list {p.slug} 查看）")


def readme_hero_warnings() -> list[str]:
    """[readme.hero] 指定的动态标志，其静态画面与当前主版不一致时提醒（渲染比对，只在工作区检查时运行）。"""
    cfg = readme_config()
    if cfg is None:
        return []
    import motions  # 延迟导入：motions.py 依赖本模块
    out = []
    projects = {p.slug: p for p in all_projects()}
    for slug, number in readme_hero(cfg, set(projects)).items():
        p = projects[slug]
        rid = p.cfg.get("state", {}).get("current_release")
        if not rid:
            continue
        _, vdir = hero_motion(p, number, lambda f: f.exists())
        if (w := motions.hero_warning(p, vdir, p.release_dir(rid) / "layouts")):
            out.append(w)
    return out


def readme_motions(p: Project, exists, hero: Path | None = None) -> list[str]:
    """首页信息表中的选定动态标志（每项一格 HTML），链接到 latest/ 固定地址（没有时链接版本文件），下方小字为版本与 motion.md 说明；
    GitHub 以图片引用 SVG 时会播放 SMIL 动画。直接用作头图的（hero）不重复。"""
    import motions  # 延迟导入：motions.py 依赖本模块
    shown = []
    for mdir, vdir in motions.selected_motions(p, exists):
        if mdir == hero:
            continue
        try:
            title = motions.motion_cfg(mdir)["motion"].get("title", mdir.name)
        except LogoError:
            continue
        src = motion_src(p, mdir, vdir, exists)
        name = readme_plain_text(title, f"{rel(mdir)} 名称")
        doc = (mdir / "motion.md").relative_to(PROJECTS).as_posix()
        shown.append(readme_item(src, html.escape(name, quote=False), html.escape(name),
                                 [f'{vdir.name} · <a href="{doc}">说明</a>']))
    return shown


def readme_label(name: str, extra: str, suffix: str = "") -> str:
    """首页显示名：原名后追加 [readme.names] / [readme.series] 的补充文字；与原名相同（NFC 比较）时不重复。"""
    name, extra = display_line(name), extra.strip()
    if extra and unicodedata.normalize("NFC", name) != unicodedata.normalize("NFC", extra):
        return f"{name} {extra}"
    return name + suffix


def layout_src(p: Project, ldir: Path, layout: str, exists) -> str | None:
    """首页引用发布版式的地址：latest/ 固定地址，没有时用发布中的文件；发布里没有该版式时为 None。"""
    if not exists(ldir / f"{layout}.svg"):
        return None
    latest = p.dir / "latest" / latest_name(p.slug, layout, "color")
    return (latest if exists(latest) else ldir / f"{layout}.svg").relative_to(PROJECTS).as_posix()


def build_readme(warnings: list[str] | None = None) -> str | None:
    """设计仓库首页 README：标题与简介、各品牌当前标志（优先引用 latest/）、系列、所用字体与使用声明。
    文字来自 repository.toml 的 [readme]，其余均由项目记录生成；没有 [readme] 时返回 None。"""
    cfg = readme_config()
    if cfg is None:
        return None
    import series  # 延迟导入：series.py 依赖本模块
    exists = (lambda f: staged_bytes(f) is not None) if STAGED_CHECK else (lambda f: f.exists())
    read = (lambda f: decode_utf8(staged_bytes(f) or b"", f)) if STAGED_CHECK else read_utf8
    groups = series.all_series()

    label = readme_label  # names / series 均为补充文字。只为比较做 NFC 归一化，保留所选文字的原始拼写。

    def series_label(sid: str) -> str:  # 信息表与系列表都是 HTML，按 HTML 转义
        name = groups.get(sid, {}).get("name", sid)
        return html.escape(label(name, cfg.get("series", {}).get(sid, ""), f"（{sid}）"), quote=False)

    def brand_link(slug: str) -> str:
        return f'<a href="#{brand_anchor(slug)}">{html.escape(names[slug], quote=False)}</a>'

    lines = [f"# {markdown_text(cfg['title'].strip())}", "", "<!-- 由 ./logo index 自动生成，请勿手改；标题、简介、显示名与声明见 repository.toml 的 [readme] -->", ""]
    if cfg.get("description", "").strip():
        lines += [cfg["description"].strip(), ""]
    used_fonts: dict[str, None] = {}
    # 已发布的在前；同为已发布或未发布时母品牌在前，其余按短名
    projects = sorted(all_projects(), key=lambda p: (not p.cfg.get("state", {}).get("current_release"),
                                                     (series.membership(p) or {}).get("role") != "master", p.slug))
    names = {p.slug: label(p.cfg.get("project", {}).get("name", p.slug), cfg.get("names", {}).get(p.slug, ""))
             for p in projects}
    prompts, details = readme_brand_details(cfg, set(names))
    heroes = readme_hero(cfg, set(names))
    import cards  # 延迟导入：cards.py 依赖本模块
    cards.reject_config(cfg)  # [readme.card] 已废弃：展示卡改由封面管理
    raw = (lambda f: staged_bytes(f)) if STAGED_CHECK else (lambda f: f.read_bytes() if f.exists() else None)
    card_cfgs = {p.slug for p in projects if cards.the_cover(p, raw)}  # 设了首页头图封面的品牌
    legacy_anchors = readme_legacy_anchors(cfg, names)
    if projects:
        lines += ["## 品牌", ""]
    if len(projects) > 1:  # 纯文字导航每行两个，给窄屏上的中英双语名称留出空间。
        columns = 2 if cfg.get("navigation") == "text" else 3
        cells = []
        for p in projects:
            rid = p.cfg.get("state", {}).get("current_release")
            img = ""
            if rid and cfg.get("navigation") != "text":
                ldir = p.release_dir(rid) / "layouts"
                src = layout_src(p, ldir, "primary", exists) or (ldir / "primary.svg").relative_to(PROJECTS).as_posix()
                img = (f'<a href="#{brand_anchor(p.slug)}"><img src="{src}" alt="{html.escape(names[p.slug])}" '
                       f'height="56"></a><br>')
            size = f'width="{100 // columns}%"'
            if columns == 2 and p is projects[-1] and len(projects) % 2:
                size = 'colspan="2"'
            cells.append(f'<td align="center" {size}>{img}{brand_link(p.slug)}</td>')
        lines += ["<table>", *("<tr>" + "".join(cells[i:i + columns]) + "</tr>" for i in range(0, len(cells), columns)),
                  "</table>", ""]
    for p in projects:
        st = p.cfg.get("state", {})
        rid = st.get("current_release")
        if p is not projects[0]:  # 品牌之间的分隔线
            lines += ["---", ""]
        lines += [f'<a name="{brand_anchor(p.slug)}"></a>', ""]
        for anchor in legacy_anchors.get(p.slug, []):
            lines += [f'<a name="{html.escape(anchor)}"></a>', ""]
        lines += [f"### {markdown_text(names[p.slug])}", ""]
        if p.slug in prompts and (rid or cfg.get("links", {}).get(p.slug)):
            lines += [download_prompt(prompts[p.slug]), ""]
        if p.slug in heroes and p.slug in card_cfgs:
            raise LogoError(f"repository.toml [readme.hero] {p.slug} 与首页头图封面冲突：头图只记一处，"
                            f"删掉 [readme.hero] 中的 {p.slug}，或 {cli_prefix()} cover select {p.slug} --readme --clear --decision <编号>")
        if not rid:
            if p.slug in heroes or p.slug in card_cfgs:
                raise LogoError(f"{p.slug} {p.no_current_release_text()}，不能指定头图（[readme.hero] 或首页头图封面）")
            lines += [p.no_current_release_text() + "。", ""]
            if details.get(p.slug):
                lines += [*html_table(details[p.slug]), ""]
            continue
        ldir = p.release_dir(rid) / "layouts"
        latest = p.dir / "latest" / latest_name(p.slug, "primary", "color")
        # 头图默认是静态主版；[readme.hero] 可改用选定的动态标志（不播放动画时显示的就是完整标志）
        hero = hero_motion(p, heroes[p.slug], exists) if p.slug in heroes else None
        slogan = read_release_slogan(p.release_dir(rid), read)
        if p.slug in card_cfgs:  # 展示卡（宣传资料，来自首页头图封面）取代头图和头图下的标语图
            lines += [*cards.readme_picture(p, f"{names[p.slug]} 宣传图", exists), ""]
        else:
            src = motion_src(p, *hero, exists) if hero else (
                layout_src(p, ldir, "primary", exists) or (ldir / "primary.svg").relative_to(PROJECTS).as_posix())
            lines += [f'<a href="{src}"><img src="{src}" alt="{html.escape(names[p.slug])}" height="200"></a>', ""]
        import taglines  # 延迟导入：taglines.py 依赖本模块
        if p.slug not in card_cfgs and (  # 选定的独立标语图优先，否则用发布里的 tagline.svg；深色页面用反白版
                tagline := taglines.readme_image(p, ldir, next(iter(slogan.values()), "标语"), exists, raw)):
            lines += [tagline, ""]
        m = series.membership(p)
        if m:
            role = (f'<a href="_series/{m["id"]}/series.md">{series_label(m["id"])}</a>'
                    f' 系列的{series.ROLES.get(m.get("role"), "?")}')
        else:
            role = "独立品牌"
        rdir = f"{p.slug}/releases/{rid}"
        primary = layout_src(p, ldir, "primary", exists) or (ldir / "primary.svg").relative_to(PROJECTS).as_posix()
        extra = dict(details.get(p.slug, []))
        rows = []
        if p.slug in card_cfgs:
            height, minimum = snippet_height(p.release_dir(rid), False, 96, read)
            if minimum is None and warnings is not None:
                warnings.append(f"{rdir}/guide.md：无法确定主标志最小宽度。首页信息表暂按 {height}px 高显示，"
                                "请对照指南核实实际显示尺寸。")
            # GitHub 表格的上下内边距很小，在标志与表格边线、说明之间各留一行。
            rows.append(f'<tr><td colspan="2" align="center"><br><a href="{primary}"><img src="{primary}" '
                        f'alt="{html.escape(names[p.slug])}" height="{height}"></a><br><br><sub>点击表内标志打开主版 SVG 原件。'
                        '表格上方的展示卡仅供宣传，不能用作标志或标志组合。</sub></td></tr>')
        rows.append(info_row("品牌关系", role))
        if "用途" in extra:
            rows.append(info_row("用途", extra["用途"]))
        if slogan:  # 第一行加粗，拼音用小字
            text = [f"<sub>{slogan_html(v)}</sub>" if k == "拼音" else
                    f"<b>{slogan_html(v)}</b>" if i == 0 else slogan_html(v)
                    for i, (k, v) in enumerate(slogan.items())]
            rows.append(info_row("标语", "<br>".join(text)))
        if (sub := read_release_subslogan(p.release_dir(rid), read)):
            rows.append(info_row("副标语", "<br>".join(f"<sub>{slogan_html(v)}</sub>" if k.endswith("拼音") else slogan_html(v)
                                                     for k, v in sub.items())))
        rows.append(info_row("当前发布", f'<a href="{rdir}/release.md">{rid} 发布说明</a> · <a href="{rdir}/guide.md">使用指南</a>'))
        take = []
        for mode, title in MODE_NAMES.items():
            path = p.dir / "latest" / latest_name(p.slug, "primary", mode)
            if exists(path):
                if mode == "reversed":
                    title += "（用于深色背景）"
                take.append(f'<a href="{path.relative_to(PROJECTS).as_posix()}">{title}</a>')
        if exists(latest):
            take.append(f'<a href="{p.slug}/latest/">当前版本文件</a>')
        rows.append(info_row("查看文件", " · ".join(take) or f'<a href="{primary}">主版</a>'))
        if "链接" in extra:
            rows.append(info_row("链接", extra["链接"]))
        if (lockup := layout_src(p, ldir, "slogan", exists)):
            alt = html.escape(" ".join([names[p.slug], *list(slogan.values())[:1]]))
            rows.append(info_row("标语组合版", readme_item(lockup, "标志与标语", alt, [])))
        rows += item_rows("应用图标", readme_icons(p, exists))
        rows += item_rows("动态标志", readme_motions(p, exists, hero[0] if hero else None))  # 直接用作头图的不重复
        lines += ["<table>", *rows, "</table>", ""]
        for fid in layout_font_ids(ldir, exists, read) + (cards.card_fonts(p, raw) if p.slug in card_cfgs else []):
            used_fonts[fid] = None
    series_lines = []
    for sid, s in groups.items():
        members = sorted(series.members(sid), key=lambda x: (x[1] != "master", x[0].slug))
        if not members:
            continue
        key = s.get("architecture")
        # 公开首页直接解释品牌关系。看板和系列命令仍显示管理用的分类名。
        rows = [("系列", f'<a href="_series/{sid}/series.md">{series_label(sid)}</a>')]
        if note := series.ARCHITECTURE_NOTES.get(key):
            rows.append(("设计约定", note))
        for role, title in series.ROLES.items():
            if (who := [brand_link(p.slug) for p, r in members if r == role]):
                rows.append((title, "、".join(who)))
        series_lines += [*html_table(rows), ""]
    if series_lines:
        lines += ["## 系列", "", *series_lines]
    fonts = {f["id"]: f for f in load_fonts()}
    if used_fonts:
        lines += ["## 标志所用字体", ""]
        lines += [font_line(fid, fonts) for fid in used_fonts] + [""]
    if cfg.get("notice", "").strip():
        if prompts:
            lines += [f'<a name="{NOTICE_ANCHOR}"></a>', ""]
        lines += ["## 使用声明", "", cfg["notice"].strip(), ""]
    lines += ["---", "", "项目进度见 [PROJECTS.md](PROJECTS.md)。"]
    return "\n".join(lines) + "\n"


def cmd_index(a) -> None:
    import indexing
    indexing.generate(preview=a.preview, confirm=a.confirm)


def cmd_check(a) -> None:
    """scope=system/projects 供两个仓库的 pre-commit 钩子使用；默认 all 检查全部。"""
    errors: list[str] = []
    warnings: list[str] = []
    system_only = a.system_only
    scope = "system" if system_only else a.scope
    if system_only:
        # 在配置解析前拦截文件及上级目录的链接，不能等到扫描提交内容时再报错。
        import covers
        for path in (FONTS_TOML, TARGETS_TOML, covers.PLATFORMS_TOML):
            if path.resolve() != path:
                raise LogoError(f"{path.relative_to(ROOT)}: 系统检查不跟随符号链接")
    global STAGED_CHECK, STAGED_SYSTEM
    staged_project_paths.cache_clear()
    STAGED_CHECK = a.staged and scope == "projects"
    STAGED_SYSTEM = a.staged and scope == "system"
    if a.staged and scope == "all":
        raise LogoError("--staged 需要配合 --scope system 或 --scope projects（由各仓库的钩子传入）")
    has_projects = not system_only and projects_repo_ready()
    projects: list[Project] | None = None
    tree_problem = getattr(a, "project_selection_error", "")
    if has_projects and not tree_problem:
        import repositories
        try:
            repositories.validate_tree(PROJECTS)
        except LogoError as e:
            if scope != "system":
                raise
            tree_problem = str(e)
    if tree_problem:
        warnings.append(f"[设计仓库] {tree_problem}，已跳过项目内容检查")
    elif not system_only and not has_projects:
        if scope == "projects" or a.slug:
            raise LogoError(missing_repo_hint())
        if not other_ready_repos():
            warnings.append(f"未找到设计仓库 {rel(PROJECTS)}/（运行 {cli_prefix()} setup 初始化），已跳过项目检查")
        elif scope != "system":  # 默认仓库不用时不打扰系统提交；手动检查时提示它查的是哪个仓库
            warnings.append(f"{missing_repo_hint()}；本次只检查了系统")
    elif has_projects:
        staged = a.staged and scope == "projects"
        perr: list[str] = []
        try:
            import repositories
            repositories.check_selected(perr, staged)
            projects = [Project(a.slug)] if a.slug else all_projects()
            for p in projects:
                check_project(p, perr, warnings, staged)
            if not a.slug:
                board = staged_bytes(PROJECTS_MD) if staged else PROJECTS_MD.read_bytes() if PROJECTS_MD.exists() else None
                try:
                    stale = board != build_index().encode("utf-8")
                except LogoError as e:  # 项目配置损坏时看板无法生成；具体原因已由 check_project 报出
                    stale = False
                    perr.append(f"{rel(PROJECTS_MD)} 无法生成：{e}")
                if stale:
                    msg = f"{rel(PROJECTS_MD)} 不是最新，请运行 {cli_prefix()} index --preview 核对后再生成"
                    (perr if staged else warnings).append(msg)
                readme = staged_bytes(README_MD) if staged else README_MD.read_bytes() if README_MD.exists() else None
                try:
                    want = build_readme(warnings)
                    if want is None and readme is not None:
                        (perr if staged else warnings).append(
                            f"{rel(README_MD)} 只能由 {cli_prefix()} index 生成，请先核实原文与维护来源，再配置 [readme] 或迁移原文")
                    elif want is not None and readme != want.encode("utf-8"):
                        (perr if staged else warnings).append(
                            f"{rel(README_MD)} 不是最新，请运行 {cli_prefix()} index --preview 核对后再生成")
                except LogoError as e:
                    perr.append(f"{rel(README_MD)} 无法生成：{e}")
                if not staged:
                    try:
                        warnings.extend(readme_hero_warnings())
                    except LogoError:
                        pass  # 配置错误已在上面报告
                try:
                    if (gaps := notice_gaps()):
                        warnings.append(f"{rel(PROJECTS / 'repository.toml')} 的使用声明逐项列出了授权图样，但没有提到："
                                        f"{'、'.join(gaps)}；如需纳入授权，与许可人确认后在 [readme] notice 中补上")
                except LogoError:
                    pass  # 配置错误已在上面报告
                check_stray_files("projects", perr, warnings)
                if ((PROJECTS / "_visual").exists() or
                        any(p.startswith("_visual/") for p in staged_project_paths()) or
                        (not staged and repositories.visual_enabled(PROJECTS))):
                    import asset_catalog
                    asset_catalog.check(perr, warnings, staged)
                check_new_docs(staged, perr, warnings)
                import series  # 延迟导入：series.py 依赖本模块
                series.check_series(perr, warnings)
                import covers  # 延迟导入：covers.py 依赖本模块
                covers.check_family_covers(perr, warnings, staged)
                check_secrets("projects", staged, perr)
        except (LogoError, OSError) as e:
            if scope != "system":
                raise
            perr.append(f"项目检查中断：{e}")  # 系统提交不受设计仓库内容影响，只提醒
        if scope != "system":
            check_immutability(staged, perr)
            errors.extend(perr)
        else:
            # 系统提交不因项目仓库工作区里未完成的内容被拦截，但要让人看到
            warnings.extend(f"[设计仓库] {e}" for e in perr)
    if not a.slug:
        check_fonts(errors, warnings)
        if scope != "projects":
            required = {tpl for _, tpl in DOC_TEMPLATES} | {
                "project.toml", "blank.svg", "projects.gitignore", "visual.gitignore", "font-license-review.md"}
            if a.staged:
                indexed = set(git("ls-files", "-z", "--cached", "--", "templates").stdout.decode().split("\0"))
            for name in sorted(required):
                if a.staged and f"templates/{name}" not in indexed:
                    errors.append(f"暂存区系统模板缺失：templates/{name}，请核对本次提交")
                elif not (TEMPLATES / name).is_file():
                    errors.append(f"系统模板缺失：templates/{name}，请从 Git 恢复")
            check_stray_files("system", errors, warnings)
            check_secrets("system", a.staged, errors)
        if not a.staged:  # 以下只在手动检查时运行，不拖慢提交
            check_hooks(warnings, system_only=system_only)
            if not system_only:
                import importer  # 延迟导入：importer.py 依赖本模块
                importer.check_inbox(warnings)
            check_backup(warnings, system_only=system_only)
            if has_projects and scope != "system":
                check_history(warnings)
        try:
            warnings.extend(profile_warnings())
            import covers  # 延迟导入：covers.py 依赖本模块
            covers.check_platforms(errors, warnings)
        except LogoError as e:
            errors.append(str(e))
    for w in warnings:
        print(f"⚠ {w}")
    for e in errors:
        if e.endswith(ROOT_SIZE_ISSUE):
            e = e.removesuffix(ROOT_SIZE_ISSUE) + "请移除最外层 <svg> 的宽高属性（width/height），用 viewBox 定义画布"
        print(f"✗ {e}")
    if errors:
        print(f"\n检查未通过：{len(errors)} 个错误，{len(warnings)} 个提醒")
        sys.exit(1)
    print(f"检查通过（{len(warnings)} 个提醒）")


# ---------------------------------------------------------------------------
# 命令：selftest
# ---------------------------------------------------------------------------
def staged_test_copy(dest: Path) -> str:
    """从单一 Git 树提取普通文件，不复制工作区代码或执行检出过滤器。"""
    result = git("write-tree", check=False)
    if result.returncode:
        raise LogoError("无法固定系统暂存树，请检查 Git 状态和未解决的冲突")
    tree = result.stdout.decode().strip()
    names = []
    for entry in git("ls-tree", "-rz", tree).stdout.split(b"\0"):
        if not entry:
            continue
        meta, raw = entry.split(b"\t", 1)
        mode, _, oid = meta.decode().split()
        name = os.fsdecode(raw)
        if mode not in ("100644", "100755") or not path_allowed(name, "system"):
            raise LogoError(f"暂存树包含非普通文件或白名单外路径：{name}")
        path = dest / name
        path.parent.mkdir(parents=True, exist_ok=True)
        blob = git("cat-file", "blob", oid, check=False)
        if blob.returncode:
            raise LogoError(f"无法读取暂存文件：{name}")
        with path.open("xb") as f:
            f.write(blob.stdout)
        if mode == "100755":
            path.chmod(0o755)
        names.append(name)
    if not any((dest / "tests").glob("test_*.py")):
        raise LogoError("系统暂存树中缺少测试，无法自测")

    # 夹具会从测试根目录查询 Git 文件清单。只在临时目录建索引，再核对提取的文件树。
    env = git_env(dest)
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")

    def local(*args: str) -> bytes:
        r = subprocess.run(["git", *args], cwd=dest, env=env, capture_output=True)
        if r.returncode:
            raise LogoError(f"无法准备自测副本：git {args[0]} 失败")
        return r.stdout

    local("init", "-q", "--object-format=" + ("sha256" if len(tree) == 64 else "sha1"))
    local("update-index", "--add", "--", *names)
    if local("write-tree").decode().strip() != tree:
        raise LogoError("自测副本和系统暂存树不一致")
    # 测试夹具会运行 setup。它们的 pip 必须指向独立环境，不能改写开发者的 .venv。
    r = subprocess.run([sys.executable, "-I", "-m", "venv", str(dest / ".venv")], env=env)
    if r.returncode:
        raise LogoError("创建暂存自测的临时 Python 环境失败")
    for font in FONTS_DIR.glob("*/*"):
        if FONT_BINARY_RE.search(font.name) and font.resolve() == font and font.is_file():
            target = dest / font.relative_to(ROOT)
            if target.parent.is_dir():
                shutil.copyfile(font, target)
    return tree


def run_selftests(a, root: Path) -> int:
    """默认多进程并行，-j 1 串行。测试模块和夹具都从同一副本读取。"""
    jobs = a.jobs if a.jobs is not None else min(os.cpu_count() or 1, 8)
    if jobs <= 1:
        cmd = [sys.executable, "-m", "unittest", *(a.tests or ["discover", "-s", str(root / "tests")])]
        if a.verbose:
            cmd.append("-v")
    else:
        cmd = [sys.executable, str(root / "tests" / "parallel.py"), "-j", str(jobs), *(["-v"] if a.verbose else []), *a.tests]
    env = git_env(root)
    if a.staged:
        # 可复用已安装的依赖，但不能从用户 PYTHONPATH 加载未暂存的测试或模块。
        env = {k: v for k, v in env.items() if not k.startswith(("PYTHON", "PIP_"))}
        libs = dict.fromkeys(sysconfig.get_path(k) for k in ("purelib", "platlib"))
        env.update(PYTHONPATH=os.pathsep.join(libs), PYTHONNOUSERSITE="1",
                   PIP_CONFIG_FILE=os.devnull, PIP_NO_INDEX="1", PIP_DISABLE_PIP_VERSION_CHECK="1")
    return subprocess.run(cmd, cwd=root / "tests", env=env).returncode


def cmd_selftest(a) -> None:
    if not a.staged:
        sys.exit(run_selftests(a, ROOT))
    with tempfile.TemporaryDirectory(prefix="yinxia-staged-") as tmp:
        dest = Path(tmp).resolve()
        tree = staged_test_copy(dest)
        print(f"自测系统暂存树：{tree}", flush=True)
        code = run_selftests(a, dest)
        if git("write-tree", check=False).stdout.decode().strip() != tree:
            raise LogoError("自测期间系统暂存树发生变化，请核对后重新验证")
        sys.exit(code)


# ---------------------------------------------------------------------------
# 命令：setup
# ---------------------------------------------------------------------------
def cmd_setup(a) -> None:
    run(["git", "-C", str(ROOT), "config", "core.hooksPath", ".githooks"])
    print("已启用系统仓库钩子（.githooks/pre-commit）")
    import repositories
    init_board = False
    if not projects_repo_ready() and not getattr(a, "repo_selected", False) and (others := other_ready_repos()):
        # 已经在用别的设计仓库时，不重建未初始化（多半是有意删除）的默认仓库
        print(f"未创建设计仓库 {REPOSITORY_ID}（{rel(PROJECTS)}/ 不存在）；已有仓库：{'、'.join(others)}。"
              f"需要时 ./logo --repo {REPOSITORY_ID} setup 创建，或 ./logo repo use {others[0]} 切换本机默认")
    else:
        repositories.setup_data_repository(PROJECTS)
        print(f"已启用设计仓库 {REPOSITORY_ID} 的钩子（{rel(PROJECTS)}）")
        init_board = True
    venv = ROOT / ".venv"
    if not venv.exists():
        run([sys.executable, "-m", "venv", str(venv)])
        print("已创建 .venv")
    print("正在安装 Python 依赖……")
    run([str(venv / "bin" / "pip"), "install", "-q", "-r", str(ROOT / "tools" / "requirements.txt")])
    if init_board:  # 保留可用的环境，旧看板缺失时才能按提示预览并恢复
        import indexing
        indexing.generate(board_only=True)
    for tool in ("resvg", "magick"):
        if not shutil.which(tool):
            print(f"⚠ 未找到 {tool}，请用 Homebrew 安装")
    missing = [f["id"] for f in load_fonts() if font_status(f) != "已就绪"]
    if missing:
        print(f"⚠ 以下字体尚未下载：{', '.join(missing)}；需要时运行 ./logo fonts fetch [id…]")
    print("环境就绪")


# ---------------------------------------------------------------------------
# 入口
# ---------------------------------------------------------------------------
def build_parser(*, with_notice: bool = False, with_assets: bool = False) -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="logo", description=f"{SYSTEM_DISPLAY_NAME} 项目管理工具")
    ap.add_argument("--repo", dest="repository", help="指定本次使用的设计仓库。省略时用本机选定的仓库，初始值为 default。")
    ap.add_argument("--repo-path", help=argparse.SUPPRESS)
    sub = ap.add_subparsers(dest="cmd", required=True, metavar="<命令>")

    s = sub.add_parser("setup", help="安装依赖并启用 Git 钩子")
    s.set_defaults(fn=cmd_setup)

    s = sub.add_parser("new", help="新建项目")
    s.add_argument("slug", help="项目短名（小写英文/数字/短横线）")
    s.add_argument("--name", help="项目显示名称，可用中文")
    s.add_argument("--series", help="所属系列（先用 ./logo series new 创建）；独立项目不填")
    s.add_argument("--role", choices=["master", "sub"], help="master 母品牌（每个系列最多一个） / sub 子品牌（可有多个）")
    s.add_argument("--targets", help="生成目标，逗号分隔（默认 svg,favicon）：" + ", ".join(TARGET_NAMES))
    s.set_defaults(fn=cmd_new)

    s = sub.add_parser("direction", help="新建设计方向")
    s.add_argument("slug")
    s.add_argument("letter", help="方向编号，单个大写字母，如 A")
    s.add_argument("name", help="方向英文短名，如 mountain")
    s.add_argument("--title", help="方向中文标题")
    s.set_defaults(fn=cmd_direction)

    s = sub.add_parser("version", help="在某方向下新建版本")
    s.add_argument("slug")
    s.add_argument("direction", help="方向编号，如 A")
    s.add_argument("--from", dest="based_on", help="基于哪个版本，如 B-v002（默认：该方向最新版本）")
    s.add_argument("--blank", action="store_true", help="从空白画布开始")
    s.add_argument("--from-master", action="store_true",
                   help="统一型或背书型的子品牌可从母品牌的主版起稿，所用发布号以子品牌的记录为准")
    s.add_argument("--inspired-by", help="灵感来源的概念图编号，如 001 或 001-mountain（须先用 ./logo concept 登记）")
    s.set_defaults(fn=cmd_version)

    s = sub.add_parser("concept", help="登记概念灵感图（含提示词）")
    s.add_argument("slug")
    s.add_argument("image", help="图片路径")
    s.add_argument("--name", required=True, help="英文短名")
    s.add_argument("--prompt", required=True, help="生成提示词或来源说明")
    s.add_argument("--tool", default="generate_image", help="生成工具")
    s.set_defaults(fn=cmd_concept)

    s = sub.add_parser("decision", help="新建决策记录")
    s.add_argument("slug")
    s.add_argument("name", help="英文短名，如 select-direction-a")
    s.add_argument("--title", help="中文标题")
    s.set_defaults(fn=cmd_decision)

    s = sub.add_parser("release", help="新建发布（定稿版式集）")
    s.add_argument("slug")
    s.add_argument("--from", dest="based_on", required=True, help="指定要沿用的设计稿（如 A-v004）或已有发布（如 r1）")
    s.set_defaults(fn=cmd_release)

    s = sub.add_parser("state", help="查看或更新项目状态")
    s.add_argument("slug")
    s.add_argument("assignments", nargs="*", help="key=value，如 stage=iterating selected_version=A-v003")
    s.set_defaults(fn=cmd_state)

    summary = "把文字转成 SVG 路径（转曲），仅限已登记的字体"
    s = sub.add_parser("outline", help=summary, description=summary)
    s.add_argument("--font", required=True, help="fonts.toml 中的字体 id")
    s.add_argument("--text", required=True, help="要转曲的文字；以 - 开头时须写成 --text=-文字")
    s.add_argument("--size", type=float, default=100, help="字号（SVG 单位）")
    s.add_argument("--tracking", type=float, default=0, help="字间距（SVG 单位）")
    s.add_argument("--fill", required=True, help="填充色（须在项目色板中）")
    s.add_argument("--project", help="项目短名：校验填充色在色板中，并把字体自动写入该项目的 [fonts] used")
    s.add_argument("--no-kern", action="store_true", help="关闭字体对特定字符组合的字距调整（等同 --features=-kern），不影响 --tracking 设置的间距")
    s.add_argument("--features", help="OpenType 特性，逗号分隔：calt 开启、-kern 关闭、cv05=2 选替代；"
                                      "默认只开字距，连字与上下文替换关闭。以 - 开头时须写成 --features=-kern")
    s.add_argument("--lang", help="语言标签，影响地区字形（如 zh-Hans、zh-Hant）；默认按文字推断")
    s.add_argument("--svg", help="输出为独立 SVG 文件；不填则输出 <path> 片段")
    s.set_defaults(fn=cmd_outline)

    s = sub.add_parser("fonts", help="查看已登记字体、下载并校验（字体文件不进 Git）、创建授权复核")
    s.add_argument("action", nargs="?", choices=["list", "fetch", "review"], default="list",
                   help="list 查看；fetch 下载并校验；review 为非开源字体创建授权复核记录")
    s.add_argument("ids", nargs="*", help="字体 ID。list 和 fetch 省略时处理全部字体，review 必须指定一款。")
    s.set_defaults(fn=cmd_fonts)

    summary = "预览设计稿或版式的彩色、单色、反白、小尺寸、剪影、模糊、左右镜像和旋转 180° 效果。指定发布号时汇总版式、App 图标和头像"
    s = sub.add_parser("preview", help=summary, description=summary)
    s.add_argument("slug")
    s.add_argument("target", help="A-v001、r1（全部版式）、r1/icon 或 SVG 路径")
    s.set_defaults(fn=cmd_preview)

    s = sub.add_parser("compare", help="生成多版本对比图（默认各方向最新版本）")
    s.add_argument("slug")
    s.add_argument("ids", nargs="*", help="版本号列表")
    s.add_argument("--mode", default="color", help="配色：color（默认）/ mono / reversed；先看单色更容易比较结构")
    s.set_defaults(fn=cmd_compare)

    s = sub.add_parser("export", help="按需生成 Logo 资产到 dist/（不提交）")
    s.add_argument("slug")
    s.add_argument("targets", nargs="*", help=f"目标（默认项目 [export] targets）：{', '.join(TARGET_NAMES)}")
    s.add_argument("--release", help="发布号（默认 current_release）")
    s.add_argument("--list", action="store_true", help="列出可用目标及项目已声明的目标")
    s.set_defaults(fn=cmd_export)

    summary = "按当前发布和生效的设计更新 latest/ 中供外部引用的固定副本，并删除不再生成的 *-latest.svg。请先核对引用，更新后与相关改动一起提交。"
    s = sub.add_parser("latest", help=summary, description=summary)
    s.add_argument("slug")
    s.set_defaults(fn=cmd_latest)

    s = sub.add_parser("render", help="按需生成单张图：任意版式、配色、尺寸（输出到 dist/，不提交）")
    s.add_argument("slug")
    s.add_argument("layout", nargs="?", default="primary",
                   help="primary（默认）、icon、horizontal、wordmark-cn、wordmark-en、wordmark-pinyin、slogan（标志和标语组合）、tagline（仅标语），或导出用的 app-icon、avatar")
    s.add_argument("--mode", help="color（默认）/ mono / reversed；app-icon / avatar 按导出来源原样（自动排版由 [export] icon_mode 决定）")
    s.add_argument("--size", type=int, default=1024)
    s.add_argument("--format", choices=["png", "svg"], default="png")
    s.add_argument("--release", help="发布号（默认 current_release）")
    s.set_defaults(fn=cmd_render)

    s = sub.add_parser("check", help="检查规范、不可变规则与导出一致性", allow_abbrev=False)
    s.add_argument("--all-repos", action="store_true", help="检查系统与所有已登记设计仓库")
    s.add_argument("slug", nargs="?")
    s.add_argument("--staged", action="store_true", help="检查暂存区（供 pre-commit 使用）")
    scope = s.add_mutually_exclusive_group()
    scope.add_argument("--scope", choices=["all", "system", "projects"], default="all",
                       help="all（默认）、system（系统提交，仍报告设计仓提醒）、projects（设计仓提交）")
    scope.add_argument("--system-only", action="store_true", help="仅查印夏系统，跳过设计仓、登记表、收件箱和设计缓存")
    s.set_defaults(fn=cmd_check)

    s = sub.add_parser("selftest", help="运行系统自动化测试（修改系统后、提交前运行）")
    s.add_argument("--staged", action="store_true", help="在临时副本运行已审查的系统暂存树中的测试")
    s.add_argument("tests", nargs="*", help="只运行指定测试，如 test_unit 或 test_guards.DocsTest")
    s.add_argument("-v", "--verbose", action="store_true")
    s.add_argument("-j", "--jobs", type=int, help="并行进程数（默认 CPU 核心数，最多 8）；-j 1 串行运行，便于排查")
    s.set_defaults(fn=cmd_selftest)

    import covers  # 延迟导入：covers.py 依赖本模块
    covers.register(sub)
    import icons  # 延迟导入：icons.py 依赖本模块
    icons.register(sub)
    import motions  # 延迟导入：motions.py 依赖本模块
    motions.register(sub)
    import gif_check
    gif_check.register(sub)
    # 普通品牌工作及单独的 GIF 复验只需在帮助中列出入口，不加载提示规范或个人设置。
    s = sub.add_parser("notice", help="仅核查面向视频观众的内容提示资产", allow_abbrev=False)
    if with_notice:
        import notice
        notice.register(s)
    s = sub.add_parser("assets", help="查找已创建设计，生成本地画廊，管理独立视觉资产", allow_abbrev=False)
    if with_assets:
        import asset_catalog
        asset_catalog.register(s)
    import taglines  # 延迟导入：taglines.py 依赖本模块
    taglines.register(sub)
    import series  # 延迟导入：series.py 依赖本模块
    series.register(sub)
    import importer  # 延迟导入：importer.py 依赖本模块
    importer.register(sub)
    import handoff  # 延迟导入：handoff.py 依赖本模块
    handoff.register(sub)
    import status  # 延迟导入：status.py 依赖本模块
    status.register(sub)
    import repositories
    repositories.register(sub)

    summary = "更新 PROJECTS.md 和启用 [readme] 时的整页 README.md，未确认的改动会阻止写入"
    s = sub.add_parser("index", help=summary, description=summary)
    mode = s.add_mutually_exclusive_group()
    mode.add_argument("--preview", action="store_true", help="只读查看两份输出、差异及本次确认摘要")
    mode.add_argument("--confirm", metavar="摘要", help="已核实并同意替换时，传入同一仓库此次预览的摘要")
    s.set_defaults(fn=cmd_index)
    return ap


# 不需要已初始化设计仓库的命令：管理、检查、字体与转曲（输出到缓存）、收件箱查看，以及封面平台与通用交接 skill
NO_REPO_COMMANDS = {"repo", "selftest", "setup", "check", "fonts", "outline", "inbox"}
NO_REPO_SUBCOMMANDS = {("cover", "platforms"), ("handoff", "skill"), ("motion", "rules")}


def needs_design_repo(args) -> bool:
    sub = getattr(args, f"{args.cmd}_cmd", None)
    return args.cmd not in NO_REPO_COMMANDS and (args.cmd, sub) not in NO_REPO_SUBCOMMANDS


def writes_project_config(args) -> bool:
    """在首次读取配置、核对评审或导入预演前锁定，直至配置和相应记录全部写完。"""
    if args.cmd == "assets":
        return args.assets_cmd not in {"find", "show", "gallery"}
    if args.cmd == "outline":
        return bool(args.project)
    if args.cmd in {"new", "direction", "version", "state", "release", "import"}:
        return True
    sub = getattr(args, f"{args.cmd}_cmd", None)
    # 封面导入也会调用封面起稿，沿用系列骨架时须把字体登记在项目配置中。
    return (args.cmd, sub) in {("series", "add"), ("series", "sync"), ("tagline", "version"),
                               ("cover", "new"), ("cover", "import")}


def main(argv: list[str] | None = None) -> None:
    try:
        import repositories
        selection = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
        group = selection.add_mutually_exclusive_group()
        group.add_argument("--repo")
        group.add_argument("--repo-path")
        selected, rest = selection.parse_known_args(sys.argv[1:] if argv is None else argv)
        if rest[:1] == ["notice"]:
            if selected.repo is not None or selected.repo_path is not None:
                raise LogoError("notice 不接受设计仓库选择")
            args = build_parser(with_notice=True).parse_args(rest)
            return args.fn(args)
        if rest[:1] == ["verify-gif"]:
            if selected.repo is not None or selected.repo_path is not None:
                raise LogoError("verify-gif 只读取指定文件，不接受设计仓库选择")
            args = build_parser().parse_args(rest)
            return args.fn(args)
        # 先解析帮助，避免只查参数时选择设计仓。双横线之后的同名文件仍按位置参数处理。
        options = rest[:rest.index("--")] if "--" in rest else rest
        if "-h" in options or "--help" in options:
            return build_parser(with_assets=rest[:1] == ["assets"]).parse_args(rest)
        # 需在按 active 选择仓库和检查缓存之前分流。旧 --scope system 保留设计仓提醒。
        if rest[:1] == ["check"] and "--system-only" in rest:
            args = build_parser().parse_args(rest)
            if not args.system_only or selected.repo or selected.repo_path or args.slug or args.all_repos:
                raise LogoError("--system-only 不能与项目名、仓库选择或 --all-repos 同时使用")
            return cmd_check(args)
        if rest[:1] == ["selftest"] and "--staged" in rest:
            if selected.repo or selected.repo_path:
                raise LogoError("selftest --staged 只验证系统仓库，不接受设计仓库选择")
            return cmd_selftest(build_parser().parse_args(rest))
        management = bool(rest and rest[0] in ("repo", "selftest", "--help", "-h")) or "--all-repos" in rest
        system_check = rest[:1] == ["check"] and ("--scope=system" in rest or any(
            rest[i:i + 2] == ["--scope", "system"] for i in range(len(rest))))
        selection_error = ""
        if management and not (selected.repo or selected.repo_path):
            repositories.bind("default", (ROOT / "projects").resolve())
        else:
            try:
                repositories.configure(selected.repo, selected.repo_path)
            except LogoError as e:
                if not system_check:
                    raise
                selection_error = str(e)
                repositories.bind("default", (ROOT / "projects").resolve())
        args = build_parser(with_assets=rest[:1] == ["assets"]).parse_args(rest)
        args.project_selection_error = selection_error
        args.repo_selected = bool(selected.repo or selected.repo_path)
        if getattr(args, "project_only", False) and (not args.slug or args.all_repos):
            raise LogoError("--project-only 必须指定一个项目，不能与 --all-repos 一起使用")
        if getattr(args, "all_repos", False):
            if selected.repo or selected.repo_path:
                raise LogoError("--all-repos 与单个仓库选择不能同时使用")
            return repositories.all_repositories(args)
        if args.cmd not in ("repo", "selftest", "check"):
            repositories.validate_tree(PROJECTS)
        if args.cmd not in ("repo", "selftest"):
            try:
                repositories.validate_cache()
            except LogoError as e:
                if not system_check:
                    raise
                args.project_selection_error = args.project_selection_error or str(e)  # 跳过项目检查，也就不写缓存
        if needs_design_repo(args) and not projects_repo_ready():
            raise LogoError(missing_repo_hint())  # 不在未初始化的目录里写看板、系列等文件
        with project_lock() if writes_project_config(args) else nullcontext():
            args.fn(args)
    except LogoError as e:
        print(f"✗ {e}", file=sys.stderr)
        sys.exit(1)
    except OSError as e:
        path = Path(os.fsdecode(e.filename)) if isinstance(e.filename, (str, bytes)) else None
        hint = "（缓存内容可删除后重试）" if path and path.resolve().is_relative_to(ROOT / ".cache") else ""
        print(f"✗ 无法读写 {rel(path) + '：' if path else ''}{e.strerror or e}{hint}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
