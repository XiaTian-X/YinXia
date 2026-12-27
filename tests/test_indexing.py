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

    def test_release_edit_after_home_write_rolls_back_confirmed_plan(self):
        ws = self.ws
        project = ws.new_project()
        ws.new_version()
        ws.logo("release", "demo", "--from", "A-v001")
        release = project / "releases/r1/release.md"
        release.write_text(re.sub(r"- \*\*英文\*\*：.*", "- **英文**：Open 24 hours", release.read_text()))
        token = self.preview()
        before = self.snapshot()
        result = ws.py(f"""
import indexing
from unittest.mock import patch
original = indexing._replace
def changed(path, expected, content):
    original(path, expected, content)
    if path == logo.README_MD and b"Open 24 hours" in content:
        release = logo.PROJECTS / "demo/releases/r1/release.md"
        release.write_text(release.read_text().replace("Open 24 hours", "Open 12 hours"))
with patch.object(indexing, "_replace", changed):
    try:
        indexing.generate(confirm="{token}")
    except logo.LogoError as e:
        print(e)
""")
        self.assertIn("输入已变化", result)
        for p in (self.home, self.board, self.cache):
            self.assertEqual(p.read_bytes(), before[p][0])
        self.assertIn("Open 12 hours", release.read_text())
        ws.logo("index", "--confirm", self.preview())
        self.assertIn("Open 12 hours", self.home.read_text())

    def test_preview_tracks_cover_selection_and_card_font_sources(self):
        ws = self.ws
        project = ws.new_project()
        ws.new_version()
        ws.logo("release", "demo", "--from", "A-v001")
        ws.logo("cover", "new", "demo", "home", "--platforms", "readme,readme-narrow",
                "--background", "secondary", "--dark-background", "ink")
        ws.logo("decision", "demo", "home", "--title", "首页头图")
        ws.logo("cover", "status", "demo", "001", "live")
        ws.logo("cover", "select", "demo", "001", "--readme", "--decision", "001")
        ws.logo("latest", "demo")
        token = self.preview()
        before = self.snapshot()
        cover = project / "covers/001-home"
        for f in (cover / "cover.toml", cover / "readme-narrow.dark.svg", ws.root / "config/cover-platforms.toml"):
            with self.subTest(source=f.name):
                data = f.read_bytes()
                f.write_bytes(data + b"\n")  # 不影响可见文字，也应重新预览
                result = ws.logo("index", "--confirm", token, ok=False)
                f.write_bytes(data)
                self.assertIn("失效", result.stderr)
                self.assertEqual(before, self.snapshot())
        ws.logo("index", "--confirm", token)
        self.assertIn("demo-card-narrow-dark-latest.svg", self.home.read_text())

    def test_broken_card_inputs_never_clear_the_home_or_latest(self):
        ws = self.ws
        project = ws.new_project()
        ws.new_version()
        ws.logo("release", "demo", "--from", "A-v001")
        ws.logo("cover", "new", "demo", "home", "--platforms", "readme,readme-narrow",
                "--background", "secondary", "--dark-background", "ink")
        ws.logo("decision", "demo", "home", "--title", "首页头图")
        ws.logo("cover", "status", "demo", "001", "live")
        ws.logo("cover", "select", "demo", "001", "--readme", "--decision", "001")
        ws.logo("latest", "demo")
        ws.logo("index")
        cover = project / "covers/001-home"
        cfg = cover / "cover.toml"
        data = cfg.read_bytes()
        latest = project / "latest"
        self.assertEqual(len(list(latest.glob("demo-card*"))), 4)
        ws.logo("new", "second")  # 看板也有待更新的内容
        token = self.preview()
        before = self.snapshot()
        copies = {f.name: f.read_bytes() for f in latest.iterdir()}
        for f, replacement in ((cfg, b"[broken"), (cfg, None), (cfg, b"[cover]\n[state]\n"),
                               (cfg, re.sub(rb"readme = .*", b"readme = false", data)),
                               (cfg, re.sub(rb"readme = .*", b"", data)),
                               (cfg, re.sub(rb"platforms = .*", b"platforms = []", data)),
                               (cover / "readme.svg", None), (cover / "readme-narrow.svg", None),
                               (cover / "readme-narrow.dark.svg", None)):
            old = f.read_bytes()
            try:
                if replacement is None:
                    f.unlink()
                else:
                    f.write_bytes(replacement)
                for args in (("index", "--preview"), ("index",), ("index", "--confirm", token), ("latest", "demo")):
                    with self.subTest(source=f.name, command=args, invalid=replacement):
                        result = ws.logo(*args, ok=False)
                        self.assertNotEqual(result.returncode, 0)
                        self.assertIn(f.name, result.stderr)
                        self.assertNotIn("Traceback", result.stderr)
                        self.assertEqual(before, self.snapshot())
                        self.assertEqual(copies, {x.name: x.read_bytes() for x in latest.iterdir()})
            finally:
                f.write_bytes(old)
        moved = ws.tmp / "hidden-cover"
        cover.rename(moved)
        try:
            for args in (("index",), ("latest", "demo")):
                self.assertIn("cover.toml", ws.logo(*args, ok=False).stderr)
                self.assertEqual(before, self.snapshot())
                self.assertEqual(copies, {x.name: x.read_bytes() for x in latest.iterdir()})
        finally:
            moved.rename(cover)
        ws.logo("cover", "new", "demo", "draft", "--platforms", "readme", "--background", "secondary")  # 未选定稿不要求配套深色稿
        ws.logo("cover", "status", "demo", "002", "live")
        ws.logo("cover", "select", "demo", "002", "--readme", "--decision", "001")
        ws.logo("latest", "demo")
        ws.logo("index")
        self.assertEqual([f.name for f in latest.glob("demo-card*")], ["demo-card-latest.svg"])
        ws.logo("cover", "select", "demo", "--readme", "--clear", "--decision", "001")
        ws.logo("latest", "demo")
        ws.logo("index")
        self.assertFalse(list(latest.glob("demo-card*")))
        self.assertNotIn("demo-card-", self.home.read_text())
        self.assertIn("second", self.board.read_text())

    def test_legacy_auto_card_has_no_cover_selection_to_clear(self):
        ws = self.ws
        project = ws.new_project()
        ws.new_version()
        ws.logo("release", "demo", "--from", "A-v001")
        ws.logo("latest", "demo")
        card = project / "latest/demo-card-latest.svg"
        card.write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 600">'
                        '<!-- card: format=1 layout=center size=wide theme=light --></svg>\n')
        ws.logo("latest", "demo")
        self.assertFalse(card.exists())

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
        icon = ws.write("projects/demo/icons/001-app/icon.toml",
                        '[icon]\ntitle="示例"\nuses=["app"]\n[state]\nselected="v001"\n')
        svg = ws.write("projects/demo/icons/001-app/v001/icon.svg",
                       '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"/>')
        notes = ws.write("projects/demo/icons/001-app/v001/notes.md", "- **依据的标志发布**: r1\n")
        ws.logo("index")
        self.assertIn("001-app", self.home.read_text())
        ws.logo("new", "another")
        token = self.preview()
        before = self.snapshot()
        for f in (project / "project.toml", ws.projects / "_series/group/series.toml", project / "releases/r1/release.md",
                  project / "releases/r1/layouts/primary.svg", icon, svg, notes):
            with self.subTest(source=f.name):
                data = f.read_bytes()
                f.unlink()
                result = ws.logo("index", "--confirm", token, ok=False)
                self.assertIn(f.name, result.stderr)
                self.assertEqual(before, self.snapshot())
                f.write_bytes(data)
