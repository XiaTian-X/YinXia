"""标语图：只有标语、不含标志的排版（./logo tagline）。

两种来源可任选其一，也可同时存在：
- 发布版式 releases/rN/layouts/tagline.svg：随标志发布冻结，与该发布严格对应；
- 独立标语图 <slug>/taglines/NNN-名称/vNNN/tagline.svg：单独出版本、迭代，用决策记录选定，不动标志发布。

生效顺序（latest/、仓库首页、引用片段、svg 导出与 render 共用）：选定的独立标语图，且文字与所用发布登记的标语一致
→ 该发布的 tagline.svg → 没有。两种来源都进同一个固定地址 <slug>-tagline[-配色]-latest.svg。
"""
from __future__ import annotations

import json
import re
import tempfile
from pathlib import Path

import logo

TAGLINE_DIR_RE = re.compile(r"^\d{3}-[a-z0-9-]+$")
VERSION_RE = re.compile(r"^v\d{3}$")
NOTES_RELEASE_RE = re.compile(r"^- \*\*标语登记于\*\*: (r\d+)\s*$", re.M)
FOLLOW_RESULTS = {"follow": "跟进", "keep": "不跟进"}
LINE_GAP = 0.3   # 起稿时行与行之间的空隙（相对首行字号）
SUB_SIZE = 0.48  # 起稿时第二行起的字号（相对首行字号）
MODE_LABELS = {"color": "彩色", "mono": "单色", "reversed": "反白（深色底）"}


# ---------------------------------------------------------------------------
# 读取
# ---------------------------------------------------------------------------
def project_taglines(p: "logo.Project") -> list[Path]:
    d = p.dir / "taglines"
    return sorted(c for c in d.iterdir() if c.is_dir() and TAGLINE_DIR_RE.match(c.name)) if d.exists() else []


def tagline_dir(p: "logo.Project", ref: str) -> Path:
    hits = [c for c in project_taglines(p) if c.name == ref or c.name.split("-", 1)[0] == ref]
    if len(hits) != 1:
        raise logo.LogoError(f"标语图不存在：{ref}（./logo tagline list {p.slug} 查看）")
    return hits[0]


def tagline_cfg(tdir: Path) -> dict:
    cfg = logo.load_toml(tdir / "tagline.toml")
    if not isinstance(cfg.get("tagline"), dict) or not isinstance(cfg.get("state"), dict):
        raise logo.LogoError(f"{logo.rel(tdir / 'tagline.toml')} 缺少 [tagline] 或 [state]")
    return cfg


def write_tagline_cfg(tdir: Path, cfg: dict) -> None:
    """tagline.toml 由命令维护（结构固定），整体重写。"""
    c, st = cfg["tagline"], cfg["state"]
    q = lambda v: json.dumps(v, ensure_ascii=False)  # noqa: E731  TOML 基本字符串与 JSON 转义兼容
    (tdir / "tagline.toml").write_text(
        "# 标语图元数据（唯一事实来源），由 ./logo tagline 命令维护，请勿手改\n"
        f'[tagline]\nname = {q(c["name"])}\ntitle = {q(c["title"])}\ncreated = {q(c["created"])}\n\n'
        f'[state]\nrelease = {q(st["release"])}\nselected = {q(st.get("selected", ""))}\n'
        f'pending = {q(st.get("pending", ""))}\nupdated = {q(logo.today())}\n', encoding="utf-8")


def versions(tdir: Path) -> list[Path]:
    return sorted(v for v in tdir.iterdir() if v.is_dir() and VERSION_RE.match(v.name)) if tdir.exists() else []


def version_dir(tdir: Path, vid: str) -> Path:
    v = tdir / vid
    if not VERSION_RE.match(vid) or not v.is_dir():
        raise logo.LogoError(f"标语图版本不存在：{tdir.name}/{vid}")
    return v


def version_release(vdir: Path) -> str:
    notes = vdir / "notes.md"
    m = NOTES_RELEASE_RE.search(logo.read_utf8(notes)) if notes.exists() else None
    return m.group(1) if m else ""


