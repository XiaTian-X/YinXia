"""标语图：只有标语、不含标志的排版（./logo tagline）。

两种来源可任选其一，也可同时存在：
- 发布版式 releases/rN/layouts/tagline.svg：随标志发布冻结，与该发布严格对应；
- 独立标语图 <slug>/taglines/NNN-名称/vNNN/tagline.svg：单独出版本、迭代，用决策记录选定，不动标志发布。

生效顺序（latest/、仓库首页、引用片段、svg 导出与 render 共用）：选定的独立标语图，且文字与所用发布登记的标语一致
→ 该发布的 tagline.svg → 没有。两种来源都进同一个固定地址 <slug>-tagline[-配色]-latest.svg。
"""
from __future__ import annotations

import html
import json
import re
import tempfile
from pathlib import Path

import logo

TAGLINE_DIR_RE = re.compile(r"^\d{3}-[a-z0-9-]+$")
VERSION_RE = re.compile(r"^v\d{3}$")
FOLLOW_RESULTS = {"follow": "跟进", "keep": "不跟进"}
LINE_GAP = 0.3   # 起稿时行与行之间的空隙（相对首行字号）
SUB_SIZE = 0.48  # 起稿时第二行起的字号（相对首行字号）
MODE_LABELS = {"color": "彩色", "mono": "单色", "reversed": "反白（深色底）"}


# ---------------------------------------------------------------------------
# 读取
# ---------------------------------------------------------------------------
def project_taglines(p: "logo.Project") -> list[Path]:
    return p.asset_groups("tagline", TAGLINE_DIR_RE)


def tagline_dir(p: "logo.Project", ref: str) -> Path:
    hits = [c for c in project_taglines(p) if c.name == ref or c.name.split("-", 1)[0] == ref]
    if len(hits) != 1:
        raise logo.LogoError(f"标语图不存在：{ref}（{logo.cli_prefix()} tagline list {p.slug} 查看）")
    return hits[0]


def tagline_cfg(tdir: Path) -> dict:
    return logo.asset_config(tdir, "tagline")


def tagline_config_text(cfg: dict) -> str:
    """允许切换前先准备好所有配置，按切换后的数据验证生效来源。"""
    c, st = cfg["tagline"], cfg["state"]
    q = lambda v: json.dumps(v, ensure_ascii=False)  # noqa: E731  TOML 基本字符串与 JSON 转义兼容
    return (
        "# 标语图元数据（唯一事实来源），由 ./logo tagline 命令维护，请勿手改\n"
        f'[tagline]\nname = {q(c["name"])}\ntitle = {q(c["title"])}\ncreated = {q(c["created"])}\n\n'
        f'[state]\nrelease = {q(st["release"])}\nselected = {q(st.get("selected", ""))}\n'
        f'pending = {q(st.get("pending", ""))}\nupdated = {q(logo.today())}\n')


def write_tagline_cfg(tdir: Path, cfg: dict) -> None:
    (tdir / "tagline.toml").write_text(tagline_config_text(cfg), encoding="utf-8")


def versions(tdir: Path) -> list[Path]:
    return logo.project_subdirs(tdir, VERSION_RE)


def version_dir(tdir: Path, vid: str) -> Path:
    v = tdir / vid
    if not VERSION_RE.match(vid) or not v.is_dir():
        raise logo.LogoError(f"标语图版本不存在：{tdir.name}/{vid}")
    return v


def version_release(vdir: Path, read=None) -> str:
    return logo.asset_version_release(vdir, read)


def selected_taglines(p: "logo.Project", read=None) -> list[tuple[Path, Path]]:
    """缺少选定记录或原稿时不能擅自回退到发布版式。"""
    out = []
    for tdir in project_taglines(p):
        cfg = logo.asset_config(tdir, "tagline", read)
        if vdir := logo.selected_asset(tdir, "tagline", cfg, read):
            out.append((tdir, vdir))
    return out


def target(p: "logo.Project", ref: str) -> tuple[Path, Path]:
    """001 或 001/v002 → (目录, 版本目录)；省略版本时取选定版本，没有选定则取最新版本。"""
    ref_id, _, vid = ref.partition("/")
    tdir = tagline_dir(p, ref_id)
    vid = vid or tagline_cfg(tdir)["state"].get("selected") or (versions(tdir)[-1].name if versions(tdir) else "")
    if not vid:
        raise logo.LogoError(f"标语图 {tdir.name} 还没有版本（{logo.cli_prefix()} tagline version {p.slug} {tdir.name[:3]}）")
    return tdir, version_dir(tdir, vid)


def slogan_of(p: "logo.Project", rid: str, read=None) -> dict[str, str]:
    """某次发布登记的标语；发布不存在时为空。read(path) 返回字节或 None。"""
    try:
        rdir = p.release_dir(rid)
    except logo.LogoError:
        return {}
    if read is None:
        return logo.read_release_slogan(rdir)
    return logo.read_release_slogan(rdir, lambda f: logo.decode_utf8(read(f) or b"", f))


def same_slogan(a: dict[str, str], b: dict[str, str]) -> bool:
    """比较登记文字，保留小数点和拼音大小写，数字声调按另一份登记的音节核对。"""
    def key(slogan):
        return {k: logo.slogan_letters(v, pinyin=True) if k == "拼音" else logo.slogan_key(v)
                for k, v in slogan.items()}

    if key(a) != key(b):
        return False
    if "拼音" in a:
        for registered, other in ((a["拼音"], b["拼音"]), (b["拼音"], a["拼音"])):
            if not re.fullmatch(logo.pinyin_pattern(registered), logo.slogan_outline_key(other)):
                return False
    return True


def default_read(f: Path) -> bytes | None:
    return f.read_bytes() if f.exists() else None


# ---------------------------------------------------------------------------
# 生效的标语图
# ---------------------------------------------------------------------------
def version_problems(p: "logo.Project", vdir: Path, rid: str, slogan: dict[str, str], text: str,
                     read=None) -> list[str]:
    """跟进后复制的稿件会登记新发布，须沿初始的“基于”记录核对仍沿用的数字。"""
    where = logo.rel(vdir / "tagline.svg")
    reader = read or (logo.staged_bytes if logo.STAGED_CHECK else default_read)

    def required(path: Path) -> str:
        data = reader(path)
        if data is None:
            raise logo.LogoError(f"{where}: 无法核对原稿数字，缺少 {logo.rel(path)}")
        return logo.decode_utf8(data, path)

    def sources():
        source, original = vdir, text
        while True:
            notes = source / "notes.md"
            record = required(notes)
            based = logo.asset_release(record)
            if not logo.RELEASE_RE.fullmatch(based):
                raise logo.LogoError(f"{logo.rel(notes)}: 缺少版本依据的发布，无法核对原稿数字")
            if based == rid:
                if source != vdir:
                    yield slogan, original
            else:
                release = p.dir / "releases" / based / "release.md"
                yield logo.release_slogan(required(release)), original
            base = logo.ASSET_BASE_RE.search(record.partition("\n## ")[0])
            if not base or base[1] >= source.name:
                break
            source = source.parent / base[1]
            original = required(source / "tagline.svg")

    return logo.slogan_problems(slogan, text, where, "tagline", sources=sources())


