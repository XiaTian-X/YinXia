"""防护规则测试：不可变、SVG 规范、文档完整、结构白名单、密钥扫描、钩子与仓库拆分。

全部经由真实的 git commit 触发钩子，断言拦截与否及原因。
"""
from __future__ import annotations

import unittest

from helpers import HAS_RENDER, PRIMARY, TRIANGLE, Workspace, fill_doc


class GuardBase(unittest.TestCase):
    def setUp(self):
        self.ws = Workspace()
        self.addCleanup(self.ws.cleanup)
        self.p = self.ws.new_project()
        self.v1 = self.ws.new_version()
        r = self.ws.commit("projects", "[demo] A-v001")
        self.assertEqual(r.returncode, 0, self.ws.blocked(r))

    def assertBlocked(self, r, *fragments: str):
        self.assertNotEqual(r.returncode, 0, "应被拦截却提交成功")
        text = "\n".join(self.ws.blocked(r))
        for frag in fragments:
            self.assertIn(frag, text)

    def assertCommitted(self, r):
        self.assertEqual(r.returncode, 0, "\n".join(self.ws.blocked(r)))


class ImmutabilityTest(GuardBase):
    def test_frozen_svg(self):
        (self.v1 / "logo.svg").write_text(TRIANGLE.format(c=PRIMARY).replace("90 90", "80 90"), encoding="utf-8")
        self.assertBlocked(self.ws.commit("projects", "x"), "已冻结的文件被修改")

    def test_frozen_delete(self):
        (self.v1 / "logo.svg").unlink()
        self.assertBlocked(self.ws.commit("projects", "x"), "已冻结的文件被删除")

    def test_append_only(self):
        notes = self.v1 / "notes.md"
        original = notes.read_text(encoding="utf-8")
        notes.write_text(original + "\n- 2026-10-13 用户：很好\n", encoding="utf-8")
        self.assertCommitted(self.ws.commit("projects", "[demo] review"))
        notes.write_text("# 改写\n" + notes.read_text(encoding="utf-8"), encoding="utf-8")
        self.assertBlocked(self.ws.commit("projects", "x"), "只允许在末尾追加")

    def test_concept_image_frozen(self):
        img = self.ws.tmp / "c.png"
        img.write_bytes(b"\x89PNG")
        self.ws.logo("concept", "demo", str(img), "--name", "c", "--prompt", "p")
        fill_doc(self.p / "concepts" / "001-c.md")
        self.ws.logo("index")
        self.assertCommitted(self.ws.commit("projects", "[demo] concept"))
        (self.p / "concepts" / "001-c.png").write_bytes(b"\x89PNG changed")
        self.assertBlocked(self.ws.commit("projects", "x"), "已冻结")


class SvgAndStateTest(GuardBase):
    def test_staged_content_is_checked(self):
        v2 = self.ws.new_version()
        (v2 / "logo.svg").write_text(TRIANGLE.format(c="#FF0000"), encoding="utf-8")
        self.ws.git("projects", "add", "-A")
        (v2 / "logo.svg").write_text(TRIANGLE.format(c=PRIMARY), encoding="utf-8")  # 工作区改好，暂存区仍是坏的
        self.assertBlocked(self.ws.commit("projects", "x", add=False), "#FF0000")

    def test_required_files_checked_in_index(self):
        """必需文件以暂存区为准：logo.svg 只在工作区、没有暂存时，提交里就缺了图形文件。"""
        v2 = self.ws.new_version()
        self.ws.git("projects", "add", "-A")
        self.ws.git("projects", "reset", "-q", str(v2 / "logo.svg"))
        self.assertBlocked(self.ws.commit("projects", "x", add=False), "v002: 缺少 logo.svg（未暂存）")
        self.ws.git("projects", "add", str(v2 / "logo.svg"))
        self.assertCommitted(self.ws.commit("projects", "[demo] A-v002", add=False))

    def test_state_must_reference_staged_content(self):
        self.ws.new_version()  # A-v002 只在工作区
        toml = self.p / "project.toml"
        toml.write_text(toml.read_text(encoding="utf-8").replace('selected_direction = ""', 'selected_direction = "A"')
                        .replace('selected_version = ""', 'selected_version = "A-v002"'), encoding="utf-8")
        self.ws.logo("index")
        self.ws.git("projects", "add", "demo/project.toml", "PROJECTS.md")
        self.assertBlocked(self.ws.commit("projects", "x", add=False), "selected_version 无效", "A-v002 没有暂存")

    def test_unstaged_work_does_not_block_other_commits(self):
        v2 = self.ws.new_version()
        (v2 / "logo.svg").write_text(TRIANGLE.format(c="#FF0000"), encoding="utf-8")  # 未完成、未暂存的新版本
        notes = self.v1 / "notes.md"
        notes.write_text(notes.read_text(encoding="utf-8") + "\n- 2026-10-27 用户：可以\n", encoding="utf-8")
        self.ws.git("projects", "add", str(notes))
        self.assertCommitted(self.ws.commit("projects", "[demo] review", add=False))

    def test_event_attr_and_external_css(self):
        v2 = self.ws.new_version()
        (v2 / "logo.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 9 9" onload="x()">'
                                     "<style>@import url(https://x.example/a.css);</style></svg>", encoding="utf-8")
        self.assertBlocked(self.ws.commit("projects", "x"), "禁止事件属性", "@import")

    def test_state_contradiction(self):
        self.ws.new_version(letter="B", name="wave")
        self.assertCommitted(self.ws.commit("projects", "[demo] B-v001"))
        toml = self.p / "project.toml"
        toml.write_text(toml.read_text(encoding="utf-8").replace('selected_direction = ""', 'selected_direction = "B"')
                        .replace('selected_version = ""', 'selected_version = "A-v001"'), encoding="utf-8")
        self.ws.logo("index")
        self.assertBlocked(self.ws.commit("projects", "x"), "不属于")


