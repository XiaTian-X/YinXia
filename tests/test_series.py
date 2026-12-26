"""需求访谈与品牌系列：按访谈结果新建独立/系列项目、系列规则、继承与检查。"""
from __future__ import annotations

import re
import subprocess
import tomllib
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from helpers import HAS_RENDER, PRIMARY, TRIANGLE, Workspace, fill_doc

SQUARE = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><path fill="{PRIMARY}" d="M10 10h80v80H10Z"/></svg>\n'


class SeriesBase(unittest.TestCase):
    """系列测试的公共工作区与辅助方法（本身不含测试）。"""

    def setUp(self):
        self.ws = Workspace()
        self.addCleanup(self.ws.cleanup)

    # -- 辅助 -------------------------------------------------------------------
    def toml(self, slug: str) -> dict:
        return tomllib.loads((self.ws.projects / slug / "project.toml").read_text(encoding="utf-8"))

    def released_master(self, slug: str = "brand") -> Path:
        """一个已发布（r1，主版为正方形）的项目，作为母品牌。"""
        ws, p = self.ws, self.ws.new_project(slug)
        ws.new_version(slug, svg=SQUARE)
        assert ws.commit("projects", f"[{slug}] A-v001").returncode == 0
        ws.logo("decision", slug, "finalize", "--title", "定稿")
        fill_doc(next((p / "decisions").glob("*.md")))
        ws.logo("release", slug, "--from", "A-v001")
        r = p / "releases" / "r1"
        fill_doc(r / "release.md")
        with (r / "release.md").open("a", encoding="utf-8") as f:
            f.write("\n依据：decisions/001-finalize.md\n")
        fill_doc(r / "guide.md")
        ws.logo("index")
        assert ws.commit("projects", f"[{slug}] r1").returncode == 0
        return p

    def series(self, sid: str, arch: str) -> Path:
        self.ws.logo("series", "new", sid, "--name", sid.title(), "--architecture", arch)
        d = self.ws.projects / "_series" / sid
        fill_doc(d / "series.md")
        return d

    def family(self, arch: str = "endorsed") -> Path:
        """母品牌 brand（已发布 r1）+ 子品牌 food（A-v001 以母品牌主版起稿，已填完）。"""
        ws = self.ws
        self.released_master("brand")
        self.series("pets", arch)
        ws.logo("series", "add", "pets", "brand", "--role", "master")
        ws.logo("new", "food", "--series", "pets", "--role", "sub")
        food = ws.projects / "food"
        fill_doc(food / "brief.md")
        ws.logo("direction", "food", "A", "paw")
        fill_doc(next((food / "directions").glob("A-*")) / "direction.md")
        if arch == "independent":
            ws.new_version("food", "A", "paw")
        else:
            ws.logo("version", "food", "A", "--from-master")
            fill_doc(food / "directions" / "A-paw" / "v001" / "notes.md")
        return food

    def review(self, result: str, note: str = "用户：可以", ok: bool = True):
        return self.ws.logo("series", "review", "pets", "--result", result, "--note", note, "--with", "food=A-v001", ok=ok)

    def released_family(self, arch: str = "endorsed") -> Path:
        """family() 之后子品牌 food 也完成系列评审并发布 r1（主版为三角形，与母品牌的正方形不同）。"""
        ws = self.ws
        food = self.family(arch)
        ws.logo("series", "review", "pets", "--result", "pass", "--note", "通过", "--with", "food=A-v001")
        ws.logo("release", "food", "--from", "A-v001")
        r = food / "releases" / "r1"
        (r / "layouts" / "primary.svg").write_text(TRIANGLE.format(c=PRIMARY), encoding="utf-8")
        fill_doc(r / "release.md")
        with (r / "release.md").open("a", encoding="utf-8") as f:
            f.write("\n依据：decisions/001-x.md\n")
        ws.logo("decision", "food", "x", "--title", "定稿")
        fill_doc(next((food / "decisions").glob("*.md")))
        fill_doc(r / "guide.md")
        return food

    def release_master_again(self) -> None:
        """母品牌基于 r1 出 r2（填完发布文档）。"""
        r = self.ws.projects / "brand" / "releases" / "r2"
        self.ws.logo("release", "brand", "--from", "r1")
        fill_doc(r / "release.md")
        with (r / "release.md").open("a", encoding="utf-8") as f:
            f.write("\n依据：decisions/001-finalize.md\n")
        fill_doc(r / "guide.md")

    def commit_ok(self, msg: str = "x") -> None:
        self.ws.logo("index")
        r = self.ws.commit("projects", msg)
        self.assertEqual(r.returncode, 0, self.ws.blocked(r))