def selected_taglines(p: "logo.Project", exists=None) -> list[tuple[Path, Path]]:
    """选定的独立标语图 [(目录, 版本目录)]；正常只有一个（多选由 check 报错），配置损坏的跳过。"""
    exists = exists or (lambda f: f.exists())
    out = []
    for tdir in project_taglines(p):
        try:
            sel = tagline_cfg(tdir)["state"].get("selected", "")
        except logo.LogoError:
            continue
        if isinstance(sel, str) and VERSION_RE.fullmatch(sel) and exists(tdir / sel / "tagline.svg"):
            out.append((tdir, tdir / sel))
    return out


def target(p: "logo.Project", ref: str) -> tuple[Path, Path]:
    """001 或 001/v002 → (目录, 版本目录)；省略版本时取选定版本，没有选定则取最新版本。"""
    ref_id, _, vid = ref.partition("/")
    tdir = tagline_dir(p, ref_id)
    vid = vid or tagline_cfg(tdir)["state"].get("selected") or (versions(tdir)[-1].name if versions(tdir) else "")
    if not vid:
        raise logo.LogoError(f"标语图 {tdir.name} 还没有版本（./logo tagline version {p.slug} {tdir.name[:3]}）")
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
    return {logo.slogan_key(v) for v in a.values()} == {logo.slogan_key(v) for v in b.values()}


def default_read(f: Path) -> bytes | None:
    return f.read_bytes() if f.exists() else None


# ---------------------------------------------------------------------------
# 生效的标语图
# ---------------------------------------------------------------------------
def effective(p: "logo.Project", ldir: Path, read=None) -> tuple[str, dict] | None:
    """某次发布（ldir 是它的 layouts/）实际使用的标语图 (SVG 文本, 来源)：
    选定的独立标语图（文字须与该发布登记的标语一致）→ 该发布的 tagline.svg → None。read(path) 返回字节或 None。"""
    read = read or default_read
    rdir = ldir.parent
    slogan = logo.read_release_slogan(rdir, lambda f: logo.decode_utf8(read(f) or b"", f))
    if slogan:
        for tdir, vdir in selected_taglines(p, lambda f: read(f) is not None):
            svg = vdir / "tagline.svg"
            text = logo.decode_utf8(read(svg) or b"", svg)
            if not logo.slogan_problems(slogan, text, "", "tagline"):
                return text, {"tagline": tdir.name, "version": vdir.name,
                              "release": tagline_cfg(tdir)["state"].get("release", "")}
    data = read(ldir / "tagline.svg")
    if data is not None:
        return logo.decode_utf8(data, ldir / "tagline.svg"), {"layout": f"{rdir.name}/tagline.svg"}
    return None


def describe(origin: dict) -> str:
    if "tagline" in origin:
        return f"独立标语图 {origin['tagline']}/{origin['version']}"
    return f"发布版式 {origin['layout']}"