def effective(p: "logo.Project", ldir: Path, read=None) -> tuple[str, dict] | None:
    """某次发布（ldir 是它的 layouts/）实际使用的标语图 (SVG 文本, 来源)：
    选定的独立标语图（文字须与该发布登记的标语一致）→ 该发布的 tagline.svg → None。read(path) 返回字节或 None。"""
    read = read or default_read
    rdir = ldir.parent
    slogan = logo.read_release_slogan(rdir, lambda f: logo.decode_utf8(read(f) or b"", f))
    if slogan:
        chosen = selected_taglines(p, read)
        if len(chosen) > 1:
            raise logo.LogoError(f"{p.slug} 同时选定多个独立标语图，无法确定生效稿")
        for tdir, vdir in chosen:
            svg = vdir / "tagline.svg"
            data = read(svg)
            if data is None:
                raise logo.LogoError(f"缺少选定稿 {logo.rel(svg)}")
            text = logo.decode_utf8(data, svg)
            release = logo.checked_asset_release(vdir, logo.STAGED_CHECK, read)
            problems = version_problems(p, vdir, rdir.name, slogan, text, read)
            if problems and release != rdir.name:
                # 只有原稿符合其制作依据时，才能将不匹配归因于另一次发布改字。
                original = slogan_of(p, release, read)
                if not version_problems(p, vdir, release, original, text, read):
                    continue
            logo.check_svg(svg, set(p.palette.values()), problems, [], data=data)
            if problems:
                raise logo.LogoError("选定的标语图未通过检查：\n  " + "\n  ".join(dict.fromkeys(problems)))
            return text, {"tagline": tdir.name, "version": vdir.name, "release": release}
    svg = ldir / "tagline.svg"
    data = p.optional_artwork(svg, read)
    if data is not None:
        logo.check_svg_canvas(svg, data)
        return logo.decode_utf8(data, svg), {"layout": f"{rdir.name}/tagline.svg"}
    return None


def case_warnings(p: "logo.Project", ldir: Path, read=None) -> list[str]:
    """生效的标语图与该发布登记的拼音只差大小写时提醒。独立标语图依据的是更早的登记、之后标语改过时不在这里报：
    那由“是否跟进”处理，用户决定不跟进后也不再提醒。"""
    hit = effective(p, ldir, read)
    if not hit:
        return []
    text, origin = hit
    slogan = slogan_of(p, ldir.parent.name, read)
    if "tagline" in origin:
        based = origin["release"]
        if not same_slogan(slogan_of(p, based, read), slogan):
            return []
    return logo.slogan_case_warnings(slogan, text, f"{p.slug} {describe(origin)}")


def describe(origin: dict) -> str:
    if "tagline" in origin:
        return f"独立标语图 {origin['tagline']}/{origin['version']}"
    return f"发布版式 {origin['layout']}"


def mode_texts(p: "logo.Project", ldir: Path, read=None, *, only_mode: str | None = None) -> tuple[dict[str, bytes], dict] | None:
    """生效标语图在各配色下的内容 ({配色: 字节}, 来源)；发布版式的配色覆盖文件 tagline.<配色>.svg 照常优先。"""
    read = read or default_read
    hit = effective(p, ldir, read)
    if not hit:
        return None
    text, origin = hit
    out = {}
    for mode in p.cfg.get("color_modes", {}).get("modes", ["color"]):
        if only_mode is not None and mode != only_mode:
            continue
        override = None
        if mode != "color" and "layout" in origin:
            override = p.optional_artwork(ldir / f"tagline.{mode}.svg", read)
        out[mode] = override if override is not None else logo.recolor_text(text, p.mode_map(mode)).encode("utf-8")
    return out, origin


def file_src(p: "logo.Project", ldir: Path, exists, read) -> str | None:
    """首页引用标语图的地址（相对设计仓库）：latest/ 固定地址，没有时用生效的源文件；都没有时为 None。"""
    hit = effective(p, ldir, read)
    if not hit:
        return None
    latest = p.dir / "latest" / logo.latest_name(p.slug, "tagline", "color")
    if exists(latest):
        return latest.relative_to(logo.PROJECTS).as_posix()
    origin = hit[1]
    src = p.dir / "taglines" / origin["tagline"] / origin["version"] / "tagline.svg" if "tagline" in origin \
        else ldir / "tagline.svg"
    return src.relative_to(logo.PROJECTS).as_posix()


def readme_image(p: "logo.Project", ldir: Path, alt: str, exists, read) -> str | None:
    """首页头图下的标语图（一行 HTML）：深色页面换用 latest/ 里的反白版，与 ./logo latest 打印的引用片段一致；
    没有反白版，或彩色版不是来自 latest/ 时只放一张。没有生效的标语图时为 None。"""
    src = file_src(p, ldir, exists, read)
    if not src:
        return None
    img = f'<img src="{src}" alt="{html.escape(alt)}" height="48">'
    color, dark = (p.dir / "latest" / logo.latest_name(p.slug, "tagline", m) for m in ("color", "reversed"))
    if src == color.relative_to(logo.PROJECTS).as_posix() and exists(dark):
        img = (f'<picture><source media="(prefers-color-scheme: dark)" '
               f'srcset="{dark.relative_to(logo.PROJECTS).as_posix()}">{img}</picture>')
    return f'<a href="{src}">{img}</a>'


def export_sources(p: "logo.Project", ldir: Path) -> dict[str, dict]:
    """manifest 记录 svg 目标里的标语图来自哪里（没有标语图时为空）。"""
    hit = effective(p, ldir)
    return {"tagline": hit[1]} if hit else {}


def stale_delivery(p: "logo.Project") -> bool:
    """当前发布的交付目录里已有 svg 目标，但其中的标语图与现在生效的不一致，需要重新导出。"""
    rid = p.cfg.get("state", {}).get("current_release")
    manifest = p.dir / "dist" / (rid or "") / "manifest.json"
    if not rid or not manifest.exists():
        return False
    try:
        record = json.loads(manifest.read_text(encoding="utf-8")).get("targets", {}).get("svg")
        if not isinstance(record, dict) or "git_head" not in record or record.get("git_head") is None:
            return False
        return (record.get("sources") or {}).get("tagline") != export_sources(p, p.release_dir(rid) / "layouts").get("tagline")
    except (OSError, ValueError, AttributeError, logo.LogoError):
        return False


# ---------------------------------------------------------------------------
# 检查
# ---------------------------------------------------------------------------
def last_cancellation(p: "logo.Project", tdir: Path) -> tuple[str, str] | None:
    """上次取消选定时的去向、当时最新稿号。旧记录只能确定被取消的稿号。"""
    md = tdir / "tagline.md"
    try:
        lines = logo.read_utf8(md).splitlines()
    except (OSError, logo.LogoError):
        return None  # 读不到记录时不隐藏待办，check 会报告原文件的问题。
    for i in range(len(lines) - 1, -1, -1):
        event = re.fullmatch(r"### \d{4}-\d{2}-\d{2} 取消选定 (v\d{3})，(改用(?:发布版式| \d{3}-[a-z0-9-]+/v\d{3}))", lines[i])
        if not event:
            continue
        if i + 1 == len(lines) or not lines[i + 1].startswith("- **决策**："):
            return None
        ref = logo.DECISION_REF_RE.fullmatch(lines[i + 1].removeprefix("- **决策**："))
        if not ref or logo.decision_content_issue(p.dir / "decisions" / ref[1], False):
            return None
        latest = event[1]
        if i + 2 < len(lines) and (m := re.fullmatch(r"- \*\*取消时最新版本\*\*：(v\d{3})", lines[i + 2])):
            latest = m[1]
        return event[2], latest
    return None