class SeriesTest(SeriesBase):
    def test_series_rules_must_be_staged(self):
        """series.md 只在工作区、没有暂存时不能提交系列。"""
        d = self.series("pets", "independent")
        self.ws.logo("index")
        self.ws.git("projects", "add", "-A")
        self.ws.git("projects", "reset", "-q", str(d / "series.md"))
        r = self.ws.commit("projects", "x", add=False)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("缺少系列规则 series.md（未暂存）", "\n".join(self.ws.blocked(r)))
        self.ws.git("projects", "add", str(d / "series.md"))
        self.commit_ok("[pets] series")

    # -- 独立项目与访谈门槛 ----------------------------------------------------------
    def test_standalone_project_from_intake(self):
        ws = self.ws
        ws.logo("new", "solo", "--name", "独立", "--targets", "ios,svg")
        cfg = self.toml("solo")
        self.assertEqual(cfg["export"]["targets"], ["svg", "ios"])  # 按固定顺序
        self.assertNotIn("series", cfg)
        brief = (ws.projects / "solo" / "brief.md").read_text(encoding="utf-8")
        self.assertIn("- **项目类型**：独立 Logo（不属于系列）", brief)
        self.assertIn("- **生成目标**：svg、ios", brief)
        self.assertIn("未知目标：cover", ws.logo("new", "x", "--targets", "svg,cover", ok=False).stderr)
        self.assertIn("须同时给出", ws.logo("new", "x", "--role", "master", ok=False).stderr)
        self.assertFalse((ws.projects / "x").exists())
        ws.logo("index")
        self.assertNotIn("## ", (ws.projects / "PROJECTS.md").read_text(encoding="utf-8"))  # 没有系列时看板不分组

    def test_direction_requires_completed_intake(self):
        ws = self.ws
        ws.logo("new", "solo")
        r = ws.logo("direction", "solo", "A", "mountain", ok=False)
        self.assertIn("需求访谈", r.stderr)
        self.assertFalse((ws.projects / "solo" / "directions" / "A-mountain").exists())
        brief = ws.projects / "solo" / "brief.md"
        fill_doc(brief)
        unconfirmed = re.sub(r"- \*\*用户确认的要点\*\*：.*", "- **用户确认的要点**：（访谈结束时向用户复述的需求摘要，"
                             "以及用户的确认或修改意见）", brief.read_text(encoding="utf-8"))
        brief.write_text(unconfirmed, encoding="utf-8")
        self.assertIn("用户确认的要点", ws.logo("direction", "solo", "A", "mountain", ok=False).stderr)  # 未经确认
        fill_doc(brief)
        ws.logo("direction", "solo", "A", "mountain")

    def test_direction_requires_series_rules(self):
        ws = self.ws
        ws.logo("series", "new", "group", "--architecture", "independent")  # 系列规则还没填
        ws.logo("new", "one", "--series", "group", "--role", "sub")
        fill_doc(ws.projects / "one" / "brief.md")
        r = ws.logo("direction", "one", "A", "own", ok=False)
        self.assertIn("系列规则 _series/group/series.md 还有", r.stderr)
        self.assertIn("请先与用户确定系列规则", r.stderr)
        fill_doc(ws.projects / "_series" / "group" / "series.md")
        ws.logo("direction", "one", "A", "own")

    # -- 系列规则 -------------------------------------------------------------------
    def test_series_rules_by_architecture(self):
        ws = self.ws
        for arch, word in (("unified", "统一型"), ("endorsed", "背书型"), ("independent", "独立型")):
            ws.logo("series", "new", f"s-{arch}", "--architecture", arch)
            text = (ws.projects / "_series" / f"s-{arch}" / "series.md").read_text(encoding="utf-8")
            self.assertIn(word, text)
        self.assertIn("共同的设计特点", (ws.projects / "_series" / "s-endorsed" / "series.md").read_text(encoding="utf-8"))
        self.assertIn("系列已存在", ws.logo("series", "new", "s-unified", "--architecture", "unified", ok=False).stderr)
        ws.logo("index")
        r = ws.commit("projects", "series")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("_series/s-endorsed/series.md: 还有", "\n".join(ws.blocked(r)))  # 未填完不能提交
        for arch in ("unified", "endorsed", "independent"):
            fill_doc(ws.projects / "_series" / f"s-{arch}" / "series.md")
        self.commit_ok("series")
        md = ws.projects / "_series" / "s-unified" / "series.md"
        md.write_text(md.read_text(encoding="utf-8").replace("测试内容", "改写", 1), encoding="utf-8")
        r = ws.commit("projects", "rewrite")
        self.assertIn("只允许在末尾追加", "\n".join(ws.blocked(r)))  # 系列规则只追加

    # -- 继承型系列（统一型 / 背书型）------------------------------------------------
    def test_endorsed_sub_inherits_master(self):
        ws = self.ws
        self.series("pets", "endorsed")
        self.assertIn("还没有母品牌", ws.logo("new", "food", "--series", "pets", "--role", "sub", ok=False).stderr)
        ws.logo("new", "draft", "--series", "pets", "--role", "master")
        self.assertIn("还没有发布", ws.logo("new", "food", "--series", "pets", "--role", "sub", ok=False).stderr)
        self.released_master("brand")
        self.assertIn("已有母品牌 draft", ws.logo("series", "add", "pets", "brand", "--role", "master", ok=False).stderr)
        draft = ws.projects / "draft" / "project.toml"  # 换由已发布的 brand 担任母品牌
        draft.write_text(draft.read_text(encoding="utf-8").split("\n[series]")[0] + "\n", encoding="utf-8")
        ws.logo("series", "add", "pets", "brand", "--role", "master")
        master = ws.projects / "brand" / "project.toml"
        master.write_text(master.read_text(encoding="utf-8").replace('icon_mode = "reversed"', 'icon_mode = "mono"'),
                          encoding="utf-8")
        ws.logo("new", "food", "--name", "食品", "--series", "pets", "--role", "sub")
        sub, m = self.toml("food"), self.toml("brand")
        self.assertEqual(sub["palette"], m["palette"])
        self.assertEqual(sub["color_modes"], m["color_modes"])
        self.assertEqual((sub["export"]["app_background"], sub["export"]["icon_mode"]), ("primary", "mono"))
        self.assertEqual(sub["series"], {"id": "pets", "role": "sub", "master_release": "r1"})
        brief = (ws.projects / "food" / "brief.md").read_text(encoding="utf-8")
        self.assertIn("系列「Pets」（pets，背书型）的子品牌（母品牌：brand）", brief)
        self.assertIn("`_series/pets/series.md`", brief)
        fill_doc(ws.projects / "food" / "brief.md")
        self.commit_ok("[food] init")

    def test_unified_sub_starts_from_master(self):
        ws = self.ws
        self.released_master("brand")
        self.series("fam", "unified")
        ws.logo("series", "add", "fam", "brand", "--role", "master")
        ws.logo("new", "brand-shop", "--series", "fam", "--role", "sub")
        fill_doc(ws.projects / "brand-shop" / "brief.md")
        ws.logo("direction", "brand-shop", "A", "lockup")
        fill_doc(next((ws.projects / "brand-shop" / "directions").glob("A-*")) / "direction.md")
        self.assertIn("不能与", ws.logo("version", "brand-shop", "A", "--from-master", "--blank", ok=False).stderr)
        ws.logo("version", "brand-shop", "A", "--from-master")
        v = ws.projects / "brand-shop" / "directions" / "A-lockup" / "v001"
        self.assertEqual((v / "logo.svg").read_text(encoding="utf-8"), SQUARE)
        self.assertIn("- **基于**: 母品牌 brand r1/primary.svg（系列 fam）", (v / "notes.md").read_text(encoding="utf-8"))
        fill_doc(v / "notes.md")
        self.commit_ok("[brand-shop] A-v001")  # 继承的色板覆盖母品牌主版的颜色
        self.assertIn("只用于系列子品牌", ws.logo("version", "brand", "A", "--from-master", ok=False).stderr)

    def test_independent_series_needs_no_master(self):
        ws = self.ws
        self.series("group", "independent")
        ws.logo("new", "one", "--series", "group", "--role", "sub")
        cfg = self.toml("one")
        self.assertEqual(cfg["series"], {"id": "group", "role": "sub"})  # 不继承、不记录母品牌发布
        self.assertEqual(cfg["palette"]["primary"], "#000000")
        fill_doc(ws.projects / "one" / "brief.md")
        ws.logo("direction", "one", "A", "own")
        self.assertIn("独立设计", ws.logo("version", "one", "A", "--from-master", ok=False).stderr)

    # -- 已有项目加入系列、检查、看板、目录 ----------------------------------------------
    def test_add_existing_project(self):
        ws = self.ws
        ws.logo("new", "solo")
        self.series("group", "independent")
        ws.logo("series", "add", "group", "solo", "--role", "master")
        brief = (ws.projects / "solo" / "brief.md").read_text(encoding="utf-8")
        self.assertIn("- **项目类型**：系列「Group」（group，独立型）的母品牌", brief)
        self.assertIn("已属于系列 group", ws.logo("series", "add", "group", "solo", "--role", "sub", ok=False).stderr)
        ws.logo("new", "other")
        self.assertIn("系列不存在：nope", ws.logo("series", "add", "nope", "other", "--role", "sub", ok=False).stderr)
        self.assertIn("母品牌  solo", ws.logo("series").stdout)

    def test_membership_errors(self):
        ws = self.ws
        self.released_master("brand")
        self.series("pets", "endorsed")
        ws.logo("series", "add", "pets", "brand", "--role", "master")
        ws.logo("new", "food", "--series", "pets", "--role", "sub")
        fill_doc(ws.projects / "food" / "brief.md")
        self.commit_ok("ok")
        food = ws.projects / "food" / "project.toml"
        good = food.read_text(encoding="utf-8")
        cases = [
            (good.replace('master_release = "r1"', 'master_release = "r9"'), "master_release 'r9' 不是母品牌 brand 的发布"),
            (good.replace('role = "sub"', 'role = "boss"'), "role 须为 master / sub"),
            (good.replace('role = "sub"\nmaster_release = "r1"  # 继承母品牌色板与起稿所依据的发布', 'role = "master"'),
             "系列 pets 有多个母品牌"),
            (good.replace('id = "pets"', 'id = "gone"'), "所属系列 'gone' 不存在"),
        ]
        for text, msg in cases:
            with self.subTest(msg=msg):
                self.assertNotEqual(text, good)
                food.write_text(text, encoding="utf-8")
                ws.logo("index")
                r = ws.commit("projects", "bad")
                self.assertNotEqual(r.returncode, 0)
                self.assertIn(msg, "\n".join(ws.blocked(r)))
                ws.git("projects", "reset", "-q", "--hard")
        food.write_text(good.replace('role = "sub"\n', ""), encoding="utf-8")  # [series] 缺 role：报错而不是崩溃
        out = ws.logo("check", ok=False).stdout
        self.assertIn("role 须为 master / sub", out)
        self.assertNotIn("Traceback", out)
        ws.logo("index")
        self.assertIn("| [food](food/brief.md) | ? |", (ws.projects / "PROJECTS.md").read_text(encoding="utf-8"))
        self.assertIn("?  food", ws.logo("series").stdout)
        food.write_text(good, encoding="utf-8")
        brand = ws.projects / "brand" / "project.toml"  # 继承型系列的母品牌离开后，子品牌失去依据
        brand.write_text(brand.read_text(encoding="utf-8").split("\n[series]")[0] + "\n", encoding="utf-8")
        self.assertIn("没有母品牌", ws.logo("check", ok=False).stdout)

    def test_board_groups_by_series(self):
        ws = self.ws
        self.released_master("brand")
        ws.logo("new", "solo")
        self.series("pets", "endorsed")
        ws.logo("series", "add", "pets", "brand", "--role", "master")
        ws.logo("new", "a-food", "--series", "pets", "--role", "sub")
        with (ws.projects / "repository.toml").open("a", encoding="utf-8") as f:
            f.write('\n[readme]\ntitle = "Pets"\n')
        ws.logo("index")
        board = (ws.projects / "PROJECTS.md").read_text(encoding="utf-8")
        self.assertIn("## 独立项目", board)
        self.assertIn("## 系列：Pets（pets，背书型）", board)
        home = ws.read("projects/README.md")
        self.assertNotIn("背书型", home)
        self.assertIn("子品牌各有自己的标志", home)
        self.assertIn('href="_series/pets/series.md"', home)
        section = board.split("## 系列：Pets")[1]
        self.assertIn("按系列约定用名称、文字或图形表明与母品牌的关系", section)
        self.assertIn("方向数 | 已选方向 | 已选设计稿 | 当前发布", section)
        self.assertEqual(board.count("阶段为 `releasing`"), 1)
        self.assertLess(section.index("[brand]"), section.index("[a-food]"))  # 母品牌在前
        self.assertIn("| [brand](brand/brief.md) | 母品牌 |", section)
        self.assertNotIn("[solo]", section)
        self.assertNotIn("[brand]", board.split("## 系列")[0])  # 系列成员不再出现在独立项目表

    def test_series_directory_allowlist(self):
        ws = self.ws
        self.series("pets", "independent")
        for rel in ("_series/pets/notes.txt", "_series/pets/draft/x.md", "_series/readme.md"):
            ws.write(f"projects/{rel}", "x")
        listed = ws.git("projects", "add", "-A", "--dry-run").stdout
        self.assertIn("_series/pets/series.toml", listed)
        self.assertNotIn("notes.txt", listed)
        self.assertNotIn("readme.md", listed)
        ws.git("projects", "add", "-f", "_series/pets/notes.txt")
        ws.logo("index")
        r = ws.commit("projects", "junk", add=False)
        self.assertIn("_series/pets/notes.txt: 不在规定的目录结构中", "\n".join(ws.blocked(r)))


