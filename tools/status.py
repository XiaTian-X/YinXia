"""项目待办：新会话里的 Agent 没有之前的记忆，运行 ./logo status 即可知道每个项目做到哪、下一步做什么。

只读、不渲染（单色结构、越界等渲染类检查留给 ./logo check）；各项判断复用 check 用到的同一批函数，结论与 check 一致。
"""
from __future__ import annotations

import json
import re

import logo

# 待办类别，按处理顺序排列
KINDS = ("暂停", "访谈", "未提交", "设计", "系列", "交付", "图标", "动态", "标语", "封面", "收件箱")


def uncommitted(p: "logo.Project") -> list[str] | None:
    """项目内未提交的路径。读取失败返回 None，不能当作工作区干净。"""
    r = logo.git("--no-optional-locks", "status", "--porcelain", "-z", "--no-renames",
                 "--untracked-files=all", "--", p.slug, check=False, repo="projects")
    if r.returncode:
        return None
    return [x[3:] for x in r.stdout.decode("utf-8").split("\0") if len(x) > 3]


def project_todo(p: "logo.Project", *, human: bool = False, project_only: bool = False) -> list[dict]:
    """面向用户的提示可展开说明，--json 保留按类别、说明、命令分列的简报。"""
    import covers  # 延迟导入：均依赖 logo
    import icons
    import importer
    import motions
    import series
    import taglines
    out: list[dict] = []
    cli = logo.cli_prefix()

    def add(kind: str, text: str, command: str = "") -> None:
        out.append({"kind": kind, "text": text, "command": command})

    st = p.cfg.get("state", {})
    cur = st.get("current_release", "")
    if not isinstance(cur, str) or cur and not logo.RELEASE_RE.fullmatch(cur):
        raise logo.LogoError("current_release 须为发布号或空字符串，请先核实本项目配置")
    # -- 访谈 --
    brief = p.dir / "brief.md"
    holes = logo.document_issues(f"{p.slug}/brief.md", logo.read_utf8(brief)) if brief.exists() else ["缺少 brief.md"]
    if holes:
        text = (f"请和用户补齐需求说明 brief.md。还有 {len(holes)} 处没填完整，例如“{holes[0]}”。" if human else
                f"brief.md 还有 {len(holes)} 处缺失或未填写（如“{holes[0]}”），需求访谈未完成")
        add("访谈", text, "与用户完成 logo-workflow 第 0 步访谈")
    if not project_only and (rh := series.rules_holes(p)):
        sid = series.membership(p)["id"]
        add("访谈", f"系列规则 {series.rules_path(sid)} 还有 {len(rh)} 处未填写", "与用户确定系列规则")
    # -- 未提交 --
    changed = uncommitted(p)
    review = f"{logo.projects_git_prefix()} --no-optional-locks status --short --untracked-files=all"
    if changed is None:
        add("未提交", "Git 状态读取失败，改动范围待确认", review)
    elif changed:
        docs = []
        for c in changed:
            path = logo.PROJECTS / c
            try:
                if path.suffix == ".md" and path.is_file() and logo.document_issues(
                        c, path.read_text(encoding="utf-8", errors="ignore")):
                    docs.append(c)
            except OSError as e:
                add("未提交", f"{c} 无法读取（{e.strerror}），改动内容待确认", review)
        text = f"有 {len(changed)} 个文件改动未提交" + (f"，其中 {len(docs)} 份文档缺失内容或仍有模板占位：{', '.join(docs[:3])}" if docs else "")
        add("未提交", text, f"先看 {cli} index --preview，核对后运行 {cli} index && {cli} check。"
            f"用 {review} 确认范围，分别审查工作区、未跟踪文件和暂存区。"
            "按路径暂存获准改动，复核全部暂存内容并获准后提交。")
    # -- 设计 --
    sel = st.get("selected_version")
    try:
        root = p.release_root_version(cur) if cur else None
    except logo.LogoError:
        root = None
    m = None if project_only else series.membership(p)
    inheriting_sub = bool(m and m.get("role") == "sub" and m.get("id") in series.all_series()
                          and series.load_series(m["id"]).get("architecture") in series.INHERITING)
    stage = st.get("stage", "")
    if stage == "paused":
        add("暂停", "项目已暂停（以下待办供恢复时参考）", f"恢复时 {cli} state {p.slug} stage=iterating")
    versions = [f"{d.name.split('-', 1)[0]}-{v.name}" for d in p.directions() for v in p.versions_in(d)]
    if not holes and not p.directions():
        add("设计", "还没有设计方向", f"{cli} direction {p.slug} A <英文短名>")
    elif versions and not sel:
        add("设计", f"已有 {len(versions)} 个版本，尚未选定", f"{cli} compare {p.slug} 给用户看，选定后 {cli} decision 并 "
            f"{cli} state {p.slug} selected_version=<版本>")
    if sel and "-v" in sel:  # 选定版本之后同方向又有新版本：系统判断不了用户是否看过，只提示给用户看
        letter, num = sel.split("-v")
        newer = [v for v in versions if v.startswith(f"{letter}-v") and v.split("-v")[1] > num]
        if newer:
            text = f"目前选的是 {sel}。同一方向还有更新的稿件" if human else f"选定版本 {sel} 之后又有新版本"
            add("设计", f"{text}：{'、'.join(newer)}",
                f"{cli} compare {p.slug} {sel} {' '.join(newer)} 给用户看后决定是否选定")
    if sel and sel != root:
        # 取消当前发布或改选以前的稿件，并不意味着这份稿件从未发布。
        try:
            released = any(p.release_root_version(rd.name) == sel for rd in p.releases())
        except (logo.LogoError, OSError):
            add("设计", f"无法核实选定版本 {sel} 的发布记录", f"{cli} check {p.slug}")
        else:
            if not released:
                if inheriting_sub and not series.review_passed(m["id"], p.slug, sel):
                    add("设计", f"选定版本 {sel} 尚未通过系列评审",
                        f"{cli} series compare {m['id']} --with {p.slug}={sel}，给用户看后按对比图中的成员和稿号记录评审")
                add("设计", f"选定版本 {sel} 尚未发布", f"与用户确认定稿：{cli} decision {p.slug} finalize-… 后 {cli} release {p.slug} --from {sel}")
    # -- 系列 --
    if not project_only and (up := series.pending_update(p)):
        _, master, based, latest = up
        text = (f"母品牌 {master.slug} 的当前发布是 {latest}。这个子品牌依据的是 {based}。" if human else
                f"母品牌 {master.slug} 已发布 {latest}（本项目依据 {based}），")
        changed, added = series.palette_diff(p, master)
        text += series.diff_text(changed, added)
        advice, palette = series.sync_advice(changed, added)
        if human:
            text += "。" + advice
        add("系列", text, f"与用户确认后 {cli} series sync {p.slug} --palette {palette} --note \"…\"")
    # -- 交付 --
    if cur and stage == "releasing" and sel == root:
        if human:
            add("交付", f"{cur} 还没标为“已交付”。请先核实交付情况。",
                f"需要生成文件时运行 {cli} export {p.slug}。确认已交付后，再运行 {cli} state {p.slug} stage=delivered")
        else:
            add("交付", f"当前发布 {cur} 尚未标记交付", f"{cli} export {p.slug} 交付后 {cli} state {p.slug} stage=delivered")
    if cur:
        guide = p.dir / "releases" / cur / "guide.md"
        if not guide.is_file():
            add("交付", f"当前发布 {cur} 缺少 guide.md，无法导出", f"请核对并恢复使用指南，再运行 {cli} check {p.slug}")
        elif logo.document_issues(f"{p.slug}/releases/{cur}/guide.md", logo.read_utf8(guide)):
            add("交付", f"当前发布 {cur} 的 guide.md 未填完，无法导出",
                f"尚未提交时请先填完。已提交的指南只能追加，需要重写时用 {cli} release {p.slug} --from {cur} 新建发布")
        # 交付清单只能判定来源可读的目标是否过期。即使尚未导出，也要逐项报告选定后丢失的依据。
        for kind, label, groups in (("icon", "应用图标", icons.project_icons(p)),
                                    ("motion", "动态标志", motions.project_motions(p)),
                                    ("tagline", "标语图", taglines.project_taglines(p))):
            for group in groups:
                try:
                    cfg = logo.asset_config(group, kind)
                    if vdir := logo.selected_asset(group, kind, cfg):
                        logo.checked_asset_release(vdir)
                except (logo.LogoError, OSError) as e:
                    add("交付", f"{label}选定来源无法核对：{e}", f"先核对并恢复原件，再运行 {cli} check {p.slug}")
        if (stale := icons.stale_delivery(p)):
            add("交付", f"dist/{cur} 中的 {'、'.join(stale)} 不是用当前的应用图标生成的",
                f"{cli} export {p.slug} {' '.join(stale)} 重新生成后再交付")
        if motions.stale_delivery(p):
            add("交付", f"dist/{cur}/motion 不是用当前选定的动态标志生成的", f"{cli} export {p.slug} motion 重新生成后再交付")
        if taglines.stale_delivery(p):
            text = (f"dist/{cur}/svg 的导出记录与当前生效的标语图来源不一致。" if human else
                    f"dist/{cur}/svg 中的标语图不是当前生效的那份")
            add("交付", text, f"{cli} export {p.slug} svg 重新生成后再交付")
        terms: list[str] = []
        importer.terms_warnings(p, terms)
        for w in terms:
            add("交付", w.split(": ", 1)[-1], "与用户确认版权与商用权")
    for rd in p.releases():
        if issue := logo.dist_guide_issue(p, rd.name, project_only=project_only):
            add("交付", issue, "先确认所需依据和查阅范围" if project_only else
                f"交付前请核对并按需重新导出，例如 {cli} export {p.slug} svg --release {rd.name}")
    # -- 应用图标 --
    for text, command in icons.todos(p):
        add("图标", text, command)
    # -- 动态标志 --
    for text, command in motions.todos(p, include_series=not project_only):
        add("动态", text, command)
    # -- 标语图 --
    for text, command in taglines.todos(p):
        add("标语", text, command)
    # -- 封面 --
    for cdir in covers.project_covers(p):
        try:
            cfg = covers.cover_cfg(cdir)
            outdated = covers.outdated_warning(p, cdir, cfg, with_command=False)
            notes = [] if project_only else covers.skeleton_notes(cdir, cfg["cover"])
        except (logo.LogoError, KeyError):
            add("封面", f"{cdir.name}：cover.toml 无效", f"{cli} check {p.slug}")
            continue
        if outdated:
            text = outdated.removeprefix(f"{logo.rel(cdir)}：")
            add("封面", f"{cdir.name}：{text}", f"{cli} cover sync-logo {p.slug} {cdir.name[:3]}")
        for n in notes:  # 去掉封面目录前缀，只保留画幅文件名与说明
            text = re.sub(rf"^{re.escape(logo.rel(cdir))}(/|[：:]\s*)", "", n)
            add("封面", f"{cdir.name}：{text}", f"{cli} cover preview {p.slug} {cdir.name[:3]}")
    # -- 收件箱 --
    for it in ([] if project_only else importer.inbox_items()):
        if it["meta"].get("project") == p.slug:
            add("收件箱", f"{logo.rel(importer.INBOX)}/{it['file']} 待导入（{it['type']}）", f"{cli} import / cover import … --analyze，给用户看后导入")
    return sorted(out, key=lambda x: KINDS.index(x["kind"]))