def unselected_notice(p: "logo.Project", tdir: Path, vs: list[str]) -> str | None:
    """从未选定的方案和取消后又出的稿件需要征求意见。历史方案仍可在 list 查看。"""
    if not (cancelled := last_cancellation(p, tdir)):
        return f"已有 {len(vs)} 个版本，尚未选定" if vs else "还没有设计版本"
    newer = [v for v in vs if v > cancelled[1]]
    return f"另有较新的稿件 {'、'.join(newer)}，请与用户确认是否采用" if newer else None


def follow_todo(p: "logo.Project", tdir: Path, release: str, cur: str, slogan: dict[str, str]) -> tuple[str, str] | None:
    """check 和 status 共用。取消标语时仍要记录决定，但不能按空标语起稿。"""
    if not cur or not release or cur == release or same_slogan(slogan_of(p, release), slogan):
        return None
    change = "的标语已改" if slogan else "没有登记标语，独立标语图暂不生效"
    result = "follow|keep" if slogan else "keep"
    return (f"当前发布 {cur} {change}（上次核对到 {release}）",
            f'问用户后 {logo.cli_prefix()} tagline follow {p.slug} {tdir.name[:3]} --result {result} --note "…"')


def pending_message(p: "logo.Project", folder: Path, st: dict) -> str:
    msg = f"已决定跟进 {st['pending']} 的标语，待出新版本并选定"
    if st["pending"] == p.cfg["state"].get("current_release"):
        msg += (f"。若用户决定停止跟进，用 {logo.cli_prefix()} tagline follow {p.slug} {folder.name[:3]}"
                ' --result keep --note "用户的决定" 记录')
    return msg


def check_taglines(p: "logo.Project", errors: list[str], warnings: list[str], staged: bool = False) -> None:
    taglines = project_taglines(p)
    if not taglines:
        return
    palette = set(p.palette.values())
    cur = p.cfg.get("state", {}).get("current_release", "")
    cur_slogan = slogan_of(p, cur) if cur and not staged else {}
    committed = set(logo.projects_paths("ls-tree", "-r", "--name-only", "-z", "HEAD")) if staged else set()
    reader = logo.staged_bytes if staged else default_read

    def read(f: Path) -> str:
        return logo.decode_utf8(reader(f) or b"", f)

    chosen = []
    picks, switches = set(), set()
    for tdir in taglines:
        if staged and not logo.staged_dir(tdir):
            continue
        where = logo.rel(tdir)
        missing = [n for n in ("tagline.toml", "tagline.md") if not logo.present(tdir / n, staged)]
        if missing:
            errors.append(f"{where}: 缺少 {'、'.join(missing)}" + ("（未暂存）" if staged else ""))
            if "tagline.toml" in missing:
                continue
        try:
            cfg = tagline_cfg(tdir)
        except logo.LogoError as e:
            errors.append(f"{where}: tagline.toml 无效：{e}")
            continue
        st = cfg["state"]
        sel = st.get("selected", "")
        if sel:
            chosen.append(f"{tdir.name}/{sel}")
        md = tdir / "tagline.md"
        for action, target, ref in logo.check_selection_record(p, md, st, errors, staged):
            if action == "选定":
                picks.add((f"{tdir.name}/{target}", ref))
            elif "/" in target:
                switches.add((target, ref))
        release = st.get("release", "")
        try:
            p.release_dir(release)
        except logo.LogoError as e:
            errors.append(f"{where}: 标语登记的发布无效：{e}")
        drafts = versions(tdir)
        for vdir in drafts:
            if staged and not logo.staged_dir(vdir):
                continue
            for need in ("tagline.svg", "notes.md"):
                if not logo.present(vdir / need, staged):
                    errors.append(f"{logo.rel(vdir)}: 缺少 {need}" + ("（未暂存）" if staged else ""))
            svg = vdir / "tagline.svg"
            if not logo.present(svg, staged):
                continue
            logo.check_svg(svg, palette, errors, warnings, staged)
            dark = vdir / DARK
            if logo.present(dark, staged):
                logo.check_svg(dark, palette, errors, warnings, staged)
                try:
                    if (problem := dark_problem(read(svg), read(dark))):
                        errors.append(f"{logo.rel(dark)}: {problem}")
                except logo.LogoError as e:
                    errors.append(str(e))
            new = svg.relative_to(logo.PROJECTS).as_posix() not in committed
            try:
                vrel = version_release(vdir, reader) or release
                slogan = slogan_of(p, vrel, reader)
                text = read(svg)
                problems = version_problems(p, vdir, vrel, slogan, text, reader)
            except logo.LogoError as e:
                errors.append(str(e))
                continue
            for msg in problems:
                (errors if staged and new else warnings).append(msg + f"（依据 {vrel} 登记的标语）")
        if sel:
            svg = tdir / sel / "tagline.svg"
            if not VERSION_RE.match(sel) or not logo.present(svg, staged):
                errors.append(f"{where}: 选定版本 {sel} 不存在" + ("或没有暂存" if staged else ""))
            elif cur_slogan:
                try:
                    mismatch = version_problems(p, svg.parent, cur, cur_slogan, logo.read_utf8(svg))
                except logo.LogoError as e:
                    errors.append(str(e))
                    mismatch = []
                if mismatch:
                    fallback = "改用发布里的 tagline.svg" if (p.release_dir(cur) / "layouts" / "tagline.svg").exists() \
                        else "首页与 latest/ 暂不显示标语图"
                    msg = f"{where}: 选定的 {sel} 与当前发布 {cur} 登记的标语不一致，暂不生效（{fallback}）"
                    if release == cur:
                        msg += (f"。按新标语 {logo.cli_prefix()} tagline version {p.slug} {tdir.name[:3]} --draft 出版本并选定，"
                                f"或 {logo.cli_prefix()} tagline select {p.slug} --release --decision <编号> 取消选定")
                    warnings.append(msg)
        elif not staged:
            notice = unselected_notice(p, tdir, [v.name for v in drafts])
            if not notice and not st.get("pending"):
                continue
            if notice and cur_slogan and drafts:
                warnings.append(f"{where}: {notice}。给用户看后 {logo.cli_prefix()} tagline select {p.slug} {tdir.name[:3]} <版本> --decision <编号>")
        if not staged and (todo := follow_todo(p, tdir, release, cur, cur_slogan)):
            warnings.append(f"{where}: {todo[0]}。{todo[1]}")
        if st.get("pending") and cur_slogan:
            warnings.append(f"{where}: {pending_message(p, tdir, st)}")
    for target, ref in sorted(switches - picks):
        errors.append(f"{p.slug}: 缺少改用 {target} 的选定记录（decisions/{ref}），请一起提交切换两端的配置和说明")
    if len(chosen) > 1:
        errors.append(f"{logo.rel(p.dir / 'taglines')}: 同时只能选定一个标语图，现在有 {'、'.join(chosen)}；"
                      f"用 {logo.cli_prefix()} tagline select 重新选定")