class SeriesReviewTest(SeriesBase):
    """第二期第 1 步：系列对比、评审记录与子品牌发布门槛（先给用户看、听用户结论，再发布）。"""

    def test_current_rules_use_only_explicit_dated_updates(self):
        ws = self.ws
        self.family()
        md = ws.projects / "_series/pets/series.md"
        old = md.read_text().replace("共同的设计特点", "共享的视觉基因").replace("如何表明与母品牌的关系", "背书组合")
        old = old.replace("**字体**： 测试内容", "**字体**：旧字体").replace("**表示方式**： 测试内容", "**背书写法**：旧写法")
        old += "\n- 2024-01-01 规则调整：两种字体都可以。\n- 2024-02-01 规则调整：使用圆印。\n"
        old += "\n### 2024-02-02 系列评审：通过\n- **对比**：brand r1、food A-v001\n- **用户意见**：右侧圆印，直径 60。\n"
        source = len(old.splitlines())
        old += "\n## 动效语言\n- **节奏**：一秒\n\n"
        old += "### 附录\n- **对比**：food A-v002\n~~~\n### 2024-03-01 现行规则（印夏）\n~~~\n\n"
        md.write_bytes(old.replace("\n", "\r\n").encode())
        history = md.read_bytes()
        self.assertIn("旧字体", ws.py("import series; print(series.checklist('pets'))"))
        rule = ("series", "rule", "pets", "--section", "共享的视觉基因", "--field", "字体",
                "--source", str(source - 5), "--text", "两种字体按需选用。")
        preview = ws.logo(*rule, "--preview").stdout
        self.assertIn("2024-01-01", preview)
        self.assertEqual(history, md.read_bytes())
        ws.logo(*rule)
        ws.logo("series", "rule", "pets", "--section", "背书组合", "--field", "背书写法", "--source", str(source - 4),
                "--source", str(source), "--text", "用圆印。右侧直径 60 只适用于 food。")
        self.assertTrue(md.read_bytes().startswith(history))
        self.assertIn("一秒", ws.py("import series; print(series.motion_language('pets'))"))
        self.assertEqual("True", ws.py("import series; print(series.review_passed('pets','food','A-v001'))").strip())
        self.assertEqual("False", ws.py("import series; print(series.review_passed('pets','food','A-v002'))").strip())
        for out in (ws.logo("series", "compare", "pets").stdout, ws.logo("handoff", "brief", "food").stdout):
            self.assertIn("共同的设计特点 · 字体：两种字体按需选用。", out)
            self.assertIn("如何表明与母品牌的关系 · 表示方式：用圆印。右侧直径 60 只适用于 food。", out)
            self.assertIn(f"第 {source - 4} 行（2024-02-01）、第 {source} 行（2024-02-02）", out)
            for ignored in ("旧字体", "旧写法", "一秒", "右侧圆印，直径 60。"):
                self.assertNotIn(ignored, out)
        self.commit_ok("explicit rule updates")
        self.assertTrue(md.read_bytes().startswith(history))

    def test_rule_rejects_invalid_sources_ambiguous_targets_and_staged_drift(self):
        ws = self.ws
        md = self.series("pets", "endorsed") / "series.md"
        md.write_text(md.read_text() + "\n- 2024-01-01 有日期的原始记录\n- 2024-02-31 无效日期\n")
        original = md.read_bytes()
        line = len(original.splitlines()) - 1
        rule = ("series", "rule", "pets", "--section", "共同的设计特点")
        for field, n, text in (("未知字段", line, "内容"), ("字体", -1, "内容"), ("字体", line + 1, "内容"),
                               ("字体", line + 2, "内容"), ("字体", line, "  "), ("字体", line, "内容\n### 伪造评审")):
            r = ws.logo(*rule, "--field", field, "--source", str(n), "--text", text, ok=False)
            self.assertNotEqual(r.returncode, 0)
            self.assertNotIn("Traceback", r.stderr)
            self.assertEqual(original, md.read_bytes())
        args = (*rule, "--field", "字体", "--source", str(line), "--text", "新字体")
        md.write_text(original.decode().replace("- **图形风格**", "- **字体**"))
        self.assertIn("恰有一项", ws.logo(*args, ok=False).stderr)
        md.write_bytes(original)
        ws.logo(*args)
        before = md.read_text()
        md.write_text(before.replace("（2024-01-01）", "（2024-01-02）"))
        ws.logo("index")
        ws.git("projects", "add", "-A")
        md.write_text(before)
        self.assertIn("依据与原记录不一致", "\n".join(ws.blocked(ws.commit("projects", "wrong date", add=False))))
        self.commit_ok("valid rule")

    def test_review_matches_comparison_and_offline_lists_only_seen_versions(self):
        ws = self.ws
        self.released_family()
        ws.new_version("food", "A", "paw")
        ws.logo("state", "food", "selected_version=A-v002")
        md = ws.projects / "_series/pets/series.md"
        old = md.read_bytes()
        review = ("series", "review", "pets", "--result", "pass", "--note", "用户同意")
        self.assertIn("--with food=", ws.logo(*review, ok=False).stderr)
        for action in (("series", "compare", "pets"), review):
            r = ws.logo(*action, "--with", "food=r1", "--with", "food=A-v002", ok=False)
            self.assertIn("重复指定", r.stderr)
        self.assertIn("food（子品牌，r1）", ws.logo("series", "compare", "pets").stdout)
        self.assertIn("最近的对比图", ws.logo(*review, "--with", "food=A-v002", ok=False).stderr)
        (ws.root / ".cache/_series/pets/compare.json").unlink()
        self.assertIn("最近的对比图", ws.logo(*review, "--with", "food=A-v002", ok=False).stderr)
        self.assertIn("--with", ws.logo(*review, "--offline", ok=False).stderr)
        self.assertEqual(old, md.read_bytes())
        self.assertIn("须先做系列评审", ws.logo("release", "food", "--from", "A-v002", ok=False).stderr)
        ws.logo(*review, "--offline", "--with", "food=A-v002")
        added = md.read_bytes()[len(old):].decode()
        self.assertIn("线下评审", added)
        self.assertIn("food A-v002", added)
        self.assertNotIn("brand", added)

    def test_review_does_not_accept_or_write_hidden_records(self):
        ws = self.ws
        self.family()
        md = ws.projects / "_series/pets/series.md"
        self.review("pass")
        original = md.read_text()
        for start in ("```示例", "说明 <!--"):
            md.write_text(original + "\n" + start + "\n")
            before = md.read_bytes()
            self.assertIn("尚未结束", self.review("revise", ok=False).stderr)
            self.assertEqual(before, md.read_bytes())
        md.write_text(original + "\n说明 <!-- 隐去 --> 接着 <!--\n- 2024-01-01 草稿\n-->\n")
        n = len(md.read_text().splitlines()) - 1
        cmd = ("series", "rule", "pets", "--section", "共同的设计特点", "--field", "字体", "--source", str(n))
        self.assertIn("来源和日期", ws.logo(*cmd, "--text", "改字体", "--preview", ok=False).stderr)
        self.assertIn("HTML 注释", ws.logo("series", "review", "pets", "--result", "pass", "--note",
                                          "同意 <!--", ok=False).stderr)
        self.review("revise")
        self.assertIn("须先做系列评审", ws.logo("release", "food", "--from", "A-v001", ok=False).stderr)

    def test_review_rechecks_rendered_sources_image_and_effective_rules(self):
        ws = self.ws
        p = self.family()
        md = ws.projects / "_series/pets/series.md"
        img = ws.root / ".cache/_series/pets/compare.png"
        svg = p / "directions/A-paw/v001/logo.svg"
        mono = ws.projects / "brand/releases/r1/layouts/primary.mono.svg"
        md.write_text(md.read_text() + "\n- 2024-01-01 允许两种字体。\n")
        source = len(md.read_text().splitlines())
        compare = ("series", "compare", "pets", "--with", "food=A-v001")
        ws.logo(*compare)
        original = md.read_bytes()
        for f in (img, svg, mono):
            old = f.read_bytes() if f.exists() else None
            f.write_bytes((old or SQUARE.encode()) + b"\n")
            self.assertIn("最近的对比图", self.review("pass", ok=False).stderr)
            self.assertEqual(original, md.read_bytes())
            if old is None:
                f.unlink()
            else:
                f.write_bytes(old)
        ws.logo("series", "rule", "pets", "--section", "共同的设计特点", "--field", "字体",
                "--source", str(source), "--text", "两种字体都可以")
        self.assertIn("最近的对比图", self.review("pass", ok=False).stderr)
        ws.logo(*compare)
        ws.logo("series", "review", "pets", "--with", "brand=r1", "--with", "food=A-v001",
                "--result", "pass", "--note", "通过")
        self.assertIn("brand r1、food A-v001", md.read_text())

    def test_compare_and_checklist(self):
        self.family()
        out = self.ws.logo("series", "compare", "pets").stdout
        self.assertIn("brand（母品牌，r1）、food（子品牌，A-v001）", out)  # 母品牌在前；未发布的子品牌取最新版本
        self.assertIn("1. 共同的设计特点 · 构图与网格：测试内容", out)  # 评审清单来自 series.md
        self.assertNotIn("系列名", out)
        self.assertNotIn("改版跟进", out)  # 流程约定不是设计评审项
        self.assertIn("如何表明与母品牌的关系 · 位置与比例", out)
        self.assertIn("--with brand=r1 --with food=A-v001", out)
        png = self.ws.root / ".cache" / "_series" / "pets" / "compare.png"
        import subprocess
        w, h = (int(v) for v in subprocess.run(["magick", "identify", "-format", "%w %h", str(png)],
                                               capture_output=True, text=True, check=True).stdout.split())
        self.assertGreater(h, w)  # 2 列 × 3 行
        for bad, msg in (("food=A-v009", "版本不存在"), ("nobody=A-v001", "不是系列 pets 的成员"), ("food", "写法为")):
            self.assertIn(msg, self.ws.logo("series", "compare", "pets", "--with", bad, ok=False).stderr)

    def test_sub_release_needs_passed_review(self):
        ws = self.ws
        self.family()
        r = ws.logo("release", "food", "--from", "A-v001", ok=False)
        self.assertIn("须先做系列评审", r.stderr)
        self.assertFalse((ws.projects / "food" / "releases" / "r1").exists())
        self.assertIn("--note", self.review("pass", "   ", ok=False).stderr)  # 必须写明用户意见
        self.review("revise", "猫耳太尖，\n和母品牌不一致")
        self.assertIn("须先做系列评审", ws.logo("release", "food", "--from", "A-v001", ok=False).stderr)
        self.review("pass")
        md = (ws.projects / "_series" / "pets" / "series.md").read_text(encoding="utf-8")
        self.assertIn("系列评审：需修改\n- **对比**：brand r1、food A-v001\n- **用户意见**：猫耳太尖， 和母品牌不一致", md)
        self.review("revise", "又改主意了")  # 以最近一次评审为准
        self.assertIn("须先做系列评审", ws.logo("release", "food", "--from", "A-v001", ok=False).stderr)
        self.review("pass")
        ws.logo("release", "food", "--from", "A-v001")
        self.assertNotIn("没有通过的系列评审", ws.logo("check").stdout)
        series_md = ws.projects / "_series" / "pets" / "series.md"
        series_md.write_text(series_md.read_text(encoding="utf-8").replace("系列评审：通过", "系列评审：需修改"),
                             encoding="utf-8")
        self.assertIn("当前发布 r1（A-v001）没有通过的系列评审记录", ws.logo("check").stdout)  # 历史发布只提醒
        ws.logo("release", "brand", "--from", "r1")  # 母品牌与基于发布的再发布不设门槛
        ws.logo("release", "food", "--from", "r1")

    def test_missing_rules_file_does_not_crash(self):
        ws = self.ws
        self.family()
        (ws.projects / "_series" / "pets" / "series.md").unlink()
        self.assertIn("缺少系列规则 series.md", ws.logo("check", ok=False).stdout)  # 报错而不是中断检查
        self.assertIn("须先做系列评审", ws.logo("release", "food", "--from", "A-v001", ok=False).stderr)
        self.assertIn("缺少系列规则", self.review("pass", ok=False).stderr)
        self.assertIn("food（子品牌，A-v001）", ws.logo("series", "compare", "pets").stdout)

    def test_independent_sub_has_no_gate(self):
        self.family("independent")
        self.ws.logo("release", "food", "--from", "A-v001")

    def test_board_shows_master_release(self):
        ws = self.ws
        self.family()
        ws.logo("index")
        board = (ws.projects / "PROJECTS.md").read_text(encoding="utf-8")
        self.assertIn("| 项目 | 角色 | 所依据的母品牌发布 |", board)
        self.assertIn("| [food](food/brief.md) | 子品牌 | r1 |", board)
        self.assertIn("| [brand](brand/brief.md) | 母品牌 | — |", board)
        self.assertNotIn("独立项目", board)  # 全部项目都在系列中：不显示空的独立项目表
        self.assertNotIn("暂无项目", board)
        ws.logo("release", "brand", "--from", "r1")
        ws.logo("index")
        self.assertIn("| [food](food/brief.md) | 子品牌 | r1（最新 r2） |",
                      (ws.projects / "PROJECTS.md").read_text(encoding="utf-8"))