class DocsTest(GuardBase):
    def test_unfilled_new_docs_blocked(self):
        self.ws.logo("direction", "demo", "C", "circle")
        self.ws.logo("version", "demo", "C")
        (next((self.p / "directions").glob("C-*")) / "v001" / "logo.svg").write_text(TRIANGLE.format(c=PRIMARY),
                                                                                       encoding="utf-8")
        self.ws.logo("index")
        self.assertBlocked(self.ws.commit("projects", "x"), "direction.md", "notes.md", "模板占位")

    def test_new_method_sections_must_be_filled(self):
        """方向的“一句话理念”“标志结构”与版本的“自查”是新模板的必填段：原样留着提示不能提交。"""
        self.ws.logo("direction", "demo", "C", "circle")
        ddir = next((self.p / "directions").glob("C-*"))
        fill_doc(ddir / "direction.md")
        vdir = ddir / "v001"
        self.ws.logo("version", "demo", "C")
        (vdir / "logo.svg").write_text(TRIANGLE.format(c=PRIMARY), encoding="utf-8")
        fill_doc(vdir / "notes.md")
        check = next(ln for ln in (self.ws.root / "templates" / "version-notes.md").read_text(encoding="utf-8").splitlines()
                     if ln.startswith("（按 logo-workflow 自查清单"))
        notes = (vdir / "notes.md").read_text(encoding="utf-8")
        head, tail = notes.split("## 3. 自查\n", 1)
        (vdir / "notes.md").write_text(head + "## 3. 自查\n" + check + "\n" + tail.split("\n", 1)[1], encoding="utf-8")
        self.ws.logo("index")
        self.assertBlocked(self.ws.commit("projects", "x"), "notes.md", "模板占位", "自查清单")
        fill_doc(vdir / "notes.md")
        direction = (ddir / "direction.md").read_text(encoding="utf-8")
        self.assertIn("## 一句话理念", direction)
        self.assertIn("## 标志结构", direction)
        self.assertCommitted(self.ws.commit("projects", "[demo] C-v001"))

    def test_release_requires_decision(self):
        self.ws.logo("release", "demo", "--from", "A-v001")
        rdir = self.p / "releases" / "r1"
        fill_doc(rdir / "release.md")
        fill_doc(rdir / "guide.md")
        self.ws.logo("index")
        self.assertBlocked(self.ws.commit("projects", "x"), "须引用决策记录")
        with (rdir / "release.md").open("a", encoding="utf-8") as f:
            f.write("\n依据：decisions/007-missing.md\n")
        self.assertBlocked(self.ws.commit("projects", "x"), "决策记录不存在")

    def test_referenced_decision_must_be_staged(self):
        """release.md 引用的决策记录只在工作区、没有暂存时，历史里的追溯链是断的。"""
        self.ws.logo("decision", "demo", "finalize", "--title", "定稿")
        dec = next((self.p / "decisions").glob("*.md"))
        fill_doc(dec)
        self.ws.logo("release", "demo", "--from", "A-v001")
        rdir = self.p / "releases" / "r1"
        fill_doc(rdir / "release.md")
        with (rdir / "release.md").open("a", encoding="utf-8") as f:
            f.write("\n依据：decisions/001-finalize.md\n")
        fill_doc(rdir / "guide.md")
        self.ws.logo("index")
        self.ws.git("projects", "add", "-A")
        self.ws.git("projects", "reset", "-q", str(dec))
        self.assertBlocked(self.ws.commit("projects", "x", add=False), "决策记录不存在 decisions/001-finalize.md（或未暂存）")
        self.ws.git("projects", "add", str(dec))
        self.assertCommitted(self.ws.commit("projects", "[demo] r1", add=False))

    def test_brief_only_warns(self):
        brief = self.p / "brief.md"
        brief.write_text(brief.read_text(encoding="utf-8") + "\n- **目标受众**：\n", encoding="utf-8")  # 模板原样的空字段
        self.assertIn("brief.md: 还有 1 处缺失或未填写", self.ws.logo("check").stdout)
        self.assertCommitted(self.ws.commit("projects", "[demo] brief"))  # brief 可随时修改，只提醒不拦截


class DamagedFilesTest(GuardBase):
    """单个损坏的文件要报出文件名，不能变成 Python 异常，也不能拖垮无关的操作。"""

    def assertClean(self, r):
        self.assertNotIn('Traceback', r.stdout + r.stderr)

    def test_non_utf8_brief_stays_with_its_project(self):
        ws = self.ws
        ws.new_project("other")
        (self.p / "brief.md").write_bytes(b"\xff")
        out = ws.logo("status").stdout
        self.assertIn("projects/demo/brief.md: 不是 UTF-8", out)
        self.assertIn("other（", out)
        self.assertIn("demo/brief.md: 不是 UTF-8", ws.logo("check").stdout)
        self.assertIn("demo/brief.md: 不是 UTF-8", ws.logo("--repo", "default", "check", "--staged", "--scope", "system").stdout)
        self.assertIn("不是 UTF-8", ws.logo("direction", "demo", "Z", "zed", ok=False).stderr)
        ws.logo("decision", "other", "note")
        fill_doc(next((ws.projects / "other" / "decisions").glob("*.md")))
        ws.git("projects", "add", "other")
        self.assertCommitted(ws.commit("projects", "[other] note", add=False))  # 未暂存的坏文件不拦别的提交
        ws.git("projects", "add", "demo/brief.md")
        self.assertBlocked(ws.commit("projects", "[demo] brief", add=False), "demo/brief.md: 不是 UTF-8")

    def test_non_utf8_design_files_are_named(self):
        ws = self.ws
        svg = self.v1 / "logo.svg"
        svg.write_bytes(b"\xff")
        r = ws.logo("preview", "demo", "A-v001", ok=False)
        self.assertIn("logo.svg: 不是 UTF-8", r.stderr)
        self.assertClean(r)
        svg.write_text(TRIANGLE.format(c=PRIMARY), encoding="utf-8")
        (ws.projects / ".gitignore").write_bytes(b"\xff")
        r = ws.logo("check", ok=False)
        self.assertIn(".gitignore 与系统模板不一致", r.stdout)
        self.assertClean(r)

    def test_version_and_sidecar_reads_name_the_file(self):
        ws = self.ws
        (self.v1 / "logo.svg").write_bytes(b"\xff")  # 上一版是新版本的起稿底稿
        r = ws.logo("version", "demo", "A", ok=False)
        self.assertIn("v001/logo.svg: 不是 UTF-8", r.stderr)
        self.assertClean(r)
        (ws.root / "templates" / "blank.svg").unlink()
        r = ws.logo("version", "demo", "A", "--blank", ok=False)
        self.assertIn("系统模板缺失：templates/blank.svg", r.stderr)
        self.assertClean(r)
        inbox = ws.root / "inbox"
        inbox.mkdir(exist_ok=True)
        (inbox / "a.svg").write_text(TRIANGLE.format(c=PRIMARY), encoding="utf-8")
        (inbox / "a.svg.import.toml").write_bytes(b"\xff")
        r = ws.logo("import", str(inbox / "a.svg"), "--project", "demo", "--direction", "A", "--analyze", ok=False)
        self.assertIn("a.svg.import.toml: 不是 UTF-8", r.stderr)
        self.assertClean(r)

    def test_missing_template_is_reported(self):
        (self.ws.root / "templates" / "brief.md").unlink()
        r = self.ws.logo("status", ok=False)
        self.assertIn("系统模板缺失", r.stdout + r.stderr)
        self.assertClean(r)
        r = self.ws.logo("--repo", "default", "check", "--staged", "--scope", "system", ok=False)  # 缺模板是系统问题，要拦
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("系统模板缺失：templates/brief.md", r.stdout)

    def test_disposable_cache_files_never_break_commands(self):
        ws = self.ws
        cache = ws.root / ".cache"
        history, structure = cache / "history-check.json", cache / "structure-cache.json"
        cache.mkdir(exist_ok=True)
        for text in ("[1]", "{bad", '{"key": 1}'):
            history.write_text(text, encoding="utf-8")
            structure.write_text(text, encoding="utf-8")
            self.assertClean(ws.logo("check"))
        history.unlink()
        history.mkdir()
        structure.unlink()
        structure.mkdir()
        self.assertClean(ws.logo("check"))
        self.assertEqual(sorted(x.name for x in cache.glob(".*.tmp")), [])  # 写不进去也不留临时文件
        (cache / "demo").mkdir(exist_ok=True)
        import shutil
        shutil.rmtree(cache / "demo")
        (cache / "demo").write_text("x", encoding="utf-8")
        r = ws.logo("preview", "demo", "A-v001", ok=False)
        self.assertIn("无法读写", r.stderr)
        self.assertClean(r)