def todos(p: "logo.Project") -> list[tuple[str, str]]:
    """./logo status 的标语图待办 [(说明, 命令)]；只读、不渲染。"""
    taglines = project_taglines(p)
    if not taglines:
        return []
    out = []
    cur = p.cfg.get("state", {}).get("current_release", "")
    cur_slogan = slogan_of(p, cur) if cur else {}
    for tdir in taglines:
        n = tdir.name[:3]
        try:
            st = tagline_cfg(tdir)["state"]
        except logo.LogoError:
            out.append((f"{tdir.name}：tagline.toml 无效", f"{logo.cli_prefix()} check {p.slug}"))
            continue
        vs = [v.name for v in versions(tdir)]
        sel = st.get("selected", "")
        notice = None if sel else unselected_notice(p, tdir, vs)
        if not sel and not notice and not st.get("pending"):
            continue
        if todo := follow_todo(p, tdir, st.get("release", ""), cur, cur_slogan):
            out.append((f"标语图 {tdir.name}：{todo[0]}", todo[1]))
        if cur and not cur_slogan:
            continue
        if notice and not vs and not st.get("pending"):
            out.append((f"标语图 {tdir.name}：{notice}", f"{logo.cli_prefix()} tagline version {p.slug} {n}"))
        elif notice and vs:
            out.append((f"标语图 {tdir.name}：{notice}",
                        f"{logo.cli_prefix()} tagline compare {p.slug} {n} 给用户看，选定后 {logo.cli_prefix()} tagline select {p.slug} {n} <版本> --decision <编号>"))
        elif sel and (newer := [v for v in vs if v > sel]):
            out.append((f"标语图 {tdir.name}：选定 {sel} 之后又有新版本 {'、'.join(newer)}",
                        f"{logo.cli_prefix()} tagline compare {p.slug} {n} {sel} {' '.join(newer)} 给用户看后决定"))
        if st.get("pending"):
            out.append((f"标语图 {tdir.name}：{pending_message(p, tdir, st)}",
                        f"{logo.cli_prefix()} tagline version {p.slug} {n} --draft"))
    return out


# ---------------------------------------------------------------------------
# 起稿
# ---------------------------------------------------------------------------
RUBY_SIZE = 1 / 3      # 注音起稿：拼音字号（相对汉字字号）
RUBY_GAP = 0.17        # 汉字下缘到拼音上缘（相对汉字字号）
RUBY_MIN_GAP = 0.85    # 相邻拼音音节之间至少留的空隙（相对拼音字号），不够时加大汉字字距（按习以成常 54 号、字距 8 校准）
EN_GAP = 0.4           # 注音组下缘到英文上缘（相对汉字字号）
HAN_RE = re.compile(r"[㐀-䶿一-鿿豈-﫿\U00020000-\U0003134f]")


def font_plan(spec: str | None, default: list[str]) -> tuple[list[str], dict[str, str]]:
    """--font：逗号分隔的候选字体（按顺序尝试），或按字段指定“中文=…,拼音=…,英文=…”，两种可以混写。"""
    fonts, fields = [], {}
    for part in filter(None, (x.strip() for x in (spec or "").split(","))):
        key, sep, fid = part.partition("=")
        if sep:
            if key.strip() not in logo.SLOGAN_FIELDS:
                raise logo.LogoError(f"--font 的字段只能是 {'、'.join(logo.SLOGAN_FIELDS)}，收到 {key.strip()!r}")
            fields[key.strip()] = fid.strip()
        else:
            fonts.append(part)
    if not spec:
        fonts = list(default)
    return fonts or list(dict.fromkeys(fields.values())), fields


def pick_font(field: str, text: str, size: float, fonts: list[str], fields: dict[str, str], tracking: float = 0.0):
    """按字段指定的字体或候选列表转曲一段文字：返回 (字体, outline_text 的结果)；都排不了时为 None。"""
    for fid in ([fields[field]] if field in fields else fonts):
        try:
            return fid, logo.outline_text(fid, text, size, tracking)
        except logo.LogoError as e:
            if "不包含这些字符" in str(e) and field not in fields:
                continue
            raise
    return None


def ruby_units(han: str, pinyin: str) -> tuple[list[tuple[int, int]], list[str]]:
    """注音的对应：汉字逐字、连续的西文或数字算一个单位，标点与空白不注音；拼音按空白拆成音节（去掉句末标点）。
    返回 ([(起, 止) 字符区间], 音节)，数量不一致时报错。"""
    units = [(m.start(), m.end()) for m in re.finditer(rf"{HAN_RE.pattern}|[A-Za-z0-9]+", han)]
    syllables = [t for t in (re.sub(r"^[^\w’']+|[^\w’']+$", "", w) for w in pinyin.split()) if t]
    if len(units) != len(syllables):
        raise logo.LogoError(f"拼音有 {len(syllables)} 个音节，中文有 {len(units)} 个字，对不上；注音起稿要求拼音逐字分写登记"
                             f"（如“bù zhǐ wéi zhèng  xí yǐ chéng cháng”），西文、数字原样写一个音节。"
                             f"已冻结的发布改不了时，可用 --no-ruby 按行起稿（拼音单独一行、不注音）")
    return units, syllables


def ruby_line(han: str, pinyin: str, base: float, fonts: list[str], fields: dict[str, str], fill: str):
    """注音组：汉字一行，每个音节居中注在对应汉字下方；字距按“相邻音节不相撞”自动取最小值。
    返回 (行内 SVG, 字形边界 (x0, y0, x1, y1), 用到的字体)；汉字基线在 y=0。"""
    units, syllables = ruby_units(han, pinyin)
    ps = round(base * RUBY_SIZE, 2)  # 写进转曲记录，取两位
    marks = []
    for syl in syllables:
        hit = pick_font("拼音", syl, ps, fonts, fields)
        if not hit:
            raise logo.LogoError(f"字体 {', '.join(fonts)} 都排不了拼音“{syl}”；用 --font 拼音=<字体> 指定")
        marks.append(hit)
    hit = pick_font("中文", han, base, fonts, fields)
    if not hit:
        raise logo.LogoError(f"字体 {', '.join(fonts)} 都排不了“{han}”；用 --font 中文=<字体> 指定")
    hfid = hit[0]

    def centers(tracking: float) -> tuple[list[float], list[int]]:
        spans = logo.glyph_spans(hfid, han, base, tracking)
        out, firsts = [], []
        for a, b in units:
            mine = [(i, x0, x1) for i, (cl, x0, x1) in enumerate(spans) if a <= cl < b]
            out.append((min(x0 for _, x0, _ in mine) + max(x1 for _, _, x1 in mine)) / 2)
            firsts.append(mine[0][0])
        return out, firsts
    c0, firsts = centers(0.0)
    widths = [m[1][2][2] - m[1][2][0] for m in marks]
    tracking = 0.0
    for i in range(len(units) - 1):  # 字距线性地拉开两字中心：差值 = 原差值 + 字距 × 其间的字形数
        need = (widths[i] + widths[i + 1]) / 2 + RUBY_MIN_GAP * ps - (c0[i + 1] - c0[i])
        tracking = max(tracking, need / max(firsts[i + 1] - firsts[i], 1))
    tracking = round(tracking + 0.05, 1) if tracking > 0 else 0.0
    hfid, (hcomment, hd, hb, _) = pick_font("中文", han, base, fonts, fields, tracking)
    cs, _ = centers(tracking)
    top = max(-m[1][2][1] for m in marks)  # 拼音（含声调）在基线以上的最大高度
    py = hb[3] + RUBY_GAP * base + top
    n = logo.fmt_num
    parts = [f"    {hcomment}", f'    <path fill="{fill}" d="{hd}"/>']
    x0, x1, y1 = hb[0], hb[2], hb[3]
    for c, (fid, (comment, d, (bx0, by0, bx1, by1), _)) in zip(cs, marks):
        tx = c - (bx0 + bx1) / 2
        parts += [f'    <g transform="translate({n(tx)} {n(py)})">', f"      {comment}",
                  f'      <path fill="{fill}" d="{d}"/>', "    </g>"]
        x0, x1, y1 = min(x0, tx + bx0), max(x1, tx + bx1), max(y1, py + by1)
    used = [hfid, *(m[0] for m in marks)]
    return "\n".join(parts), (x0, hb[1], x1, y1), used