class SeriesSyncTest(SeriesBase):
    """第二期第 2 步：母品牌出新发布后，按用户决定跟进色板，旧色值保护冻结的设计。"""

    def master_update(self) -> None:
        """母品牌改色（secondary、ink 改值，新增 accent，单色版 secondary 改为留白）并发布 r2。"""
        toml = self.ws.projects / "brand" / "project.toml"
        text = toml.read_text(encoding="utf-8")
        for old, new in (('secondary = "#666666"', 'secondary = "#777777"'), ('ink = "#111111"', 'ink = "#222222"\naccent = "#ABCDEF"'),
                         ('[color_modes.mono]\nprimary = "#000000"\nsecondary = "#000000"',
                          '[color_modes.mono]\nprimary = "#000000"\nsecondary = "#FFFFFF"')):
            self.assertEqual(text.count(old), 1, old)
            text = text.replace(old, new)
        toml.write_text(text, encoding="utf-8")
        self.release_master_again()

    def sync(self, palette: str, note: str = "用户：跟随", ok: bool = True):
        return self.ws.logo("series", "sync", "food", "--palette", palette, "--note", note, ok=ok)

    def overlap_sync(self, filename, command, expected=0):
        # 在同步最后一次核对旧字节后、替换文件前启动另一命令，等子进程确认被锁挡住再继续。
        worker = """
import fcntl, sys
sys.path.insert(0, "tools")
import logo
lock = fcntl.flock
def probe(fd, flags):
    try:
        lock(fd, flags | fcntl.LOCK_NB)
    except BlockingIOError:
        print("等待同步", flush=True)
        lock(fd, flags)
fcntl.flock = probe
logo.main(sys.argv[1:])
"""
        out = self.ws.py(f"""
import os, select, subprocess, sys
from pathlib import Path
replace = os.replace
child = None
def interleave(src, dst):
    global child
    if Path(dst).name == {filename!r}:
        child = subprocess.Popen([sys.executable, "-c", {worker!r}, *{command!r}],
                                 stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        assert select.select([child.stdout], [], [], 30)[0], "并发命令未启动"
        print(child.stdout.readline().strip())
    replace(src, dst)
os.replace = interleave
try:
    logo.main(["series", "sync", "food", "--palette", "all", "--note", "跟进色板"])
    print(child.communicate(timeout=30)[0])
    assert child.returncode == {expected}
finally:
    if child and child.poll() is None:
        child.kill()
        child.wait()
""")
        self.assertIn("等待同步", out)
        return out

    def test_sync_preserves_concurrent_release_state(self):
        food = self.family()
        self.review("pass")
        self.master_update()
        self.overlap_sync("project.toml", ["release", "food", "--from", "A-v001"])
        cfg = self.toml("food")
        self.assertEqual(cfg["series"]["master_release"], "r2")
        self.assertEqual(cfg["state"]["current_release"], "r1")
        self.assertEqual(cfg["state"]["selected_version"], "A-v001")
        self.assertTrue((food / "releases/r1/layouts/primary.svg").is_file())

    @unittest.skipUnless(HAS_RENDER, "需要 resvg 与 magick")
    def test_sync_invalidates_concurrent_import_before_any_writes(self):
        ws = self.ws
        food = self.family()
        self.master_update()
        src = ws.write("inbox/food/x.svg", SQUARE.replace(PRIMARY, "#FF6600"))
        command = ["import", "food/x.svg", "--direction", "A", "--resolve", "#FF6600=palette:orange",
                   "--source", "样例", "--terms", "测试", "--kind", "candidate",
                   "--series-rule", "exception", "--note", "导入橙色"]
        ws.logo(*command, "--analyze")
        self.assertIn("--analyze", self.overlap_sync("project.toml", command, expected=1))
        self.assertTrue(src.is_file())
        self.assertFalse((food / "directions/A-paw/v002").exists())
        self.assertFalse(list((food / "concepts").glob("*.png")))
        self.assertNotIn("orange", self.toml("food")["palette"])
        ws.logo(*command, "--analyze")
        ws.logo(*command)
        cfg = self.toml("food")
        self.assertEqual(cfg["palette"]["orange"], "#FF6600")
        self.assertEqual(cfg["series"]["master_release"], "r2")
        self.assertEqual((ws.projects / "_series/pets/series.md").read_text().count("导入橙色"), 1)
        fill_doc(food / "directions/A-paw/v002/notes.md")
        self.commit_ok("keep sync and rechecked import")

    @unittest.skipUnless(HAS_RENDER, "需要 resvg 与 magick")
    def test_sync_invalidates_cover_import_before_skeleton_registers_font(self):
        ws = self.ws
        food = self.released_family()
        brand = ws.projects / "brand"
        toml = brand / "project.toml"
        toml.write_text(toml.read_text().replace("used = []", 'used = ["inter"]'))
        ws.logo("cover", "new", "brand", "main", "--platforms", "x")
        main = brand / "covers/001-main"
        fill_doc(main / "cover.md")
        svg = main / "3x1.svg"
        svg.write_text(svg.read_text().replace('<g id="content">', '<g id="content">'
                       '<!-- outline: font=inter size=10 text="SALE" --><path d="M0 0h10v10z"/>'))
        ws.logo("series", "skeleton", "pets", "--from", "brand", "001", "--note", "使用带文字的骨架")
        self.master_update()
        src = ws.root / "inbox/food/hero.png"
        src.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["magick", "-size", "900x300", "xc:#E76F51", str(src)], check=True)
        command = ["cover", "import", "food", "food/hero.png", "--platforms", "x", "--from-skeleton",
                   "--contains-logo", "no", "--contains-text", "no", "--source", "样例", "--terms", "测试",
                   "--kind", "candidate"]
        ws.logo(*command, "--analyze")
        self.assertIn("--analyze", self.overlap_sync("project.toml", command, expected=1))
        cover = food / "covers/001-hero"
        self.assertTrue(src.is_file())
        self.assertFalse(cover.exists())
        ws.logo(*command, "--analyze")
        ws.logo(*command)
        self.assertEqual(self.toml("food")["fonts"]["used"], ["inter"])
        self.assertEqual(self.toml("food")["series"]["master_release"], "r2")
        fill_doc(cover / "cover.md")
        fill_doc(cover / "assets/001-hero.md")
        self.commit_ok("keep sync and font from imported cover")

    def test_sync_cannot_overwrite_concurrent_review(self):
        ws = self.ws
        food = self.family()
        self.review("pass", "首轮通过")
        self.commit_ok("initial acceptance")
        self.master_update()
        self.commit_ok("brand r2")
        md = ws.projects / "_series/pets/series.md"
        original = md.read_bytes()
        self.overlap_sync("series.md", ["series", "review", "pets", "--with", "food=A-v001",
                                        "--result", "revise", "--note", "复审要求修改"])
        self.assertTrue(md.read_bytes().startswith(original))
        added = md.read_bytes()[len(original):].decode()
        self.assertIn("跟进色板", added)
        self.assertEqual(added.count("复审要求修改"), 1)
        self.commit_ok("keep sync and latest review")
        self.assertIn("须先做系列评审", ws.logo("release", "food", "--from", "A-v001", ok=False).stderr)
        self.assertFalse((food / "releases/r1").exists())

    def test_review_before_sync_lock_rejects_stale_snapshot(self):
        ws = self.ws
        cfg = self.family() / "project.toml"
        self.master_update()
        before = cfg.read_bytes()
        out = ws.py("""
import subprocess
write = logo.replace_documents
def interleave(changes):
    subprocess.run(["./logo", "series", "review", "pets", "--with", "food=A-v001",
                    "--result", "revise", "--note", "先复审"], check=True, timeout=30)
    write(changes)
logo.replace_documents = interleave
import series
from types import SimpleNamespace
try:
    series.cmd_sync(SimpleNamespace(slug="food", palette="all", note="未成功的跟进"))
except logo.LogoError as error:
    print(error)
""")
        self.assertIn("series.md 在操作期间发生变化", out)
        self.assertEqual(cfg.read_bytes(), before)
        self.sync("all", "重新核对后跟进")
        md = (ws.projects / "_series/pets/series.md").read_text()
        self.assertNotIn("未成功的跟进", md)
        self.assertLess(md.index("先复审"), md.index("重新核对后跟进"))
        self.commit_ok("retry with current review")

    def test_sync_requires_the_staged_followup_for_this_member_and_release(self):
        ws = self.ws
        food = self.released_family()
        self.commit_ok("initial family")
        self.master_update()
        self.commit_ok("brand r2")
        md = ws.projects / "_series/pets/series.md"
        before = md.read_bytes()
        self.sync("none", "暂不跟色")
        ws.logo("index")
        ws.git("projects", "add", "-A")
        # 即使完整记录已暂存，指定路径的提交也不能漏交它。
        r = ws.git("projects", "commit", "-q", "--only", "-m", "incomplete", "--",
                   "food/project.toml", "PROJECTS.md", ok=False)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("series.md", "\n".join(ws.blocked(r)))
        added = md.read_bytes()[len(before):].decode()
        check = ("check", "--scope", "projects", "--staged")
        for old, new in (("暂不跟色", " "), ("food r1", "food r2"), ("brand r2", "brand r1"),
                         ("brand r2", "wrong r2"), ("food r1", "other r1")):
            with self.subTest(old=old, new=new):
                self.assertIn(old, added)
                md.write_bytes(before + added.replace(old, new).encode())
                ws.git("projects", "add", str(md))
                self.assertIn("series.md", ws.logo(*check, ok=False).stdout)
        md.write_bytes(before + added.encode())
        ws.git("projects", "add", str(md))
        ws.git("projects", "reset", "-q", "--", str(food / "project.toml"))
        self.assertIn("series.md", ws.logo(*check, ok=False).stdout)
        ws.git("projects", "add", str(food / "project.toml"))
        md.write_bytes(before)  # 工作区不完整不能影响暂存树
        r = ws.commit("projects", "follow r2", add=False)
        self.assertEqual(r.returncode, 0, ws.blocked(r))
        ws.git("projects", "restore", str(md))
        self.sync("all", "同一发布再补色")
        r = ws.git("projects", "commit", "-q", "--only", "-m", "only record", "--", str(md), ok=False)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("food/project.toml", "\n".join(ws.blocked(r)))
        self.assertIn("secondary", "\n".join(ws.blocked(r)))
        self.commit_ok("same release")
        self.assertIn("food r2 → brand r2", md.read_text(encoding="utf-8"))

    def test_first_member_sync_cannot_commit_only_the_series_record(self):
        ws = self.ws
        master = self.released_master("brand")
        md = self.series("pets", "endorsed") / "series.md"
        ws.logo("series", "add", "pets", "brand", "--role", "master")
        cfg = master / "project.toml"
        cfg.write_text(cfg.read_text().replace('secondary = "#666666"', 'secondary = "#777777"'))
        self.commit_ok("master without children")
        ws.new_project("food")
        ws.logo("series", "add", "pets", "food", "--role", "sub")
        self.sync("all", "首次加入时统一配色")
        ws.logo("index")
        ws.git("projects", "add", "-A")
        partial = ws.git("projects", "commit", "--only", "-m", "record only", "--", str(md), ok=False)
        self.assertNotEqual(partial.returncode, 0)
        self.assertIn("project.toml", "\n".join(ws.blocked(partial)))
        self.commit_ok("include first member")

    def test_sync_requires_staged_colors_and_mappings_across_releases(self):
        ws = self.ws
        cfg = self.family() / "project.toml"
        self.commit_ok()
        self.master_update()
        self.commit_ok()
        before = cfg.read_text(encoding="utf-8")
        self.sync("secondary")
        self.sync("none", "其余先不跟")
        self.sync("ink,accent")
        ws.logo("index")
        ws.git("projects", "add", "-A")
        full = cfg.read_text(encoding="utf-8")
        for label, partial in (
            ("secondary", before.replace('master_release = "r1"', 'master_release = "r2"')),
            ("accent", full.replace('accent = "#ABCDEF"\n', "")),
            ("ink", full.replace('ink = "#222222"', 'ink = "#333333"')),
            ("mono.secondary", full.replace('secondary = "#FFFFFF"', 'secondary = "#000000"', 1)),
        ):
            with self.subTest(label=label):
                self.assertNotEqual(partial, full)
                cfg.write_text(partial, encoding="utf-8")
                ws.git("projects", "add", str(cfg))
                cfg.write_text(full, encoding="utf-8")
                r = ws.commit("projects", "missing colors", add=False)
                self.assertNotEqual(r.returncode, 0)
                self.assertIn(label, "\n".join(ws.blocked(r)))
        ws.git("projects", "add", str(cfg))
        cfg.write_text(before, encoding="utf-8")  # 提交只看暂存树
        r = ws.commit("projects", "all colors", add=False)
        self.assertEqual(r.returncode, 0, ws.blocked(r))
        ws.git("projects", "restore", str(cfg))
        cfg.write_text(full.replace('ink = "#222222"', 'ink = "#333333"'), encoding="utf-8")
        self.commit_ok("manual edits after sync")

    def test_sync_uses_last_value_for_each_color_and_accepts_previous_format(self):
        ws = self.ws
        cfg = self.family() / "project.toml"
        with cfg.open("a", encoding="utf-8") as f:
            f.write('\n[color_modes.custom]\nsecondary = "#010101"\n')
        self.commit_ok()
        self.master_update()
        self.sync("secondary,ink")
        master = ws.projects / "brand/project.toml"
        master.write_text(master.read_text(encoding="utf-8").replace('secondary = "#777777"', 'secondary = "#888888"')
                          .replace('secondary = "#FFFFFF"', 'secondary = "#112233"', 1), encoding="utf-8")
        self.sync("secondary")
        self.assertEqual(self.toml("food")["color_modes"]["mono"]["secondary"], "#112233")
        # 子品牌自有映射未被同步覆盖，同一提交可以独立维护。
        cfg.write_text(cfg.read_text(encoding="utf-8").replace("#010101", "#020202"), encoding="utf-8")
        ws.logo("check")
        # 旧版追加的记录没有映射字段，合并提交时仍按最后一次写入的色值核对。
        md = ws.projects / "_series/pets/series.md"
        text = md.read_text(encoding="utf-8")
        legacy, count = re.subn(r"；配色映射：[^；\n]+", "", text, count=1)
        self.assertEqual(count, 1)
        for broken in ("新增 ink #222222、ink #111111→#222222", "ink #111111→#gggggg"):
            md.write_text(legacy.replace("ink #111111→#222222", broken), encoding="utf-8")
            r = ws.logo("check", "--scope", "projects", ok=False)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("series.md", r.stdout)
        md.write_text(legacy, encoding="utf-8")
        self.commit_ok("two syncs")

    def test_sync_never_updates_configuration_without_series_rules(self):
        cfg = self.family() / "project.toml"
        self.master_update()
        (self.ws.projects / "_series/pets/series.md").unlink()
        before = cfg.read_bytes()
        r = self.sync("all", ok=False)
        self.assertIn("series.md", r.stderr)
        self.assertEqual(cfg.read_bytes(), before)

    def test_follow_all_keeps_frozen_colors(self):
        ws = self.ws
        self.family()
        ws.new_version("food", "A", "paw", svg=SQUARE.replace(PRIMARY, "#666666"))  # A-v002 用母品牌原来的 secondary
        self.commit_ok("[food] A-v001 A-v002")
        self.master_update()
        out = ws.logo("check").stdout
        self.assertIn("母品牌 brand 已发布 r2（子品牌依据 r1），当前可同步的配色差异（子品牌→母品牌）："
                      "secondary #666666→#777777、ink #111111→#222222、"
                      "新增 accent #ABCDEF", out)
        self.assertIn("--note", self.sync("all", "  ", ok=False).stderr)  # 必须写明用户的决定
        self.assertIn("可选：secondary, ink, accent", self.sync("nope", ok=False).stderr)
        self.sync("all", "用户：全部跟随")
        cfg = self.toml("food")
        self.assertEqual({k: cfg["palette"].get(k) for k in ("secondary", "secondary_r1", "ink", "ink_r1", "accent")},
                         {"secondary": "#777777", "secondary_r1": "#666666", "ink": "#222222", "ink_r1": None,
                          "accent": "#ABCDEF"})  # 只有仍被设计使用的旧值才保留
        self.assertEqual((cfg["color_modes"]["mono"]["secondary"], cfg["color_modes"]["mono"]["secondary_r1"]),
                         ("#FFFFFF", "#000000"))  # 新值沿用母品牌映射，旧值沿用子品牌原映射
        self.assertEqual(cfg["series"]["master_release"], "r2")
        md = (ws.projects / "_series" / "pets" / "series.md").read_text(encoding="utf-8")
        self.assertIn("改版跟进：food r1 → brand r2\n- **色板**：secondary #666666→#777777（旧值仍被已有设计使用，保留为 "
                      "secondary_r1）、ink #111111→#222222、新增 accent #ABCDEF；配色映射："
                      "mono.secondary #FFFFFF、mono.ink #000000、mono.secondary_r1 #000000、"
                      "reversed.secondary #FFFFFF、reversed.ink #FFFFFF、reversed.secondary_r1 #FFFFFF\n"
                      "- **用户意见**：用户：全部跟随", md)
        config = ws.projects / "food/project.toml"
        full = config.read_text(encoding="utf-8")
        config.write_text(full.replace('secondary_r1 = "#000000"\n', ""), encoding="utf-8")
        self.assertIn("mono.secondary_r1", ws.logo("check", ok=False).stdout)
        config.write_text(full, encoding="utf-8")
        self.assertNotIn("母品牌 brand 已发布", ws.logo("check").stdout)
        self.commit_ok("[food] 跟进 brand r2")  # 冻结的 A-v002 仍通过检查
        self.assertIn("无需同步", self.sync("all").stdout)

    def frozen_avatar(self, color: str) -> Path:
        ws = self.ws
        food = self.released_family()
        config = food / "project.toml"
        header = "[color_modes.mono]  # 保留头像专用灰"
        config.write_text(config.read_text().replace("[color_modes.mono]", header)
                          .replace('ink = "#000000"', 'ink = "#ACACAC"'))
        ws.logo("icon", "new", "food", "avatar", "--uses", "avatar")
        ws.logo("icon", "version", "food", "001")
        icon = food / "icons/001-avatar"
        fill_doc(icon / "icon.md")
        fill_doc(icon / "v001/notes.md")
        (icon / "v001/icon.svg").write_text(SQUARE.replace(PRIMARY, color))
        (icon / "v001/small.svg").write_text(SQUARE.replace(PRIMARY, "#acacac"))
        self.commit_ok("[food] 头像的小尺寸稿只用 ink 的单色映射")
        return config

    def test_follow_keeps_frozen_icon_and_small_mode_colors(self):
        ws = self.ws
        config = self.frozen_avatar("#666666")
        self.master_update()
        self.sync("secondary")
        self.assertEqual(self.toml("food")["palette"].get("secondary_r1"), "#666666")
        ws.logo("check", "food")
        self.sync("ink")
        self.assertEqual(self.toml("food")["color_modes"]["mono"].get("ink_r2"), "#ACACAC")
        self.assertIn("[color_modes.mono]  # 保留头像专用灰", config.read_text())
        ws.logo("check", "food")
        self.commit_ok("[food] 保留冻结头像用色")

    def test_follow_reuses_old_hex_without_shadowing_incoming_mapping(self):
        self.frozen_avatar("#000000")
        master = self.ws.projects / "brand" / "project.toml"
        master.write_text(master.read_text().replace('secondary = "#666666"', 'secondary = "#777777"')
                          .replace('secondary = "#000000"', 'secondary = "#FFFFFF"')
                          .replace('ink = "#111111"', 'ink = "#666666"')
                          .replace('ink = "#000000"', 'ink = "#ACACAC"'))
        self.release_master_again()
        self.sync("all")
        pal = self.toml("food")["palette"]
        # 头像可直接用纯黑，不能据此保留旧 secondary，挤掉新 ink 对 #666666 的映射。
        self.assertEqual(pal, {"primary": PRIMARY, "secondary": "#777777", "ink": "#666666"})
        self.assertEqual(self.ws.py("print(logo.Project('food').mode_map('mono')['#666666'])").strip(), "#ACACAC")
        self.assertNotIn("重复色值", self.ws.logo("check", "food").stdout)
        self.commit_ok("[food] 跟进后头像与小尺寸稿仍可用")

    def test_follow_reserves_names_added_in_the_same_sync(self):
        self.family()
        self.ws.new_version("food", "A", "paw", svg=SQUARE.replace(PRIMARY, "#666666"))
        self.commit_ok()
        master = self.ws.projects / "brand" / "project.toml"
        master.write_text(master.read_text().replace('secondary = "#666666"',
                                                    'secondary = "#777777"\nsecondary_r1 = "#ABCDEF"'))
        self.release_master_again()
        self.sync("all")
        pal = self.toml("food")["palette"]
        self.assertEqual((pal["secondary_r1"], pal["secondary_r1_2"]), ("#ABCDEF", "#666666"))
        self.ws.logo("check", "food")
        self.commit_ok()

    def test_incompatible_old_mapping_does_not_write_configuration_or_log(self):
        config = self.frozen_avatar("#FFFFFF")
        master = self.ws.projects / "brand" / "project.toml"
        # 旧 ink 的灰色只在小尺寸稿使用。母品牌的新 secondary 占用了该 HEX，映射为纯黑。
        master.write_text(master.read_text().replace('secondary = "#666666"', 'secondary = "#111111"')
                          .replace('ink = "#111111"', 'ink = "#777777"'))
        self.release_master_again()
        log = self.ws.projects / "_series/pets/series.md"
        before = config.read_bytes(), log.read_bytes()
        # 只跟随 secondary 会与保留的 ink 产生不同映射，全部跟随则无法保留旧灰色。
        for keys, color in (("secondary", "#111111"), ("all", "#ACACAC")):
            r = self.sync(keys, ok=False)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn(color, r.stderr)
            self.assertIn("未写入", r.stderr)
            self.assertEqual((config.read_bytes(), log.read_bytes()), before)
        self.sync("ink")  # 只跟随 ink，便可保留旧映射
        self.ws.logo("check", "food")

    def test_invalid_sync_result_keeps_configuration_and_log(self):
        config = self.family() / "project.toml"
        self.master_update()
        log = self.ws.projects / "_series/pets/series.md"
        before = config.read_bytes(), log.read_bytes()
        out = self.ws.py("""
from types import SimpleNamespace
from unittest.mock import patch
import series
with patch.object(series, 'toml_set', return_value='[palette]\\n[palette]\\n'):
    try:
        series.cmd_sync(SimpleNamespace(slug='food', palette='secondary', note='跟随'))
    except logo.LogoError as e:
        print(e)
""")
        self.assertIn("project.toml", out)
        self.assertIn("未写入", out)
        self.assertEqual((config.read_bytes(), log.read_bytes()), before)

    def test_palette_users_includes_derived_versions_and_readme_covers(self):
        ws = self.ws
        ws.new_project()
        for path, color in (("icons/001-app/v001/small.svg", "#000001"),
                            ("motions/001-open/v002/motion.svg", "#000002"),
                            ("taglines/001-main/v001/tagline.svg", "#000003"),
                            ("taglines/001-main/v001/tagline.dark.svg", "#000004"),
                            ("covers/001-home/readme.svg", "#000005"),
                            ("covers/001-home/readme-narrow.dark.svg", "#000006"),
                            ("covers/001-home/3x1.svg", "#000007"),  # 普通封面的颜色不受项目色板约束
                            ("latest/demo-card-latest.svg", "#000008")):
            svg = SQUARE.replace(PRIMARY, color)
            if "readme" in path:
                svg = svg.replace("</svg>", '<g id="guides" fill="#000009"></g></svg>')
            ws.write(f"projects/demo/{path}", svg)
        used = ws.py("import series; print(*sorted(series.palette_users(logo.Project('demo'))))")
        self.assertEqual(used.split(), [f"#{n:06d}" for n in range(1, 7)])

    def test_follow_uses_only_modes_permitted_for_each_source(self):
        ws = self.ws
        food = self.released_family()
        config = food / "project.toml"
        config.write_text(config.read_text().replace('ink = "#000000"', 'ink = "#ACACAC"')
                          .replace('primary = "#FFFFFF"', 'primary = "#ACACAC"'))
        # 反白模式始终提供同样的灰，但手工单色覆盖稿只能借用单色映射。
        override = food / "releases/r1/layouts/primary.mono.svg"
        override.write_text(SQUARE.replace(PRIMARY, "#ACACAC"))
        self.commit_ok()
        self.master_update()
        self.sync("all")
        self.assertEqual(self.toml("food")["color_modes"]["mono"]["ink_r1"], "#ACACAC")
        ws.logo("check", "food")

    def test_selected_none_and_name_collision(self):
        ws = self.ws
        food = self.family()
        ws.new_version("food", "A", "paw", svg=SQUARE.replace(PRIMARY, "#666666"))
        toml = food / "project.toml"
        toml.write_text(toml.read_text(encoding="utf-8").replace('ink = "#111111"', 'ink = "#111111"\nsecondary_r1 = "#010101"'),
                        encoding="utf-8")  # 旧值色名已被占用（值不同）
        self.master_update()
        self.sync("secondary", "用户：只跟 secondary")
        cfg = self.toml("food")
        self.assertEqual((cfg["palette"]["secondary"], cfg["palette"]["secondary_r1"], cfg["palette"]["secondary_r1_2"]),
                         ("#777777", "#010101", "#666666"))
        self.assertEqual((cfg["palette"]["ink"], "accent" in cfg["palette"]), ("#111111", False))
        md = (ws.projects / "_series" / "pets" / "series.md").read_text(encoding="utf-8")
        self.assertIn("；未跟随：ink、accent", md)

    def test_existing_difference_is_offered_even_when_master_palette_did_not_change(self):
        ws = self.ws
        cfg = self.family() / "project.toml"
        master = self.toml("brand")["palette"]
        cfg.write_text(cfg.read_text().replace(f'primary = "{PRIMARY}"', f'primary = "#A62521"\noriginal = "{PRIMARY}"', 1))
        self.release_master_again()
        self.assertEqual(master, self.toml("brand")["palette"])
        out = ws.logo("check").stdout
        self.assertIn(f"当前可同步的配色差异（子品牌→母品牌）：primary #A62521→{PRIMARY}", out)
        self.assertIn("以前保留的颜色", out)
        self.assertNotIn("母品牌这次改", out)
        self.sync("none", "保留原来的配色")
        self.assertEqual("#A62521", self.toml("food")["palette"]["primary"])
        self.sync("all", "确认同步当前全部差异")
        self.assertEqual(PRIMARY, self.toml("food")["palette"]["primary"])

    def test_palette_names_equal_to_flags(self):
        self.family()
        path = self.ws.projects / "brand/project.toml"
        path.write_text(path.read_text().replace("[palette]", '[palette]\nall = "#010204"\nnone = "#112244"', 1))
        self.release_master_again()
        out = self.ws.logo("status", "food").stdout
        self.assertIn("--palette 'all,'", out)
        self.assertIn("--palette 'none,'", out)
        self.assertIn("请写明", self.sync(",", ok=False).stderr)
        self.sync("all,")
        self.assertNotIn("none", self.toml("food")["palette"])
        self.assertEqual(self.toml("food")["palette"]["all"], "#010204")
        self.sync("none,")
        self.assertEqual(self.toml("food")["palette"]["none"], "#112244")

    def test_acknowledge_without_color_change(self):
        ws = self.ws
        self.family()
        self.release_master_again()  # 只出新发布、色板不变
        pending = ws.logo("check").stdout
        self.assertIn("母品牌 brand 已发布 r2（子品牌依据 r1），没有需要同步的颜色", pending)
        self.assertIn("--palette none", pending)
        self.assertNotIn("--palette all", pending)
        before = self.toml("food")["palette"]
        self.sync("none", "用户：已知悉，暂不改版")
        self.assertEqual(self.toml("food")["palette"], before)
        self.assertEqual(self.toml("food")["series"]["master_release"], "r2")
        self.assertIn("- **色板**：不改\n", (ws.projects / "_series" / "pets" / "series.md").read_text(encoding="utf-8"))
        self.assertIn("不是系列子品牌", ws.logo("series", "sync", "brand", "--palette", "all", "--note", "x", ok=False).stderr)

    def test_independent_sub_needs_no_sync(self):
        self.family("independent")
        self.assertIn("无需跟进", self.sync("all", ok=False).stderr)