class LegacyDataTest(GuardBase):
    """规则出台前（或绕过钩子）提交的数据：钩子只看新增文档，这些要由 check 提醒。"""

    def bypass(self, msg: str) -> None:
        self.ws.git("projects", "add", "-A")
        self.ws.git("projects", "commit", "-q", "--no-verify", "-m", msg)

    def release(self, src: str) -> str:
        """发布并填完文档、引用决策记录（不提交），返回发布号。"""
        out = self.ws.logo("release", "demo", "--from", src).stdout
        rid = out.split("已创建发布：", 1)[1].split()[0]
        rdir = self.p / "releases" / rid
        if not list((self.p / "decisions").glob("*.md")):
            self.ws.logo("decision", "demo", "finalize-a-v001")
            fill_doc(next((self.p / "decisions").glob("*.md")))
        fill_doc(rdir / "release.md")
        fill_doc(rdir / "guide.md")
        with (rdir / "release.md").open("a", encoding="utf-8") as f:
            f.write("\n依据：decisions/001-finalize-a-v001.md\n")
        self.ws.logo("index")
        return rid

    def test_missing_legacy_guide_allows_unrelated_commits_but_never_export(self):
        ws = self.ws
        self.release("A-v001")
        guide = self.p / "releases/r1/guide.md"
        original = guide.read_bytes()
        guide.unlink()
        self.bypass("legacy release without guide")
        with (self.p / "brief.md").open("a", encoding="utf-8") as f:
            f.write("\n补充使用场景。\n")
        self.assertCommitted(ws.git("projects", "commit", "--only", "-m", "review", "--", "demo/brief.md", ok=False))
        self.assertIn("guide.md", ws.logo("check", "demo").stdout)
        self.assertIn("guide.md", ws.logo("export", "demo", "svg", ok=False).stderr)
        guide.write_bytes(original)
        self.assertCommitted(ws.commit("projects", "supply missing guide"))
        guide.unlink()
        self.assertBlocked(ws.commit("projects", "remove guide"), "guide.md", "只追加文件不能删除")

    def test_guide_and_decision_need_content_in_index_and_export(self):
        ws = self.ws
        self.release("A-v001")
        guide = self.p / "releases/r1/guide.md"
        decision = self.p / "decisions/001-finalize-a-v001.md"
        for path in (guide, decision):
            original = path.read_bytes()
            path.write_bytes(b" \n<!-- empty -->\n")
            ws.git("projects", "add", "-A")
            self.assertIn(path.name, ws.logo("export", "demo", "svg", ok=False).stderr)
            self.assertFalse((self.p / "dist").exists())
            path.write_bytes(original)
            self.assertBlocked(ws.commit("projects", "blank document", add=False), path.name, "正文")
        self.assertCommitted(ws.commit("projects", "complete documents"))

    def test_multiline_decision_and_guide_fields_keep_real_content(self):
        ws = self.ws
        self.release("A-v001")
        guide = self.p / "releases/r1/guide.md"
        decision = self.p / "decisions/001-finalize-a-v001.md"
        guide.write_text(guide.read_text().replace("- **安全留白**： 测试内容", "- **安全留白**：\n  至少一个字高"))
        decision.write_text(decision.read_text().replace("1. **选项 A**: 测试内容", "1. **选项 A**:\n   沿用旧方案"))
        self.assertIn("至少一个字高", guide.read_text())
        self.assertIn("沿用旧方案", decision.read_text())
        self.assertCommitted(ws.commit("projects", "multiline fields"))
        with decision.open("a") as f:
            f.write("\n## 复审\n- **用户意见**：\n  - 继续沿用现有标志。\n  - 下个发布再调整配色。\n")
        result = ws.commit("projects", "additional feedback")
        self.assertCommitted(result)
        self.assertNotIn("未填完", result.stdout + result.stderr)
        ws.logo("export", "demo", "svg")
        self.assertNotIn("无法导出", ws.logo("check", "demo").stdout)

    def test_empty_decision_fields_do_not_borrow_other_items(self):
        from helpers import logo
        path = "demo/decisions/001-test.md"
        for tail in ("", "  <!-- 仅有注释 -->", "  - ", "  ## 标题", "- 下一项", "- **用途**：已填",
                     " - **用途**：已填"):
            with self.subTest(tail=tail):
                field = "- **用户意见**："
                self.assertIn(field, logo.document_issues(path, f"已有正文\n{field}\n{tail}\n## 之后\n正文\n"))
        for indent in ("", " ", "  "):
            self.assertIn("1. **选项 A**:", logo.document_issues(path, f"1. **选项 A**:\n{indent}2. **选项 B**: 已填"))
        self.assertFalse(logo.document_issues(path, "1. **选项 A**:\n   - 沿用"))
        self.assertFalse(logo.document_issues(path, "- **色值**：\n  #112233"))

    def test_new_reference_in_committed_release_must_have_staged_content(self):
        ws = self.ws
        self.release("A-v001")
        md = self.p / "releases/r1/release.md"
        ws.logo("decision", "demo", "extra")
        old = self.p / "decisions/002-extra.md"
        old.write_bytes(b"")
        self.bypass("legacy empty decision")
        with md.open("a") as f:
            f.write("\n补记 decisions/002-extra.md\n")
        old.write_text("已核对，继续沿用。\n")
        def only():
            return ws.git("projects", "commit", "--only", "-m", "review", "--", "demo/releases/r1/release.md", ok=False)
        self.assertBlocked(only(), old.name, "缺少正文")
        self.assertCommitted(ws.commit("projects", "complete old decision and reference"))
        ws.logo("decision", "demo", "new")
        fill_doc(self.p / "decisions/003-new.md")
        with md.open("a") as f:
            f.write("\n补记 decisions/003-new.md\n")
        self.assertBlocked(only(), "003-new.md", "未暂存")
        self.assertCommitted(ws.commit("projects", "include decision"))
        # 历史中原有的残缺引用不因无关评审而阻断提交。
        with md.open("a") as f:
            f.write("\n历史 decisions/004-missing.md\n")
        self.bypass("old missing reference")
        with md.open("a") as f:
            f.write("\n今天仅核对留白。\n")
        self.assertCommitted(only())

    def test_merge_only_freeze_violations_and_inherited_updates(self):
        ws = self.ws
        def git(*args):
            return ws.git("projects", *args).stdout.strip()
        self.release("A-v001")
        md = self.p / "releases/r1/release.md"
        md.write_text(md.read_text().replace("- **中文**： 测试内容", "- **中文**：无"))
        self.assertCommitted(ws.commit("projects", "r1"))
        git("switch", "-c", "feedback")
        with md.open("a") as f:
            f.write("\n评审通过。\n")
        self.assertCommitted(ws.commit("projects", "review"))
        git("switch", "main")
        git("merge", "--no-ff", "--no-edit", "feedback")
        self.assertNotIn("违反不可变规则", ws.logo("check").stdout)
        git("switch", "-c", "supplement")
        with (self.p / "brief.md").open("a") as f:
            f.write("\n用于小尺寸。\n")
        self.assertCommitted(ws.commit("projects", "more details"))
        git("switch", "main")
        git("merge", "--no-ff", "--no-commit", "supplement")
        with md.open("a") as f:
            f.write("\n## 标语\n- **中文**：改写\n")
        (md.parent / "layouts/primary.svg").write_text(TRIANGLE.format(c="#111111"))
        self.bypass("legacy merge with extra changes")
        commit = git("rev-parse", "HEAD")[:7]
        for _ in range(2):
            out = ws.logo("check").stdout
            self.assertIn(f"{commit} 改变了冻结标语 demo/releases/r1/release.md", out)
            self.assertEqual(out.count(f"{commit} 修改了冻结文件 demo/releases/r1/layouts/primary.svg"), 1)

    def test_merge_of_records_appended_on_both_sides(self):
        """两边都追加过记录时，保留当前分支原样、在末尾补记另一边不算改写。历史检查与提交检查口径一致。"""
        ws, notes = self.ws, self.v1 / "notes.md"
        path = notes.relative_to(ws.projects).as_posix()

        def append(text):
            with notes.open("a", encoding="utf-8") as f:
                f.write(f"\n{text}\n")

        def diverge(branch):
            ws.git("projects", "switch", "-c", branch)
            append(f"{branch} 的评审。")
            self.assertCommitted(ws.commit("projects", branch))
            ws.git("projects", "switch", "main")
            append(f"与 {branch} 同时的评审。")
            self.assertCommitted(ws.commit("projects", "review"))
            self.assertIn("CONFLICT", ws.git("projects", "merge", branch, ok=False).stdout)

        diverge("one")
        ws.git("projects", "checkout", "HEAD", "--", path)
        append("补记 one 的评审。")
        self.assertCommitted(ws.commit("projects", "merge one"))
        self.assertEqual(len(ws.git("projects", "show", "-s", "--format=%P").stdout.split()), 2)
        self.assertNotIn("违反不可变规则", ws.logo("check").stdout)
        diverge("two")
        ws.git("projects", "checkout", "MERGE_HEAD", "--", path)
        append("补记当前分支的评审。")
        self.assertBlocked(ws.commit("projects", "x"), "只允许在末尾追加")
        self.bypass("merge two")
        commit = ws.git("projects", "rev-parse", "HEAD").stdout[:7]
        for _ in range(2):  # 包括读取缓存
            self.assertIn(f"{commit} 改写了只追加文件 {path}", ws.logo("check").stdout)

    def test_merge_cannot_replace_current_reviews_with_other_parent(self):
        ws, notes = self.ws, self.v1 / "notes.md"
        path = notes.relative_to(ws.projects).as_posix()
        ws.git("projects", "switch", "-c", "review")
        with notes.open("a", encoding="utf-8") as f:
            f.write("\n另一分支的意见。\n")
        self.assertCommitted(ws.commit("projects", "review"))
        ws.git("projects", "switch", "main")
        with notes.open("a", encoding="utf-8") as f:
            f.write("\n当前分支的意见。\n")
        self.assertCommitted(ws.commit("projects", "main"))
        head = ws.git("projects", "rev-parse", "HEAD").stdout
        merge = ws.git("projects", "merge", "--no-ff", "--no-edit", "-X", "theirs", "review", ok=False)
        self.assertBlocked(merge, "只允许在末尾追加")
        self.assertEqual(ws.git("projects", "rev-parse", "HEAD").stdout, head)
        self.assertEqual(notes.read_text(encoding="utf-8"), ws.git("projects", "show", f"review:{path}").stdout)
        self.bypass("legacy merge with missing reviews")
        commit = ws.git("projects", "rev-parse", "HEAD").stdout[:7]
        for _ in range(2):
            self.assertEqual(ws.logo("check").stdout.count(f"{commit} 改写了只追加文件 {path}"), 1)

    def test_merge_preserves_an_incoming_brand_decision(self):
        ws = self.ws
        ws.git("projects", "switch", "-c", "other")
        ws.logo("decision", "demo", "pick")
        decision = self.p / "decisions/001-pick.md"
        fill_doc(decision)
        original = decision.read_bytes()
        self.assertCommitted(ws.commit("projects", "另一分支首份决定"))
        ws.git("projects", "switch", "main")
        for action in ("追加", "改写"):
            ws.git("projects", "merge", "--no-ff", "--no-commit", "other")
            decision.write_bytes((original if action == "追加" else original.replace(b"# ", b"# X ", 1))
                                 + "\n追加说明\n".encode())
            result = ws.commit("projects", action)
            if action == "追加":
                self.assertCommitted(result)
                self.assertNotIn("违反不可变规则", ws.logo("check").stdout)
                ws.git("projects", "switch", "-c", "alternate", "HEAD^1")
            else:
                self.assertBlocked(result, "只允许在末尾追加")
                self.bypass("历史合并改写新决定")
                self.assertIn("改写了只追加文件 demo/decisions/001-pick.md", ws.logo("check").stdout)

    def test_merge_of_first_archive_and_first_selection(self):
        """另一分支独有的日志可不引入，也可按当前已选稿重新记录有效归档。"""
        ws = self.ws
        ws.logo("assets", "init")
        source = ws.write("inbox/shape.svg", TRIANGLE.format(c=PRIMARY))
        ws.logo("assets", "add", "rain", str(source), "--kind", "icon", "--shared", "--title", "小雨",
                "--origin", "绘制", "--rights", "仅样本")
        self.assertCommitted(ws.commit("projects", "首稿"))
        ws.git("projects", "switch", "-c", "selected")
        ws.logo("assets", "select", "rain", "v001", "--decision", "确认选择")
        self.assertCommitted(ws.commit("projects", "首次选稿"))
        ws.git("projects", "switch", "main")
        archive = ("assets", "describe", "rain", "--state", "archived")
        ws.logo(*archive)
        self.assertCommitted(ws.commit("projects", "首次归档"))
        ws.git("projects", "branch", "archived")
        outputs = []
        for branch, other, path in (("main", "selected", "_visual/rain/selections.jsonl"),
                                    ("selected", "archived", "_visual/links.jsonl")):
            ws.git("projects", "switch", branch)
            ws.git("projects", "merge", "--no-ff", "--no-commit", other)
            self.assertTrue((ws.projects / path).is_file())
            ws.git("projects", "restore", "--source=HEAD", "--staged", "--worktree", "--", path)
            self.assertFalse((ws.projects / path).exists())
            if branch == "selected":
                ws.logo(*archive)
                self.assertNotEqual(ws.read(f"projects/{path}"), ws.git("projects", "show", f"{other}:{path}").stdout)
            self.assertCommitted(ws.commit("projects", "核对后保留归档"))
            self.assertEqual(len(ws.git("projects", "show", "-s", "--format=%P").stdout.split()), 2)
            outputs.append(ws.logo("check").stdout)
        self.assertNotIn("违反不可变规则", "\n".join(outputs))

    def test_merge_still_protects_own_decision_and_other_frozen_version(self):
        ws = self.ws
        ws.git("projects", "switch", "-c", "drawing")
        drawing = ws.new_version() / "logo.svg"
        self.assertCommitted(ws.commit("projects", "另一分支的新稿"))
        ws.git("projects", "switch", "main")
        ws.logo("decision", "demo", "review")
        decision = self.p / "decisions/001-review.md"
        fill_doc(decision)
        self.assertCommitted(ws.commit("projects", "当前分支的决定"))
        ws.git("projects", "merge", "--no-ff", "--no-commit", "drawing")
        decision.unlink()
        drawing.write_text(TRIANGLE.format(c=PRIMARY).replace("M10 90", "M20 90"), encoding="utf-8")
        self.bypass("merge with lost decision and changed drawing")
        commit = ws.git("projects", "rev-parse", "HEAD").stdout[:7]
        out = ws.logo("check").stdout
        self.assertIn(f"{commit} 删除了只追加文件 demo/decisions/001-review.md", out)
        self.assertIn(f"{commit} 修改了冻结文件 demo/directions/A-mountain/v002/logo.svg", out)

    def test_history_detects_appended_changes_to_frozen_slogan(self):
        self.release("A-v001")
        md = self.p / "releases/r1/release.md"
        md.write_text(md.read_text().replace("- **中文**： 测试内容", "- **中文**：无"))
        self.assertCommitted(self.ws.commit("projects", "original slogan"))
        with md.open("a", encoding="utf-8") as f:
            f.write("\n## 标语\n- **中文**：改写\n")
        self.bypass("legacy append")
        for _ in range(2):  # 包括读取缓存
            self.assertIn("改变了冻结标语 demo/releases/r1/release.md", self.ws.logo("check").stdout)

    def test_history_refreshes_after_deepening_a_shallow_clone(self):
        ws = self.ws
        frozen = self.v1 / "logo.svg"
        frozen.write_text(TRIANGLE.format(c=PRIMARY).replace("M10 90", "M20 90"))
        self.bypass("changed frozen version")
        with (self.v1 / "notes.md").open("a") as f:
            f.write("\n补充评审\n")
        self.assertCommitted(ws.commit("projects", "ordinary review"))
        source = ws.tmp / "original"
        ws.projects.rename(source)
        ws.git("system", "clone", "-q", "--depth=1", source.as_uri(), str(ws.projects))
        expected = "修改了冻结文件 demo/directions/A-mountain/v001/logo.svg"
        head = ws.git("projects", "rev-parse", "HEAD").stdout
        self.assertNotIn(expected, ws.logo("check").stdout)
        ws.git("projects", "fetch", "--deepen=2")
        self.assertEqual(ws.git("projects", "rev-parse", "--is-shallow-repository").stdout.strip(), "true")
        self.assertIn(expected, ws.logo("check").stdout)
        ws.git("projects", "fetch", "--unshallow")
        self.assertEqual(ws.git("projects", "rev-parse", "HEAD").stdout, head)
        for _ in range(2):
            self.assertIn(expected, ws.logo("check").stdout)

    def test_follow_source_and_motion_starter_must_be_present(self):
        ws = self.ws
        self.release("A-v001")
        ws.logo("motion", "new", "demo", "intro")
        group = self.p / "motions/001-intro"
        fill_doc(group / "motion.md")
        self.release("A-v001")
        layout = self.p / "releases/r2/layouts/horizontal.svg"
        layout.write_bytes((layout.parent / "primary.svg").read_bytes())
        ws.logo("motion", "follow", "demo", "001", "--result", "keep", "--note", "继续原方案")
        ws.logo("motion", "version", "demo", "001", "--layout", "horizontal")
        notes = group / "v001/notes.md"
        base = next(line for line in notes.read_text().splitlines() if "**基于**" in line)
        fill_doc(notes)
        notes.write_text(notes.read_text().replace("- **基于**: 测试内容", base))
        ws.logo("motion", "select", "demo", "001", "v001", "--decision", "001")
        ws.logo("index")
        ws.git("projects", "add", "-A")
        ws.git("projects", "reset", "-q", "demo/releases/r1", str(layout))
        self.assertBlocked(ws.commit("projects", "omit sources", add=False), "跟进", "r1", "horizontal.svg")
        self.assertCommitted(ws.commit("projects", "complete sources"))

    @unittest.skipUnless(HAS_RENDER, "需要 resvg 与 magick")
    def test_new_references_recheck_legacy_decisions_and_versions(self):
        ws = self.ws
        self.release("A-v001")
        ws.logo("decision", "demo", "blank")
        decision = self.p / "decisions/002-blank.md"
        decision.write_bytes(b"")
        ws.logo("icon", "new", "demo", "app", "--uses", "app")
        group = self.p / "icons/001-app"
        fill_doc(group / "icon.md")
        ws.logo("icon", "version", "demo", "001")
        notes = group / "v001/notes.md"
        fill_doc(notes)
        valid = notes.read_bytes()
        broken = valid.replace(b"r1", b"r2")
        notes.write_bytes(broken)
        self.bypass("legacy incomplete records")
        rejected = ws.logo("icon", "select", "demo", "001", "v001", "--decision", "002", ok=False)
        self.assertIn("r2", rejected.stderr)
        # 仅在隔离仓模拟旧命令已写入选定的结果。恢复旧缺件后，钩子和导出仍须独立拒绝。
        notes.write_bytes(valid)
        ws.logo("icon", "select", "demo", "001", "v001", "--decision", "002")
        notes.write_bytes(broken)
        self.assertBlocked(ws.commit("projects", "select incomplete version"), "r2", decision.name, "缺少正文")
        self.assertIn("r2", ws.logo("export", "demo", "ios", ok=False).stderr)
        self.release("r1")
        md = self.p / "releases/r2/release.md"
        md.write_text(md.read_text().replace("001-finalize-a-v001.md", decision.name))
        self.assertBlocked(ws.commit("projects", "reuse blank decision"), "r2/release.md", decision.name, "缺少正文")
        decision.write_text("确认上线。\n")
        self.assertCommitted(ws.commit("projects", "complete records"))
        ws.logo("export", "demo", "ios")
        manifest = self.p / "dist/r2/manifest.json"
        snapshot = manifest.read_bytes()
        notes.rename(ws.tmp / "removed")
        self.assertIn("notes.md", ws.logo("export", "demo", "ios", ok=False).stderr)
        self.assertEqual(manifest.read_bytes(), snapshot)

    def test_committed_release_readiness(self):
        ws = self.ws
        ws.logo("release", "demo", "--from", "A-v001")
        ws.logo("index")
        self.bypass("[demo] legacy r1")  # 模板未填、没有决策记录
        out = ws.logo("check").stdout
        self.assertIn("发布 r1 无法导出", out)
        self.assertIn("发布 r1 没有引用决策记录", out)
        # 决策依据可以在末尾追加补上；guide.md 补不上，只能新建发布
        ws.logo("decision", "demo", "finalize-a-v001")
        fill_doc(next((self.p / "decisions").glob("*.md")))
        with (self.p / "releases" / "r1" / "release.md").open("a", encoding="utf-8") as f:
            f.write("\n## 决策依据（补记）\ndecisions/001-finalize-a-v001.md\n")
        self.assertCommitted(ws.commit("projects", "[demo] r1 补记决策依据"))
        out = ws.logo("check").stdout
        self.assertNotIn("没有引用决策记录", out)
        self.assertIn("发布 r1 无法导出", out)
        # 已提交的指南补不上：导出时指向新建发布，而不是“填完再导出”
        self.assertIn("release demo --from r1 新建发布", ws.logo("export", "demo", ok=False).stderr)
        self.release("r1")
        self.assertCommitted(ws.commit("projects", "[demo] r2"))
        self.assertNotIn("无法导出", ws.logo("check").stdout)  # 只看当前发布

    def test_unknown_layouts(self):
        ws = self.ws
        self.release("A-v001")
        self.assertCommitted(ws.commit("projects", "[demo] r1"))
        self.release("r1")
        lay = self.p / "releases" / "r2" / "layouts"
        for name in ("cover-og.svg", "primay.svg"):
            (lay / name).write_text(TRIANGLE.format(c=PRIMARY), encoding="utf-8")
        out = ws.logo("check").stdout
        self.assertIn("cover-og.svg, primay.svg 不是系统认识的版式", out)
        self.assertIn("提交时会被拦截", out)
        self.assertBlocked(ws.commit("projects", "[demo] r2"), "cover-og.svg, primay.svg 不是系统认识的版式")
        self.bypass("[demo] legacy r2")
        self.assertIn("已冻结，./logo release demo --from r2 不会继承", ws.logo("check").stdout)
        out = ws.logo("release", "demo", "--from", "r2").stdout
        self.assertIn("未继承 r2 中不属于 Logo 版式的文件：cover-og.svg, primay.svg", out)
        self.assertEqual(sorted(f.name for f in (self.p / "releases" / "r3" / "layouts").iterdir()), ["primary.svg"])

    def test_bypassed_commits_found_in_history(self):
        ws = self.ws
        notes = self.v1 / "notes.md"
        notes.write_text(notes.read_text(encoding="utf-8") + "\n- 追加的评审意见\n", encoding="utf-8")
        self.assertCommitted(ws.commit("projects", "[demo] 追加评审"))
        self.assertNotIn("违反不可变规则", ws.logo("check").stdout)  # 正常追加不算
        (self.v1 / "logo.svg").write_text(TRIANGLE.format(c=PRIMARY).replace("M10 90", "M20 90"), encoding="utf-8")
        notes.write_text("改写开头\n" + notes.read_text(encoding="utf-8"), encoding="utf-8")
        self.bypass("[demo] 绕过钩子")
        out = ws.logo("check").stdout
        self.assertIn("违反不可变规则", out)
        self.assertIn("修改了冻结文件 demo/directions/A-mountain/v001/logo.svg", out)
        self.assertIn("改写了只追加文件 demo/directions/A-mountain/v001/notes.md", out)
        self.assertIn("违反不可变规则", ws.logo("check").stdout)  # 走缓存时结果相同