def starter_svg(p: "logo.Project", rid: str, fonts: list[str], fill: str,
                fields: dict[str, str] | None = None, ruby: bool = True) -> tuple[str, list[str], list[str]]:
    """按发布登记的标语起稿，按中 / 拼 / 英排列、居中。同时有中文与拼音时，拼音逐音节注在汉字下方，
    和汉字合成一行（注音组，封面里整组移动、缩放）；其余各行较小。fonts 依次尝试，fields 按字段指定字体。
    返回 (SVG, 用到的字体, 没有字体能排的行)。"""
    slogan = slogan_of(p, rid)
    fields = fields or {}
    if not slogan:
        raise logo.LogoError(f"{rid} 的 release.md 没有登记标语；标语随发布冻结，请在出新发布时登记")
    if not fonts and not fields:
        raise logo.LogoError("项目 [fonts] used 还没有字体：用 --font 指定登记过的字体（可写多个，逗号分隔）")
    base = 100.0
    rows, used, skipped = [], [], []  # rows: (行内 SVG, 边界, 与上一行的间距)
    ruby = ruby and "中文" in slogan and "拼音" in slogan
    if ruby:
        inner, bounds, fids = ruby_line(slogan["中文"], slogan["拼音"], base, fonts, fields, fill)
        rows.append((inner, bounds, 0.0))
        used += fids
    for i, (field, text) in enumerate(slogan.items()):
        if ruby and field in ("中文", "拼音"):
            continue
        size = base if not rows else base * SUB_SIZE
        hit = pick_font(field, text, size, fonts, fields)
        if not hit:
            skipped.append(f"{field}：{text}")
            continue
        fid, (comment, d, bounds, _) = hit
        rows.append((f"    {comment}\n    <path fill=\"{fill}\" d=\"{d}\"/>", bounds,
                     base * (EN_GAP if ruby and len(rows) == 1 else LINE_GAP) if rows else 0.0))
        used.append(fid)
    if not rows:
        raise logo.LogoError(f"字体 {', '.join(fonts or fields.values())} 都排不了登记的标语，用 --font 换一个包含这些字的字体")
    pad = base * 0.1
    width = max(b[2] - b[0] for _, b, _ in rows)
    y, groups = pad, []
    for inner, (x0, y0, x1, y1), gap in rows:
        y += gap
        tx = pad + (width - (x1 - x0)) / 2 - x0
        groups.append(f'  <g transform="translate({logo.fmt_num(tx)} {logo.fmt_num(y - y0)})">\n{inner}\n  </g>')
        y += y1 - y0
    height = y + pad
    note = "汉字与拼音合成一行注音组、英文另成一行" if ruby else "逐行转曲、居中"
    svg = (f'<svg xmlns="{logo.SVG_NS}" viewBox="0 0 {logo.fmt_num(width + 2 * pad)} {logo.fmt_num(height)}">\n'
           f"  <!-- 标语图起稿：{rid} 登记的标语按中 / 拼 / 英排列，{note}；按 tagline.md 的排版说明调整 -->\n"
           + "\n".join(groups) + "\n</svg>\n")
    return svg, list(dict.fromkeys(used)), skipped


def next_tagline_id(p: "logo.Project", name: str) -> str:
    nums = [int(c.name[:3]) for c in project_taglines(p)]
    return f"{max(nums, default=0) + 1:03d}-{logo.to_slug(name)}"


def create_version(tdir: Path, svg: str, based_on: str) -> Path:
    nums = [int(v.name[1:]) for v in versions(tdir)]
    vdir = tdir / f"v{max(nums, default=0) + 1:03d}"
    vdir.mkdir()
    (vdir / "tagline.svg").write_text(svg, encoding="utf-8")
    logo.write_new(vdir / "notes.md", logo.render_template(
        "tagline-notes.md", id=f"{tdir.name}/{vdir.name}", tagline=tdir.name, based_on=based_on,
        release=tagline_cfg(tdir)["state"]["release"], date=logo.today()))
    return vdir


def find_decision(p: "logo.Project", number: str) -> Path:
    hits = sorted((p.dir / "decisions").glob(f"{number}-*.md")) if re.fullmatch(r"\d{3}", number) else []
    if len(hits) != 1:
        raise logo.LogoError(f"决策记录不存在：{number}（先用 {logo.cli_prefix()} decision {p.slug} … 记下为什么这样选，再传编号如 003）")
    return hits[0]


# ---------------------------------------------------------------------------
# 命令
# ---------------------------------------------------------------------------
def cmd_list(a) -> None:
    p = logo.Project(a.slug)
    for tdir in project_taglines(p):
        try:
            cfg = tagline_cfg(tdir)
        except logo.LogoError as e:
            print(f"{tdir.name}  ✗ {e}")
            continue
        c, st = cfg["tagline"], cfg["state"]
        vs = [v.name for v in versions(tdir)]
        selection = f"选定：{st['selected']}" if st["selected"] else "尚未选定"
        if not st["selected"] and (cancelled := last_cancellation(p, tdir)):
            selection = f"已取消选定，当时{cancelled[0]}"
        print(f"{tdir.name}  {c.get('title', '')}  上次核对到 {st.get('release')}  "
              f"版本：{'、'.join(vs) or '无'}  {selection}")
    if not project_taglines(p):
        print(f"{p.slug} 还没有独立标语图（{logo.cli_prefix()} tagline new {p.slug} <英文短名> --title <中文名>）")
    rid = p.cfg.get("state", {}).get("current_release")
    if rid:
        hit = effective(p, p.release_dir(rid) / "layouts")
        print(f"当前生效（{rid}）：{describe(hit[1]) if hit else '没有标语图（首页与引用片段改用标语文字）'}")


def cmd_new(a) -> None:
    p = logo.Project(a.slug)
    rid = a.release or p.cfg["state"].get("current_release")
    if not rid:
        raise logo.LogoError(f"标语随发布登记。请用 --release 指定已有发布，或先用 {logo.cli_prefix()} release 创建发布")
    p.release_dir(rid)
    if not slogan_of(p, rid):
        raise logo.LogoError(f"{rid} 的 release.md 没有登记标语；标语随发布冻结，请在出新发布时登记")
    tid = next_tagline_id(p, a.name)
    tdir = p.dir / "taglines" / tid
    tdir.mkdir(parents=True)
    title = a.title or a.name
    write_tagline_cfg(tdir, {"tagline": {"name": logo.to_slug(a.name), "title": title, "created": logo.today()},
                             "state": {"release": rid}})
    logo.write_new(tdir / "tagline.md", logo.render_template(
        "tagline.md", id=tid, title=title, release=rid, date=logo.today()))
    print(f"已创建标语图：{logo.rel(tdir)}（标语登记于 {rid}）")
    gi = logo.PROJECTS / ".gitignore"
    if not gi.exists() or gi.read_bytes() != logo.PROJECTS_GITIGNORE_TEMPLATE.read_bytes():
        print(f"⚠ {logo.rel(gi)} 还是旧模板，taglines/ 下的文件不会被 Git 记录；"
              f"先运行 {logo.cli_prefix()} setup，并在设计仓库提交 .gitignore")
    print(f"请与用户填写 tagline.md 的“用途”和“排版说明”，再运行以下命令起稿。\n"
          f"{logo.cli_prefix()} tagline version {p.slug} {tid[:3]}")