@unittest.skipUnless(HAS_RENDER, "需要 resvg 与 magick")
class SeriesSkeletonTest(SeriesBase):
    """第二期第 3a 步：系列封面骨架——登记、套用（换 Logo、照片转图片区、参考线重画、原文提醒）与必须先问用户。"""

    def setUp(self):
        super().setUp()
        ws = self.ws
        self.food = self.released_family()
        brand = ws.projects / "brand"
        toml = brand / "project.toml"
        toml.write_text(toml.read_text(encoding="utf-8").replace("used = []", 'used = ["inter"]'), encoding="utf-8")
        ws.logo("cover", "new", "brand", "main", "--platforms", "x,youtube")
        self.main = brand / "covers" / "001-main"
        fill_doc(self.main / "cover.md")
        photo = ws.tmp / "photo.png"
        subprocess.run(["magick", "-size", "200x100", "xc:#E76F51", str(photo)], check=True)
        ws.logo("cover", "asset", "brand", "001", str(photo), "--name", "photo", "--source", "自摄", "--license", "自有版权")
        fill_doc(self.main / "assets" / "001-photo.md")
        svg = self.main / "3x1.svg"
        svg.write_text(svg.read_text(encoding="utf-8").replace('<g id="content">', (
            '<image href="assets/001-photo.png" x="800" y="60" width="600" height="380" preserveAspectRatio="none"/>'
            '<g id="content"><!-- outline: font=inter size=10 text="SALE" -->'
            '<rect x="700" y="200" width="300" height="80" fill="#FFFFFF"/>')), encoding="utf-8")
        self.commit_ok("[brand] cover 001 + [food] r1")

    def skeleton(self, *extra: str, ok: bool = True):
        return self.ws.logo("series", "skeleton", "pets", "--from", "brand", "001", "--note", "用户：以首张封面为骨架",
                            *extra, ok=ok)

    def test_register_rules(self):
        ws = self.ws
        ws.logo("new", "solo")
        self.assertIn("不是系列 pets 的成员", ws.logo("series", "skeleton", "pets", "--from", "solo", "001", "--note", "x",
                                                ok=False).stderr)
        svg = self.main / "3x1.svg"
        good = svg.read_text(encoding="utf-8")
        svg.write_text(good.replace("assets/001-photo.png", "assets/002-nope.png"), encoding="utf-8")
        self.assertIn("骨架封面未通过检查", self.skeleton(ok=False).stderr)  # 只能登记通过检查的封面
        svg.write_text(good, encoding="utf-8")
        self.assertIn("--note", ws.logo("series", "skeleton", "pets", "--from", "brand", "001", "--note", " ",
                                         ok=False).stderr)
        self.skeleton()
        self.assertEqual(tomllib.loads((ws.projects / "_series" / "pets" / "series.toml").read_text(encoding="utf-8"))
                         ["covers"]["skeleton"], "brand/001-main")
        md = (ws.projects / "_series" / "pets" / "series.md").read_text(encoding="utf-8")
        self.assertIn("封面骨架：brand/001-main\n- **画幅**：16x9、3x1\n- **用户意见**：用户：以首张封面为骨架", md)
        self.assertIn("封面骨架：brand/001-main", ws.logo("series").stdout)
        self.commit_ok("[pets] skeleton")

    def test_members_must_choose(self):
        ws = self.ws
        self.assertIn("没有登记封面骨架", ws.logo("cover", "new", "food", "a", "--platforms", "x", "--from-skeleton",
                                           ok=False).stderr)
        self.skeleton()
        for slug in ("food", "brand"):  # 母品牌也是成员
            self.assertIn("请先问用户是否套用", ws.logo("cover", "new", slug, "a", "--platforms", "x", ok=False).stderr)
        self.assertNotEqual(ws.logo("cover", "new", "food", "a", "--platforms", "x", "--from-skeleton", "--no-skeleton",
                                    ok=False).returncode, 0)
        ws.logo("cover", "new", "food", "plain", "--platforms", "x", "--no-skeleton")
        plain = self.food / "covers" / "001-plain"
        self.assertNotIn("skeleton", (plain / "cover.toml").read_text(encoding="utf-8"))
        self.assertIn("- **封面骨架**：无", (plain / "cover.md").read_text(encoding="utf-8"))

    def test_derive_from_skeleton(self):
        ws = self.ws
        self.skeleton()
        out = ws.logo("cover", "new", "food", "spring", "--platforms", "x,weibo,og", "--from-skeleton").stdout
        self.assertIn("1.91x1.svg：骨架 brand/001-main 没有这个画幅，已按常规起稿", out)
        self.assertIn("已写入 food 的 [fonts] used", out)
        c = self.food / "covers" / "001-spring"
        derived, source = (c / "3x1.svg").read_text(encoding="utf-8"), (self.main / "3x1.svg").read_text(encoding="utf-8")
        logo_tag = re.compile(r'<g id="logo"[^>]*>')
        self.assertIn('data-release="r1"', logo_tag.search(derived).group(0))  # food 自己的 r1（提交时按 food 的发布核对指纹）
        logo_part = derived[logo_tag.search(derived).start():derived.index('id="content"')]
        self.assertIn('d="M10 90 50 10 90 90Z"', logo_part)  # food 的三角形主版，而不是母品牌的正方形
        self.assertNotIn('d="M10 10h80v80H10Z"', logo_part)
        self.assertEqual(re.search(r'transform="[^"]*"', logo_tag.search(derived).group(0)).group(0),
                         re.search(r'transform="[^"]*"', logo_tag.search(source).group(0)).group(0))  # 位置不变
        self.assertNotIn("<image", derived)  # 照片授权按封面登记，不沿用
        self.assertIn("图片区", derived)
        self.assertIn('<!-- outline: font=inter size=10 text="SALE" -->', derived)  # 转曲注释逐字保留
        g0, g1 = __import__("covers").group_span(derived, "guides")
        self.assertIn(">weibo<", derived[g0:g1])
        self.assertNotIn(">youtube<", derived[g0:g1])  # 参考线按本封面平台重画
        cfg = tomllib.loads((c / "cover.toml").read_text(encoding="utf-8"))["cover"]
        self.assertEqual((cfg["skeleton"], list(cfg["skeleton_sha"])), ("brand/001-main", ["3x1.svg"]))
        self.assertIn("- **封面骨架**：brand/001-main", (c / "cover.md").read_text(encoding="utf-8"))
        self.assertIn("inter", self.toml("food")["fonts"]["used"])
        self.assertIn("001-spring/3x1.svg: 关键内容仍是骨架原文（来自 brand/001-main）", ws.logo("check").stdout)
        (c / "3x1.svg").write_text(derived.replace('fill="#FFFFFF"/>', 'fill="#000000"/>', 1), encoding="utf-8")
        self.assertNotIn("骨架原文", ws.logo("check").stdout)
        fill_doc(c / "cover.md")
        self.commit_ok("[food] cover from skeleton")  # 派生封面完整通过提交检查
        self.release_master_again()  # 骨架项目换了新 Logo：版式没变，不算骨架修改
        ws.logo("cover", "sync-logo", "brand", "001")
        self.assertNotIn("所套用的骨架", ws.logo("check").stdout)
        skel = self.main / "3x1.svg"
        skel.write_text(re.sub(r'(id="logo"[^>]*transform="translate\()[^ ]*', r"\g<1>300", skel.read_text(encoding="utf-8"),
                               count=1), encoding="utf-8")  # 挪动 Logo 是版式修改
        self.assertIn("所套用的骨架 brand/001-main/3x1.svg 已修改", ws.logo("check").stdout)

    def test_dangling_skeleton(self):
        ws = self.ws
        self.skeleton()
        brand = ws.projects / "brand" / "project.toml"
        good = brand.read_text(encoding="utf-8")
        brand.write_text(good.split("\n[series]")[0] + "\n", encoding="utf-8")  # 骨架所属项目离开系列
        self.assertIn("封面骨架 brand/001-main 所属项目 brand 已不是系列成员", ws.logo("check", ok=False).stdout)
        brand.write_text(good, encoding="utf-8")
        toml = ws.projects / "_series" / "pets" / "series.toml"
        rec = toml.read_text(encoding="utf-8")
        toml.write_text(rec.replace('skeleton = "brand/001-main"', 'skeleton = "brand"'), encoding="utf-8")  # 手改坏的记录
        self.assertIn("封面骨架记录 'brand' 格式应为 项目/NNN-名称", ws.logo("check", ok=False).stdout)
        toml.write_text(rec, encoding="utf-8")
        import shutil
        shutil.rmtree(self.main)  # 骨架封面被删
        self.assertIn("系列 pets 登记的封面骨架 brand/001-main 不存在", ws.logo("check", ok=False).stdout)
        r = ws.logo("cover", "new", "food", "a", "--platforms", "x", "--from-skeleton", ok=False)
        self.assertIn("无法套用", r.stderr)
        self.assertFalse((self.food / "covers").exists() and any((self.food / "covers").iterdir()))

    def test_derived_cover_can_become_skeleton(self):
        ws = self.ws
        self.skeleton()
        ws.logo("cover", "new", "food", "spring", "--platforms", "x", "--from-skeleton")
        c = self.food / "covers" / "001-spring"
        fill_doc(c / "cover.md")
        ws.logo("series", "skeleton", "pets", "--from", "food", "001", "--note", "用户：改用 food 的封面作骨架")
        ws.logo("cover", "new", "brand", "again", "--platforms", "x", "--from-skeleton")
        text = (ws.projects / "brand" / "covers" / "002-again" / "3x1.svg").read_text(encoding="utf-8")
        self.assertEqual(text.count("data-skeleton="), 1)  # 只保留新指纹，设计稿仍是合法 XML
        self.assertIn("002-again/3x1.svg: 关键内容仍是骨架原文（来自 food/001-spring）", ws.logo("check").stdout)