class BackupTest(GuardBase):
    def test_remote_upstream_and_unpushed(self):
        ws = self.ws
        out = ws.logo("check").stdout
        self.assertIn("系统仓库没有配置远程仓库", out)
        self.assertIn("设计仓库没有配置远程仓库", out)
        bare = ws.tmp / "projects-remote.git"
        ws.git("projects", "init", "-q", "--bare", str(bare))
        ws.git("projects", "remote", "add", "origin", str(bare))
        self.assertIn("设计仓库当前分支没有设置上游", ws.logo("check").stdout)
        ws.git("projects", "push", "-q", "-u", "origin", "main")
        out = ws.logo("check").stdout
        self.assertNotIn("设计仓库没有配置远程仓库", out)
        self.assertNotIn("设计仓库当前分支", out)
        self.assertNotIn("尚未推送", out)
        ws.new_version()
        self.assertCommitted(ws.commit("projects", "[demo] A-v002"))
        self.assertIn("设计仓库有 1 个提交尚未推送到 origin/main", ws.logo("check").stdout)


class FontUsageTest(GuardBase):
    OUTLINED = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">\n'
                '<!-- outline: font={f} size=100 tracking=0 shaper=harfbuzz-14.6.0 features=kern=1 lang=auto text="A" bbox=0,0,1,1 advance=1 -->\n'
                f'<path fill="{PRIMARY}" d="M10 90 50 10 90 90Z"/></svg>\n')

    def test_undeclared_font_blocked(self):
        v2 = self.ws.new_version(svg=self.OUTLINED.format(f="inter"))
        self.assertBlocked(self.ws.commit("projects", "x"), "SVG 中用字体 inter 转曲", "未声明")
        self.ws.py("logo.Project('demo').add_font('inter')")
        self.assertCommitted(self.ws.commit("projects", "[demo] A-v002"))
        self.assertIn("使用：demo", self.ws.logo("fonts", "list", "inter").stdout)

    def test_unknown_font_blocked(self):
        self.ws.new_version(svg=self.OUTLINED.format(f="comic-sans"))
        self.assertBlocked(self.ws.commit("projects", "x"), "comic-sans 未在 fonts.toml 登记")

    def test_declared_but_unused_warns(self):
        self.ws.py("logo.Project('demo').add_font('inter')")
        out = self.ws.logo("check").stdout
        self.assertIn("声明了 inter，但没有 SVG 用它转曲", out)
        self.assertNotIn("used_by", out)  # 不再有跨仓库的 used_by 反查

    def test_add_font_edits_toml(self):
        toml = self.p / "project.toml"
        self.assertEqual(self.ws.py("print(logo.Project('demo').add_font('inter'))").strip(), "True")
        self.assertEqual(self.ws.py("print(logo.Project('demo').add_font('inter'))").strip(), "False")
        self.ws.py("logo.Project('demo').add_font('source-han-sans-sc-bold')")
        self.assertIn('used = ["inter", "source-han-sans-sc-bold"]', toml.read_text(encoding="utf-8"))
        text = toml.read_text(encoding="utf-8")
        toml.write_text(text.replace('used = ["inter", "source-han-sans-sc-bold"]',
                                     'used = [\n  "inter",\n  "source-han-sans-sc-bold",\n]'), encoding="utf-8")  # 多行数组
        self.ws.py("logo.Project('demo').add_font('x-font')")
        self.assertEqual(self.ws.py("print(logo.Project('demo').cfg['fonts']['used'])").strip(),
                         "['inter', 'source-han-sans-sc-bold', 'x-font']")
        text = toml.read_text(encoding="utf-8")
        toml.write_text(text[:text.index("[fonts]")] + text[text.index("[export]"):], encoding="utf-8")  # 无 [fonts] 表
        self.ws.py("logo.Project('demo').add_font('inter')")
        self.assertEqual(self.ws.py("print(logo.Project('demo').cfg['fonts']['used'])").strip(), "['inter']")


