"""只在临时工作区验证 index 的预览、来源核对、联动写入与回滚。"""
import re
import unittest

from helpers import Workspace


class IndexGuardTest(unittest.TestCase):
    def setUp(self):
        self.ws = Workspace()
        self.addCleanup(self.ws.cleanup)
        self.board = self.ws.projects / "PROJECTS.md"
        self.home = self.ws.projects / "README.md"
        self.meta = self.ws.projects / "repository.toml"
        self.cache = self.ws.root / ".cache" / "index-outputs.json"
        self.meta.write_text('[repository]\nkind="workspace"\n[readme]\ntitle="示例"\n')
        self.ws.logo("index")

    def snapshot(self):
        return {p: (p.read_bytes(), p.stat().st_mtime_ns, p.stat().st_ino) if p.exists() else None
                for p in (self.home, self.board, self.cache)}

    def preview(self):
        before = self.snapshot()
        text = self.ws.logo("index", "--preview").stdout
        self.assertEqual(before, self.snapshot())
        self.assertIn("PROJECTS.md", text)
        self.assertIn("README.md", text)
        return re.search(r"预览摘要：([0-9a-f]{64})", text)[1]

    def test_skip_unchanged_and_refresh_generated_without_commit(self):
        before = self.snapshot()
        self.preview()
        self.ws.logo("index")
        self.assertEqual(self.snapshot(), before)
        for title in ("二", "三"):
            self.meta.write_text(self.meta.read_text() + f'# {title}\n')
            self.meta.write_text(re.sub('title=".*"', f'title="{title}"', self.meta.read_text()))
            self.ws.logo("index")
            self.assertIn(f"# {title}", self.home.read_text())
            self.assertEqual(self.snapshot()[self.board], before[self.board])

    def test_foreign_block_prevents_both_writes_and_stale_confirmations(self):
        self.ws.logo("new", "newbrand")
        self.home.write_bytes(self.home.read_bytes() + b"<!-- external -->\r\nother\r\n")
        before = self.snapshot()
        err = self.ws.logo("index", ok=False).stderr
        self.assertIn("README.md", err)
        self.assertIn("--preview", err)
        self.assertEqual(before, self.snapshot())
        token = self.preview()
        self.meta.write_text(self.meta.read_text() + "# New input with the same rendering\n")
        self.assertIn("失效", self.ws.logo("index", "--confirm", token, ok=False).stderr)
        self.assertEqual(before, self.snapshot())
        token = self.preview()
        self.board.write_text("另一工具的看板\n")
        before = self.snapshot()
        self.assertIn("失效", self.ws.logo("index", "--confirm", token, ok=False).stderr)
        self.assertEqual(before, self.snapshot())
        self.ws.logo("index", "--confirm", self.preview())
        self.assertIn("newbrand", self.board.read_text())
        self.assertIn("newbrand", self.home.read_text())
        self.assertNotIn("external", self.home.read_text())

    def test_lost_output_requires_approval_even_during_setup(self):
        self.board.unlink()
        self.assertIn("缺失", self.ws.logo("setup", ok=False).stderr)
        self.home.unlink()  # 首次生成尚未暂存的首页也应保护
        before = self.snapshot()
        self.assertIn("缺失", self.ws.logo("index", ok=False).stderr)
        self.assertEqual(self.snapshot(), before)
        self.ws.logo("index", "--confirm", self.preview())
        self.assertTrue(self.board.exists() and self.home.exists())
        self.home.write_text("外来首页")
        self.meta.write_text('[repository]\nkind="workspace"\n')
        self.assertIn("保留原文件", self.ws.logo("index").stdout)
        self.assertEqual(self.home.read_text(), "外来首页")
        self.meta.write_text('[repository]\nkind="workspace"\n[readme]\ntitle="其他"\n')
        self.assertIn("README.md", self.ws.logo("index", ok=False).stderr)

    def test_lost_cache_and_cross_repository_confirmation(self):
        ws = self.ws
        ws.logo("repo", "new", "other", "--kind", "workspace")
        other = ws.root / "repositories/other"
        (other / "repository.toml").write_bytes(self.meta.read_bytes())
        for f in (self.home, other / "README.md"):
            f.write_text("# 外来文档\n<!-- 由 ./logo index 自动生成，请勿手改 -->\n")
        token = self.preview()
        self.assertIn("失效", ws.logo("--repo", "other", "index", "--confirm", token, ok=False).stderr)
        self.assertEqual(self.home.read_bytes(), (other / "README.md").read_bytes())
        ws.logo("index", "--confirm", token)
        self.assertEqual(ws.commit("projects", "generated").returncode, 0)
        self.cache.unlink()
        self.meta.write_text(self.meta.read_text().replace("示例", "新标题"))
        self.assertIn("README.md", ws.logo("index", ok=False).stderr)
        self.meta.write_text(self.meta.read_text().replace("新标题", "示例"))
        ws.logo("index")  # 与预览完全一致时可重新核实来源
        self.meta.write_text(self.meta.read_text().replace("示例", "新标题"))
        ws.logo("index")
        self.assertIn("新标题", self.home.read_text())

    def test_reboot_keeps_trust_but_replaced_repository_does_not(self):
        """重启后磁盘设备号会变，路径与 .git 的 inode 不变：仍能核实上次生成结果；换成另一个仓库则不能。"""
        import json
        cache = json.loads(self.cache.read_text())
        path, *_, ino = cache["repository"]
        retitle = lambda t: self.meta.write_text(re.sub('title=".*"', f'title="{t}"', self.meta.read_text()))  # noqa: E731
        # 旧版缓存记有设备号：只改设备号，模拟重启后重新挂载
        self.cache.write_text(json.dumps({**cache, "repository": [path, 987654321, ino]}))
        retitle("重启后")
        self.ws.logo("index")
        self.assertIn("# 重启后", self.home.read_text())
        self.assertNotIn(987654321, json.loads(self.cache.read_text())["repository"])  # 不再记录设备号
        # 同一路径换了仓库（.git 的 inode 不同）：不能沿用缓存，未提交的生成结果须确认
        cache = json.loads(self.cache.read_text())
        self.cache.write_text(json.dumps({**cache, "repository": [path, ino + 1]}))
        retitle("换仓后")
        self.assertIn("无法核实上次生成结果", self.ws.logo("index", ok=False).stderr)
        self.assertIn("# 重启后", self.home.read_text())

    def test_rollback_and_concurrent_edits(self):
        self.ws.logo("new", "newbrand")
        before = self.snapshot()
        code = """
import indexing
from unittest.mock import patch
original = indexing._replace
def replace(path, expected, content):
    if path.name == "README.md":
        CALLBACK
    original(path, expected, content)
with patch.object(indexing, "_replace", replace):
    try:
        indexing.generate()
    except (OSError, logo.LogoError) as e:
        print("blocked", e)
"""
        for failure in ("raise OSError('simulated')", "path.write_text('并发编辑')"):
            result = self.ws.py(code.replace("CALLBACK", failure))
            self.assertIn("blocked", result)
            self.assertEqual(self.board.read_bytes(), before[self.board][0])
            self.assertEqual(self.snapshot()[self.cache], before[self.cache])
            self.assertFalse(list(self.ws.projects.glob(".index-*")))
        self.assertEqual(self.home.read_text(), "并发编辑")

    def test_recheck_before_writing(self):
        self.ws.logo("new", "newbrand")
        before = self.snapshot()
        result = self.ws.py("""
import indexing
from unittest.mock import patch
old = indexing._describe
def changed(plan, preview):
    old(plan, preview)
    p = logo.PROJECTS / 'repository.toml'
    p.write_text(p.read_text() + '# edit during generation')
with patch.object(indexing, '_describe', changed):
    try:
        indexing.generate()
    except logo.LogoError as e:
        print(e)
""")
        self.assertIn("已变化", result)
        self.assertEqual(before, self.snapshot())

    def test_lost_evidence_during_generation_stops_both_writes(self):
        self.ws.logo("new", "newbrand")
        before = self.snapshot()
        result = self.ws.py("""
import indexing
from unittest.mock import patch
with patch.object(indexing, '_describe', lambda *_: (logo.CACHE / 'index-outputs.json').unlink()):
    try:
        indexing.generate()
    except logo.LogoError as e:
        print(e)
""")
        self.assertIn("已变化", result)
        for p in (self.home, self.board):
            self.assertEqual(self.snapshot()[p], before[p])

    def test_input_change_after_first_write_rolls_back(self):
        self.ws.logo("new", "newbrand")
        before = self.snapshot()
        result = self.ws.py("""
import indexing
from unittest.mock import patch
original = indexing._replace
def changed(path, expected, content):
    original(path, expected, content)
    if path == logo.PROJECTS_MD:
        with (logo.PROJECTS / "repository.toml").open("a") as f:
            print('# 另一个进程更新', file=f)
with patch.object(indexing, '_replace', changed):
    try:
        indexing.generate()
    except logo.LogoError as e:
        print(e)
""")
        self.assertIn("输入已变化", result)
        for p in (self.home, self.board, self.cache):
            self.assertEqual(p.read_bytes(), before[p][0])
        self.assertIn("另一个进程更新", self.meta.read_text())

    def test_private_permissions_are_preserved(self):
        self.home.unlink()
        self.board.chmod(0o640)
        self.ws.logo("new", "newbrand")
        token = self.preview()
        self.ws.py(f"import indexing, os; os.umask(0o077); indexing.generate(confirm='{token}')")
        self.assertEqual(self.home.stat().st_mode & 0o077, 0)
        self.assertEqual(self.board.stat().st_mode & 0o777, 0o640)

    def test_incomplete_sources_cannot_silently_remove_content(self):
        ws = self.ws
        project = ws.new_project()
        ws.new_version()
        ws.logo("release", "demo", "--from", "A-v001")
        ws.logo("series", "new", "group", "--architecture", "independent")
        icon = ws.write("projects/demo/icons/001-app/icon.toml", '[icon]\ntitle="示例"\n[state]\nselected="v001"\n')
        svg = ws.write("projects/demo/icons/001-app/v001/icon.svg", "<svg/>")
        ws.logo("index")
        self.assertIn("001-app", self.home.read_text())
        ws.logo("new", "another")
        token = self.preview()
        before = self.snapshot()
        for f in (project / "project.toml", ws.projects / "_series/group/series.toml",
                  project / "releases/r1/layouts/primary.svg", icon, svg):
            with self.subTest(source=f.name):
                data = f.read_bytes()
                f.unlink()
                result = ws.logo("index", "--confirm", token, ok=False)
                self.assertIn(f.name, result.stderr)
                self.assertEqual(before, self.snapshot())
                f.write_bytes(data)