@unittest.skipUnless(HAS_RENDER, "需要 resvg 与 magick")
class FamilyCoverTest(SeriesBase):
    """第二期第 3b 步：家族封面——系列名下同时展示多个成员的 Logo，逐个成员核对、提醒与同步。"""

    def setUp(self):
        super().setUp()
        self.released_family()
        self.fam = self.ws.projects / "_series" / "pets" / "covers" / "001-fam"

    def new_fam(self, *extra: str, ok: bool = True):
        return self.ws.logo("cover", "new", "series:pets", "fam", "--platforms", "x,youtube", *extra, ok=ok)

    def committed_fam(self) -> None:
        self.new_fam("--members", "food,brand")
        fill_doc(self.fam / "cover.md")
        self.commit_ok("[pets] family cover")
        tracked = set(self.ws.git("projects", "ls-files", "_series/pets/covers").stdout.split())
        self.assertEqual(tracked, {f"_series/pets/covers/001-fam/{n}" for n in ("cover.toml", "cover.md", "3x1.svg", "16x9.svg")})

    def test_new_rules(self):
        ws = self.ws
        self.assertIn("先问用户展示哪些品牌", self.new_fam(ok=False).stderr)
        self.assertIn("至少要两个成员", self.new_fam("--members", "food", ok=False).stderr)
        ws.logo("new", "solo")
        self.assertIn("不是系列 pets 的成员", self.new_fam("--members", "food,solo", ok=False).stderr)
        ws.logo("new", "drink", "--series", "pets", "--role", "sub")
        self.assertIn("成员 drink 还没有发布", self.new_fam("--members", "food,drink", ok=False).stderr)
        self.assertIn("不使用 --release", self.new_fam("--members", "food,brand", "--release", "r1", ok=False).stderr)
        self.assertIn("不使用 --release", self.new_fam("--members", "food,brand", "--from-skeleton", ok=False).stderr)
        self.assertIn("只用于家族封面", ws.logo("cover", "new", "food", "a", "--platforms", "x", "--members", "food,brand",
                                            ok=False).stderr)
        self.assertIn("系列不存在：nope", ws.logo("cover", "new", "series:nope", "a", "--platforms", "x", "--members",
                                             "food,brand", ok=False).stderr)
        self.assertFalse((ws.projects / "_series" / "pets" / "covers").exists())

    def test_starter_check_and_tamper(self):
        ws = self.ws
        self.committed_fam()
        svg = self.fam / "3x1.svg"
        root = ET.parse(svg).getroot()
        shown = {}
        for g in root.iter("{http://www.w3.org/2000/svg}g"):
            if (g.get("id") or "").startswith("logo-"):
                scale = float(re.search(r"scale\(([\d.]+)\)", g.get("transform")).group(1))
                shown[g.get("id")] = (g.get("data-project"), g.get("data-release"), scale * float(list(g)[0].get("height")))
        self.assertEqual({k: v[:2] for k, v in shown.items()}, {"logo-food": ("food", "r1"), "logo-brand": ("brand", "r1")})
        self.assertAlmostEqual(shown["logo-food"][2] / shown["logo-brand"][2], 1.25, places=2)  # 第一个成员为主，更大
        cfg = tomllib.loads((self.fam / "cover.toml").read_text(encoding="utf-8"))["cover"]
        self.assertEqual((cfg["members"], cfg["releases"]), (["food", "brand"], {"food": "r1", "brand": "r1"}))
        self.assertFalse([ln for ln in ws.logo("check").stdout.splitlines() if "001-fam" in ln])  # 起稿即干净
        good = svg.read_text(encoding="utf-8")
        brand_part = good[good.index('id="logo-brand"'):]
        tampered = good.replace(brand_part, brand_part.replace('d="M10 10h80v80H10Z"', 'd="M10 10h70v80H10Z"', 1))
        a0, a1 = __import__("covers").group_span(good, "logo-food")
        for text, msg in ((tampered, "Logo（brand）: Logo 与 r1/primary.svg"),
                          (good[:a0] + good[a1:], "成员 food 的 Logo 分组 <g id=\"logo-food\"> 应有 1 个，实有 0 个"),
                          (good.replace('data-project="brand"', 'data-project="food"'), "标注的项目 'food' 应为 brand")):
            with self.subTest(msg=msg):
                self.assertNotEqual(text, good)
                svg.write_text(text, encoding="utf-8")
                r = ws.commit("projects", "bad")
                self.assertNotEqual(r.returncode, 0)
                self.assertIn(msg, "\n".join(ws.blocked(r)))
                ws.git("projects", "reset", "-q", "--hard")

    def test_outdated_and_sync(self):
        ws = self.ws
        self.committed_fam()
        self.release_master_again()
        self.assertIn("家族封面使用的 Logo 不是成员的当前发布：brand 用 r1（当前 r2）", ws.logo("check").stdout)
        ws.logo("cover", "status", "series:pets", "001", "live", "--on", "x")
        self.assertIn("上线中的家族封面（x）仍在使用旧 Logo：brand 用 r1（当前 r2）", ws.logo("check").stdout)
        self.assertIn("须同时用 --member", ws.logo("cover", "sync-logo", "series:pets", "001", "--release", "r1",
                                                ok=False).stderr)
        self.assertIn("不是这张家族封面的成员", ws.logo("cover", "sync-logo", "series:pets", "001", "--member", "nope",
                                                ok=False).stderr)
        out = ws.logo("cover", "sync-logo", "series:pets", "001").stdout
        self.assertIn("3x1 brand：r1/primary → r2/primary", out)
        self.assertNotIn(" food：", out)  # food 已是当前发布，不动
        self.assertEqual(tomllib.loads((self.fam / "cover.toml").read_text(encoding="utf-8"))["cover"]["releases"],
                         {"food": "r1", "brand": "r2"})
        self.assertNotIn("家族封面", ws.logo("check").stdout)
        self.assertIn("无需同步", ws.logo("cover", "sync-logo", "series:pets", "001").stdout)
        ws.logo("cover", "sync-logo", "series:pets", "001", "--member", "brand", "--release", "r1")
        self.assertIn('id="logo-brand" data-project="brand" data-release="r1"', (self.fam / "3x1.svg").read_text(encoding="utf-8"))

    def test_assets_export_and_fonts(self):
        ws = self.ws
        self.committed_fam()
        photo = ws.tmp / "photo.png"
        subprocess.run(["magick", "-size", "200x100", "xc:#E76F51", str(photo)], check=True)
        ws.logo("cover", "asset", "series:pets", "001", str(photo), "--name", "photo", "--source", "自摄", "--license", "自有版权")
        fill_doc(self.fam / "assets" / "001-photo.md")
        self.commit_ok("[pets] family asset")
        (self.fam / "assets" / "001-photo.png").write_bytes(photo.read_bytes() + b"\0")
        r = ws.commit("projects", "replace")
        self.assertIn("已冻结的文件被修改", "\n".join(ws.blocked(r)))  # 家族封面素材同样登记后不可替换
        ws.git("projects", "reset", "-q", "--hard")
        ws.logo("cover", "export", "series:pets", "001", "x")
        dist = ws.projects / "_series" / "pets" / "dist" / "covers" / "001-fam"
        import json
        rec = json.loads((dist / "manifest.json").read_text(encoding="utf-8"))["files"]["x-1500x500.png"]
        self.assertEqual(rec["release"], {"food": "r1", "brand": "r1"})
        self.assertEqual(ws.git("projects", "status", "--porcelain").stdout.strip(), "")  # dist 不入库
        self.assertIn("预览：.cache/_series/pets/covers/001-fam/preview.png", ws.logo("cover", "preview", "series:pets", "001").stdout)
        svg = self.fam / "3x1.svg"
        good = svg.read_text(encoding="utf-8")
        svg.write_text(good.replace('<g id="content">', '<g id="content"><!-- outline: font=nofont size=1 -->'), encoding="utf-8")
        self.assertIn("转曲所用字体 nofont 未在 fonts.toml 登记", ws.logo("check", ok=False).stdout)
        svg.write_text(good.replace('<g id="content">', '<g id="content"><!-- outline: font=inter size=1 -->'), encoding="utf-8")
        self.assertNotIn("✗", ws.logo("check").stdout)  # 已登记字体即可，无须项目 [fonts] used

    def test_geometry_per_member_and_retarget(self):
        ws = self.ws
        self.committed_fam()
        svg = self.fam / "3x1.svg"
        text = svg.read_text(encoding="utf-8")
        text = re.sub(r'(id="logo-food"[^>]*transform=")[^"]*"', r'\1translate(40 320) scale(0.5)"', text, count=1)
        text = re.sub(r'(id="logo-brand"[^>]*transform="translate\([^)]*\) )scale\([^)]*\)', r"\1scale(0.03)", text, count=1)
        svg.write_text(text, encoding="utf-8")
        out = ws.logo("check").stdout
        self.assertIn("Logo（food）在 x 上会被遮挡", out)
        self.assertIn("Logo（brand） 在 x 手机显示", out)
        ws.git("projects", "checkout", "--", ".")
        out = ws.logo("cover", "retarget", "series:pets", "001", "--platforms", "x,youtube,og").stdout
        self.assertIn("1.91x1.svg：新起稿", out)
        new = (self.fam / "1.91x1.svg").read_text(encoding="utf-8")
        self.assertIn('id="logo-food"', new)
        self.assertIn('id="logo-brand"', new)
        self.assertIn("food:r1 brand:r1", ws.logo("cover", "list", "series:pets").stdout)
        self.assertNotIn("✗", ws.logo("check").stdout)