def mode_texts(p: "logo.Project", ldir: Path, read=None) -> tuple[dict[str, bytes], dict] | None:
    """生效标语图在各配色下的内容 ({配色: 字节}, 来源)；发布版式的配色覆盖文件 tagline.<配色>.svg 照常优先。"""
    read = read or default_read
    hit = effective(p, ldir, read)
    if not hit:
        return None
    text, origin = hit
    out = {}
    for mode in p.cfg.get("color_modes", {}).get("modes", ["color"]):
        override = read(ldir / f"tagline.{mode}.svg") if mode != "color" and "layout" in origin else None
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
def check_taglines(p: "logo.Project", errors: list[str], warnings: list[str], staged: bool = False) -> None:
    taglines = project_taglines(p)
    if not taglines:
        return
    palette = set(p.palette.values())
    cur = p.cfg.get("state", {}).get("current_release", "")
    committed = set(logo.projects_paths("ls-tree", "-r", "--name-only", "-z", "HEAD")) if staged else set()
    read = (lambda f: logo.decode_utf8(logo.staged_bytes(f) or b"", f)) if staged else \
        (lambda f: logo.read_utf8(f) if f.exists() else "")
    chosen = []
    for tdir in taglines:
        where = logo.rel(tdir)
        if not staged or logo.staged_dir(tdir):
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
        if staged and not logo.staged_dir(tdir):
            continue
        md = tdir / "tagline.md"
        try:
            refs = logo.DECISION_REF_RE.findall(read(md)) if logo.present(md, staged) else []
        except logo.LogoError as e:
            errors.append(str(e))
            refs = []
        for ref in refs:
            if not logo.present(p.dir / "decisions" / ref, staged):
                errors.append(f"{logo.rel(md)}: 引用的决策记录不存在 decisions/{ref}" + ("（或未暂存）" if staged else ""))
        release = st.get("release", "")
        try:
            p.release_dir(release)
        except logo.LogoError as e:
            errors.append(f"{where}: 标语登记的发布无效：{e}")
        for vdir in versions(tdir):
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
            vrel = version_release(vdir) or release
            new = svg.relative_to(logo.PROJECTS).as_posix() not in committed
            try:
                text = read(svg)
            except logo.LogoError as e:
                errors.append(str(e))
                continue
            for msg in logo.slogan_problems(slogan_of(p, vrel), text, logo.rel(svg), "tagline"):
                (errors if staged and new else warnings).append(msg + f"（依据 {vrel} 登记的标语）")
        if sel:
            svg = tdir / sel / "tagline.svg"
            if not VERSION_RE.match(sel) or not logo.present(svg, staged):
                errors.append(f"{where}: 选定版本 {sel} 不存在" + ("或没有暂存" if staged else ""))
            elif cur and not staged:
                cur_slogan = slogan_of(p, cur)
                if logo.slogan_problems(cur_slogan, logo.read_utf8(svg), "", "tagline"):
                    fallback = "改用发布里的 tagline.svg" if (p.release_dir(cur) / "layouts" / "tagline.svg").exists() \
                        else "首页与 latest/ 暂不显示标语图"
                    fix = (f"问用户后 ./logo tagline follow {p.slug} {tdir.name[:3]} --result follow|keep --note \"…\"" if release != cur
                           else f"按新标语 ./logo tagline version {p.slug} {tdir.name[:3]} --draft 出版本并选定，"
                                f"或 ./logo tagline select {p.slug} --release --decision <编号> 取消选定")
                    warnings.append(f"{where}: 选定的 {sel} 与当前发布 {cur} 登记的标语不一致，暂不生效（{fallback}）；{fix}")
        elif versions(tdir) and not staged:
            warnings.append(f"{where}: 已有 {len(versions(tdir))} 个版本，尚未选定；"
                            f"给用户看后 ./logo tagline select {p.slug} {tdir.name[:3]} <版本> --decision <编号>")
        if cur and release and release != cur and not staged and not same_slogan(slogan_of(p, release), slogan_of(p, cur)):
            warnings.append(f"{where}: 标语登记于 {release}，当前发布 {cur} 的标语已改；"
                            f"问用户是否跟进后 ./logo tagline follow {p.slug} {tdir.name[:3]} --result follow|keep --note \"…\"")
        if st.get("pending") and not staged:
            warnings.append(f"{where}: 已决定跟进 {st['pending']} 的标语，待出新版本并选定")
    if len(chosen) > 1:
        errors.append(f"{logo.rel(p.dir / 'taglines')}: 同时只能选定一个标语图，现在有 {'、'.join(chosen)}；"
                      f"用 ./logo tagline select 重新选定")


def todos(p: "logo.Project") -> list[tuple[str, str]]:
    """./logo status 的标语图待办 [(说明, 命令)]；只读、不渲染。"""
    out = []
    cur = p.cfg.get("state", {}).get("current_release", "")
    for tdir in project_taglines(p):
        n = tdir.name[:3]
        try:
            st = tagline_cfg(tdir)["state"]
        except logo.LogoError:
            out.append((f"{tdir.name}：tagline.toml 无效", f"./logo check {p.slug}"))
            continue
        vs = [v.name for v in versions(tdir)]
        sel = st.get("selected", "")
        if not vs:
            out.append((f"标语图 {tdir.name}：还没有设计版本", f"./logo tagline version {p.slug} {n}"))
        elif not sel:
            out.append((f"标语图 {tdir.name}：已有 {len(vs)} 个版本，尚未选定",
                        f"./logo tagline compare {p.slug} {n} 给用户看，选定后 ./logo tagline select {p.slug} {n} <版本> --decision <编号>"))
        elif (newer := [v for v in vs if v > sel]):
            out.append((f"标语图 {tdir.name}：选定 {sel} 之后又有新版本 {'、'.join(newer)}",
                        f"./logo tagline compare {p.slug} {n} {sel} {' '.join(newer)} 给用户看后决定"))
        if cur and st.get("release") and st["release"] != cur and not same_slogan(slogan_of(p, st["release"]), slogan_of(p, cur)):
            out.append((f"标语图 {tdir.name}：当前发布 {cur} 的标语已改（标语图依据 {st['release']}）",
                        f"问用户后 ./logo tagline follow {p.slug} {n} --result follow|keep --note \"…\""))
        if st.get("pending"):
            out.append((f"标语图 {tdir.name}：已决定跟进 {st['pending']} 的标语，待出新版本并选定",
                        f"./logo tagline version {p.slug} {n} --draft"))
    return out