class StructureAndSecretsTest(GuardBase):
    PROJECT_JUNK = ["notes.txt", ".env", "demo/trace.py", "demo/.final-build/a.png",
                    "demo/directions/A-mountain/v001/debug.png", "demo/directions/A-mountain/v001/trace.py",
                    "demo/decisions/draft.txt", "demo/concepts/ref.gif", "demo/final/x.tmp", "demo/id_rsa"]
    SYSTEM_JUNK = ["notes.txt", ".env", "trace.py", "tools/debug.log", "tools/run.sh", "config/.env.local",
                   "config/aws-credentials.toml", "tools/id_ed25519", ".claude/settings.local.json",
                   "assets/fonts/x/Foo.otf", "assets/fonts/x/LICENSE-cache.py", ".agents/debug.txt",
                   ".agents/skills/demo/node_modules/pkg/package.json", ".agents/skills/demo/.cache/trace.py",
                   ".agents/skills/demo/.aws/config.json", ".agents/skills/demo/notes.tmp.md",
                   ".agents/skills/demo/data/client.crt", ".agents/skills/demo/data/service-account.json",
                   ".agents/skills/demo/data/.EnV.json", ".claude/commands/debug.txt", "tools/cache.tmp.py",
                   "config/Secrets.toml", ".agents/skills/demo/.env/config.json",
                   ".agents/skills/demo/Credentials/config.json"]

    def test_projects_gitignore_hides_junk(self):
        for rel in self.PROJECT_JUNK:
            self.ws.write(f"projects/{rel}", "x")
        self.assertEqual(self.ws.git("projects", "add", "-A", "--dry-run").stdout.strip(), "")

    def test_repository_license_files_and_private_state(self):
        for repo, public_files in (("system", ("LICENSE.md", "PROJECT-RIGHTS.md", "THIRD-PARTY.md")),
                                   ("projects", ("LICENSE.md",))):
            with self.subTest(repo=repo):
                base = self.ws.root if repo == "system" else self.ws.projects
                for name in public_files:
                    (base / name).write_text(f"# {name}\n", encoding="utf-8")
                private = ".yunxia/state.json"
                (base / ".yunxia").mkdir()
                (base / private).write_text("{}\n", encoding="utf-8")
                hidden = [private, "AI-USAGE.md"]
                if repo == "projects":
                    hidden.extend(["PROJECT-RIGHTS.md", "THIRD-PARTY.md", "demo/LICENSE.md"])
                ignored = self.ws.git(repo, "check-ignore", "--no-index", "--", *public_files, *hidden)
                self.assertEqual(set(ignored.stdout.splitlines()), set(hidden))
                self.ws.git(repo, "add", "--", *public_files)
                committed = self.ws.commit(repo, "许可材料", add=False)
                self.assertEqual(committed.returncode, 0, committed.stderr + committed.stdout)
                self.ws.git(repo, "add", "-f", "--", private)
                self.assertBlocked(self.ws.commit(repo, "内部记录", add=False), "不在规定的目录结构中")

    def test_final_blocked_and_dist_hidden(self):
        self.ws.write("projects/demo/dist/r1/ios/AppIcon-1024.png", "x")
        self.assertEqual(self.ws.git("projects", "add", "-A", "--dry-run").stdout.strip(), "")
        self.ws.write("projects/demo/final/manifest.json", "{}")
        self.ws.git("projects", "add", "-f", "demo/final/manifest.json")
        self.assertBlocked(self.ws.commit("projects", "x", add=False), "不在规定的目录结构中")

    def test_projects_forced_junk_blocked(self):
        self.ws.write("projects/demo/trace.py", "x")
        self.ws.write("projects/demo/id_rsa", "x")
        self.ws.git("projects", "add", "-f", "demo/trace.py", "demo/id_rsa")
        self.assertBlocked(self.ws.commit("projects", "x", add=False), "不在规定的目录结构中", "疑似密钥")

    def test_system_gitignore_hides_junk(self):
        for rel in self.SYSTEM_JUNK:
            self.ws.write(rel, "x")
        self.assertEqual(self.ws.git("system", "add", "-A", "--dry-run").stdout.strip(), "")

    def test_system_forced_junk_blocked(self):
        for rel, why in (("notes.txt", "不在规定的目录结构中"), ("tools/run.sh", "不在规定的目录结构中"),
                         ("config/aws-credentials.toml", "疑似密钥"), ("assets/fonts/x/Foo.otf", "字体文件不应提交"),
                         (".agents/skills/demo/node_modules/pkg/package.json", "不在规定的目录结构中"),
                         (".agents/skills/demo/.cache/trace.py", "不在规定的目录结构中"),
                         (".agents/skills/demo/notes.tmp.md", "不在规定的目录结构中"),
                         (".agents/skills/demo/data/client.crt", "疑似密钥"),
                         (".agents/skills/demo/data/service-account.json", "疑似密钥"),
                         (".agents/skills/demo/.env/config.json", "疑似密钥"),
                         (".agents/skills/demo/Credentials/config.json", "疑似密钥"),
                         (".agents/skills/demo/id_rsa.backup.md", "疑似密钥")):
            with self.subTest(rel=rel):
                self.ws.write(rel, "x")
                self.ws.git("system", "add", "-f", rel)
                self.assertBlocked(self.ws.commit("system", "x", add=False), why)
                self.ws.git("system", "rm", "-q", "--cached", rel)
                (self.ws.root / rel).unlink()  # 避免本用例下一次 add -A 又加回已验证的文件

    def test_secret_content_blocked_without_echo(self):
        token = "ghp_" + "Q" * 36
        self.ws.write("tools/helper.py", f"TOKEN = '{token}'\n")
        r = self.ws.commit("system", "x")
        self.assertBlocked(r, "第 1 行疑似包含密钥")
        self.assertNotIn(token[:8], r.stdout + r.stderr)

    def test_staged_secret_is_not_hidden_by_clean_worktree(self):
        token = "ghp_" + "Q" * 36
        path = self.ws.write("tools/helper.py", f"TOKEN = '{token}'\n")
        self.ws.git("system", "add", "tools/helper.py")
        path.write_text("# clean working copy\n", encoding="utf-8")
        result = self.ws.commit("system", "x", add=False)
        self.assertBlocked(result, "疑似包含密钥")
        self.assertNotIn(token[:8], result.stdout + result.stderr)

    def test_secret_scan_includes_binary_and_image_extensions(self):
        token = "ghp_" + "Q" * 36
        for repo, rel in (("system", ".agents/skills/demo/data/sample.json"),
                          ("projects", "demo/concepts/001-photo.png")):
            with self.subTest(repo=repo):
                root = self.ws.root if repo == "system" else self.ws.projects
                path = root / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"\x89PNG\x00\xff\n" + token.encode())
                manual = self.ws.logo("check", ok=False)
                self.assertNotEqual(manual.returncode, 0)
                self.assertIn("疑似包含密钥", manual.stdout)
                self.assertNotIn(token[:8], manual.stdout + manual.stderr)
                result = self.ws.commit(repo, "x")
                self.assertBlocked(result, "疑似包含密钥")
                self.assertNotIn(token[:8], result.stdout + result.stderr)
                self.ws.git(repo, "rm", "-q", "--cached", rel)
                path.unlink()

    def test_large_worktree_file_is_scanned(self):
        token = "ghp_" + "Q" * 36
        self.ws.write("tools/large.py", "#" + "x" * (5 << 20) + f"\nTOKEN = '{token}'\n")
        result = self.ws.logo("check", ok=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("第 2 行疑似包含密钥", result.stdout)
        self.assertNotIn(token[:8], result.stdout + result.stderr)

    def test_sensitive_assignment_is_blocked(self):
        value = "Q" * 32
        self.ws.write(".agents/skills/demo/data/config.json", '{"client_secret": "' + value + '"}\n')
        result = self.ws.commit("system", "x")
        self.assertBlocked(result, "疑似包含密钥")
        self.assertNotIn(value, result.stdout + result.stderr)

    def test_legit_files_pass(self):
        self.ws.write("tools/helper.py", "def f():\n    return 1\n")
        self.ws.write(".claude/settings.json", "{}\n")
        for rel in (".agents/skills/demo/SKILL.md", ".agents/skills/demo/scripts/helper.py",
                    ".agents/skills/demo/scripts/run.sh", ".agents/skills/demo/references/rules.toml",
                    ".agents/skills/demo/data/options.json", ".claude/commands/nested/review.md"):
            self.ws.write(rel, "# example\n")
        self.assertCommitted(self.ws.commit("system", "add helper"))
        self.ws.logo("decision", "demo", "secret-garden", "--title", "秘密花园")  # 项目里的关键词不误伤
        fill_doc(self.p / "decisions" / "001-secret-garden.md")
        self.assertCommitted(self.ws.commit("projects", "[demo] decision"))


class SystemCheckTest(unittest.TestCase):
    def setUp(self):
        self.ws = Workspace()
        self.addCleanup(self.ws.cleanup)

    def test_system_only_never_selects_a_design_repo(self):
        # 包括手动检查中的钩子、备份和输出 ./logo fonts fetch 提醒时的隐式读取。
        for mode in ([], ["--staged"]):
            text = self.ws.py(f"""
import repositories
def fail(*args, **kw):
    raise AssertionError('访问了设计仓库')
repositories.configure = repositories.registry = repositories.validate_cache = fail
logo.projects_repo_ready = logo.other_ready_repos = logo.projects_git_prefix = fail
logo.main(["check", "--system-only"] + {mode!r})
""")
            self.assertIn("检查通过", text)
            self.assertIn("字体文件未下载", text)
            self.assertNotIn("设计仓库", text)
        self.ws.write(".yinxia/repositories.toml", "[bad")
        self.assertIn("检查通过", self.ws.logo("check", "--system-only").stdout)

    def test_system_only_rejects_ambiguous_targets(self):
        for other in (["--repo", "default"], ["--repo-path", str(self.ws.projects)],
                      ["--all-repos"], ["demo"], ["--scope", "projects"]):
            with self.subTest(other=other):
                result = self.ws.logo("check", "--system-only", *other, ok=False)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("--system-only", result.stderr)

    def test_system_only_does_not_read_link_target(self):
        ws = self.ws
        (ws.root / "tools/alias.py").symlink_to(ws.projects / "PROJECTS.md")
        result = ws.logo("check", "--system-only", ok=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("tools/alias.py: 系统检查不跟随符号链接", result.stdout)
        fonts = "assets/fonts/fonts.toml"
        ws.write(fonts, ws.read(fonts).replace('"open-source"', '"free-commercial"', 1))
        review = ws.root / "assets/fonts/inter/LICENSE-REVIEW.md"
        review.symlink_to(ws.projects / "PROJECTS.md")
        self.assertIn("授权复核不跟随符号链接", ws.logo("check", "--system-only", ok=False).stdout)
        config = ws.root / "config/logo-targets.toml"
        config.unlink()
        config.symlink_to(ws.projects / "PROJECTS.md")
        for mode in ([], ["--staged"]):
            result = ws.logo("check", "--system-only", *mode, ok=False)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("config/logo-targets.toml: 系统检查不跟随符号链接", result.stderr)
            self.assertNotIn("格式错误", result.stdout + result.stderr)

    def test_cached_deletion_cannot_hide_behind_a_working_file(self):
        ws = self.ws
        for path in ("templates/brief.md", "templates/blank.svg", "assets/fonts/fonts.toml"):
            with self.subTest(path=path):
                ws.git("system", "rm", "--cached", "--", path)
                self.assertTrue((ws.root / path).is_file())
                self.assertIn("检查通过", ws.logo("check", "--system-only").stdout)
                staged = ws.logo("check", "--system-only", "--staged", ok=False)
                self.assertNotEqual(staged.returncode, 0)
                self.assertIn(path, staged.stdout)
                failed = ws.commit("system", "missing file", add=False)
                self.assertNotEqual(failed.returncode, 0)
                self.assertIn(path, failed.stdout + failed.stderr)
                ws.git("system", "add", "--", path)


class RepoSplitTest(GuardBase):
    def test_system_commit_not_blocked_by_project_wip(self):
        v2 = self.ws.new_version()
        (v2 / "logo.svg").write_text(TRIANGLE.format(c="#FF0000"), encoding="utf-8")
        self.ws.write("README.md", self.ws.read("README.md") + "\n<!-- note -->\n")
        r = self.ws.commit("system", "docs")
        self.assertCommitted(r)
        self.assertIn("[设计仓库]", r.stdout + r.stderr)

    def test_system_commit_not_blocked_by_broken_project_config(self):
        (self.p / "project.toml").write_text("[project\nname = ", encoding="utf-8")
        self.ws.write("README.md", self.ws.read("README.md") + "\n<!-- note -->\n")
        r = self.ws.commit("system", "docs")
        self.assertCommitted(r)
        self.assertIn("project.toml 格式错误", r.stdout + r.stderr)  # 只提醒
        self.assertBlocked(self.ws.commit("projects", "x"), "project.toml 格式错误")  # 设计仓库仍拦截

    def test_hook_and_gitignore_drift_warnings(self):
        self.ws.git("projects", "config", "--unset", "core.hooksPath")
        self.ws.write("projects/.gitignore", ".DS_Store\n")
        out = self.ws.logo("check").stdout
        self.assertIn("projects 仓库的 pre-commit 钩子未启用", out)
        self.assertIn("projects/.gitignore 与系统模板不一致", out)
        self.ws.logo("setup")
        out = self.ws.logo("check").stdout
        self.assertNotIn("钩子未启用", out)
        self.assertNotIn("与系统模板不一致", out)


class SystemAloneTest(unittest.TestCase):
    def test_without_projects_repo(self):
        ws = Workspace(setup=False)
        self.addCleanup(ws.cleanup)
        r = ws.logo("check")
        self.assertIn("未找到设计仓库", r.stdout)
        self.assertIn("检查通过", r.stdout)
        self.assertIn("请先运行 ./logo setup", ws.logo("new", "x", ok=False).stderr)
        ws.logo("setup")
        ws.logo("new", "x")
        self.assertTrue((ws.projects / ".git").exists())


if __name__ == "__main__":
    unittest.main()
