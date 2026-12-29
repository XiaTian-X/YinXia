"""封面可继续修改，检索注记和固定引用须重新核对原件。"""
import hashlib
import json
import shutil
import subprocess
import unittest
from functools import partial
from pathlib import Path

from helpers import TRIANGLE, Workspace, fill_doc


class CoverPinTest(unittest.TestCase):
    key = "demo/covers/001-spring"
    path = key + "/9x16.svg"
    owner = ("--work", "原作", "--episode", "EP01")

    def setUp(self):
        ws = self.ws = Workspace(setup=False)
        self.addCleanup(ws.cleanup)
        ws.logo("repo", "new", "studio", "--kind", "workspace")
        self.cmd = partial(ws.logo, "--repo", "studio")
        self.cmd("assets", "init")
        self.cmd("new", "demo")
        repo = ws.root / "repositories/studio"
        fill_doc(repo / "demo/brief.md")
        self.cmd("direction", "demo", "A", "leaf")
        self.cmd("version", "demo", "A")
        (repo / "demo/directions/A-leaf/v001/logo.svg").write_text(TRIANGLE.format(c="#000000"))
        self.cmd("release", "demo", "--from", "A-v001")
        self.cmd("cover", "new", "demo", "spring", "--platforms", "douyin")
        self.svg = repo / self.path
        self.link = partial(self.cmd, "assets", "link", self.key, "--file", self.path)

    def show(self):
        return json.loads(self.cmd("assets", "show", self.key, "--json").stdout)["items"][0]

    def test_stale_description_cannot_lift_restrictions(self):
        describe = partial(self.cmd, "assets", "describe", self.key)
        describe(*self.owner, "--state", "disabled")
        self.svg.write_bytes(self.svg.read_bytes() + b"\n")
        self.assertEqual(self.show()["state"], "issue")
        other = ("--work", "另一部", "--episode", "EP02")
        self.assertNotEqual(self.link(*other, ok=False).returncode, 0)
        self.assertFalse(self.show()["links"])

        describe(*self.owner, "--state", "disabled")
        self.assertEqual(self.show()["state"], "disabled")
        self.assertNotEqual(self.link(*self.owner, ok=False).returncode, 0)
        describe("--state", "active")
        self.assertNotEqual(self.link(*other, ok=False).returncode, 0)
        self.link(*self.owner)
        self.assertTrue(self.show()["links"][0]["valid"])

    @unittest.skipUnless(shutil.which("magick"), "需要 ImageMagick")
    def test_link_requires_same_background_even_if_svg_is_identical(self):
        src = self.ws.tmp / "bg.png"
        subprocess.run(["magick", "-size", "8x8", "xc:red", str(src)], check=True, env=self.ws.env)
        self.cmd("cover", "asset", "demo", "001", str(src), "--name", "bg", "--source", "测试", "--license", "测试")
        bg = self.svg.parent / "assets/001-bg.png"
        self.svg.write_text(self.svg.read_text().replace('<g id="content">',
                            '<image href="assets/001-bg.png" width="8" height="8"/><g id="content">'))
        self.link(*self.owner)
        old = self.show()["links"][0]
        self.assertTrue(old["valid"])
        # 模拟从另一份副本还原了底图与相符的登记。SVG 和旧引用均未改，只有底图的摘要不同。
        subprocess.run(["magick", "-size", "8x8", "xc:blue", str(bg)], check=True, env=self.ws.env)
        record = bg.with_suffix(".md")
        record.write_text(record.read_text().replace(old["dependencies"]["assets/001-bg.png"],
                                                     hashlib.sha256(bg.read_bytes()).hexdigest()))
        current = self.show()
        self.assertEqual(current["files"][0]["sha256"], old["sha256"])
        self.assertFalse(current["links"][0]["valid"])
        self.assertTrue(current["link_issue"])
        issues = json.loads(self.cmd("assets", "find", "--state", "issue", "--json").stdout)
        self.assertIn(self.key, {item["id"] for item in issues["items"]})
        result = self.cmd("assets", "find", *self.owner, "--json")
        self.assertEqual(json.loads(result.stdout)["total"], 0)

    def test_original_issue_and_current_link_never_borrow_each_others_target(self):
        old = (*self.owner, "--frame", "竖版", "--cut", "初剪")
        other = ("--work", "另一部", "--episode", "EP02", "--frame", "横版", "--cut", "终剪")
        self.link(*old)
        digest = hashlib.sha256(self.svg.read_bytes()).hexdigest()
        self.svg.write_bytes(self.svg.read_bytes() + b"\n")
        self.link(*other)
        self.link("--work", "原作", "--episode", "EP03", "--frame", "横版")
        issue = ("--state", "issue")

        def find(*args):
            return json.loads(self.cmd("assets", "find", *args, "--json").stdout)

        result = find(*issue, *old)
        item, = result["items"]
        self.assertEqual(item["files"], [])
        self.assertTrue(item["history_only"])
        self.assertEqual(item["matched_issues"], [0])
        self.assertEqual([link["sha256"] for link in item["links"]], [digest])
        self.assertEqual([link["episode"] for link in result["unresolved"]], ["EP01"])
        self.assertEqual(find(*issue, *old, "--linked")["total"], 0)
        self.assertEqual(find(*issue, *other)["total"], 0)
        self.assertEqual(find(*issue, *other)["unresolved"], [])
        self.assertEqual(find(*issue, *self.owner, "--cut", "终剪")["total"], 0)
        self.assertEqual(find(*issue, "--work", "原作", "--episode", "EP03")["total"], 0)
        self.assertEqual(find("--linked", *other)["total"], 1)
        self.assertEqual(find(*old)["total"], 0)
        result = self.cmd("assets", "find", *issue, *old).stdout
        for part in ("画幅 竖版", "剪辑版 初剪", digest, self.path):
            self.assertIn(part, result)
        self.assertNotIn("本集引用", result)
        gallery = json.loads(self.cmd("assets", "gallery", *issue, *old, "--json").stdout)
        for key in ("markdown", "html", "json"):
            text = Path(gallery[key]).read_text()
            self.assertIn(digest, text)
            self.assertNotIn("EP02", text)
        self.assertFalse(list((Path(gallery["html"]).parent / "assets").iterdir()))
        # 整个对象缺失也能从原目标找回引用凭据。
        shutil.rmtree(self.svg.parent)
        self.assertEqual(find(*issue, *old)["items"][0]["links"][0]["sha256"], digest)
        self.assertEqual(find(*issue, *other)["items"][0]["links"][0]["episode"], "EP02")
        self.assertEqual(find(*issue, *old, "--project", "demo")["total"], 1)
        self.assertEqual(find(*issue, *old, "--project", "other")["total"], 0)
        self.assertEqual(find(*old, "--linked")["total"], 0)

    def test_frame_keeps_both_light_and_dark_and_no_other_ratio(self):
        self.cmd("cover", "new", "demo", "home", "--platforms", "readme,readme-narrow",
                 "--dark-background", "primary")
        for ratio in ("readme", "readme-narrow"):
            for suffix in ("", " · 深色"):
                args = ("assets", "find", "--kind", "cover", "--frame", ratio + suffix)
                item, = json.loads(self.cmd(*args, "--json").stdout)["items"]
                hits = [f for f in item["files"] if f["matched"]]
                self.assertEqual(len(hits), 1 if suffix else 2)
                self.assertEqual({f["frame"] for f in hits}, {ratio})
                self.assertTrue(all(f["untracked"] for f in hits))
                self.assertIn("仅本地", self.cmd(*args).stdout)
        self.cmd("assets", "describe", item["id"], *self.owner)
        path = next(f["path"] for f in item["files"] if f["frame"] == "readme-narrow" and ".dark." in f["path"])
        for field in ("--frame", "--cut"):
            self.cmd("assets", "link", item["id"], "--file", path, *self.owner, field, "横版")
        broad = self.cmd("assets", "find", "原作", "EP01").stdout
        for hint in ("另有固定稿", "--work", "--episode", "--linked", "画幅 横版", "剪辑版 横版"):
            self.assertIn(hint, broad)
        exact = self.cmd("assets", "find", *self.owner, "--linked", "--frame", "横版").stdout
        self.assertIn(path, exact)
        self.assertNotIn("剪辑版 横版", exact)
        self.assertNotIn("另有固定稿", exact)
