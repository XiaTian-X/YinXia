"""真实入口、跨作品固定稿、画廊和品牌流程的隔离回归。"""
import json
from pathlib import Path
import re
import shutil
import subprocess
import unittest

from helpers import PRIMARY, TRIANGLE, Workspace, fill_doc
from test_workflow import prepare_release


class AssetCatalogTest(unittest.TestCase):
    def setUp(self):
        self.ws = Workspace()
        self.addCleanup(self.ws.cleanup)
        self.log = self.ws.projects / "_visual/links.jsonl"

    def assets(self, *args, ok=True):
        r = self.ws.logo("assets", *args, ok=ok)
        if not ok:
            self.assertNotEqual(r.returncode, 0)
            self.assertNotIn("Traceback", r.stderr)
        return r.stdout

    def query(self, *args):
        return json.loads(self.assets(*args, "--json"))

    def first(self):
        self.assets("init")
        self.svg = self.ws.write("inbox/sample.svg", TRIANGLE.format(c=PRIMARY))
        self.add = ("add", "rain", str(self.svg), "--origin", "绘制", "--rights", "仅样本")
        self.assets(*self.add, "--kind", "mark", "--shared", "--title", "小雨", "--aliases", "阵雨",
                    "--tags", "春天,雨滴")
        self.target = ("--work", "甲", "--episode", "EP01", "--cut", "a", "--frame", "9x16")
        self.link = ("link", "rain", "--version", "v001", *self.target)

    def test_brand_find_without_init_and_no_design_side_effects(self):
        self.ws.new_project()
        self.ws.new_version()
        before = self.ws.git("projects", "status", "--porcelain").stdout
        ignore = (self.ws.projects / ".gitignore").read_bytes()
        self.ws.write("projects/demo/dist/export/a.svg", TRIANGLE.format(c=PRIMARY))
        self.ws.write("inbox/b.svg", TRIANGLE.format(c=PRIMARY))
        found = self.query("find", "Ａ－ｖ００１", "--project", "demo")
        self.assertEqual(found["total"], 1)
        self.assertEqual(found["items"][0]["id"], "demo/logo")
        self.assertEqual(self.query("find", "--work", "demo")["total"], 0)
        self.assertEqual(self.query("show", "demo/logo", "--project", "demo")["total"], 1)
        self.assets("show", "demo/logo", "--project", "other", ok=False)
        self.assertEqual(len(found["items"][0]["files"]), 1)
        self.assets("link", "demo/logo", "--work", "甲", "--version", "A-v001", ok=False)
        self.assertEqual(before, self.ws.git("projects", "status", "--porcelain").stdout)
        self.assertEqual(ignore, (self.ws.projects / ".gitignore").read_bytes())
        self.assertFalse(self.log.parent.exists())
        self.assets("init")
        self.assets("describe", "demo/logo", "--work", "甲", "--tags", "山间")
        self.assets("link", "demo/logo", "--version", "A-v001", "--work", "甲")
        self.assertEqual(self.query("find", "--tag", "山间", "--work", "甲")["total"], 1)
        self.ws.write("projects/demo/project.toml", self.ws.read("projects/demo/project.toml").replace('"demo"', '"fake"'))
        self.assertEqual(self.query("find")["items"][0]["state"], "issue")
        self.assets("link", "demo/logo", "--version", "A-v001", "--work", "甲", ok=False)

    def test_frozen_reference_and_local_gallery(self):
        self.first()
        self.assets(*self.link, "--sha256", "0" * 64, ok=False)
        self.assets(*self.link)
        log = self.log.read_bytes()
        self.assets(*self.link)
        self.assertEqual(log, self.log.read_bytes())
        self.svg.write_text(TRIANGLE.format(c="#ABCD12"))
        self.assets(*self.add)
        self.assets("select", "rain", "v002", "--decision", "选第二稿")
        self.assets("link", "rain", "--version", "v002", "--work", "乙", "--episode", "EP02")
        q = ("阵雨", "--tag", "春天", "--work", "甲", "--episode", "EP01")
        self.assertEqual(self.query("find", *q, "--state", "selected")["total"], 0)
        self.assertEqual(self.query("find", "--work", "甲", "--episode", "EP02")["total"], 0)
        self.assertEqual(self.query("find", "--shared", "--form", "motion")["total"], 0)
        self.assertNotIn("已选定", self.assets("find", *q))
        result = self.query("gallery", *q)
        self.assertEqual(result["count"], 1)
        if shutil.which("resvg"):
            self.assertFalse(result["warnings"])
            self.assertTrue(any((Path(result["html"]).parent / "assets").glob("*.png")))
        self.assertIn("设计画廊", Path(result["html"]).read_text())
        md = Path(result["markdown"]).read_text()
        self.assertIn("v001", md)
        self.assertNotIn("已选定", md)
        self.assertNotIn("v002", md.split("## 待核对")[0])
        file = self.query("show", "rain")["items"][0]["files"][-1]
        self.assertEqual(file["sha256"], json.loads(log)["sha256"])
        self.assets("unlink", "_visual/rain", *self.target, "--file", file["path"], "--sha256", file["sha256"])
        self.assertEqual(self.query("find", *q)["total"], 0)
        self.assertEqual(self.query("find", "--work", "乙")["total"], 1)
        r = self.ws.commit("projects", "保留第二部的引用")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.log.unlink()
        self.assets(*self.link, ok=False)
        self.assertFalse(self.log.exists())

    def test_selected_tree_and_record_digest(self):
        self.first()
        self.assets(*self.link)
        record = self.log.parent / "rain/v001/record.json"
        original = record.read_bytes()
        row = json.loads(original)
        row["rights"] = "条件变更"
        record.write_text(json.dumps(row, ensure_ascii=False) + "\n")
        self.assertFalse(self.query("show", "rain")["items"][0]["links"][0]["valid"])
        self.ws.git("projects", "add", "-A")
        record.write_bytes(original)
        result = self.ws.commit("projects", "只暂存元数据的改动", add=False)
        self.assertIn("新增设计引用不符", result.stdout + result.stderr)
        self.assertNotEqual(result.returncode, 0)

    def test_retitle_only_matches_that_version(self):
        self.first()
        self.assets("select", "rain", "v001", "--decision", "选用第一稿")
        self.assets(*self.add, "--title", "新版中雨")
        self.assertEqual(self.query("find", "新版中雨", "--state", "selected")["total"], 0)
        self.assertEqual(self.query("find", "小雨", "--version", "v002")["total"], 0)
        for term, version in (("小雨", "v001"), ("新版中雨", "v002")):
            item = self.query("find", term)["items"][0]
            self.assertEqual(item["title"], term)
            self.assertEqual([f["version"] for f in item["files"] if f["matched"]], [version])

    def test_missing_pin_does_not_inherit_current_title_or_rights(self):
        self.first()
        self.assets(*self.link)
        old = json.loads(self.log.read_text())
        self.assets(*self.add[:-1], "可公开", "--title", "雨后放晴")
        self.assets("describe", "rain", "--summary", "新稿说明", "--tags", "新稿标签")
        source = self.ws.projects / old["path"]
        source.rename(self.ws.tmp / "saved.svg")
        scope = ("--work", "甲", "--episode", "EP01")
        issue = ("--state", "issue", *scope)
        self.assertEqual(self.query("find", "--linked", *scope)["total"], 0)
        hit, = self.query("find", *issue)["items"]
        self.assertTrue(hit["history_only"])
        self.assertEqual(hit["files"], [])
        self.assertEqual(hit["links"][0]["sha256"], old["sha256"])
        self.assertEqual(self.query("find", *issue, "--version", "v002")["total"], 0)
        gallery = self.query("gallery", *issue)
        for text in (self.assets("find", *issue), json.dumps(hit, ensure_ascii=False),
                     *(Path(gallery[k]).read_text() for k in ("json", "html", "markdown"))):
            self.assertIn(old["sha256"], text)
            self.assertNotRegex(text, "雨后放晴|可公开|新稿说明|新稿标签")
        # 在完整画廊里切换到待核卡也不能借用当前稿的信息。
        if shutil.which("node"):
            import asset_gallery
            page = Path(self.query("gallery")["html"]).read_text()
            payload = re.search('<script id="catalog" type="application/json">(.*?)</script>', page)[1]
            script = "const data = " + payload + ";\n" + asset_gallery._SEARCH + """
            const [row] = query({state:"issue",work:"甲",episode:"EP01"});
            console.log(JSON.stringify([row.title, row.item]));
            """
            result = subprocess.run(["node", "-"], input=script, capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn(old["sha256"], result.stdout)
            self.assertNotRegex(result.stdout, "雨后放晴|可公开|新稿说明|新稿标签")
        (self.ws.tmp / "saved.svg").rename(source)
        valid, = self.query("find", "--linked", *scope)["items"]
        self.assertEqual(valid["title"], "小雨")
        self.assertEqual(self.query("find", *issue)["total"], 0)

    def derived(self):
        ws = self.ws
        project = ws.new_project()
        ws.new_version()
        prepare_release(ws)
        self.assets("init")
        ws.logo("icon", "new", "demo", "rain", "--uses", "favicon")
        group = project / "icons/001-rain"
        fill_doc(group / "icon.md")
        ws.logo("icon", "version", "demo", "001")
        fill_doc(group / "v001/notes.md")
        return group

    def test_missing_optional_artwork_never_makes_a_version_unique(self):
        ws = self.ws
        group = self.derived()
        key = "demo/icons/001-rain"
        link = ("link", key, "--version", "v001", "--work", "正片")
        self.assets(*link, "--cut", "试排")
        ws.logo("icon", "select", "demo", "001", "v001", "--decision", "001")
        small = group / "v001/small.svg"
        small.write_text(TRIANGLE.format(c=PRIMARY))
        ws.git("projects", "add", str(group))
        self.assets(*link, ok=False)
        for stage in ("index", "head"):
            if stage == "head":
                ws.logo("index")
                result = ws.commit("projects", "固定两份原件")
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            saved = ws.tmp / "saved.svg"
            small.rename(saved)
            before = self.log.read_bytes()
            current, = self.query("show", key)["items"]
            self.assets(*link, ok=False)
            self.assertEqual(current["state"], "issue", stage)
            self.assertIn("small.svg", " ".join(current["warnings"]))
            self.assertFalse(current["links"][0]["valid"])
            self.assertEqual(before, self.log.read_bytes())
            saved.rename(small)
            self.assertTrue(self.query("show", key)["items"][0]["links"][0]["valid"])
        self.assets("link", key, "--work", "正片", "--file", key + "/v001/icon.svg")
        self.assets("link", key, "--work", "缩略图", "--file", key + "/v001/small.svg")
        main = group / "v001/icon.svg"
        main.rename(saved)
        self.assertEqual(self.query("find", "--work", "缩略图", "--linked")["total"], 0)
        saved.rename(main)
        self.assertEqual(self.query("find", "--work", "缩略图", "--linked")["total"], 1)
        ws.logo("icon", "version", "demo", "001")
        small.rename(saved)
        self.assets(*link, "--cut", "再试", ok=False)
        self.assets("link", key, "--work", "正片", "--cut", "再试", "--file", key + "/v001/icon.svg", ok=False)
        self.assets("link", key, "--work", "正片", "--version", "v002")
        self.assertEqual(self.query("find", "--kind", "icon", "--version", "v001", "--state", "issue")["total"], 1)
        self.assertEqual(self.query("find", "--kind", "icon", "--version", "v002", "--state", "draft")["total"], 1)

    def test_release_layout_loss_does_not_lock_another_version(self):
        ws = self.ws
        project = ws.new_project()
        ws.new_version()
        prepare_release(ws, extra={"icon.svg": TRIANGLE.format(c=PRIMARY)})
        self.assets("init")
        link = ("link", "demo/logo", "--work", "试排", "--version")
        self.assets(*link, "r1", ok=False)
        extra = project / "releases/r1/layouts/icon.svg"
        extra.rename(ws.tmp / "saved.svg")
        self.assets(*link, "r1", ok=False)
        self.assets(*link, "A-v001")
        issue, = self.query("find", "--state", "issue", "--version", "r1")["items"]
        self.assertIn("layouts/icon.svg", " ".join(issue["warnings"]))
        (ws.tmp / "saved.svg").rename(extra)
        self.assertEqual(self.query("find", "--state", "released")["total"], 1)
        self.assets("link", "demo/logo", "--work", "试排", "--file", "demo/releases/r1/layouts/icon.svg")

    def test_selected_derived_assets_require_their_decision(self):
        ws = self.ws
        icon = self.derived()
        ws.logo("motion", "new", "demo", "rain")
        motion = ws.projects / "demo/motions/001-rain"
        fill_doc(motion / "motion.md")
        ws.logo("motion", "version", "demo", "001")
        fill_doc(motion / "v001/notes.md")
        ws.logo("decision", "demo", "choice")
        decision = ws.projects / "demo/decisions/002-choice.md"
        fill_doc(decision)
        for kind in ("icon", "motion"):
            ws.logo(kind, "select", "demo", "001", "v001", "--decision", "002")
        ws.logo("index")
        result = ws.commit("projects", "选定图标和动效")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        # 标语也使用同样的选定记录。合成稿不依赖本机字体，尚未暂存。
        base = "projects/demo/taglines/001-rain"
        ws.write(base + "/tagline.toml", '[tagline]\n[state]\nrelease="r1"\nselected="v001"\n')
        ws.write(base + "/tagline.md", "- **标语登记于**: r1\n### 2026-12-10 选定 v001\n- **决策**：decisions/002-choice.md\n")
        ws.write(base + "/v001/notes.md", "- **标语登记于**: r1\n")
        tagline = ws.write(base + "/v001/tagline.svg", TRIANGLE.format(c=PRIMARY)).parent.parent
        selected = ("find", "--state", "selected", "--project", "demo")
        keys = {g.relative_to(ws.projects).as_posix() for g in (icon, motion, tagline)}
        self.assertTrue(keys <= {i["id"] for i in self.query(*selected)["items"]})
        saved = ws.tmp / "decision.md"
        decision.rename(saved)
        for item in self.query("find", "--project", "demo")["items"]:
            if item["id"] in keys:
                self.assets("link", item["id"], "--file", item["files"][0]["path"], "--work", "甲", ok=False)
                self.assertEqual(item["state"], "issue", item["id"])
                self.assertFalse(any(f["selected"] for f in item["files"]))
                self.assertIn("决策", " ".join(item["warnings"]))
        self.assertFalse(keys & {i["id"] for i in self.query(*selected)["items"]})
        self.assertFalse(self.log.exists())
        ws.logo("icon", "version", "demo", "001")
        self.assets("link", "demo/icons/001-rain", "--version", "v002", "--work", "试排")
        self.assets("link", "demo/icons/001-rain", "--version", "v001", "--work", "甲", ok=False)
        saved.rename(decision)
        self.assertTrue(keys <= {i["id"] for i in self.query(*selected)["items"]})
        self.assets("link", "demo/icons/001-rain", "--file", "demo/icons/001-rain/v001/icon.svg", "--work", "甲")
        dark = ws.write(base + "/v001/tagline.dark.svg", TRIANGLE.format(c=PRIMARY))
        ws.git("projects", "add", str(tagline))
        dark.rename(ws.tmp / "dark.svg")
        self.assets("link", "demo/taglines/001-rain", "--version", "v001", "--work", "甲", ok=False)
        self.assertIn("tagline.dark.svg", self.assets("find", "--state", "issue", "--kind", "tagline"))

    def test_blank_version_keeps_released_logo_searchable(self):
        self.ws.new_project()
        self.ws.new_version()
        self.ws.logo("release", "demo", "--from", "A-v001")
        self.ws.logo("version", "demo", "A", "--blank")
        self.assets("init")
        result = self.query("find", "--state", "released")
        self.assertIn("空白画布", " ".join(result["warnings"]))
        self.assertEqual(result["total"], 1)
        self.assets("link", "demo/logo", "--version", "r1", "--work", "甲")
        self.assertTrue(self.query("show", "demo/logo")["items"][0]["links"][0]["valid"])

    def test_series_short_names_and_visual_keys_do_not_change_object_type(self):
        from asset_links import _verify
        for key in ("icons", "directions", "releases", "latest", "motions", "taglines"):
            item = f"_series/{key}/covers/001-spring"
            row = dict(id=item, op="link", version="", uid="", path=f"{item}/9x16.svg",
                       sha256="0" * 64, dependencies={}, frame="", cut="", work="甲", episode="")
            _verify(row)
            with self.assertRaises(ValueError):
                _verify(dict(row, id="_series/" + key))
        self.first()
        self.assets("add", "latest", str(self.svg), "--shared", "--kind", "icon", "--title", "测试",
                    "--origin", "自绘", "--rights", "演示")
        self.assets("link", "latest", "--version", "v001", "--work", "甲")
        self.assertTrue(self.query("show", "latest")["items"][0]["links"][0]["valid"])

    def test_gap_in_staged_records(self):
        self.first()
        self.svg.write_text(TRIANGLE.format(c="#123456"))
        self.assets(*self.add)
        self.ws.git("projects", "add", ".gitignore", "_visual/rain/v002")
        r = self.ws.commit("projects", "错误跳号", add=False)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("稿号不连续", r.stdout + r.stderr)

    def test_unregistered_folder_and_single(self):
        self.ws.write("projects/_visual/links.jsonl", "不可解析")
        self.assertIn("跳过 _visual", self.assets("find"))
        self.assets("init", ok=False)
        repo = self.ws.tmp / "foreign"
        subprocess.run(["git", "init", "-q", str(repo)], check=True, env=self.ws.env)
        (repo / "_visual").mkdir()
        (repo / "repository.toml").write_text('[repository]\nkind="single"\n')
        result = self.ws.logo("repo", "add", "foreign", str(repo), ok=False)
        self.assertIn("_visual", result.stderr)
        self.assertFalse((repo / ".gitignore").exists())

    def test_owner_and_link_filters_never_mix_two_targets(self):
        self.first()
        self.assets(*self.link)
        self.assets("link", "rain", "--version", "v001", "--work", "乙", "--episode", "EP02",
                    "--frame", "16x9", "--cut", "终剪")
        args = ("--work", "甲", "--episode", "EP01")
        for extra in (("16x9", "终剪"), ("--frame", "16x9"), ("--cut", "终剪"), ("--episode", "EP02")):
            self.assertEqual(self.query("find", *args, *extra)["total"], 0)
        self.assertEqual(self.query("find", "甲", "EP02")["total"], 0)
        found = self.query("find", "雨滴", *args, "--frame", "9x16", "--cut", "a", "--linked")
        self.assertEqual(found["items"][0]["files"][0]["matched_links"], [0])
        self.assertNotIn("乙", self.assets("find", *args))
        for flag in ("--work", "--episode", "--frame", "--cut"):
            self.assets("find", flag, "", ok=False)

    def test_episode_pin_sorting_and_multiple_candidates(self):
        self.first()
        self.assets("add", "entry", str(self.svg), "--kind", "mark", "--title", "旧稿",
                    "--work", "甲", "--episode", "EP01", "--origin", "测试", "--rights", "本集")
        self.assets("link", "entry", "--version", "v001", *self.target)
        for title, color in (("选稿", "#882277"), ("新稿", "#113355")):
            self.svg.write_text(TRIANGLE.format(c=color))
            self.assets("add", "entry", str(self.svg), "--title", title, "--origin", "测试", "--rights", "本集")
        self.assets("select", "entry", "v002", "--decision", "本人已选")
        import os
        for n in range(1, 4):
            os.utime(self.log.parent / f"entry/v00{n}/source.svg", ns=(1700000000000000000 + n * 100000000,) * 2)
        args = ("--work", "甲", "--episode", "EP01")
        item = self.query("find", *args)["items"][0]
        self.assertEqual(item["title"], "旧稿")
        self.assertTrue(item["files"][0]["pinned"])
        self.assertIn("本集引用", self.assets("find", *args))
        self.assertNotIn("甲 甲", self.assets("find", *args))
        self.assertEqual(self.query("find", "--sort", "recent", *args)["items"][0]["title"], "新稿")
        self.assertEqual(self.query("find", "--linked", "--version", "v002", *args)["total"], 0)
        self.assertIn("多稿候选", self.assets("link", "entry", "--version", "v002", *self.target))
        data = self.query("find", "--linked", *self.target)["items"][0]
        self.assertEqual([r["candidates"] for r in data["links"]], [2, 2])
        self.assertEqual(sum(f["matched"] for f in data["files"]), 2)
        self.assertIn("多稿候选", self.assets("find", *args))
        gallery = self.query("gallery", *args)
        self.assertIn("多稿候选", Path(gallery["markdown"]).read_text())
        pin = data["links"][1]
        self.assets("unlink", pin["id"], *self.target, "--sha256", pin["sha256"], "--file", pin["path"])
        self.assertEqual(self.query("find", *args)["items"][0]["links"][0]["candidates"], 1)

    def test_invalid_cross_work_link_cannot_survive_a_merge(self):
        self.first()
        self.assets("add", "own", str(self.svg), "--work", "甲", "--episode", "EP01", "--title", "专用",
                    "--kind", "icon", "--origin", "绘制", "--rights", "本集")
        self.assets("link", "own", "--version", "v001", *self.target)
        good = json.loads(self.log.read_text())
        for changes in (dict(work="乙"), dict(episode="EP02")):
            self.ws.git("projects", "restore", "--staged", "--", ".")
            bad = dict(good, **changes)
            self.log.write_text(json.dumps(bad, ensure_ascii=False) + "\n")
            self.assertFalse(self.query("show", "own")["items"][0]["links"][0]["valid"])
            self.assertEqual(self.query("find", "--linked", "--work", bad["work"])["total"], 0)
            self.assertEqual(self.query("find", "--state", "issue")["total"], 1)
            self.ws.git("projects", "add", "-A")
            self.log.write_text(json.dumps(good, ensure_ascii=False) + "\n")
            result = self.ws.commit("projects", "误改引用", add=False)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("新增设计引用不符", result.stdout + result.stderr)

    def test_history_requires_new_source_even_after_unlink_or_redescription(self):
        self.first()
        self.assertEqual(self.ws.commit("projects", "首稿").returncode, 0)
        self.svg.write_text(TRIANGLE.format(c="#335577"))
        self.assets(*self.add)
        self.assets("link", "rain", "--version", "v002", *self.target)
        pin = json.loads(self.log.read_text())
        self.assets("unlink", pin["id"], *self.target, "--sha256", pin["sha256"], "--file", pin["path"])
        self.assets("describe", "rain", "--tags", "新版")
        self.assets("select", "rain", "v001", "--decision", "选第一稿")
        self.assets("describe", "rain", "--tags", "首版")
        self.ws.git("projects", "add", "_visual/links.jsonl")
        r = self.ws.commit("projects", "仅提交引用历史", add=False)
        self.assertNotEqual(r.returncode, 0)
        self.assertGreaterEqual((r.stdout+r.stderr).count("新增设计引用不符"), 2)
        r = self.ws.commit("projects", "完整提交")
        self.assertEqual(r.returncode, 0, r.stdout+r.stderr)

    def test_stop_read_remove_and_resume(self):
        self.first()
        self.assets(*self.link)
        pin = json.loads(self.log.read_text())
        self.assets("select", "rain", "v001", "--decision", "原先选择")
        self.assets("describe", "rain", "--state", "disabled")
        self.ws.git("projects", "add", ".gitignore", "_visual/links.jsonl", "_visual/rain/v001")
        self.assertNotEqual(self.ws.commit("projects", "漏掉停用前的选择", add=False).returncode, 0)
        r = self.ws.commit("projects", "先选后停")
        self.assertEqual(r.returncode, 0, r.stdout+r.stderr)
        self.assets("unlink", pin["id"], *self.target, "--file", pin["path"], "--sha256", pin["sha256"])
        self.svg.write_text(TRIANGLE.format(c="#115566"))
        self.assets(*self.add)
        for state in ("disabled", "archived"):
            self.assets("describe", "rain", "--state", state)
            self.assets("describe", "rain", "--tags", "保留")
            self.assertEqual(self.query("show", "rain")["items"][0]["state"], state)
            self.assets(*self.link, ok=False)
            self.assets("select", "rain", "v002", "--decision", "停用期间", ok=False)
        self.assets("describe", "rain", "--state", "active")
        self.assets("select", "rain", "v002", "--decision", "已恢复")
        self.assets(*self.link)
        self.assertEqual(self.ws.commit("projects", "恢复后选择").returncode, 0)

    def tag_on_branch(self, key):
        """保留补标签分支的新增行，另一分支从同一份记录继续。"""
        base = self.log.read_bytes()
        self.assets("describe", key, "--tags", "阵雨")
        tag = self.log.read_bytes()[len(base):]
        self.log.write_bytes(base)
        return tag

    def test_merged_tag_cannot_restore_a_disabled_design(self):
        self.first()
        self.assets("add", "sun", str(self.svg), "--shared", "--kind", "icon", "--title", "晴",
                    "--origin", "绘制", "--rights", "仅样本")
        self.assets("describe", "rain", "--state", "active")
        self.assertEqual(self.ws.commit("projects", "正常使用").returncode, 0)
        tag = self.tag_on_branch("rain")
        self.assets("describe", "rain", "--state", "disabled")
        self.assertEqual(self.ws.commit("projects", "停用").returncode, 0)
        self.log.write_bytes(self.log.read_bytes() + tag)
        self.assertEqual(self.query("show", "sun")["items"][0]["state"], "draft")
        self.assertEqual(self.query("show", "rain")["items"][0]["state"], "issue")
        self.assets(*self.link, ok=False)
        self.assets("select", "rain", "v001", "--decision", "误用旧状态", ok=False)
        self.assertNotEqual(self.ws.commit("projects", "合入旧标签").returncode, 0)

    def test_merged_tag_cannot_restore_a_previous_owner(self):
        self.ws.new_project()
        self.ws.new_version()
        self.assets("init")
        self.assets("describe", "demo/logo", "--work", "甲")
        self.assertEqual(self.ws.commit("projects", "原归属").returncode, 0)
        tag = self.tag_on_branch("demo/logo")
        self.assets("describe", "demo/logo", "--work", "乙")
        self.log.write_bytes(self.log.read_bytes() + tag)
        self.assets("link", "demo/logo", "--version", "A-v001", "--work", "甲", ok=False)
        self.assertNotEqual(self.ws.commit("projects", "误合并旧归属").returncode, 0)

    def test_legacy_description_is_only_trusted_as_committed_history(self):
        from unittest.mock import patch
        from helpers import logo
        import asset_links

        self.first()
        item = self.query("show", "rain")["items"][0]
        self.assets("describe", "rain", "--state", "active", "--tags", "旧标签")
        current = json.loads(self.log.read_bytes())
        current.pop("previous", None)
        legacy = (json.dumps(current, ensure_ascii=False) + "\n").encode()
        self.log.write_bytes(legacy)
        # 同样的旧格式，已提交时保留原意，新加时不能剥掉前序依据冒充历史。
        with (patch.object(logo, "PROJECTS", self.ws.projects),
              patch.object(logo, "head_bytes", return_value=legacy),
              patch.object(logo, "staged_bytes", return_value=legacy)):
            asset_links.enrich([item], [], None)
        self.assertIn("旧标签", item["tags"])
        self.assertEqual(item["state"], "draft")
        self.assets(*self.link, ok=False)
        self.assets("select", "rain", "v001", "--decision", "伪旧行", ok=False)
        self.assertNotEqual(self.ws.commit("projects", "新增无前序的旧格式").returncode, 0)

    @unittest.skipUnless(shutil.which("resvg"), "需要 resvg")
    def test_merged_link_respects_native_cover_archive_and_index(self):
        from test_workflow import prepare_release

        ws = self.ws
        ws.new_project()
        ws.new_version()
        prepare_release(ws)
        key = "demo/covers/001-spring"
        link = ("link", key, "--file", key + "/9x16.svg", "--work", "甲", "--cut")
        status = ("cover", "status", "demo", "001")
        ws.logo("cover", "new", "demo", "spring", "--platforms", "douyin")
        fill_doc(ws.projects / key / "cover.md")
        ws.logo("index")
        self.assets("init")
        self.assets(*link, "a")
        self.assertEqual(ws.commit("projects", "封面及原有引用").returncode, 0)
        original = self.log.read_bytes()
        self.assets(*link, "b")
        merged = self.log.read_bytes()
        ws.logo(*status, "archived")
        ws.git("projects", "add", "-A")
        ws.logo(*status, "draft")
        self.assertNotEqual(ws.commit("projects", "暂存的是归档封面", add=False).returncode, 0)

        self.log.write_bytes(original)
        ws.logo(*status, "archived")
        self.assertEqual(ws.commit("projects", "仅归档").returncode, 0)
        self.log.write_bytes(merged)
        item = self.query("show", key)["items"][0]
        self.assertEqual({r["cut"]: r["valid"] for r in item["links"]}, {"a": True, "b": False})
        self.assertNotEqual(ws.commit("projects", "合入归档前另一分支的新增引用").returncode, 0)
        ws.git("projects", "restore", "--staged", "--worktree", "_visual/links.jsonl")
        old = json.loads(original)
        self.assets("unlink", key, "--work", "甲", "--cut", "a", "--file", old["path"], "--sha256", old["sha256"])
        self.assertEqual(ws.commit("projects", "归档后解除旧引用").returncode, 0)
        ws.logo(*status, "draft")
        self.assets(*link, "b")
        self.assertEqual(ws.commit("projects", "封面恢复后重新引用").returncode, 0)

    def test_archive_requires_the_selection_prefix(self):
        self.first()
        self.assertEqual(self.ws.commit("projects", "首稿").returncode, 0)
        self.assets("select", "rain", "v001", "--decision", "原选择")
        self.assets("describe", "rain", "--state", "archived")
        self.ws.git("projects", "add", "_visual/links.jsonl")
        self.assertNotEqual(self.ws.commit("projects", "漏掉归档前的选择", add=False).returncode, 0)
        self.assertEqual(self.ws.commit("projects", "连同选择一起归档").returncode, 0)

    @unittest.skipUnless(shutil.which("resvg"), "需要 resvg")
    def test_automatic_merge_checks_visual_changes_and_keeps_native_archive(self):
        from test_workflow import prepare_release

        ws = self.ws
        ws.new_project()
        ws.new_version()
        prepare_release(ws)
        ws.logo("cover", "new", "demo", "spring", "--platforms", "douyin")
        key = "demo/covers/001-spring"
        fill_doc(ws.projects / key / "cover.md")
        ws.logo("index")
        self.assets("init")
        self.assertEqual(ws.commit("projects", "封面").returncode, 0)
        ws.git("projects", "switch", "-c", "trial")
        self.assets("link", key, "--file", key + "/9x16.svg", "--work", "试排")
        self.assertEqual(ws.commit("projects", "另一分支引用").returncode, 0)
        ws.git("projects", "switch", "main")
        status = ("cover", "status", "demo", "001")
        ws.logo(*status, "archived")
        self.assertEqual(ws.commit("projects", "归档").returncode, 0)
        head = ws.git("projects", "rev-parse", "HEAD").stdout
        merge = ("projects", "merge", "--no-ff", "--no-edit", "trial")
        r = ws.git(*merge, ok=False)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("归档", r.stdout + r.stderr)
        self.assertEqual(ws.git("projects", "rev-parse", "HEAD").stdout, head)
        ws.git("projects", "merge", "--abort")
        ws.logo(*status, "draft")
        self.assertEqual(ws.commit("projects", "经确认恢复").returncode, 0)
        checked = ws.git(*merge)
        self.assertIn("检查通过", checked.stdout + checked.stderr)
        self.assertEqual(self.query("find", "--linked", "--work", "试排")["total"], 1)

    def test_diverged_records_are_restored_in_the_merge_commit(self):
        """按 README 的步骤合并。当前分支的记录保持原样，另一边仍有效的内容用命令补回，之后没有历史提醒。"""
        self.first()
        ws, path = self.ws, "_visual/links.jsonl"
        self.assertEqual(ws.commit("projects", "首稿").returncode, 0)
        other = ("link", "rain", "--version", "v001", "--work", "乙")
        ws.git("projects", "switch", "-c", "trial")
        self.assets(*other)
        self.assertEqual(ws.commit("projects", "另一分支引用").returncode, 0)
        ws.git("projects", "switch", "main")
        self.assets(*self.link)
        self.assertEqual(ws.commit("projects", "当前分支引用").returncode, 0)
        self.assertIn("CONFLICT", ws.git("projects", "merge", "trial", ok=False).stdout)
        self.assertEqual(json.loads(ws.git("projects", "show", f"MERGE_HEAD:{path}").stdout)["work"], "乙")
        ws.git("projects", "checkout", "HEAD", "--", path)
        self.assets(*other)
        self.assertEqual(ws.commit("projects", "合并").returncode, 0)
        self.assertEqual(len(ws.git("projects", "show", "-s", "--format=%P").stdout.split()), 2)
        self.assertNotIn("违反不可变规则", ws.logo("check").stdout)
        for work in ("甲", "乙"):
            self.assertEqual(self.query("find", "--linked", "--work", work)["total"], 1)

    def test_ordinary_brand_merge_does_not_start_visual_checks(self):
        ws = self.ws
        ws.git("projects", "switch", "-c", "other")
        ws.new_project()
        ws.git("projects", "switch", "main")
        merged = ws.git("projects", "merge", "--no-ff", "--no-edit", "other")
        self.assertNotIn("检查通过", merged.stdout + merged.stderr)
        self.assertFalse((ws.projects / "_visual").exists())

    def test_empty_archive_prefix_excludes_merged_choice_but_allows_new_choice(self):
        self.first()
        self.assets("select", "rain", "v001", "--decision", "另一分支的选择")
        selections = self.log.parent / "rain/selections.jsonl"
        old = selections.read_bytes()
        selections.unlink()
        self.assets("describe", "rain", "--state", "archived")
        selections.write_bytes(old)
        self.assertEqual(self.query("show", "rain")["items"][0]["state"], "issue")
        self.assertNotEqual(self.ws.commit("projects", "合入另一分支的选择").returncode, 0)
        self.ws.git("projects", "restore", "--staged", "_visual/rain/selections.jsonl")
        selections.unlink()
        self.assets("describe", "rain", "--state", "active")
        self.assets("select", "rain", "v001", "--decision", "恢复后新选")
        self.assertEqual(self.ws.commit("projects", "归档再恢复后选择").returncode, 0)

    def test_injected_link_in_inactive_period_and_stale_selection(self):
        self.first()
        self.assets("describe", "rain", "--state", "disabled")
        self.assertEqual(self.ws.commit("projects", "已停用").returncode, 0)
        self.assets("describe", "rain", "--state", "active")
        self.assets(*self.link)
        self.assets("select", "rain", "v001", "--decision", "恢复后选择")
        first, resume, link = self.log.read_bytes().splitlines(keepends=True)
        self.log.write_bytes(first + link + resume)
        self.assertFalse(self.query("show", "rain")["items"][0]["links"][0]["valid"])
        r = self.ws.commit("projects", "引用误放在恢复前")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("已停用", r.stdout+r.stderr)
        self.log.write_bytes(first)
        r = self.ws.commit("projects", "遗漏恢复")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("新选稿", r.stdout+r.stderr)

    def test_covers_slug_does_not_mask_a_concept(self):
        self.ws.new_project("covers")
        self.assets("init")
        src = self.ws.tmp / "photo.png"
        if not shutil.which("magick"):
            self.skipTest("需要 ImageMagick")
        subprocess.run(["magick", "-size", "16x16", "xc:red", str(src)], check=True, env=self.ws.env)
        self.ws.logo("concept", "covers", str(src), "--name", "photo", "--prompt", "概念")
        self.assets("describe", "covers/concepts/001-photo", "--tags", "红色")
        self.assertEqual(self.query("find", "--tag", "红色")["total"], 1)
        self.assets("link", "covers/concepts/001-photo", "--work", "乙",
                    "--file", "covers/concepts/001-photo.png", ok=False)

    def test_brand_scope_changes_apply_only_to_new_references(self):
        self.ws.new_project()
        self.ws.new_version()
        self.assets("init")
        self.assets("link", "demo/logo", "--work", "甲", "--version", "A-v001")
        self.assets("describe", "demo/logo", "--work", "乙", "--episode", "EP01")
        self.assertEqual(self.query("find", "--linked", "--work", "甲")["total"], 1)
        self.assets("link", "demo/logo", "--work", "甲", "--version", "A-v001", ok=False)
        self.assets("link", "demo/logo", "--work", "乙", "--episode", "EP01", "--version", "A-v001")

    def test_same_index_in_another_branch_cannot_supply_a_new_decision(self):
        self.first()
        self.assets("describe", "rain", "--tags", "春季")
        self.assets("describe", "rain", "--tags", "夏季")
        self.assets("select", "rain", "v001", "--decision", "标签分支的选择")
        path = self.log.parent / "rain/selections.jsonl"
        choice = path.read_bytes()
        self.assertEqual(json.loads(choice)["description_index"], 2)
        path.unlink()
        self.log.unlink()
        self.assets("describe", "rain", "--state", "disabled")
        self.assets("describe", "rain", "--state", "active")
        self.assertEqual(self.ws.commit("projects", "另一分支已停用后恢复").returncode, 0)
        path.write_bytes(choice)
        item = self.query("show", "rain")["items"][0]
        self.assertEqual(item["state"], "issue")
        self.assertFalse(item["files"][0]["selected"])
        self.assets(*self.link, ok=False)
        result = self.ws.commit("projects", "同序号的另一条历史")
        self.assertIn("新选稿", result.stdout + result.stderr)
        self.assertNotEqual(result.returncode, 0)

    def test_merged_selection_during_suspension_is_not_current(self):
        self.first()
        self.assets("describe", "rain", "--state", "archived")
        self.assets("describe", "rain", "--state", "active")
        self.assets("select", "rain", "v001", "--decision", "已恢复")
        log = self.log.parent / "rain/selections.jsonl"
        event = json.loads(log.read_bytes())
        log.write_text(json.dumps(dict(event, description_index=1)) + "\n")
        item = self.query("show", "rain")["items"][0]
        self.assertEqual(item["state"], "issue")
        self.assertFalse(item["files"][0]["selected"])
        self.assets(*self.link, ok=False)
        self.assets("select", "rain", "v001", "--decision", "新决定", ok=False)
        self.assertNotEqual(self.ws.commit("projects", "停用时的决定").returncode, 0)

    def test_descriptive_change_can_be_committed_before_selection(self):
        self.first()
        self.assertEqual(self.ws.commit("projects", "首稿").returncode, 0)
        self.assets("select", "rain", "v001", "--decision", "已选择")
        self.assets("describe", "rain", "--tags", "雨天")
        self.ws.git("projects", "add", "_visual/links.jsonl")
        self.assertEqual(self.ws.commit("projects", "先保存标签", add=False).returncode, 0)
        self.assertEqual(self.query("show", "rain")["items"][0]["state"], "selected")
        self.assertEqual(self.ws.commit("projects", "另存选择").returncode, 0)
