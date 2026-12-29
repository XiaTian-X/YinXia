"""离线画廊只嵌入检索数据，预览只使用本次生成的图片。"""
import hashlib
import json
import re
import shutil
import subprocess
import unittest
from base64 import b64encode

import helpers  # noqa: F401  加载系统工具路径
import asset_gallery


def embedded(page):
    payload = re.search(r'<script id="catalog" type="application/json">(.*?)</script>', page, re.S)
    return json.loads(payload[1])


class GalleryTest(unittest.TestCase):
    def test_text_is_inert_and_extra_fields_are_not_embedded(self):
        name = '</sCrIPt><img src=x onerror="alert(1)">&\u2028'
        item = dict(id="sample", title=name, kind="icon", project="demo",
                    files=[dict(path="demo/test.svg", body="raw drawing")],
                    notes="private text", links=[dict(work="demo", note="private text")])
        page = asset_gallery.render(dict(repository=name, items=[item], warnings=[name]))
        self.assertEqual(embedded(page)["items"][0]["title"], name)
        self.assertEqual(embedded(page)["warnings"], [name])
        for forbidden in ("<img src=x", "raw drawing", "private text", "innerHTML"):
            self.assertNotIn(forbidden, page)
        for tag in ("script", "style"):
            source = re.search(rf"<{tag}>(.*?)</{tag}>", page, re.S)[1]
            digest = b64encode(hashlib.sha256(source.encode()).digest()).decode()
            self.assertIn(tag + "-src 'sha256-" + digest + "'", page)
        self.assertIn("default-src 'none'", page)
        self.assertIn("img-src 'self'", page)

    def test_only_digest_named_png_posters_and_gif_animations(self):
        base = "assets/" + "a" * 64
        invalid = ["../" + base, "/" + base, "https://invalid/" + base, base + "/../" + base,
                   base + ".svg?", base + ".gif#", base.replace("/", "\\"), base.upper()]
        files = [dict(path="demo.svg", thumb=s + ".png", animation=s + ".gif") for s in [base, *invalid]]
        files.append(dict(path="other.svg", thumb=base + ".gif", animation=base + ".png"))
        item = dict(id="demo", kind="motion", title="示例", project="demo", files=files)
        result = embedded(asset_gallery.render(dict(items=[item])))["items"][0]["files"]
        self.assertEqual((result[0]["thumb"], result[0]["animation"]), (base + ".png", base + ".gif"))
        for f in result[1:]:
            self.assertFalse(f.get("thumb") or f.get("animation"))
        self.assertEqual(files[1]["thumb"], invalid[0] + ".png")

    def test_history_keeps_original_status_and_fixed_reference(self):
        current = dict(version="v002", path="item/v002/source.svg", sha256="a" * 64,
                       selected=True, matched=False, rights="可供预览")
        old = dict(version="v001", path="item/v001/source.svg", sha256="b" * 64,
                   selected=False, matched=True, rights="来源待确认",
                   matched_owner=False, matched_links=[0], pinned=True, hit_reason="本集引用")
        link = dict(work="甲", episode="01", frame="竖版", cut="乙", version=old["version"],
                    sha256=old["sha256"], path=old["path"], valid=True, search="甲 01 竖版 乙", candidates=1)
        stale = dict(link, valid=False, sha256="c" * 64)
        item = dict(id="item", title="草图", kind="icon", state="selected", shared=True,
                    files=[current, old], links=[link, stale], link_issue=True)
        data = dict(items=[item], sort="recent", total=2)
        self.assertEqual(embedded(asset_gallery.render(data))["items"], [item])

    def test_missing_design_remains_a_warning_not_a_search_result(self):
        link = dict(path="old.svg", sha256="d" * 64, work="春游", episode="03", version="v001")
        unresolved = [dict(link, op="link", id="gone", uid="not-public", dependencies={"extra": "not-public"}),
                      dict(link, op="describe", id="gone", summary="not-public")]
        page = asset_gallery.render(dict(items=[], unresolved=unresolved))
        self.assertEqual(embedded(page)["unresolved"], [link])
        self.assertEqual(embedded(page)["items"], [])
        self.assertNotIn("not-public", page)