def styled(color: str) -> str:
    """同名渐变 id 与同名样式类的 Logo：嵌入同一张封面时若不隔离，会互相串色。"""
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><defs><linearGradient id="g">'
            f'<stop offset="0" stop-color="{color}"/><stop offset="1" stop-color="{color}"/></linearGradient></defs>'
            '<style>.s{fill:url(#g)}</style><path class="s" d="M10 10h80v80H10Z"/></svg>\n')


@unittest.skipUnless(HAS_RENDER, "需要 resvg 与 magick")
class FamilyCoverIsolationTest(SeriesBase):
    """家族封面中各成员 Logo 的 id、样式类互不干扰（母品牌绿色、子品牌灰色，导出后各自保持原色）。"""

    def test_same_ids_keep_their_own_colors(self):
        ws = self.ws
        brand = ws.new_project("brand")
        ws.new_version("brand", svg=styled(PRIMARY))
        self.commit_ok("[brand] A-v001")
        ws.logo("decision", "brand", "finalize", "--title", "定稿")
        fill_doc(next((brand / "decisions").glob("*.md")))
        ws.logo("release", "brand", "--from", "A-v001")
        self.series("pets", "independent")
        ws.logo("series", "add", "pets", "brand", "--role", "master")
        ws.logo("new", "food", "--series", "pets", "--role", "sub")
        food = ws.projects / "food"
        toml = food / "project.toml"
        toml.write_text(toml.read_text(encoding="utf-8").replace('primary = "#000000"', f'primary = "{PRIMARY}"', 1),
                        encoding="utf-8")
        fill_doc(food / "brief.md")
        ws.new_version("food", "A", "paw", svg=styled("#666666"))
        fill_doc(food / "directions" / "A-paw" / "direction.md")
        ws.logo("decision", "food", "finalize", "--title", "定稿")
        fill_doc(next((food / "decisions").glob("*.md")))
        ws.logo("release", "food", "--from", "A-v001")
        for p in (brand, food):
            r = p / "releases" / "r1"
            fill_doc(r / "release.md")
            with (r / "release.md").open("a", encoding="utf-8") as f:
                f.write("\n依据：decisions/001-finalize.md\n")
            fill_doc(r / "guide.md")
            t = p / "project.toml"  # 彩色 Logo 放在深色底上，便于取样
            t.write_text(t.read_text(encoding="utf-8").replace('icon_mode = "reversed"', 'icon_mode = "color"')
                         .replace('app_background = "primary"', 'app_background = "ink"'), encoding="utf-8")
        self.commit_ok("r1")
        ws.logo("cover", "new", "series:pets", "fam", "--platforms", "x", "--members", "brand,food")
        fam = ws.projects / "_series" / "pets" / "covers" / "001-fam"
        fill_doc(fam / "cover.md")
        self.commit_ok("[pets] family cover")
        svg = fam / "3x1.svg"
        text = svg.read_text(encoding="utf-8")
        root = ET.fromstring(text)
        ids = [el.get("id") for el in root.iter() if el.get("id")]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertIn('fill:url(#yx-logo-food-g)', text)
        self.assertNotIn("✗", ws.logo("check").stdout)

        ws.logo("cover", "export", "series:pets", "001", "x")
        png = next((ws.projects / "_series" / "pets" / "dist" / "covers" / "001-fam").glob("x-*.png"))
        width = float(root.get("viewBox").split()[2])
        k = int(subprocess.run(["magick", "identify", "-format", "%w", str(png)], capture_output=True, text=True,
                               check=True).stdout) / width
        for slug, color in (("brand", PRIMARY[1:]), ("food", "666666")):
            g = next(el for el in root.iter() if el.get("id") == f"logo-{slug}")
            x, y, scale = map(float, re.findall(r"[-\d.]+", g.get("transform")))
            cx, cy = (x + 50 * scale) * k, (y + 50 * scale) * k
            px = subprocess.run(["magick", str(png), "-format", f"%[hex:p{{{int(cx)},{int(cy)}}}]", "info:"],
                                capture_output=True, text=True, check=True).stdout.strip().upper()[:6]
            self.assertEqual(px, color, slug)

        # 旧版嵌入（id 未隔离）：check 报不一致，sync-logo 在发布未变时也能重新嵌入
        legacy = text.replace("yx-logo-food-", "").replace("yx-logo-brand-", "")
        legacy = re.sub(r' id="yx-logo-(?:food|brand)"', "", legacy)
        legacy = legacy.replace("#yx-logo-food .s", ".s").replace("#yx-logo-brand .s", ".s")
        svg.write_text(legacy, encoding="utf-8")
        self.assertIn("Logo 与 r1/primary.svg", ws.logo("check", ok=False).stdout)
        self.assertIn("已同步", ws.logo("cover", "sync-logo", "series:pets", "001").stdout)
        self.assertEqual(svg.read_text(encoding="utf-8"), text)
        self.assertIn("无需同步", ws.logo("cover", "sync-logo", "series:pets", "001").stdout)


if __name__ == "__main__":
    unittest.main()
