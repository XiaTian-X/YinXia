"""封面可继续修改，检索注记和固定引用须重新核对原件。"""
import hashlib
import json
import shutil
import subprocess
import unittest
from functools import partial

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