def global_todo(*, human: bool = True) -> list[dict]:
    import covers  # 延迟导入：均依赖 logo
    import importer
    import series
    out = []
    for it in importer.inbox_items():
        if not it["meta"].get("project"):
            out.append({"kind": "收件箱", "text": f"{logo.rel(importer.INBOX)}/{it['file']} 去向待定（{it['type']}）", "command": "问用户放进哪个项目"})
    for sid in series.all_series():
        fam = covers.Family(sid)
        for cdir in covers.project_covers(fam):
            try:
                w = covers.family_outdated_warning(fam, cdir, covers.cover_cfg(cdir), with_command=False)
            except (logo.LogoError, KeyError):
                continue
            if w:
                out.append({"kind": "封面", "text": w,
                            "command": f"{logo.cli_prefix()} cover sync-logo {fam.slug} {cdir.name[:3]}"})
    backup: list[str] = []
    logo.check_backup(backup, projects_label="设计" if human else "项目")  # JSON 沿用原文字，避免影响读取方
    out += [{"kind": "备份", "text": w.split("：", 1)[0],
             "command": "告知用户并核对备份目标，未经授权不添加远程或推送"} for w in backup]
    return out


def cmd_status(a) -> None:
    if not logo.projects_repo_ready():
        raise logo.LogoError(logo.missing_repo_hint())
    projects = [logo.Project(a.slug)] if a.slug else logo.all_projects()
    data = {"repository": logo.REPOSITORY_ID, "projects": [], "global": [] if a.slug else global_todo(human=not a.json)}
    if a.project_only:
        data["global"].append({"kind": "范围", "text": "仅核对本项目，未查系列、封面骨架或收件箱", "command": ""})
    for p in projects:
        try:
            st = p.cfg.get("state", {})
            name = p.cfg.get("project", {}).get("name", "")
            entry = {"slug": p.slug, "name": name if a.json else logo.display_line(name), "stage": st.get("stage", ""),
                     "current_release": st.get("current_release", ""),
                     "todo": project_todo(p, human=not a.json, project_only=a.project_only)}
        except logo.LogoError as e:  # 一个项目的配置坏了，不影响查看其他项目的待办
            entry = {"slug": p.slug, "name": "", "stage": "?", "current_release": "",
                     "todo": [{"kind": "访谈", "text": f"项目配置无法读取：{e}",
                               "command": f"{logo.cli_prefix()} check {p.slug}"}]}
        data["projects"].append(entry)
    if a.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return
    if logo.REPOSITORY_ID != "default":
        print(f"设计仓库：{logo.REPOSITORY_ID}（{logo.rel(logo.PROJECTS)}）")
    if not data["projects"]:
        print(f"还没有项目：先与用户完成需求访谈（logo-workflow 第 0 步），再 {logo.cli_prefix()} new")
    for p, pr in zip(projects, data["projects"]):
        if pr["stage"] == "?":
            print(f"{pr['slug']}（发布状态未知）")
        else:
            release = f"当前发布 {pr['current_release']}" if pr["current_release"] else p.no_current_release_text()
            print(f"{pr['slug']}（{pr['name']} · {pr['stage']} · {release}）")
        for i, t in enumerate(pr["todo"], 1):
            print(f"  {i}. [{t['kind']}] {t['text']}" + (f"\n     → {t['command']}" if t["command"] else ""))
        if not pr["todo"]:
            print("  没有待办")
    if data["global"]:
        print("全局：")
        for t in data["global"]:
            print(f"  - [{t['kind']}] {t['text']}" + (f"（{t['command']}）" if t["command"] else ""))
    if not a.project_only:
        print(f"以上不含渲染类检查。完整检查请运行 {logo.cli_prefix()} check。请把待办讲给用户，问从哪一项开始。")


def register(sub) -> None:
    s = sub.add_parser("status", help="各项目的进度与待办（新会话先运行，把待办讲给用户）")
    s.add_argument("slug", nargs="?", help="只列这个项目的待办，默认还查系列和收件箱")
    s.add_argument("--project-only", action="store_true", help="指定项目时跳过系列、封面骨架和收件箱，仍检查仓库和缓存路径")
    s.add_argument("--json", action="store_true", help="以 JSON 输出（供 Agent 读取）")
    s.add_argument("--all-repos", action="store_true", help="汇总所有已登记设计仓库")
    s.set_defaults(fn=cmd_status)