@unittest.skipUnless(shutil.which("node"), "用本机 Node.js 运行画廊内嵌的筛选逻辑")
class GallerySearchTest(unittest.TestCase):
    def test_delayed_close_preserves_the_new_preview(self):
        start = asset_gallery._SCRIPT.index("dialog.onclose =")
        end = asset_gallery._SCRIPT.index('el("clear").onclick', start)
        self.check_search("""
        let cleared = 0;
        const dialog = {open:true}, poster = {replaceChildren(){ cleared++; }};
        """ + asset_gallery._SCRIPT[start:end] + """
        dialog.onclose();
        assert.equal(cleared, 0);
        dialog.open = false;
        dialog.onclose();
        assert.equal(cleared, 1);
        """)

    def setUp(self):
        self.current = dict(path="new.svg", version="r2", title="当前稿", sha256="a" * 64,
                            released=True, selected=True, label="主版", updated="2025-02-01")
        self.old = dict(path="old.svg", version="r1", title="旧稿", sha256="b" * 64, search="花朵",
                        historical=True, released=True, selected=False, updated="2025-01-01")
        pin = dict(path="old.svg", version="r1", sha256="b" * 64, valid=True)
        self.item = dict(id="demo/logo", kind="logo", project="demo", state="released", title="图案",
                         work="春游", episode="01", search="设计", owner_search="春游 01", files=[self.current, self.old],
                         links=[dict(pin, work="春游", episode="01", frame="竖版", cut="a", candidates=2),
                                dict(pin, work="野餐", episode="02", frame="横版", cut="b"),
                                dict(pin, work="已失效", sha256="c" * 64, valid=False)], link_issue=True)

    def check_search(self, script):
        data = embedded(asset_gallery.render(dict(items=[self.item])))
        source = ('const assert = require("assert").strict;\nconst data = ' + json.dumps(data) + ';\n'
                  + asset_gallery._SEARCH + '\n' + script)
        result = subprocess.run(["node", "-"], input=source, capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_only_one_target_can_supply_terms_and_exact_filters(self):
        self.check_search(r"""
        for (const filters of [{work:"春游", episode:"02"}, {work:"野餐", q:"竖版"},
                               {frame:"横版", cut:"a"}, {q:"野餐 竖版"}, {q:"已失效"},
                               {state:"selected", linked:"yes"}, {state:"draft"}, {q:"春游 横版"},
                               {frame:"主版", linked:"yes"}, {work:"春游", cut:"b"}])
          assert.equal(query(filters).length, 0);
        const [row] = query({work:"\ndemo", q:"设计 花朵 野餐", frame:"横版", cut:"b"});
        assert.equal(row.first.f.version, "r1");
        assert.equal(row.first.targets.length, 1);
        assert.equal(row.first.reason, "固定引用");
        assert.equal(query({state:"released"})[0].hits.length, 2);
        assert.equal(query({state:"historical"})[0].first.f.version, "r1");
        assert.equal(query({state:"selected"})[0].hits.length, 1);
        assert.equal(query({frame:"主版", q:"春游"})[0].first.f.version, "r2");
        assert.equal([...query({state:"issue"})[0].invalid][0].sha256, "c".repeat(64));
        assert.equal(query({})[0].first.f.version, "r2");
        const [episode] = query({episode:"01"});
        assert.equal(episode.title, "旧稿");
        assert.equal(episode.first.reason, "本集引用 · 多稿候选");
        assert.equal(query({episode:"01", order:"recent"})[0].title, "当前稿");
        """)

    def test_page_cannot_expand_cli_match_to_another_link_or_owner(self):
        self.current.update(matched=False)
        self.old.update(matched=True, matched_links=[1], matched_owner=False, pinned=True, hit_reason="本集引用")
        self.check_search(r"""
        for (const filters of [{state:"selected"}, {episode:"01"}, {q:"竖版"}, {work:"春游"}])
          assert.equal(query(filters).length, 0);
        const [row] = query({});
        assert.equal(row.first.reason, "本集引用");
        assert.equal(row.first.targets[0].work, "野餐");
        assert.equal(row.first.links.length, 2);
        """)

    def test_old_target_search_preserves_only_its_evidence(self):
        self.item["links"][-1].update(episode="03", frame="大屏", cut="初剪")
        self.item["links"].append(dict(self.item["links"][-1], episode="04", frame="横版", cut="定剪"))
        self.check_search(r"""
        assert(works.has("已失效") && episodes.has("03") && frames.has("大屏") && cuts.has("初剪"));
        const old = {state:"issue", work:"已失效", episode:"03", frame:"大屏", cut:"初剪"};
        const [hit] = query(old);
        assert.equal(hit.invalid.size, 1);
        assert.equal([...hit.invalid][0].sha256, "c".repeat(64));
        assert.equal(hit.first.f, null);
        assert.equal(hit.item.files.length, 0);
        assert.equal(query({...old, linked:"yes"}).length, 0);
        assert.equal(query({...old, state:""}).length, 0);
        assert.equal(query({...old, episode:"04"}).length, 0);
        assert.equal(query({state:"issue", work:"春游"}).length, 0);
        assert.equal(query({state:"issue", q:"已失效 定剪"})[0].invalid.size, 1);
        assert.equal(query({work:"春游", linked:"yes"})[0].invalid.size, 0);
        """)

    def test_wide_search_signals_other_pin_and_distinguishes_target_fields(self):
        self.current.update(untracked=True)
        self.check_search(r"""
        const [row] = query({q:"春游 01"});
        assert(row.otherPin && row.first.f.untracked);
        assert.equal(row.first.f.version, "r2");
        assert(!query({work:"春游", episode:"01"})[0].otherPin);
        assert.equal(targetName({frame:"横版"}), "画幅 横版");
        assert.equal(targetName({cut:"横版"}), "剪辑版 横版");
        """)

    def test_frame_and_exact_variant_have_different_scope(self):
        self.item.update(kind="cover", links=[], files=[
            dict(self.current, frame=ratio, label=ratio + suffix) for ratio in ("readme", "readme-narrow")
            for suffix in ("", " · 深色")])
        self.check_search(r"""
        for (const frame of ["readme","readme-narrow"]) {
          assert.equal(query({frame})[0].hits.length, 2);
          assert.equal(query({frame:frame + " · 深色"})[0].hits.length, 1);
          assert.equal(query({frame, linked:"yes"}).length, 0);
        }
        """)
