"""共享设计与作品原件。只用临时工作区及合成输入。"""
import hashlib
import json
import subprocess
import unittest

from helpers import HAS_RENDER, PRIMARY, TRIANGLE, Workspace
from test_gif_check import FRAME, HEADER


class VisualLibraryTest(unittest.TestCase):
    def setUp(self):
        self.ws = Workspace()
        self.addCleanup(self.ws.cleanup)
        self.ws.logo("assets", "init")
        self.root = self.ws.projects / "_visual"
        self.src = self.ws.write("inbox/shape.svg", TRIANGLE.format(c=PRIMARY))

    def add(self, key="bell", *args, source=None, ok=True):
        return self.ws.logo("assets", "add", key, str(source or self.src),
                            "--origin", "自行绘制", "--rights", "仅本次试排", *args, ok=ok)

    def select(self, version, *, ok=True):
        return self.ws.logo("assets", "select", "bell", version, "--decision", "实看通过，内部选择说明", ok=ok)

    def items(self):
        return json.loads(self.ws.py("import json, visual_library; print(json.dumps(visual_library.collect()))"))

    def first(self):
        self.add("bell", "--shared", "--kind", "icon", "--title", "铃声", "--tags", "提示,消息", "--aliases", "铃铛")

    def test_replayed_choice_after_stop_never_becomes_an_approved_choice(self):
        ws = self.ws
        self.first()
        self.src.write_text(TRIANGLE.format(c="#123456"))
        self.add()
        self.select("v001")
        self.assertEqual(ws.commit("projects", "原选择").returncode, 0)
        ws.git("projects", "switch", "-c", "other")
        self.select("v002")
        self.assertEqual(ws.commit("projects", "另选").returncode, 0)
        ws.git("projects", "switch", "main")
        ws.logo("assets", "describe", "bell", "--state", "disabled")
        self.assertEqual(ws.commit("projects", "停用").returncode, 0)
        ws.git("projects", "switch", "other")
        ws.git("projects", "rebase", "main")
        ws.git("projects", "switch", "main")
        ws.git("projects", "merge", "--ff-only", "other")
        path = self.root / "bell/selections.jsonl"
        old = path.read_bytes()
        self.assertIn("选稿", ws.logo("check", "--scope", "projects").stdout)
        self.assertNotEqual(self.select("v002", ok=False).returncode, 0)
        ws.logo("assets", "describe", "bell", "--state", "active")
        def chosen():
            return [f["version"] for f in self.items()[0][0]["files"] if f["selected"]]
        self.assertEqual(chosen(), ["v001"])
        self.select("v001")
        self.assertEqual(len(path.read_bytes().splitlines()), len(old.splitlines()) + 1)
        self.assertFalse(self.items()[1])
        self.assertIn("未重复", self.select("v001").stdout)
        self.select("v002")
        self.assertTrue(path.read_bytes().startswith(old))
        self.assertGreater(len(path.read_bytes()), len(old))
        self.assertEqual(ws.commit("projects", "确认恢复并重新选定").returncode, 0)
        self.assertEqual(chosen(), ["v002"])

    def test_legacy_stop_uses_the_choice_at_that_commit(self):
        ws = self.ws
        self.first()
        self.src.write_text(TRIANGLE.format(c="#115566"))
        self.add()
        self.select("v001")
        self.assertEqual(ws.commit("projects", "已有选择").returncode, 0)
        ws.git("projects", "switch", "-c", "other")
        self.select("v002")
        self.assertEqual(ws.commit("projects", "另一选择").returncode, 0)
        ws.git("projects", "switch", "main")
        ws.logo("assets", "describe", "bell", "--state", "archived")
        log = self.root / "links.jsonl"
        row = json.loads(log.read_bytes())
        del row["selections"], row["previous"]
        log.write_text(json.dumps(row, ensure_ascii=False) + "\n")
        # 仅在测试仓构造不含两项新字段的旧版提交。
        ws.git("projects", "add", "_visual/links.jsonl")
        legacy = ws.git("projects", "commit-tree", ws.git("projects", "write-tree").stdout.strip(),
                        "-p", "HEAD", "-m", "旧版归档").stdout.strip()
        ws.git("projects", "merge", "--ff-only", legacy)
        ws.git("projects", "switch", "other")
        ws.git("projects", "rebase", "main")
        ws.git("projects", "switch", "main")
        ws.git("projects", "merge", "--ff-only", "other")
        ws.logo("assets", "describe", "bell", "--state", "active")
        files = self.items()[0][0]["files"]
        self.assertEqual([f["version"] for f in files if f["selected"]], ["v001"])

    @unittest.skipUnless(HAS_RENDER, "需要渲染工具")
    def test_archived_cover_keeps_only_links_made_while_available(self):
        from helpers import fill_doc
        from test_workflow import prepare_release
        ws = self.ws
        ws.new_project()
        ws.new_version()
        prepare_release(ws)
        ws.logo("cover", "new", "demo", "spring", "--platforms", "douyin")
        key = "demo/covers/001-spring"
        fill_doc(ws.projects / key / "cover.md")
        ws.logo("index")

        def pin(cut, ok=True):
            return ws.logo("assets", "link", key, "--file", key + "/9x16.svg", "--work", "甲", "--cut", cut, ok=ok)

        def remove(cut):
            rows = json.loads(ws.logo("assets", "show", key, "--json").stdout)["items"][0]["links"]
            row = next(r for r in rows if r["cut"] == cut)
            ws.logo("assets", "unlink", key, "--work", "甲", "--cut", cut,
                    "--file", row["path"], "--sha256", row["sha256"])

        def active():
            rows = json.loads(ws.logo("assets", "show", key, "--json").stdout)["items"][0]["links"]
            return {r["cut"]: r["valid"] for r in rows}

        pin("a")
        self.assertEqual(ws.commit("projects", "保留旧引用").returncode, 0)
        ws.git("projects", "switch", "-c", "other")
        pin("b")
        self.assertEqual(ws.commit("projects", "试排").returncode, 0)
        ws.git("projects", "switch", "main")
        status = ("cover", "status", "demo", "001")
        ws.logo(*status, "archived")
        self.assertEqual(ws.commit("projects", "归档").returncode, 0)
        ws.git("projects", "switch", "other")
        ws.git("projects", "rebase", "main")
        ws.git("projects", "switch", "main")
        ws.git("projects", "merge", "--ff-only", "other")
        self.assertEqual(active(), {"a": True, "b": False})
        self.assertIn("引用", ws.logo("check", "--scope", "projects").stdout)
        ws.logo(*status, "draft")
        self.assertEqual(ws.commit("projects", "恢复封面").returncode, 0)
        self.assertEqual(active(), {"a": True, "b": False})
        # 仅有恢复后的快照，不足以证明归档前后两次引用是否有效。
        clone = ws.tmp / "shallow"
        ws.git("system", "clone", "--depth", "1", ws.projects.as_uri(), str(clone))
        ws.logo("repo", "add", "shallow", str(clone))
        result = ws.logo("--repo", "shallow", "assets", "find", "--linked", "--work", "甲", "--json")
        self.assertEqual(json.loads(result.stdout)["total"], 0)
        self.assertNotEqual(pin("b", ok=False).returncode, 0)
        remove("b")
        pin("b")
        self.assertEqual(ws.commit("projects", "恢复后重新引用").returncode, 0)
        self.assertEqual(active(), {"a": True, "b": True})
        pin("c")
        ws.logo(*status, "archived")
        self.assertNotEqual(ws.commit("projects", "仍有新引用").returncode, 0)
        remove("c")
        result = ws.commit("projects", "同批撤回试排并归档")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(active(), {"a": True, "b": True})

    def test_only_untracked_versions_are_labelled_local(self):
        self.first()
        self.assertTrue(self.items()[0][0]["files"][0]["untracked"])
        self.ws.git("projects", "add", ".gitignore", "_visual")
        self.src.write_text(TRIANGLE.format(c="#ACCDEF"))
        self.add()
        rows = self.items()[0][0]["files"]
        self.assertEqual([f["version"] for f in rows if f.get("untracked")], ["v002"])

    def test_shared_versions_selections_and_provenance(self):
        self.first()
        self.select("v001")
        self.src.write_text(TRIANGLE.format(c="#ACCDEF"))
        self.add()
        self.src.write_bytes(HEADER + FRAME * 2 + b";")
        self.add(source=self.src.rename(self.src.with_suffix(".gif")))
        self.select("v003")
        items, issues = self.items()
        self.assertFalse(issues)
        self.assertEqual(len(items), 1)
        item = items[0]
        self.assertTrue(item["shared"])
        self.assertEqual(item["id"], "_visual/bell")
        self.assertNotIn("内部选择说明", str(items))
        files = {f["version"]: f for f in item["files"]}
        self.assertTrue(files["v001"]["selected"])
        self.assertFalse(files["v002"]["selected"])
        self.assertTrue(files["v003"]["selected"] and files["v003"]["motion"])
        for f in files.values():
            self.assertEqual(f["rights"], "仅本次试排")
            self.assertIn("铃铛", f["tags"])
            self.assertEqual(f["sha256"], hashlib.sha256((self.ws.projects / f["path"]).read_bytes()).hexdigest())
        self.select("v002")
        changed = self.items()[0][0]["files"]
        self.assertEqual({f["version"] for f in changed if f["selected"]}, {"v002", "v003"})

    def test_scope_frame_and_invalid_input(self):
        base = ["--kind", "cover", "--title", "试播封面"]
        for args in ([], [*base, "--shared"], [*base, "--shared", "--episode", "EP01"],
                     [*base, "--work", "   "], [*base, "--work", "作品", "--frame", "多\n行"]):
            self.add("bell", *args, ok=False)
        self.add("../moving", "--kind", "icon", "--title", "不合法", "--shared", ok=False)
        self.assertFalse(self.root.exists())
        self.add("bell", *base, "--work", "试播", "--episode", "EP01", "--frame", "16:9")
        self.add("bell", "--frame", "9:16")
        self.select("v001")
        self.select("v002")
        for args in (["--work", "另一部"], ["--episode", "EP02"], ["--shared"], ["--kind", "mark"]):
            self.add("bell", *args, ok=False)
        self.select("../v001", ok=False)
        self.ws.logo("assets", "select", "bell", "v001", "--decision", " ", ok=False)
        item = self.items()[0][0]
        self.assertEqual((item["project"], item["episode"]), ("试播", "EP01"))
        self.assertEqual({f["label"] for f in item["files"] if f["selected"]}, {"16:9", "9:16"})

    def test_no_unsafe_or_disguised_source(self):
        base = ["--kind", "mark", "--title", "试稿", "--shared"]
        for fragment in ('<script/>', '<path onload="run()"/>', '<image href="file:///tmp/p"/>',
                         '<use href="https://example.org/file"/>', '<g xml:base="https://example.org"/>',
                         '<style>@import "remote";</style>', '<g fill="url(https://example.org/p)"/>',
                         '<text>未转曲</text>', '<set attributeName="href" to="file:///tmp/p"/>'):
            with self.subTest(fragment=fragment):
                self.src.write_text(TRIANGLE.format(c=PRIMARY).replace("</svg>", fragment + "</svg>"))
                self.add("bell", *base, ok=False)
        for data in (b"<!DOCTYPE svg>" + TRIANGLE.format(c=PRIMARY).encode(), b"<svg/>", b"GIF89a", b"\x89PNG\r\n\x1a\n"):
            self.src.write_bytes(data)
            self.add("bell", *base, ok=False)
        self.src.write_text(TRIANGLE.format(c=PRIMARY))
        link = self.src.with_name("linked.svg")
        link.symlink_to(self.src)
        self.add("bell", *base, source=link, ok=False)
        folder = self.src.with_name("external")
        folder.symlink_to(self.ws.tmp)
        (self.ws.tmp / "shape.svg").write_bytes(self.src.read_bytes())
        self.add("bell", *base, source="inbox/external/shape.svg", ok=False)
        self.add("bell", *base, source=self.ws.write("projects/demo/latest/icon.svg", self.src.read_text()), ok=False)
        self.assertFalse(self.root.exists())

    def test_interrupted_save_leaves_no_incomplete_version(self):
        self.first()
        self.src.write_text(TRIANGLE.format(c="#ACCDEF"))
        self.ws.py("""
from unittest.mock import patch
with patch('pathlib.Path.rename', side_effect=OSError('模拟中断')):
    try:
        logo.main(['assets', 'add', 'bell', 'inbox/shape.svg', '--origin', '自制', '--rights', '未知'])
    except SystemExit as e:
        assert e.code == 1
    else:
        raise AssertionError('保存应中断')
""")
        self.assertEqual(list(self.root.iterdir()), [self.root / "bell"])
        self.assertEqual(list((self.root / "bell").iterdir()), [self.root / "bell/v001"])
        self.add()
        self.assertTrue((self.root / "bell/v002/source.svg").is_file())

    def test_smil_source_and_one_frame_gif(self):
        svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 90 90">'
               '<circle cx="45" cy="45" r="33" fill="#00897B">'
               '<animate attributeName="opacity" values="0;1" dur="1s"/></circle></svg>')
        self.src.write_text(svg)
        self.first()
        self.src.write_bytes(HEADER + FRAME + b";")
        self.add(ok=False)
        self.add(source=self.src.rename(self.src.with_suffix(".gif")))
        files = self.items()[0][0]["files"]
        self.assertEqual({f["version"]: f["motion"] for f in files}, {"v001": True, "v002": False})

    @unittest.skipUnless(HAS_RENDER, "需要 ImageMagick")
    def test_bitmap_originals(self):
        for kind in ("png", "jpg", "webp"):
            src = self.src.with_suffix("." + kind)
            subprocess.run(["magick", "-size", "16x16", "xc:none", "-fill", "red", "-draw",
                            "rectangle 4,4 10,10", str(src)], check=True, env=self.ws.env)
            self.add(kind, "--shared", "--title", "同名", "--kind", "illustration", source=src)
            self.assertEqual((self.root / kind / "v001" / ("source." + kind)).read_bytes(), src.read_bytes())
            src.write_bytes(src.read_bytes()[:20])
            self.add(kind, source=src, ok=False)
        self.assertEqual(len(self.items()[0]), 3)

    @unittest.skipUnless(HAS_RENDER, "需要 ImageMagick")
    def test_photo_with_trailing_bytes_is_kept_with_a_note(self):
        src = self.src.with_suffix(".jpg")
        subprocess.run(["magick", "-size", "16x16", "xc:red", str(src)], check=True, env=self.ws.env)
        data = src.read_bytes()
        src.write_bytes(data[:-2] + b"\0" * 16 + data[-2:])
        r = self.add("photo", "--shared", "--title", "照片", "--kind", "illustration", source=src)
        self.assertIn("⚠ shape.jpg: 照片末尾有多余字节", r.stdout)
        self.assertEqual((self.root / "photo/v001/source.jpg").read_bytes(), src.read_bytes())
        self.assertFalse(self.items()[1])
        self.assertNotIn("多余字节", self.ws.logo("check").stdout)
        gallery = json.loads(self.ws.logo("assets", "gallery", "照片", "--json").stdout)
        self.assertFalse(gallery["warnings"])
        self.assertTrue(any((self.ws.root / gallery["html"]).parent.joinpath("assets").glob("*.png")))
        src.write_bytes(data[:-2])
        r = self.add("photo", source=src, ok=False)
        self.assertRegex(r.stderr, r"无法完整解码，请核对原件。解码器提示：\w")
        self.assertNotIn("magick-", r.stderr)

    def test_staged_exact_bytes_and_append_only_decisions(self):
        self.first()
        self.select("v001")
        folder = self.root / "bell"
        record = folder / "v001/record.json"
        original = record.read_bytes()
        record.write_bytes(b"{}")
        self.ws.git("projects", "add", "-A")
        record.write_bytes(original)
        self.assertNotEqual(self.ws.commit("projects", "broken", add=False).returncode, 0)
        self.ws.git("projects", "add", "-A")
        record.write_bytes(b"{}")
        result = self.ws.commit("projects", "valid", add=False)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        record.write_bytes(original.replace("仅本次试排".encode(), "未知".encode()))
        self.add(ok=False)
        record.write_bytes(original)
        self.src.write_text(TRIANGLE.format(c="#ACCDEF"))
        self.add()
        self.select("v002")
        self.assertEqual(self.ws.commit("projects", "second").returncode, 0)
        history = folder / "selections.jsonl"
        history.write_bytes(history.read_bytes().splitlines(keepends=True)[-1])
        self.select("v001", ok=False)
        self.assertNotEqual(self.ws.commit("projects", "rewrite").returncode, 0)

    def assert_history_issue(self):
        items, issues = self.items()
        self.assertTrue(issues)
        item = next(i for i in items if i["id"] == "_visual/bell")
        self.assertEqual(item["state"], "issue")
        self.assertTrue(item["history_issue"] and item["warnings"])
        self.assertFalse(any(f["selected"] for f in item["files"]))
        self.assertNotEqual(self.select("v001", ok=False).returncode, 0)
        self.assertNotEqual(self.add(ok=False).returncode, 0)
        result = self.ws.logo("assets", "link", "bell", "--work", "作品", "--version", "v001", ok=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("Traceback", result.stderr)
        return item

    def test_frozen_history_even_when_replacement_matches_its_record(self):
        self.first()
        self.assertEqual(self.ws.commit("projects", "原件").returncode, 0)
        folder = self.root / "bell/v001"
        record, svg = folder / "record.json", folder / "source.svg"
        original = record.read_bytes()
        svg.write_text(TRIANGLE.format(c="#003344"))
        changed = dict(json.loads(original), title="改写原件", sha256=hashlib.sha256(svg.read_bytes()).hexdigest())
        record.write_text(json.dumps(changed))
        self.assertEqual(self.assert_history_issue()["title"], "铃声")
        self.ws.git("projects", "add", "-A")
        # 写回工作区不能使错误暂存就此通过。
        record.write_bytes(original)
        svg.write_text(TRIANGLE.format(c=PRIMARY))
        self.assert_history_issue()
        self.assertNotEqual(self.ws.commit("projects", "改写", add=False).returncode, 0)
        self.ws.git("projects", "add", "-A")
        self.assertFalse(self.items()[1])

    def test_indexed_only_versions_and_disappearing_library(self):
        self.first()
        self.ws.git("projects", "add", "-A")
        record = self.root / "bell/v001/record.json"
        saved = record.read_bytes()
        record.write_bytes(saved.replace("消息".encode(), "提示".encode()))
        self.assert_history_issue()
        record.write_bytes(saved)
        # 整个目录消失时，首次暂存和已提交两种情况均应可查。
        backup = self.ws.tmp / "saved"
        self.root.rename(backup)
        self.assertEqual(self.assert_history_issue()["files"], [])
        result = self.ws.commit("projects", "暂存有效", add=False)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        shown = json.loads(self.ws.logo("assets", "show", "bell", "--json").stdout)
        self.assertEqual(shown["items"][0]["state"], "issue")
        self.ws.git("projects", "add", "-A")
        self.assert_history_issue()
        result = self.add("bell", "--kind", "icon", "--title", "同名", "--shared", ok=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.root.exists())

    def test_indexed_selections_cannot_roll_back_to_older_valid_log(self):
        self.first()
        self.select("v001")
        path = self.root / "bell/selections.jsonl"
        first = path.read_bytes()
        self.assertEqual(self.ws.commit("projects", "首选").returncode, 0)
        self.src.write_text(TRIANGLE.format(c="#123456"))
        self.add()
        self.select("v002")
        both = path.read_bytes()
        self.ws.git("projects", "add", "-A")
        path.write_bytes(first)
        self.assert_history_issue()
        self.assertEqual(path.read_bytes(), first)
        self.assertEqual(self.ws.commit("projects", "选二", add=False).returncode, 0)
        self.ws.git("projects", "add", "-A")
        path.write_bytes(both)
        self.assert_history_issue()
        self.ws.git("projects", "add", "-A")
        self.select("v001")
        self.assertFalse(self.items()[1])

    def test_legacy_selection_and_current_description_index(self):
        self.first()
        self.select("v001")
        path = self.root / "bell/selections.jsonl"
        event = json.loads(path.read_bytes())
        self.assertEqual(event.pop("description_index", None), 0)
        event.pop("description_basis")
        for marker in (False, -1, "0"):
            path.write_text(json.dumps(dict(event, description_index=marker)) + "\n")
            self.assertTrue(self.items()[1])
        path.write_text(json.dumps(event) + "\n")
        self.assertEqual(self.ws.commit("projects", "旧选稿").returncode, 0)
        self.src.write_text(TRIANGLE.format(c="#773300"))
        self.add()
        for state in ("disabled", "archived"):
            self.ws.logo("assets", "describe", "bell", "--state", state)
            self.assertNotEqual(self.select("v002", ok=False).returncode, 0)
        self.assertEqual(len(path.read_bytes().splitlines()), 1)
        self.ws.logo("assets", "describe", "bell", "--state", "active")
        self.select("v002")
        self.assertEqual(json.loads(path.read_bytes().splitlines()[-1])["description_index"], 3)
        self.assertEqual(self.ws.commit("projects", "恢复后选稿").returncode, 0)

    def test_frame_and_motion_metadata_are_inherited_before_retry(self):
        self.first()
        gif = self.src.with_suffix(".gif")
        gif.write_bytes(HEADER + FRAME * 2 + b";")
        self.add("bell", "--frame", "横", "--title", "横版", "--tags", "横图", "--aliases", "横铃")
        self.add("bell", "--frame", "横", "--title", "动态", "--tags", "动图", "--aliases", "动铃", source=gif)
        self.add("bell", "--frame", "竖")
        for frame, source, version in (("横", self.src, "v002"), ("横", gif, "v003"), ("", self.src, "v001")):
            message = self.add("bell", "--frame", frame, source=source).stdout
            self.assertIn("未重复", message)
            self.assertIn(version, message)
        self.src.write_text(TRIANGLE.format(c="#334466"))
        self.add("bell", "--frame", "横")
        files = {f["version"]: f for f in self.items()[0][0]["files"]}
        self.assertEqual(files["v004"]["tags"], files["v001"]["tags"])
        self.assertEqual(files["v005"]["tags"], ["横版", "横图", "横铃"])
        self.assertEqual(len(files), 5)
        self.add("new", "--frame", "横", "--shared", "--kind", "icon", "--title", "新图", "--tags", "横图")
        self.add("new", "--frame", "竖")
        self.assertEqual(self.items()[0][1]["files"][0]["tags"], ["新图"])

    def test_malformed_record_and_missing_source_are_local_issues(self):
        self.first()
        self.add("next", "--kind", "icon", "--title", "第二份", "--shared")
        self.select("v001")
        folder = self.root / "bell"
        log = folder / "selections.jsonl"
        original = log.read_bytes()
        log.write_bytes(original[:-1])
        self.select("v001", ok=False)
        self.assertEqual(log.read_bytes(), original[:-1])
        log.write_bytes(original)
        (folder / "v001/source.svg").unlink()
        items, issues = self.items()
        self.assertTrue(issues)
        self.assertIn("_visual/next", {i["id"] for i in items})
        self.assertNotIn("内部选择说明", str(issues))
        self.add(ok=False)
        self.assertFalse((folder / "v002").exists())

    def test_two_writers_never_replace_the_same_version(self):
        self.first()
        cmd = [str(self.ws.root / "logo"), "assets", "add", "bell", "--origin", "自行绘制", "--rights", "未知"]
        other = self.ws.write("inbox/other.svg", TRIANGLE.format(c="#6740CC"))
        runs = [subprocess.Popen([*cmd, str(src)], cwd=self.ws.root, env=self.ws.env, stdout=subprocess.PIPE,
                                 stderr=subprocess.PIPE, text=True) for src in (self.src, other)]
        for run in runs:
            _, err = run.communicate(timeout=30)
            self.assertEqual(run.returncode, 0, err)
        item = self.items()[0][0]
        self.assertEqual({f["version"] for f in item["files"]}, {"v001", "v002", "v003"})
        self.assertEqual({f["sha256"] for f in item["files"]}, {
            hashlib.sha256(src.read_bytes()).hexdigest() for src in (self.src, other)})

    def test_retry_and_same_name_never_merge_distinct_assets(self):
        self.first()
        self.assertIn("未重复", self.add().stdout)
        self.add("other", "--shared", "--kind", "icon", "--title", "铃声")
        items, issues = self.items()
        self.assertFalse(issues)
        self.assertEqual(len({i["uid"] for i in items}), 2)
        self.assertEqual([len(i["files"]) for i in items], [1, 1])
        # 冒用同一身份但文件夹短名不同，必须分别提示。
        other = self.root / "other/v001/record.json"
        first = json.loads((self.root / "bell/v001/record.json").read_bytes())
        other.write_text(json.dumps(dict(first, key="other")))
        items, issues = self.items()
        self.assertTrue(issues)
        self.assertTrue(all(i["state"] == "issue" for i in items))
        self.select("v001", ok=False)
        self.add(ok=False)
        self.assertNotEqual(self.ws.commit("projects", "duplicate").returncode, 0)
