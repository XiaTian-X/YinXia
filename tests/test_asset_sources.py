"""品牌资产收录只读当前工作区，以下素材与登记均为临时样例。"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from helpers import GIT_ENV, TRIANGLE, logo
import asset_catalog
import asset_previews
import asset_sources


class AssetSourcesTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.enterContext(patch.object(logo, "PROJECTS", self.root))
        self.svg = TRIANGLE.format(c="#112233")

    def write(self, name, text=None):
        path = self.root / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text(self.svg if text is None else text, encoding="utf-8")
        return path

    def brand(self, slug="demo", selected="", current=""):
        self.write(f"{slug}/project.toml",
                   f'[project]\nslug="{slug}"\nname="样品牌"\nclient="私人委托人"\n'
                   f'[state]\nselected_version="{selected}"\ncurrent_release="{current}"\n'
                   '[series]\nid="group"\nrole="master"\n')

    def test_logo_is_one_entry_with_its_own_version_labels(self):
        self.brand(selected="A-v001", current="r2")
        for letter, title in (("A", "春雨"), ("B", "秋叶")):
            d = f"demo/directions/{letter}-leaf"
            self.write(f"{d}/direction.md", f"# 方向 {letter}: {title}\n\n私人说明\n")
            self.write(f"{d}/v001/logo.svg")
            self.write(f"{d}/v001/notes.md", "私人评审")
        self.write("demo/directions/A-leaf/v002/logo.svg")
        for rid, base in (("r1", "A-v001"), ("r2", "r1"), ("r10", "r2")):
            self.write(f"demo/releases/{rid}/release.md", f"- **基于**: {base}\n")
            self.write(f"demo/releases/{rid}/layouts/primary.svg")
        self.write("demo/releases/r2/layouts/primary.mono.svg")
        self.write("demo/releases/r1/layouts/app-icon.svg")
        for path in ("demo/latest/demo-primary-latest.svg", "demo/dist/r2/svg/demo.svg",
                     "inbox/001-demo.svg", "_visual/demo/v001/logo.svg"):
            self.write(path)
        items, warnings = asset_sources.collect()
        self.assertEqual(warnings, [])
        self.assertEqual([item["id"] for item in items], ["demo/logo"])
        files = items[0]["files"]
        self.assertEqual(len(files), 8)
        self.assertEqual(files[0]["path"], "demo/releases/r2/layouts/primary.svg")
        self.assertEqual(files[0]["source"], "r1")
        self.assertEqual({f["version"] for f in files if f["selected"]}, {"A-v001", "r2"})
        self.assertEqual({f["version"] for f in files if "秋叶" in f["label"]}, {"B-v001"})
        self.assertNotIn("私人", json.dumps(items, ensure_ascii=False))

    def test_historical_release_needs_committed_record_and_original_layout(self):
        self.enterContext(patch.dict(os.environ, GIT_ENV))
        subprocess.run(["git", "init", "-q", str(self.root)], env=logo.git_env(self.root), check=True)
        self.brand(selected="A-v001", current="r1")
        self.write("demo/directions/A-rain/direction.md", "# 方向 A: 雨\n")
        self.write("demo/directions/A-rain/v001/logo.svg")
        self.write("demo/decisions/001-yes.md", "审定该稿。\n")
        record = "- **基于**: A-v001\n\n## 决策依据\ndecisions/001-yes.md\n"
        doc = self.write("demo/releases/r1/release.md", record)
        self.write("demo/releases/r1/layouts/primary.svg")
        side = self.write("demo/releases/r1/layouts/icon.svg")
        # 强行保存的未填模板不能因为有发布号、版式甚至决策引用就变成历史发布。
        draft = logo.render_template("release.md", id="r2", based_on="r1", date="2020-01-01", layouts="")
        self.write("demo/releases/r2/release.md", draft + "\ndecisions/001-yes.md\n")
        self.write("demo/releases/r2/layouts/primary.svg")
        logo.git("add", ".", repo="projects")
        logo.git("commit", "-qm", "测试旧发布", repo="projects")
        self.brand(selected="A-v001", current="r4")
        doc.write_text(record + "\n## 复核\n追加说明\n")
        self.write("demo/releases/r1/layouts/horizontal.svg")
        for rid in ("r3", "r4"):
            self.write(f"demo/releases/{rid}/release.md", record)
            self.write(f"demo/releases/{rid}/layouts/primary.svg")
        logo.git("add", ".", repo="projects")

        def historical():
            item = asset_sources.collect("demo")[0][0]
            self.assertEqual({f["version"] for f in item["files"] if f["selected"]}, {"r4", "A-v001"})
            return {f["path"] for f in item["files"] if f.get("historical")}

        primary = "demo/releases/r1/layouts/primary.svg"
        self.assertEqual(historical(), {primary, "demo/releases/r1/layouts/icon.svg"})
        item = asset_catalog.one(asset_catalog.collect("demo"), "demo/logo")
        released = {f["path"]: asset_catalog.file_state(item, f) for f in item["files"] if f["released"]}
        self.assertEqual(released, {primary: "historical", "demo/releases/r1/layouts/icon.svg": "historical",
                                    "demo/releases/r4/layouts/primary.svg": "released"})
        side.write_text(self.svg.replace("112233", "332211"))
        self.assertEqual(historical(), {primary})
        doc.write_text(record.replace("A-v001", "B-v001"))
        self.assertFalse(historical())
        with patch.object(asset_sources, "_release_tree", side_effect=logo.LogoError("不可读")):
            self.assertFalse(historical())
        (self.root / primary).unlink()
        item = asset_catalog.collect("demo")["items"][0]
        self.assertEqual(item["state"], "issue")
        current = next(f for f in item["files"] if f["version"] == "r4")
        self.assertEqual(asset_catalog.file_state(item, current), "released")

    def test_reference_checks_initial_record_before_display_and_render(self):
        self.brand("covers")
        image = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAAAAAA6fptVAAAACklEQVR4nGNg"
                                 "AAAAAgABSK+kcQAAAABJRU5ErkJggg==")
        digest = hashlib.sha256(image).hexdigest()
        for folder, field in (("covers/concepts", "图片"), ("covers/covers/001-show/assets", "文件")):
            with self.subTest(folder=folder):
                name = f"{folder}/001-sky.png"
                img = self.write(name)
                img.write_bytes(image)
                header = f"- **{field}**：`{img.name}`\n- **sha256**: {digest}\n"
                record = self.write(f"{folder}/001-sky.md", header + "## 说明\n- **sha256**: 私人说明\n")
                self.assertEqual(asset_previews.snapshot(name), (image, {}))
                file = asset_catalog.one(asset_catalog.collect("covers"), name[:-4])["files"][0]
                self.assertEqual(file["sha256"], digest)
                for bad in (header.replace(img.name, "001-other.png"),
                            header.replace(digest, "0" * 64) + "## 说明\n" + header,
                            header + header):
                    record.write_text(bad)
                    with self.assertRaises(ValueError):
                        asset_previews.snapshot(name)
                    with self.assertRaises(ValueError):
                        asset_previews._render(file, self.root)
                    self.assertNotIn("thumb", file)
                record.write_text(header)
                img.write_bytes(image + b"changed")
                item = asset_catalog.one(asset_catalog.collect("covers"), name[:-4])
                self.assertEqual(item["state"], "issue")
                self.assertTrue(item["files"][0]["missing"])
                self.assertFalse(item["files"][0]["sha256"])
                img.write_bytes(image)
                self.assertEqual(asset_previews.snapshot(name), (image, {}))
                record.write_text("**sha256**: " + digest)
                if field == "文件":  # 旧封面可能只有摘要。
                    self.assertEqual(asset_previews.snapshot(name), (image, {}))
                else:
                    with self.assertRaises(ValueError):
                        asset_previews.snapshot(name)

    def test_markdown_uses_matching_title_and_separates_old_links(self):
        old = dict(path="demo/v001/source.svg", version="v001", label="横版", title="旧稿", matched=True,
                   matched_links=[0], hit_reason="本集引用", thumb="assets/first.png")
        new = dict(old, path="demo/v002/source.svg", title="新稿", version="v002", thumb="assets/second.png",
                   matched_links=[], hit_reason="归属作品")
        live = dict(path=old["path"], work="短片", episode="EP01", frame="横版", cut="甲", valid=True,
                    candidates=2, sha256="a" * 64, id="demo", op="link")
        expired = dict(live, valid=False, cut="乙", sha256="b" * 64)
        lost = dict(expired, id="gone", path="gone/v001/source.svg", sha256="c" * 64)
        item = dict(kind="icon", id="demo", title="新稿", files=[old, new], state="draft", links=[live, expired])
        md = asset_previews._markdown(dict(repository="test", generated="", items=[item],
                                           unresolved=[expired, lost], warnings=[]))
        self.assertIn("### 旧稿", md)
        self.assertIn('src="assets/first.png" alt="旧稿"', md)
        self.assertIn("新稿", md)
        self.assertIn("本集引用", md)
        self.assertIn("多稿候选（未确认采用）", md)
        self.assertEqual(md.count(expired["sha256"]), 1)
        self.assertIn("EP01 · 横版 · 乙", md)
        self.assertIn(lost["path"], md)
        self.assertIn(lost["sha256"], md)

    def test_derived_assets_keep_older_selection_and_each_source(self):
        self.brand()
        for kind in ("motion", "icon", "tagline"):
            g = f"demo/{kind}s/001-round"
            uses = 'uses=["app","avatar"]\n' if kind == "icon" else ""
            self.write(f"{g}/{kind}.toml", f'[{kind}]\ntitle="同名"\n{uses}[state]\nrelease="r2"\nselected="v001"\n')
            for n in (1, 2):
                self.write(f"{g}/v00{n}/{kind}.svg")
                self.write(f"{g}/v00{n}/notes.md", f"- **依据的标志发布**: r{n}\n\n## 评审\n私人备注")
        self.write("demo/icons/001-round/v001/small.svg")
        self.write("demo/taglines/001-round/v002/tagline.dark.svg")
        items, warnings = asset_sources.collect()
        self.assertEqual(warnings, [])
        by_kind = {i["kind"]: i for i in items}
        self.assertEqual(set(by_kind), {"motion", "icon", "tagline"})
        self.assertIn("头像", by_kind["icon"]["summary"])
        self.assertEqual(sorted(len(i["files"]) for i in items), [2, 3, 3])
        for item in items:
            files = item["files"]
            self.assertEqual(files[0]["version"], "v001")
            self.assertEqual(files[0]["source"], "r1")
            self.assertEqual(files[-1]["source"], "r2")
            self.assertFalse(files[-1]["selected"])
            self.assertEqual(files[0]["motion"], item["kind"] == "motion")

    def test_family_covers_and_references_are_scoped(self):
        self.brand()
        self.write("_series/group/series.toml", '[series]\nid="group"\nname="合辑"\n')
        for owner in ("demo", "_series/group"):
            g = f"{owner}/covers/001-show"
            binding = ('members=["demo","other"]\nreleases={demo="r1",other="r2"}'
                       if owner.startswith("_") else 'release="r1"')
            self.write(f"{g}/cover.toml", f'[cover]\ntitle="春日"\n{binding}\nplatforms=["douyin","github"]\n'
                       '[state]\nstatus="live"\nlive_on=["douyin"]\n')
            self.write(f"{g}/9x16.svg")
            self.write(f"{g}/1.91x1.svg")
            self.write(f"{g}/assets/001-sky.jpg", "示例图片")
            self.write(f"{g}/assets/001-sky.md", "私人说明")
        self.write("demo/concepts/001-sky.webp", "示例图片")
        self.write("demo/concepts/001-sky.md", "私人提示词")
        self.write("bad/project.toml", "坏配置")
        self.write("_series/bad/series.toml", "坏配置")
        with patch.object(logo, "load_toml", wraps=logo.load_toml) as read:
            items, warnings = asset_sources.collect("series:group")
            self.assertTrue(all(not f.args[0].is_relative_to(self.root) or
                                f.args[0].is_relative_to(self.root / "_series/group") for f in read.call_args_list))
        self.assertEqual(warnings, [])
        self.assertEqual([i["id"] for i in items if i["kind"] == "cover"], ["_series/group/covers/001-show"])
        cover = next(i for i in items if i["kind"] == "cover")
        self.assertEqual(cover["project"], "series:group")
        self.assertIn("other", cover["tags"])
        self.assertEqual([f["selected"] for f in cover["files"]], [True, False])
        items, warnings = asset_sources.collect("demo")
        self.assertFalse(warnings)
        self.assertEqual(sorted(i["kind"] for i in items), ["cover", "reference", "reference"])
        self.assertEqual(len({i["id"] for i in items}), len(items))
        self.assertNotIn("私人", json.dumps(items, ensure_ascii=False))
        for wrong in ("../demo", "series:../demo", "unknown", "inbox"):
            self.assertFalse(asset_sources.collect(wrong)[0])

    def test_missing_empty_and_broken_are_not_silent_or_selected(self):
        self.brand(selected="B-v005", current="r8")
        self.write("demo/directions/A-rain/v001/logo.svg", logo.template_text("blank.svg"))
        self.write("demo/icons/001-bad/icon.toml", "不是有效配置")
        self.write("demo/icons/001-bad/v001/icon.svg")
        self.write("demo/motions/002-x/motion.toml", '[motion]\ntitle="候选"\n[state]\nselected="v002"\n')
        self.write("demo/motions/002-x/v001/motion.svg")
        self.write("demo/concepts/001-sky.png", "缺同名登记")
        self.write("broken/project.toml", "不是有效配置")
        self.brand("ok")
        self.write("ok/directions/A-rain/v001/logo.svg")
        items, warnings = asset_sources.collect()
        text = "\n".join(warnings)
        for term in ("空白", "B-v005", "r8", "icon.toml", "v002", "001-sky", "broken/project.toml"):
            self.assertIn(term, text)
        self.assertNotIn(str(self.root), text)
        self.assertFalse(any(f["selected"] for i in items for f in i["files"]))
        self.assertIn("ok/logo", [i["id"] for i in items])
        self.assertFalse(any(f["path"].startswith("demo/directions") for i in items for f in i["files"]))

    def test_unreadable_artwork_does_not_hide_siblings_or_copy_notes(self):
        self.brand()
        self.write("demo/directions/A-rain/direction.md", "# 方向 A: 雨\n私人批注")
        self.write("demo/directions/A-rain/v001/logo.svg")
        self.write("demo/directions/A-rain/v002/logo.svg").write_bytes(b"\xff")
        self.write("demo/concepts/001-rain.png", "示例图片")
        self.write("demo/concepts/001-rain.md", "私人提示词")
        items, warnings = asset_sources.collect("demo")
        self.assertEqual([i["kind"] for i in items], ["logo", "reference"])
        self.assertEqual([f["version"] for f in items[0]["files"]], ["A-v001"])
        self.assertIn("v002/logo.svg", "\n".join(warnings))
        self.assertNotIn("私人", json.dumps(items, ensure_ascii=False))