# ---------------------------------------------------------------------------
# 起稿
# ---------------------------------------------------------------------------
def starter_svg(p: "logo.Project", rid: str, fonts: list[str], fill: str) -> tuple[str, list[str], list[str]]:
    """按发布登记的标语逐行转曲、居中排版：首行为主，其余各行较小。依次尝试 fonts，取第一个包含该行全部文字的字体。
    返回 (SVG, 用到的字体, 没有字体能排的行)。"""
    slogan = slogan_of(p, rid)
    if not slogan:
        raise logo.LogoError(f"{rid} 的 release.md 没有登记标语；标语随发布冻结，请在出新发布时登记")
    if not fonts:
        raise logo.LogoError("项目 [fonts] used 还没有字体：用 --font 指定登记过的字体（可写多个，逗号分隔）")
    base = 100.0
    lines, used, skipped = [], [], []
    for i, (field, text) in enumerate(slogan.items()):
        size = base if i == 0 else base * SUB_SIZE
        for fid in fonts:
            try:
                comment, d, bounds, _ = logo.outline_text(fid, text, size)
            except logo.LogoError as e:
                if "不包含这些字符" in str(e):
                    continue
                raise
            lines.append((comment, d, bounds))
            used.append(fid)
            break
        else:
            skipped.append(f"{field}：{text}")
    if not lines:
        raise logo.LogoError(f"字体 {', '.join(fonts)} 都排不了登记的标语，用 --font 换一个包含这些字的字体")
    pad = base * 0.1
    width = max(b[2] - b[0] for _, _, b in lines)
    y, groups = pad, []
    for comment, d, (x0, y0, x1, y1) in lines:
        tx = pad + (width - (x1 - x0)) / 2 - x0
        groups.append(f'  <g transform="translate({logo.fmt_num(tx)} {logo.fmt_num(y - y0)})">\n'
                      f'    {comment}\n    <path fill="{fill}" d="{d}"/>\n  </g>')
        y += (y1 - y0) + base * LINE_GAP
    height = y - base * LINE_GAP + pad
    svg = (f'<svg xmlns="{logo.SVG_NS}" viewBox="0 0 {logo.fmt_num(width + 2 * pad)} {logo.fmt_num(height)}">\n'
           f"  <!-- 标语图起稿：{rid} 登记的标语逐行转曲、居中；按 tagline.md 的排版说明调整 -->\n"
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
        raise logo.LogoError(f"决策记录不存在：{number}（先用 ./logo decision {p.slug} … 记下为什么这样选，再传编号如 003）")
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
        print(f"{tdir.name}  {c.get('title', '')}  标语登记于 {st.get('release')}  "
              f"版本：{'、'.join(vs) or '无'}  选定：{st.get('selected') or '—'}")
    if not project_taglines(p):
        print(f"{p.slug} 还没有独立标语图（./logo tagline new {p.slug} <英文短名> --title <中文名>）")
    rid = p.cfg.get("state", {}).get("current_release")
    if rid:
        hit = effective(p, p.release_dir(rid) / "layouts")
        print(f"当前生效（{rid}）：{describe(hit[1]) if hit else '没有标语图（首页与引用片段改用标语文字）'}")


def cmd_new(a) -> None:
    p = logo.Project(a.slug)
    rid = a.release or p.cfg["state"].get("current_release")
    if not rid:
        raise logo.LogoError("项目还没有标志发布；标语随发布登记，先 ./logo release，或用 --release 指定")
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
    print(f"下一步：与用户填写 tagline.md 的“用途”“排版说明”，再 ./logo tagline version {p.slug} {tid[:3]} 起稿")


def cmd_version(a) -> None:
    p = logo.Project(a.slug)
    tdir = tagline_dir(p, a.tagline)
    rid = tagline_cfg(tdir)["state"]["release"]
    if a.based_on and a.draft:
        raise logo.LogoError("--from 与 --draft 不能同时使用")
    if a.based_on or (versions(tdir) and not a.draft):
        vdir = version_dir(tdir, a.based_on) if a.based_on else versions(tdir)[-1]
        svg, based = logo.read_utf8(vdir / "tagline.svg"), vdir.name
    else:
        fonts = [f.strip() for f in a.font.split(",") if f.strip()] if a.font else \
            list(p.cfg.get("fonts", {}).get("used", []))
        fill = (a.fill or min(p.palette.values(), key=logo.luminance, default="")).upper()
        if fill not in set(p.palette.values()):
            raise logo.LogoError(f"--fill {fill or '（空）'} 不在 {p.slug} 的色板中")
        svg, used, skipped = starter_svg(p, rid, fonts, fill)
        for fid in used:
            if p.add_font(fid):
                print(f"已将字体 {fid} 写入 {p.slug} 的 [fonts] used")
        for line in skipped:
            print(f"⚠ 没有字体能排这一行，已跳过：{line}（用 --font 补充字体后可重新起稿）")
        based = f"{rid} 登记的标语（{', '.join(used)} 转曲起稿）"
    vdir = create_version(tdir, svg, based)
    print(f"已创建标语图版本：{tdir.name}/{vdir.name} → {logo.rel(vdir)}（基于 {based}）")
    if logo.slogan_problems(slogan_of(p, rid), svg, "", "tagline"):
        print(f"⚠ 文字与 {rid} 登记的标语不一致：用 --draft 按登记的标语重新起稿，或用 ./logo outline 替换文字")
    print(f"调整 tagline.svg（文字只能用 ./logo outline --project {p.slug} 转曲）并填写 notes.md 后 "
          f"./logo tagline preview {p.slug} {tdir.name[:3]}/{vdir.name} 给用户看；提交后冻结")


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
    problems = logo.slogan_problems(slogan_of(p, rid), text, f"{tdir.name}/{vdir.name}", "tagline")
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
    if logo.rel(dark) in set(logo.projects_paths("ls-tree", "-r", "--name-only", "-z", "HEAD")):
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
    print(f"已生成深色版：{logo.rel(dark)}；./logo tagline preview {p.slug} {tdir.name[:3]}/{vdir.name} 给用户看，"
          "与版本一起提交（提交后冻结）；封面深色稿的标语分组用 data-mode=\"dark\" 引用它")


def after_change(p: "logo.Project") -> None:
    rid = p.cfg["state"].get("current_release")
    if rid:
        hit = effective(p, p.release_dir(rid) / "layouts")
        print(f"当前生效（{rid}）：{describe(hit[1]) if hit else '没有标语图'}")
    if (p.dir / "latest").exists():
        print(f"项目有 latest/：运行 ./logo latest {p.slug} 更新标语图的固定地址，与本次改动一起提交")
    print("仓库首页显示生效的标语图：运行 ./logo index 后一起提交")


def cmd_select(a) -> None:
    p = logo.Project(a.slug)
    decision = find_decision(p, a.decision)
    rec = f"- **决策**：decisions/{decision.name}\n"
    chosen = [(tdir, tagline_cfg(tdir)) for tdir, _ in selected_taglines(p)]
    if a.release:
        if a.tagline or a.version:
            raise logo.LogoError("--release 表示取消独立标语图、改用发布里的 tagline.svg，不再指定编号与版本")
        if not chosen:
            raise logo.LogoError("现在没有选定的独立标语图，已经在用发布里的 tagline.svg（没有时不显示标语图）")
        dropped = []
        for tdir, cfg in chosen:
            old = cfg["state"]["selected"]
            dropped.append(f"{tdir.name}/{old}")
            cfg["state"]["selected"] = ""
            write_tagline_cfg(tdir, cfg)
            logo.append_text(tdir / "tagline.md", f"\n\n### {logo.today()} 取消选定 {old}，改用发布版式\n{rec}")
        print(f"已取消独立标语图 {'、'.join(dropped)}，改用发布里的 tagline.svg（没有时不显示标语图）")
        after_change(p)
        return
    if not (a.tagline and a.version):
        raise logo.LogoError("用法：./logo tagline select <项目> <编号> <版本> --decision <编号>；"
                             "改用发布版式时 ./logo tagline select <项目> --release --decision <编号>")
    tdir = tagline_dir(p, a.tagline)
    vdir = version_dir(tdir, a.version)
    svg = vdir / "tagline.svg"
    if not svg.exists():
        raise logo.LogoError(f"{logo.rel(vdir)} 缺少 tagline.svg")
    errors: list[str] = []
    logo.check_svg(svg, set(p.palette.values()), errors, [])
    cur = p.cfg["state"].get("current_release")
    if cur:
        errors += logo.slogan_problems(slogan_of(p, cur), logo.read_utf8(svg), logo.rel(svg), "tagline")
    if errors:
        raise logo.LogoError("不能选定：\n  " + "\n  ".join(dict.fromkeys(errors)))
    for other, cfg in chosen:
        if other != tdir:
            old = cfg["state"]["selected"]
            cfg["state"]["selected"] = ""
            write_tagline_cfg(other, cfg)
            logo.append_text(other / "tagline.md", f"\n\n### {logo.today()} 取消选定 {old}，改用 {tdir.name}/{vdir.name}\n{rec}")
    cfg = tagline_cfg(tdir)
    st = cfg["state"]
    st["selected"] = vdir.name
    if st.get("pending") and version_release(vdir) == st["pending"]:
        st["pending"] = ""
    write_tagline_cfg(tdir, cfg)
    logo.append_text(tdir / "tagline.md", f"\n\n### {logo.today()} 选定 {vdir.name}\n{rec}")
    print(f"已选定 {tdir.name}/{vdir.name}；latest/、仓库首页、引用片段与 svg 导出改用它")
    after_change(p)


def cmd_follow(a) -> None:
    p = logo.Project(a.slug)
    tdir = tagline_dir(p, a.tagline)
    cfg = tagline_cfg(tdir)
    st = cfg["state"]
    cur = p.cfg["state"].get("current_release")
    if not cur:
        raise logo.LogoError("项目没有当前发布")
    if st.get("release") == cur:
        raise logo.LogoError(f"{tdir.name} 已依据当前发布 {cur} 登记的标语，无需跟进")
    if not slogan_of(p, cur):
        raise logo.LogoError(f"当前发布 {cur} 没有登记标语，独立标语图无从跟进")
    note = " ".join(a.note.split())
    if not note:
        raise logo.LogoError("--note 须写明用户的决定（原话或要点）")
    old = st.get("release", "")
    st["release"] = cur
    st["pending"] = cur if a.result == "follow" else ""
    write_tagline_cfg(tdir, cfg)
    logo.append_text(tdir / "tagline.md", f"\n\n### {logo.today()} 标语 {old} → {cur}：{FOLLOW_RESULTS[a.result]}\n"
                                           f"- **用户意见**：{note}\n")
    if a.result == "follow":
        print(f"已记录跟进 {cur} 的标语：./logo tagline version {p.slug} {tdir.name[:3]} --draft 按新标语起稿，选定后跟进完成")
    else:
        print(f"已记录不跟进：{tdir.name} 的文字与 {cur} 的标语不一致时不会生效（改用发布版式或不显示）")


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
    c.add_argument("--font", help="起稿用的字体 id，逗号分隔、按顺序尝试（默认项目 [fonts] used）")
    c.add_argument("--fill", help="起稿的文字颜色（须在色板中，默认色板中最深的颜色）")
    c.set_defaults(fn=cmd_version)
    c = ss.add_parser("preview", help="预览：各配色（反白放深色底）与小尺寸")
    c.add_argument("slug")
    c.add_argument("target", help="001 或 001/v002（默认选定版本或最新版本）")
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
    c = ss.add_parser("select", help="选定版本，或用 --release 取消独立标语图、改用发布版式（须引用决策记录）")
    c.add_argument("slug")
    c.add_argument("tagline", nargs="?")
    c.add_argument("version", nargs="?", help="如 v002")
    c.add_argument("--release", action="store_true", help="取消选定的独立标语图，改用发布里的 tagline.svg")
    c.add_argument("--decision", required=True, help="决策记录编号，如 003")
    c.set_defaults(fn=cmd_select)
    c = ss.add_parser("follow", help="发布的标语改了以后，记录标语图是否跟进（用户的决定）")
    c.add_argument("slug")
    c.add_argument("tagline")
    c.add_argument("--result", required=True, choices=list(FOLLOW_RESULTS), help="follow 跟进 / keep 不跟进")
    c.add_argument("--note", required=True, help="用户的决定（原话或要点）")
    c.set_defaults(fn=cmd_follow)