def cmd_version(a) -> None:
    p = logo.Project(a.slug)
    tdir = tagline_dir(p, a.tagline)
    rid = tagline_cfg(tdir)["state"]["release"]
    if a.based_on and a.draft:
        raise logo.LogoError("--from 与 --draft 不能同时使用")
    if not slogan_of(p, rid):
        raise logo.LogoError(f"{rid} 没有登记标语。请等新发布登记标语后再跟进、出版本")
    if a.based_on or (versions(tdir) and not a.draft):
        vdir = version_dir(tdir, a.based_on) if a.based_on else versions(tdir)[-1]
        svg, based = logo.read_utf8(vdir / "tagline.svg"), vdir.name
    else:
        fonts, fields = font_plan(a.font, list(p.cfg.get("fonts", {}).get("used", [])))
        fill = (a.fill or min(p.palette.values(), key=logo.luminance, default="")).upper()
        if fill not in set(p.palette.values()):
            raise logo.LogoError(f"--fill {fill or '（空）'} 不在 {p.slug} 的色板中")
        svg, used, skipped = starter_svg(p, rid, fonts, fill, fields, not a.no_ruby)
        for fid in used:
            if p.add_font(fid):
                print(f"已将字体 {fid} 写入 {p.slug} 的 [fonts] used")
        for line in skipped:
            print(f"⚠ 当前选用的字体无法排出这一行，已跳过“{line}”。请用 --font 指定合适的字体，"
                  "并加 --draft 重新排版。--draft 不能与 --from 同用。")
        based = f"{rid} 登记的标语（{', '.join(used)} 转曲起稿）"
    vdir = create_version(tdir, svg, based)
    print(f"已创建标语图版本：{tdir.name}/{vdir.name} → {logo.rel(vdir)}（基于 {based}）")
    try:
        if version_problems(p, vdir, rid, slogan_of(p, rid), svg):
            print(f"⚠ 文字与 {rid} 登记的标语不一致：用 --draft 按登记的标语重新起稿，或用 {logo.cli_prefix()} outline 替换文字")
    except logo.LogoError as e:
        print(f"⚠ {e}")
    print(f"调整 tagline.svg 时，文字只能用 {logo.cli_prefix()} outline --project {p.slug} 转曲。"
          "填完 notes.md 后，请把预览发给用户。提交后图稿会冻结。\n"
          f"{logo.cli_prefix()} tagline preview {p.slug} {tdir.name[:3]}/{vdir.name}")


def preview_rows(p: "logo.Project", text: str, t: Path, tag: str, dark: str | None = None) -> list[str]:
    """预览格：各配色（反白放深色底）、深色版（有时，放深色底）、首页高度 48px 与 24px 小尺寸（原样放大便于看清）。"""
    cells = []
    if dark is not None:
        png = logo.render_text(dark, t / f"{tag}-dark.png", width=760)
        logo.run(["magick", str(png), "-background", logo.dark_background(p), "-gravity", "center", "-extent", "800x", str(png)])
        cells += ["-label", f"{tag}深色版 {DARK}（封面深色稿用）", str(png)]
    for mode in p.cfg.get("color_modes", {}).get("modes", ["color"]):
        png = logo.render_text(logo.recolor_text(text, p.mode_map(mode)), t / f"{tag}-{mode}.png", width=760)
        bg = logo.dark_background(p) if mode == "reversed" else "white"
        logo.run(["magick", str(png), "-background", bg, "-gravity", "center", "-extent", "800x", str(png)])
        cells += ["-label", f"{tag}{MODE_LABELS.get(mode, mode)}", str(png)]
    for h, zoom in ((48, 2), (24, 4)):
        png = logo.render_text(text, t / f"{tag}-h{h}.png", height=h)
        logo.run(["magick", str(png), "-filter", "point", "-resize", f"{zoom * 100}%", "-background", "white",
                  "-gravity", "center", "-extent", "800x", str(png)])
        cells += ["-label", f"{tag}高 {h}px（放大 {zoom} 倍）" + ("，首页头图下方的显示高度" if h == 48 else ""), str(png)]
    return cells


def cmd_preview(a) -> None:
    p = logo.Project(a.slug)
    tdir, vdir = target(p, a.target)
    text = logo.read_utf8(vdir / "tagline.svg")
    dark = logo.read_utf8(vdir / DARK) if (vdir / DARK).exists() else None
    out = logo.CACHE / p.slug / "taglines" / f"{tdir.name}-{vdir.name}.png"
    with tempfile.TemporaryDirectory() as td:
        cells = preview_rows(p, text, Path(td), "", dark)
        out.parent.mkdir(parents=True, exist_ok=True)
        logo.run(["magick", "montage", *logo.label_font_args(), *cells, "-tile", "1x", "-geometry", "+6+6",
                  "-background", "#DDDDDD", str(out)])
    rid = tagline_cfg(tdir)["state"]["release"]
    try:
        problems = version_problems(p, vdir, rid, slogan_of(p, rid), text)
    except logo.LogoError as e:
        problems = [str(e)]
    print(f"预览：{logo.rel(out)}（各配色与小尺寸；请把图发给用户看）")
    for m in problems:
        print(f"⚠ {m}")


def cmd_compare(a) -> None:
    p = logo.Project(a.slug)
    tdir = tagline_dir(p, a.tagline)
    vids = a.versions or [v.name for v in versions(tdir)]
    if not vids:
        raise logo.LogoError(f"标语图 {tdir.name} 还没有版本")
    out = logo.CACHE / p.slug / "taglines" / f"{tdir.name}-compare.png"
    cells: list[str] = []
    with tempfile.TemporaryDirectory() as td:
        t = Path(td)
        for vid in vids:
            text = logo.read_utf8(version_dir(tdir, vid) / "tagline.svg")
            png = logo.render_text(text, t / f"{vid}.png", width=760)
            logo.run(["magick", str(png), "-background", "white", "-gravity", "center", "-extent", "800x", str(png)])
            cells += ["-label", vid, str(png)]
        rid = p.cfg.get("state", {}).get("current_release")
        if rid and (rlayout := p.release_dir(rid) / "layouts" / "tagline.svg").exists():
            png = logo.render_text(logo.read_utf8(rlayout), t / "release.png", width=760)
            logo.run(["magick", str(png), "-background", "white", "-gravity", "center", "-extent", "800x", str(png)])
            cells += ["-label", f"发布版式 {rid}/tagline.svg", str(png)]
        out.parent.mkdir(parents=True, exist_ok=True)
        logo.run(["magick", "montage", *logo.label_font_args(), *cells, "-tile", "1x", "-geometry", "+6+6",
                  "-background", "#DDDDDD", str(out)])
    print(f"对比图：{logo.rel(out)}（每个版本一行；当前发布有 tagline.svg 时附在最后）；请把图发给用户看")


DARK = "tagline.dark.svg"  # 版本的深色版：路径与 tagline.svg 逐一相同，只换色板内的颜色（封面深色稿用）
COLOR_RE = re.compile(r"#[0-9A-Fa-f]{6}\b|#[0-9A-Fa-f]{3}\b")


def dark_problem(light: str, dark: str) -> str | None:
    """深色版只能换颜色：去掉颜色值后须与 tagline.svg 逐字相同（字形、位置、转曲记录都不能变）。"""
    if COLOR_RE.sub("#", light) != COLOR_RE.sub("#", dark):
        return f"深色版只能换颜色，其余（路径、位置、转曲记录）须与同版本的 tagline.svg 逐字相同"
    return None


def cmd_dark(a) -> None:
    """按色名映射由 tagline.svg 生成同版本的深色版 tagline.dark.svg（提交前可重做，提交后冻结）。"""
    p = logo.Project(a.slug)
    tdir = tagline_dir(p, a.tagline)
    vdir = version_dir(tdir, a.version)
    dark = vdir / DARK
    path = dark.relative_to(logo.PROJECTS).as_posix()
    if path in logo.projects_paths("ls-tree", "--name-only", "-z", "HEAD", "--", path):
        raise logo.LogoError(f"{logo.rel(dark)} 已提交，提交后冻结；要换颜色请出新版本")
    pal = p.palette
    mapping = {}
    for pair in filter(None, (x.strip() for x in a.map.split(","))):
        src, sep, dst = pair.partition("=")
        if not sep or src.strip() not in pal or dst.strip() not in pal:
            raise logo.LogoError(f"--map 写作 浅色名=深色名,…，色名须在 {p.slug} 的色板中：{pair!r}")
        mapping[pal[src.strip()].upper()] = pal[dst.strip()]
    light = logo.read_utf8(vdir / "tagline.svg")
    text = COLOR_RE.sub(lambda m: mapping.get(m.group(0).upper(), m.group(0)), light)
    if text == light:
        raise logo.LogoError("映射没有改变任何颜色：深色版与浅色版相同，不需要生成")
    dark.write_text(text, encoding="utf-8")
    gi = logo.PROJECTS / ".gitignore"
    if not gi.exists() or gi.read_bytes() != logo.PROJECTS_GITIGNORE_TEMPLATE.read_bytes():
        print(f"⚠ {logo.rel(gi)} 还是旧模板，tagline.dark.svg 不会被 Git 记录；"
              f"先运行 {logo.cli_prefix()} setup，并在设计仓库提交 .gitignore")
    print(f"已生成深色版：{logo.rel(dark)}；{logo.cli_prefix()} tagline preview {p.slug} {tdir.name[:3]}/{vdir.name} 给用户看，"
          "与版本一起提交（提交后冻结）；封面深色稿的标语分组用 data-mode=\"dark\" 引用它")


def _check_release_target(p: "logo.Project", ldir: Path) -> None:
    """切回发布前核对实际要用的基础稿及手工配色。没有标语图的发布仍可取消选定。"""
    record = ldir.parent / "release.md"
    if not record.is_file():
        raise logo.LogoError(f"缺少发布记录 {logo.rel(record)}")
    base = ldir / "tagline.svg"
    modes = p.cfg.get("color_modes", {}).get("modes", ["color"])
    files = [base, *(ldir / f"tagline.{mode}.svg" for mode in modes if mode != "color")]
    errors: list[str] = []
    palette = set(p.palette.values())
    for svg in files:
        data = p.optional_artwork(svg)
        if data is None:
            continue
        if svg != base and not base.is_file():
            errors.append(f"{logo.rel(svg)}: 覆盖文件没有对应的基础版式 tagline.svg")
        logo.check_svg(svg, logo.layout_palette(p, svg, palette), errors, [], data=data)
        errors.extend(logo.layout_slogan_problems(svg))
    if errors:
        raise logo.LogoError("不能切回发布版式：\n  " + "\n  ".join(dict.fromkeys(errors)))


def cmd_select(a) -> None:
    p = logo.Project(a.slug)
    decision = find_decision(p, a.decision)
    rec = f"- **决策**：decisions/{decision.name}\n"
    # 先收集快照。切换和取消都须保证旧组、新组的选定与追加记录同时生效。
    changes: dict[Path, tuple[bytes, bytes]] = {}

    def read(path: Path) -> bytes | None:
        return changes[path][1] if path in changes else default_read(path)

    configs = {}
    for folder in project_taglines(p):
        path = folder / "tagline.toml"
        original = default_read(path)
        if original is None:
            raise logo.LogoError(f"缺少配置 {logo.rel(path)}")
        changes[path] = (original, original)
        cfg = logo.asset_config(folder, "tagline", read)
        if not all(isinstance(cfg["tagline"].get(key), str) for key in ("name", "title", "created")) or not (
                isinstance(cfg["state"].get("release"), str) and logo.RELEASE_RE.fullmatch(cfg["state"]["release"])):
            raise logo.LogoError(f"{logo.rel(path)} 中标语图信息或依据的发布无效")
        configs[folder] = cfg

    def record(folder: Path, selected: str, action: str) -> None:
        cfg = configs[folder]
        cfg["state"]["selected"] = selected
        path = folder / "tagline.toml"
        changes[path] = (changes[path][0], tagline_config_text(cfg).encode("utf-8"))
        md = folder / "tagline.md"
        if not md.is_file():
            raise logo.LogoError(f"缺少选定记录 {logo.rel(md)}")
        original = md.read_bytes()
        logo.decode_utf8(original, md)
        detail = rec
        if not selected and (drafts := versions(folder)):
            # 可能选的是较早的稿件。取消后只提醒此时还没有的稿件。
            detail += f"- **取消时最新版本**：{drafts[-1].name}\n"
        changes[md] = (original, original + f"\n\n### {logo.today()} {action}\n{detail}".encode("utf-8"))

    chosen = {folder: cfg["state"]["selected"] for folder, cfg in configs.items() if cfg["state"]["selected"]}
    cur = p.cfg["state"].get("current_release")
    if a.release:
        if a.tagline or a.version:
            raise logo.LogoError("--release 用于取消对独立标语图的选定。请去掉标语图编号和版本。")
        if not chosen:
            raise logo.LogoError("现在没有选定的独立标语图。发布里有 tagline.svg 就用它，没有就不显示标语图。")
        for folder, old in chosen.items():
            record(folder, "", f"取消选定 {old}，改用发布版式")
        dropped = "、".join(f"{folder.name}/{old}" for folder, old in chosen.items())
        message = f"已取消对独立标语图 {dropped} 的选定，原稿已保留。发布里有 tagline.svg 就用它，没有就不显示标语图。"
    else:
        if not (a.tagline and a.version):
            raise logo.LogoError(f"选定时用 {logo.cli_prefix()} tagline select {p.slug} <编号> <版本> --decision <编号>。\n"
                                 f"取消选定时用 {logo.cli_prefix()} tagline select {p.slug} --release --decision <编号>")
        tdir = tagline_dir(p, a.tagline)
        vdir = version_dir(tdir, a.version)
        svg = vdir / "tagline.svg"
        if not svg.is_file():
            raise logo.LogoError(f"{logo.rel(vdir)} 缺少 tagline.svg")
        based = logo.checked_asset_release(vdir)
        errors: list[str] = []
        logo.check_svg(svg, set(p.palette.values()), errors, [])
        if cur:
            errors += version_problems(p, vdir, cur, slogan_of(p, cur), logo.read_utf8(svg))
        if errors:
            raise logo.LogoError("不能选定：\n  " + "\n  ".join(dict.fromkeys(errors)))
        for other, old in chosen.items():
            if other != tdir:
                record(other, "", f"取消选定 {old}，改用 {tdir.name}/{vdir.name}")
        st = configs[tdir]["state"]
        if based == st.get("pending"):
            st["pending"] = ""
        record(tdir, vdir.name, f"选定 {vdir.name}")
        message = f"已选定 {tdir.name}/{vdir.name}；latest/、仓库首页、引用片段与 svg 导出改用它"

    if cur:
        ldir = p.release_dir(cur) / "layouts"
        if a.release:
            _check_release_target(p, ldir)
        hit = effective(p, ldir, read)
        message += f"\n当前生效（{cur}）：{describe(hit[1]) if hit else '没有标语图'}"
    logo.replace_documents(changes)
    print(message)
    for folder in chosen:
        state = configs[folder]["state"]
        if not state["selected"] and state.get("pending"):
            print(f"取消选定后仍保留 {folder.name} 的跟进任务。{pending_message(p, folder, state)}")
    if (p.dir / "latest").exists():
        print(f"请更新 latest/ 里的标语图，与本次改动一起提交。\n{logo.cli_prefix()} latest {p.slug}")
    print(logo.index_hint())


@logo.project_lock()
def cmd_follow(a) -> None:
    p = logo.Project(a.slug)
    tdir = tagline_dir(p, a.tagline)
    cfg = tagline_cfg(tdir)
    st = cfg["state"]
    cur = p.cfg["state"].get("current_release")
    if not cur:
        raise logo.LogoError("项目没有当前发布")
    if st.get("release") == cur and not (st.get("pending") == cur and a.result == "keep"):
        raise logo.LogoError(f"{tdir.name} 已核对到当前发布 {cur}，无需跟进")
    if not (p.release_dir(cur) / "release.md").is_file():
        raise logo.LogoError(f"当前发布 {cur} 缺少 release.md，无法核对标语")
    if not slogan_of(p, cur) and a.result == "follow":
        raise logo.LogoError(f"当前发布 {cur} 没有登记标语。与用户确认后用 --result keep 记录不跟进")
    note = " ".join(a.note.split())
    if not note:
        raise logo.LogoError("--note 须写明用户的决定（原话或要点）")
    old = st.get("release", "")
    st["release"] = cur
    st["pending"] = cur if a.result == "follow" else ""
    config, md = tdir / "tagline.toml", tdir / "tagline.md"
    history = md.read_bytes()
    logo.decode_utf8(history, md)
    record = f"\n\n### {logo.today()} 标语 {old} → {cur}：{FOLLOW_RESULTS[a.result]}\n- **用户意见**：{note}\n"
    logo.replace_documents({config: (config.read_bytes(), tagline_config_text(cfg).encode()),
                            md: (history, history + record.encode())})
    if a.result == "follow":
        print(f"已记录按 {cur} 的标语更新标语图的决定。请按新标语起稿，选定新版后才算完成。\n"
              f"{logo.cli_prefix()} tagline version {p.slug} {tdir.name[:3]} --draft")
    else:
        print(f"已记录不跟进：{tdir.name} 的文字与 {cur} 的标语不一致时不会生效（改用发布版式或不显示）；只差大小写时照常使用")


def register(sub) -> None:
    """在 ./logo 下注册 tagline 子命令组。"""
    s = sub.add_parser("tagline", help="标语图：只有标语的排版，可独立于标志发布单独设计迭代（也可用发布里的 tagline.svg）")
    ss = s.add_subparsers(dest="tagline_cmd", required=True)
    c = ss.add_parser("list", help="列出独立标语图，以及当前生效的标语图来自哪里")
    c.add_argument("slug")
    c.set_defaults(fn=cmd_list)
    c = ss.add_parser("new", help="新建独立标语图：记录标语登记于哪次发布")
    c.add_argument("slug")
    c.add_argument("name", help="英文短名，如 stacked、oneline")
    c.add_argument("--title", help="中文名称")
    c.add_argument("--release", help="标语登记于哪次发布（默认当前发布）")
    c.set_defaults(fn=cmd_new)
    c = ss.add_parser("version", help="新建版本（默认基于最新版本；首个版本按登记的标语与项目字体转曲起稿）")
    c.add_argument("slug")
    c.add_argument("tagline", help="标语图编号，如 001")
    c.add_argument("--from", dest="based_on", help="基于的版本，如 v002")
    c.add_argument("--draft", action="store_true", help="按登记的标语重新转曲起稿（跟进新标语时用）")
    c.add_argument("--font", help="起稿用的字体 id，逗号分隔、按顺序尝试（默认项目 [fonts] used）；"
                                  "也可按字段指定，如 中文=lxgw-wenkai-medium,拼音=lxgw-pinyin-regular,英文=lxgw-wenkai-medium")
    c.add_argument("--no-ruby", action="store_true",
                   help="不把拼音注在汉字下方，按中 / 拼 / 英逐行起稿（拼音没有逐字分写、又改不了登记时用）")
    c.add_argument("--fill", help="起稿的文字颜色（须在色板中，默认色板中最深的颜色）")
    c.set_defaults(fn=cmd_version)
    c = ss.add_parser("preview", help="预览：各配色（反白放深色底）与小尺寸")
    c.add_argument("slug")
    c.add_argument("target", help="填 001 时优先预览已选定的版本，尚未选定时看最新版本。填 001/v002 可指定版本。")
    c.set_defaults(fn=cmd_preview)
    c = ss.add_parser("dark", help="按色名映射生成版本的深色版 tagline.dark.svg（封面深色稿用，提交后冻结）")
    c.add_argument("slug")
    c.add_argument("tagline", help="标语图编号，如 001")
    c.add_argument("version", help="如 v001")
    c.add_argument("--map", required=True, help="浅色名=深色名，逗号分隔，如 indigo_5=indigo_1,indigo_4=indigo_2")
    c.set_defaults(fn=cmd_dark)
    c = ss.add_parser("compare", help="对比同一标语图的多个版本（附当前发布的 tagline.svg）")
    c.add_argument("slug")
    c.add_argument("tagline")
    c.add_argument("versions", nargs="*", help="版本，如 v001 v002（默认全部）")
    c.set_defaults(fn=cmd_compare)
    c = ss.add_parser("select", help="选定版本，或用 --release 取消选定并保留原稿（须引用决策记录）")
    c.add_argument("slug")
    c.add_argument("tagline", nargs="?")
    c.add_argument("version", nargs="?", help="如 v002")
    c.add_argument("--release", action="store_true",
                   help="取消对独立标语图的选定，保留原稿。发布里有 tagline.svg 就用它，没有就不显示标语图。")
    c.add_argument("--decision", required=True, help="决策记录编号，如 003")
    c.set_defaults(fn=cmd_select)
    c = ss.add_parser("follow", help="发布的标语改了以后，记录标语图是否跟进（用户的决定）")
    c.add_argument("slug")
    c.add_argument("tagline")
    c.add_argument("--result", required=True, choices=list(FOLLOW_RESULTS),
                   help="follow 只记录按新标语调整标语图的决定，另建并选定新版本后才算完成。"
                        "keep 表示不跟进，也用来停止尚未完成的跟进。新发布取消标语时只能用 keep。")
    c.add_argument("--note", required=True, help="用户的决定（原话或要点）")
    c.set_defaults(fn=cmd_follow)
