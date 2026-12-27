"""首页展示卡并入封面：readme 平台、深色稿、逐行核对的标语分组、cover select --readme 与 latest/ 输出。"""
from __future__ import annotations

import re
import unittest

from helpers import FONT_BINARIES, HAS_RENDER, PRIMARY, TRIANGLE, Workspace, fill_doc

import cards  # noqa: E402  helpers 已把 tools/ 加入 sys.path
import covers  # noqa: E402
import logo  # noqa: E402
import taglines  # noqa: E402

LINES = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 60">\n'
         '  <title>标语</title>\n'
         '  <!-- outline: font=inter size=100 text="A" bbox=0,-70,50,0 -->\n'
         '  <g transform="translate(10 30)" fill="#111111"><path d="M0 0h50v-70h-50z"/></g>\n'
         '  <g transform="translate(10 50) scale(0.5)" fill="#00897B">\n'
         '    <!-- outline: font=inter size=100 text="B" bbox=0,-70,40,0 -->\n'
         '    <path d="M0 0h40v-70h-40z"/>\n  </g>\n</svg>\n')


class TaglineLinesTest(unittest.TestCase):
    """标语图按行拆分：顶层每个 <g> 是一行，行前的转曲注释随行带走；不能拆分的结构明确拒绝。"""

    def test_lines_and_prints(self):
        lines = covers.tagline_lines(LINES, "t.svg")
        self.assertEqual(len(lines), 2)
        self.assertEqual(lines[0]["comments"], ['<!-- outline: font=inter size=100 text="A" bbox=0,-70,50,0 -->'])
        self.assertEqual(lines[0]["attrs"], ' fill="#111111"')
        self.assertIn('text="B"', lines[1]["inner"])
        moved = LINES.replace("translate(10 50) scale(0.5)", "translate(99 1) scale(2)")
        self.assertEqual([x["print"] for x in covers.tagline_lines(moved, "t")], [x["print"] for x in lines])
        recolored = LINES.replace('fill="#00897B"', 'fill="#FFFFFF"')
        self.assertNotEqual(covers.tagline_lines(recolored, "t")[1]["print"], lines[1]["print"])

    def test_unsplittable_taglines_rejected(self):
        for bad, msg in (('<path d="M0 0h1v1z"/>', "顶层只能是逐行的 <g>"),
                         ('<g transform="rotate(5)"><path d="M0 0h1v1z"/></g>', "只能是 translate / scale"),
                         ('<g id="x"><path d="M0 0h1v1z"/></g>', "带有 id"),
                         ('<g><path class="c" d="M0 0h1v1z"/></g>', "class"),
                         ('<defs/>', "顶层只能是逐行的 <g>")):
            with self.subTest(msg=msg), self.assertRaises(logo.LogoError) as e:
                covers.tagline_lines(f'<svg xmlns="http://www.w3.org/2000/svg">{bad}</svg>', "t.svg")
            self.assertIn(msg, str(e.exception))
        with self.assertRaises(logo.LogoError):
            covers.tagline_lines('<svg xmlns="http://www.w3.org/2000/svg"><title>x</title></svg>', "t.svg")

    def test_dark_variant_only_changes_colors(self):
        self.assertIsNone(taglines.dark_problem(LINES, LINES.replace("#111111", "#EEEEEE")))
        self.assertIn("只能换颜色", taglines.dark_problem(LINES, LINES.replace("h50", "h51")))

    def test_strip_guides_cuts_the_whole_line(self):
        text = '<svg>\n  <rect/>\n  <g id="guides"><g><text>x</text></g></g>\n</svg>\n'
        self.assertEqual(cards.strip_guides(text), "<svg>\n  <rect/>\n</svg>\n")
        self.assertEqual(cards.strip_guides("<svg><rect/></svg>"), "<svg><rect/></svg>")
        for layer in ("<g id='guides'><image href='assets/001.png'/></g>", '<g id = "guides"/>'):
            kept = '<g data-id="guides"><path/></g>'
            self.assertEqual(cards.strip_guides(f"<svg>{kept}{layer}</svg>"), f"<svg>{kept}</svg>")

    def test_deprecated_card_config(self):
        cards.reject_config({"title": "x"})
        with self.assertRaises(logo.LogoError) as e:
            cards.reject_config({"card": {"demo": {}}})
        self.assertIn("[readme.card] 已废弃", str(e.exception))
        self.assertIn("cover select", str(e.exception))


RUBY_LINE = {"comments": [], "transform": "translate(5 90)", "inner": (
    '<!-- outline: font=x size=100 text="甲乙" bbox=4,-80,196,10 -->'
    '<path d="M0 0h1v1z"/>'
    '<g transform="translate(30 50)"><!-- outline: font=y size=33.33 text="jiǎ" bbox=-2,-30,40,6 -->'
    '<path d="M0 0h1v1z"/></g>'
    '<g transform="translate(130 50)"><!-- outline: font=y size=33.33 text="yǐ" bbox=0,-28,30,9 -->'
    '<path d="M0 0h1v1z"/></g>')}
EN_LINE = {"comments": ['<!-- outline: font=z size=48 text="AB  CD" bbox=0,-35,150,1 -->'],
           "transform": "translate(30 200)", "inner": '<path d="M0 0h1v1z"/>'}


class SloganRulesTest(unittest.TestCase):
    """标语排版规范：中 / 拼 / 英，两句之间 2 个半角空格、不加标点；拼音逐音节注在汉字下方。"""

    def test_field_order(self):
        self.assertEqual(logo.SLOGAN_FIELDS, ("中文", "拼音", "英文"))
        text = "## 标语\n- **中文**：甲乙  丙丁\n- **英文**：AB  CD\n- **拼音**：Jiǎ yǐ  bǐng dīng\n"
        self.assertEqual(list(logo.release_slogan(text)), ["中文", "拼音", "英文"])  # 旧发布的书写顺序不影响显示顺序

    def test_style_warnings(self):
        good = {"中文": "不止为正  习以成常", "拼音": "Bù zhǐ wéi zhèng  xí yǐ chéng cháng", "英文": "KeepTrue  DayForge"}
        self.assertEqual(logo.slogan_style_warnings(good, "r"), [])
        self.assertEqual(logo.slogan_style_warnings({"中文": "用 AI 写作  日日精进", "英文": "Write with AI  every day",
                                                     "拼音": "Xī’ān  yòng AI"}, "r"), [])  # 西文旁 1 个空格、隔音符都可以
        cases = {"用了标点“，”": {"中文": "不止为正，习以成常"}, "用了标点“,”": {"英文": "KeepTrue, DayForge"},
                 "用了标点“.”": {"英文": "Every day."}, "空白不规范（' '）": {"中文": "不止为正 习以成常"},
                 "空白不规范（'\\u3000'）": {"中文": "不止为正\u3000习以成常"}, "空白不规范（'   '）": {"英文": "A   B"},
                 "句数对不上": {"中文": "甲乙  丙丁", "英文": "AB"}}
        for frag, slogan in cases.items():
            with self.subTest(frag):
                (w,) = logo.slogan_style_warnings(slogan, "r")
                self.assertIn(frag, w)
                self.assertIn("2 个半角空格", w)

    def test_subslogan(self):
        head = "## 标语\n- **中文**：甲乙  丙丁\n- **拼音**：jiǎ yǐ  bǐng dīng\n"
        both = head + "- **副标语**：一句话说完\n- **副标语拼音**：yī jù huà shuō wán\n"
        self.assertEqual(logo.release_subslogan(both), {"副标语": "一句话说完", "副标语拼音": "yī jù huà shuō wán"})
        self.assertEqual(logo.release_slogan(both), logo.release_slogan(head))  # 不并入主标语
        self.assertEqual(logo.subslogan_warnings(both, "r"), [])  # 句数不必与主标语相同
        for text in (head, head + "- **副标语**：无\n- **副标语拼音**：无\n",
                     logo.template_text("release.md")):  # 旧发布没有字段、写“无”、还没填
            self.assertEqual((logo.release_subslogan(text), logo.subslogan_warnings(text, "r")), ({}, []))
        for text, frag in ((head + "- **副标语**：甲\n- **副标语**：乙\n", "最多一条"),
                           (head + "- **副标语拼音**：jiǎ\n", "没有副标语"),
                           (head + "- **副标语**：甲，乙\n", "用了标点“，”"),
                           (head + "- **副标语**：甲 乙\n", "空白不规范"),
                           (head + "- **副标语**：甲  乙\n- **副标语拼音**：jiǎ yǐ\n", "句数对不上")):
            with self.subTest(frag):
                (w,) = logo.subslogan_warnings(text, "r")
                self.assertIn(frag, w)

    def test_pinyin_case(self):
        svg = '<!-- outline: font=x text="{}" -->'
        slogan = {"中文": "源于一夏", "拼音": "yuán yú yī Xià", "英文": "Born of summer"}
        warn = lambda *t: logo.slogan_case_warnings(slogan, "".join(svg.format(x) for x in t), "x")
        self.assertEqual(warn("源于一夏", "yuan2yu2yi1", "Xia4"), [])  # 拼音字体的数字写法先还原再比
        self.assertEqual(warn("源于一夏"), [])  # 图里没有拼音
        self.assertEqual(warn("yuán yú yī Xià", "BORN OF SUMMER"), [])  # 英文可以有意全大写
        (w,) = warn("Yuan2", "yu2", "yi1", "Xia4")
        self.assertIn("大小写", w)
        self.assertEqual(logo.slogan_problems(slogan, svg.format("Yuán yú yī Xià"), "x"), [])  # 只提醒，不算对不上

    def test_numeric_slogan_and_tone_numbers(self):
        self.assertTrue(taglines.same_slogan({"拼音": "yìn Xià"}, {"拼音": "yin4 Xia4"}))
        self.assertFalse(taglines.same_slogan({"拼音": "yìn Xià"}, {"拼音": "yin4 xia4"}))
        for field, text in (("中文", "每天 24 小时"), ("英文", "Open 24 hours")):
            self.assertFalse(taglines.same_slogan({field: text}, {field: text.replace("24", "12")}))

    def test_template_example_is_lowercase(self):
        text = logo.template_text("release.md")
        self.assertIn("“bù zhǐ wéi zhèng  xí yǐ chéng cháng”", text)
        for old in ("- **拼音**：（带声调的拼音，如 Yìn Xià；没有写“无”）",
                    "- **拼音**：（带声调的拼音，逐字分写，如 Yìn xià；标语图按音节注在汉字下方；没有写“无”）"):
            self.assertEqual(logo.unfilled_placeholders("demo/releases/r1/release.md", old), [old])  # 旧模板的提示仍算没填

    def test_html_keeps_two_spaces(self):
        self.assertEqual(logo.slogan_html("甲乙  丙丁 <b>"), "甲乙&nbsp; 丙丁 &lt;b&gt;")
        self.assertEqual(logo.slogan_html("A   B"), "A&nbsp;&nbsp; B")

    def test_ruby_units(self):
        units, syl = taglines.ruby_units("不止为正  习以成常", "Bù zhǐ wéi zhèng  xí yǐ chéng cháng")
        self.assertEqual(len(units), 8)
        self.assertEqual(syl[3:5], ["zhèng", "xí"])
        units, syl = taglines.ruby_units("用 AI 写作，好", "Yòng AI xiě zuò, hǎo")  # 西文算一个单位，标点不注音
        self.assertEqual([(a, b) for a, b in units][1], (2, 4))
        self.assertEqual(syl, ["Yòng", "AI", "xiě", "zuò", "hǎo"])
        with self.assertRaises(logo.LogoError) as e:
            taglines.ruby_units("不止为正", "Bùzhǐ wéizhèng")
        self.assertIn("逐字分写", str(e.exception))
        self.assertIn("--no-ruby", str(e.exception))

    def test_font_plan(self):
        self.assertEqual(taglines.font_plan(None, ["a"]), (["a"], {}))
        self.assertEqual(taglines.font_plan("a,b", ["x"]), (["a", "b"], {}))
        self.assertEqual(taglines.font_plan("中文=a,拼音=b", []), (["a", "b"], {"中文": "a", "拼音": "b"}))
        with self.assertRaises(logo.LogoError):
            taglines.font_plan("日文=a", [])

    def test_line_geometry_composes_nested_places(self):
        g = cards.line_geometry(RUBY_LINE, "t", 1)
        self.assertTrue(g["ruby"])
        self.assertEqual(g["size"], 100)
        self.assertEqual(g["bounds"], (4, -80, 196, 59))  # 拼音 (130+30, 50+9) 叠加了嵌套平移
        self.assertFalse(cards.line_geometry(EN_LINE, "t", 2)["ruby"])
        bad = dict(RUBY_LINE, inner=RUBY_LINE["inner"] + '<rect width="1" height="1"/>')
        with self.assertRaises(logo.LogoError):
            cards.line_geometry(bad, "t", 1)

    def test_tagline_places(self):
        lines = [RUBY_LINE, EN_LINE]
        wide, h, note = cards.tagline_places(lines, "t", "wide", 640, 0)
        self.assertIsNone(note)
        self.assertAlmostEqual(wide[0][2], 0.54)  # 汉字 100 → 54
        self.assertAlmostEqual(wide[1][2], 0.54)  # 整体等比缩放
        narrow, _, _ = cards.tagline_places(lines, "t", "narrow", 360, 0)
        self.assertAlmostEqual(narrow[0][2], 0.64)
        self.assertAlmostEqual(narrow[1][2], 0.64 * cards.NARROW_BOOST)  # 窄版的英文另放大
        self.assertAlmostEqual(wide[0][1] + 0.54 * -80, 0)  # 首行上缘对齐给定的 top
        gap = (200 - 35) - (90 + 59)  # 标语图里英文上缘到注音组下缘
        self.assertAlmostEqual((wide[1][1] - 0.54 * 35) - (wide[0][1] + 0.54 * 59), gap * 0.54)


@unittest.skipUnless(HAS_RENDER and any(f.name == "Inter-Regular.ttf" for f in FONT_BINARIES), "需要 resvg、magick 与 Inter")
class TaglineLifecycleTest(unittest.TestCase):
    """从带英文标语和已选独立标语图的 r1 出发，检查发布切换与部分暂存。"""

    def setUp(self):
        ws = self.ws = Workspace(with_fonts=True)
        self.addCleanup(ws.cleanup)
        self.p = ws.new_project()
        ws.new_version()
        self.assertEqual(ws.commit("projects", "[demo] A-v001").returncode, 0)
        ws.logo("decision", "demo", "final", "--title", "定稿和标语图")
        fill_doc(self.p / "decisions" / "001-final.md")
        meta = ws.projects / "repository.toml"
        old = meta.read_text(encoding="utf-8") if meta.exists() else '[repository]\nkind = "workspace"\n'
        meta.write_text(old + '\n[readme]\ntitle = "演示仓库"\n', encoding="utf-8")
        self.release("r1", "A-v001", "Open 24 hours")
        ws.logo("tagline", "new", "demo", "hours")
        ws.logo("tagline", "version", "demo", "001", "--font", "inter")
        self.t = self.p / "taglines" / "001-hours"
        fill_doc(self.t / "tagline.md")
        fill_doc(self.t / "v001" / "notes.md")
        ws.logo("tagline", "select", "demo", "001", "v001", "--decision", "001")
        self.commit("r1")

    def release(self, rid, source, english):
        self.ws.logo("release", "demo", "--from", source)
        release = self.p / "releases" / rid
        md = release / "release.md"
        text = md.read_text(encoding="utf-8")
        for key in (*logo.SLOGAN_FIELDS, *logo.SUBSLOGAN_FIELDS):
            value = english if key == "英文" else "无"
            text = re.sub(rf"^- \*\*{key}\*\*：.*$", f"- **{key}**：{value}", text, flags=re.M)
        md.write_text(text + "\n依据：decisions/001-final.md\n", encoding="utf-8")
        fill_doc(md)
        fill_doc(release / "guide.md")

    def commit(self, rid):
        self.ws.logo("latest", "demo")
        self.ws.logo("index")
        r = self.ws.commit("projects", f"[demo] {rid}")
        self.assertEqual(r.returncode, 0, self.ws.blocked(r))

    def test_number_change_retires_previous_graphic(self):
        ws = self.ws
        latest = self.p / "latest"
        self.assertIn("Open 24 hours", (latest / "demo-tagline-latest.svg").read_text(encoding="utf-8"))
        self.release("r2", "r1", "Open 12 hours")
        self.commit("r2")
        ws.logo("export", "demo", "svg")
        self.assertIn("当前发布 r2 的标语已改", ws.logo("status", "demo").stdout)
        self.assertIn("当前发布 r2 的标语已改", ws.logo("check", "demo").stdout)
        self.assertFalse(list(latest.glob("demo-tagline-*.svg")))
        dist = self.p / "dist" / "r2"
        self.assertFalse(list((dist / "svg").glob("demo-tagline-*.svg")))
        self.assertIn("Open 12 hours", (dist / "guide.md").read_text(encoding="utf-8"))
        readme = (ws.projects / "README.md").read_text(encoding="utf-8")
        self.assertIn("Open 12 hours", readme)
        self.assertNotIn("demo-tagline-", readme)

    def test_previous_english_number_cannot_be_reinterpreted_as_a_tone(self):
        ws = self.ws
        self.release("r2", "r1", "YinXia4")
        md = self.p / "releases/r2/release.md"
        md.write_text(md.read_text().replace("**拼音**：无", "**拼音**：yìn xià"))
        ws.logo("tagline", "follow", "demo", "001", "--result", "follow", "--note", "重新排版")
        ws.logo("tagline", "version", "demo", "001", "--draft", "--font", "inter")
        fill_doc(self.t / "v002/notes.md")
        ws.logo("tagline", "select", "demo", "001", "v002", "--decision", "001")
        self.commit("bilingual")
        self.release("r3", "r2", "YinXia3")
        md = self.p / "releases/r3/release.md"
        md.write_text(md.read_text().replace("**拼音**：无", "**拼音**：yìn xià"))
        self.commit("new number")
        self.assertFalse((self.p / "latest/demo-tagline-latest.svg").exists())
        self.assertIn("不能选定", ws.logo("tagline", "select", "demo", "001", "v002",
                                         "--decision", "001", ok=False).stderr)
        ws.logo("export", "demo", "svg", "--release", "r2")
        self.assertIn("YinXia4", (self.p / "dist/r2/svg/demo-tagline-color.svg").read_text())

    def test_removed_slogan_can_be_acknowledged_and_restored(self):
        import json
        ws = self.ws
        self.release("r2", "r1", "无")
        self.commit("r2")
        follow = ("tagline", "follow", "demo", "001", "--result")
        self.assertIn("没有登记标语", ws.logo(*follow, "follow", "--note", "跟进", ok=False).stderr)
        for command in ("status", "check"):
            out = ws.logo(command, "demo").stdout
            self.assertIn("--result keep", out)
            self.assertNotIn("--result follow", out)
        ws.logo(*follow, "keep", "--note", "本次取消标语")
        self.assertIn("本次取消标语", (self.t / "tagline.md").read_text(encoding="utf-8"))
        for name in ("tagline.toml", "tagline.md"):
            ws.git("projects", "add", str(self.t / name))
            r = ws.commit("projects", "partial keep", add=False)
            self.assertIn("跟进", "\n".join(ws.blocked(r)))
            ws.git("projects", "reset", "-q", str(self.t / name))
        self.commit("keep")
        for command in ("status", "check"):
            self.assertNotRegex(ws.logo(command, "demo").stdout, "tagline follow|tagline version|标语已改")
        self.assertIn("没有登记标语", ws.logo("tagline", "version", "demo", "001", ok=False).stderr)
        self.assertFalse((self.t / "v002").exists())
        self.release("r3", "r2", "Open 24 hours")
        self.commit("r3")
        self.assertIn("当前发布 r3 的标语已改", ws.logo("status", "demo").stdout)
        self.assertIn("当前生效（r3）：独立标语图 001-hours/v001", ws.logo("tagline", "list", "demo").stdout)
        for rid in ("r1", "r3"):
            ws.logo("export", "demo", "svg", "--release", rid)
            doc = json.loads((self.p / "dist" / rid / "manifest.json").read_bytes())
            self.assertEqual(doc["targets"]["svg"]["sources"]["tagline"]["release"], "r1")

    def test_corrupt_selection_is_not_an_automatic_fallback(self):
        ws = self.ws
        groups = {"tagline": (self.t, "svg")}
        for kind, target in (("icon", "ios"), ("motion", "motion")):
            g = self.p / f"{kind}s/001-intro"
            groups[kind] = (g, target)
            ws.logo(kind, "new", "demo", "intro", *(["--uses", "app"] if kind == "icon" else []))
            ws.logo(kind, "version", "demo", "001")
            fill_doc(g / f"{kind}.md")
            fill_doc(g / "v001/notes.md")
            ws.logo(kind, "select", "demo", "001", "v001", "--decision", "001")
        self.commit("selected derived designs")
        ws.logo("export", "demo", "svg", "ios", "motion")

        def outputs():
            return {f: f.read_bytes() for name in ("dist/r1", "latest")
                    for f in (self.p / name).rglob("*") if f.is_file()}

        before = outputs()
        for kind, (group, target) in groups.items():
            config = group / f"{kind}.toml"
            original = config.read_bytes()
            for broken in (b"bad = [", original.replace(b'selected = "v001"', b'selected = false'),
                           original.replace(b'selected = "v001"', b'')):
                config.write_bytes(broken)
                for args in (("latest", "demo"), ("export", "demo", target), ("index", "--preview")):
                    with self.subTest(kind=kind, cmd=args, broken=broken[:10]):
                        self.assertIn(config.name, ws.logo(*args, ok=False).stderr)
                        self.assertEqual(before, outputs())
                config.write_bytes(original)
            svg = group / "v001" / f"{kind}.svg"
            source_bytes = svg.read_bytes()
            if kind in ("icon", "motion"):
                # 保留可解析的 SVG，验证固定副本也会拒绝不在色板内的颜色。
                svg.write_bytes(source_bytes.replace(b"<svg ", b'<svg fill="#ABCDEF" ', 1))
                self.assertIn("#ABCDEF", ws.logo("latest", "demo", ok=False).stderr)
                if kind == "icon":
                    self.assertIn("#ABCDEF", ws.logo("render", "demo", "app-icon", "--format", "svg", ok=False).stderr)
                self.assertEqual(before, outputs())
            svg.write_bytes(b"")
            for args in (("latest", "demo"), ("export", "demo", target), ("index", "--preview")):
                self.assertIn(svg.name, ws.logo(*args, ok=False).stderr)
                self.assertEqual(before, outputs())
            svg.write_bytes(source_bytes)
            for source in (group / "v001" / f"{kind}.svg", group):
                away = ws.tmp / "moved"
                source.rename(away)
                try:
                    for args in (("latest", "demo"), ("export", "demo", target), ("index", "--preview")):
                        with self.subTest(kind=kind, cmd=args, source=source.name):
                            self.assertNotEqual(ws.logo(*args, ok=False).returncode, 0)
                            self.assertEqual(before, outputs())
                finally:
                    away.rename(source)
        # 不涉及图标的导出不应要求它能被解析。
        (groups["icon"][0] / "icon.toml").write_text("bad = [")
        ws.logo("export", "demo", "svg")

    def test_failed_switch_restores_both_records_and_selections(self):
        ws = self.ws
        ws.logo("tagline", "new", "demo", "other")
        ws.logo("tagline", "version", "demo", "002", "--font", "inter")
        other = self.p / "taglines/002-other"
        fill_doc(other / "tagline.md")
        notes = other / "v001/notes.md"
        fill_doc(notes)
        cmd = ("tagline", "select", "demo", "002", "v001", "--decision", "001")
        def snapshot():
            return {f: f.read_bytes() for d in (self.t, other) for f in d.glob("tagline.*")}
        before = snapshot()
        notes.rename(ws.tmp / "missing")
        failed = ws.logo(*cmd, ok=False)
        self.assertIn("notes.md", failed.stderr)
        self.assertNotIn("已选定", failed.stdout)
        self.assertEqual(before, snapshot())
        (ws.tmp / "missing").rename(notes)
        out = ws.py("""
import indexing, taglines
from types import SimpleNamespace
save = indexing._replace
def fail(path, expected, content):
    save(path, expected, content)
    if path.parent.name == "002-other" and path.name == "tagline.md" and b"v001" in content:
        raise OSError("模拟最后一个文件替换后失败")
indexing._replace = fail
try:
    taglines.cmd_select(SimpleNamespace(slug="demo", tagline="002", version="v001", release=False, decision="001"))
except (OSError, logo.LogoError) as e:
    print(e)
""")
        self.assertIn("模拟", out)
        self.assertNotIn("已选定", out)
        self.assertEqual(before, snapshot())
        ws.logo(*cmd)
        self.commit("successful switch")
        ws.logo("tagline", "select", "demo", "--release", "--decision", "001")
        self.commit("back to release")

    def test_complete_unstaged_group_does_not_block_a_commit(self):
        ws = self.ws
        ws.logo("tagline", "new", "demo", "draft")
        logo.append_text(self.p / "brief.md", "\n补充说明。\n")
        ws.git("projects", "add", "demo/brief.md")
        r = ws.commit("projects", "[demo] update brief", add=False)
        self.assertEqual(r.returncode, 0, ws.blocked(r))
        ws.git("projects", "add", "demo/taglines/002-draft/tagline.toml")
        r = ws.commit("projects", "[demo] incomplete draft", add=False)
        self.assertIn("缺少 tagline.md", "\n".join(ws.blocked(r)))

    def test_switch_needs_both_selection_records(self):
        ws = self.ws
        ws.logo("tagline", "new", "demo", "other")
        ws.logo("tagline", "version", "demo", "002", "--font", "inter")
        other = self.p / "taglines/002-other"
        fill_doc(other / "tagline.md")
        fill_doc(other / "v001/notes.md")
        self.commit("other draft")
        ws.logo("tagline", "select", "demo", "002", "v001", "--decision", "001")
        ws.git("projects", "add", "demo/taglines/001-hours")
        r = ws.commit("projects", "partial switch", add=False)
        self.assertIn("缺少改用 002-other/v001", "\n".join(ws.blocked(r)))
        ws.logo("tagline", "select", "demo", "001", "v001", "--decision", "001")
        self.commit("round trip")

    def test_version_uses_its_staged_release_reference(self):
        ws = self.ws
        ws.logo("tagline", "version", "demo", "001")
        notes = self.t / "v002" / "notes.md"
        fill_doc(notes)
        valid = notes.read_text(encoding="utf-8")
        notes.write_text(valid.replace("**标语登记于**: r1", "**标语登记于**: r9"), encoding="utf-8")
        ws.git("projects", "add", "demo/taglines/001-hours/v002")
        notes.write_text(valid, encoding="utf-8")
        r = ws.commit("projects", "[demo] wrong reference", add=False)
        self.assertIn("依据 r9 登记的标语", "\n".join(ws.blocked(r)))


@unittest.skipUnless(HAS_RENDER and {"Inter-Regular.ttf", "SourceHanSansSC-Bold.otf"} <= {f.name for f in FONT_BINARIES},
                     "需要 resvg、magick、Inter 与思源黑体")
class RubyTaglineTest(unittest.TestCase):
    """注音起稿：按中 / 拼 / 英排，拼音逐音节居中注在汉字下方并与汉字合成一行；check 仍核对得上登记的标语。"""

    @classmethod
    def setUpClass(cls):
        ws = cls.ws = Workspace(with_fonts=True)
        p = cls.p = ws.new_project()
        ws.new_version()
        assert ws.commit("projects", "[demo] A-v001").returncode == 0
        ws.logo("decision", "demo", "finalize-a-v001", "--title", "定稿")
        fill_doc(next((p / "decisions").glob("*.md")))
        ws.logo("release", "demo", "--from", "A-v001")
        r1 = p / "releases" / "r1"
        (r1 / "layouts" / "primary.svg").write_text(TRIANGLE.format(c=PRIMARY), encoding="utf-8")
        md = r1 / "release.md"
        text = md.read_text(encoding="utf-8")
        for key, value in (("中文", "日日精进  一起向前"), ("拼音", "Rì rì jīng jìn  yì qǐ xiàng qián"),
                           ("英文", "Better  every day")):
            text = "\n".join(f"- **{key}**：{value}" if line.startswith(f"- **{key}**：（") else line
                             for line in text.splitlines()) + "\n"
        md.write_text(text + "\n依据：decisions/001-finalize-a-v001.md\n", encoding="utf-8")
        fill_doc(md)
        fill_doc(r1 / "guide.md")
        meta = ws.projects / "repository.toml"
        old = meta.read_text(encoding="utf-8") if meta.exists() else '[repository]\nkind = "workspace"\n'
        meta.write_text(old + '\n[readme]\ntitle = "演示仓库"\n', encoding="utf-8")
        ws.logo("tagline", "new", "demo", "ruby", "--title", "注音标语")
        cls.out = ws.logo("tagline", "version", "demo", "001", "--font",
                          "中文=source-han-sans-sc-bold,拼音=source-han-sans-sc-bold,英文=inter").stdout
        cls.svg = (p / "taglines" / "001-ruby" / "v001" / "tagline.svg").read_text(encoding="utf-8")

    @classmethod
    def tearDownClass(cls):
        cls.ws.cleanup()

    def test_ruby_line_and_order(self):
        lines = covers.tagline_lines(self.svg, "t")
        self.assertEqual(len(lines), 2)  # 注音组一行，英文一行
        texts = re.findall(r'text="([^"]*)"', self.svg)
        self.assertEqual(texts[0], "日日精进  一起向前")
        self.assertEqual(texts[1:9], "Rì rì jīng jìn yì qǐ xiàng qián".split())
        self.assertEqual(texts[9], "Better  every day")
        self.assertNotIn("不一致", self.out)
        slogan = {"中文": "日日精进  一起向前", "拼音": "Rì rì jīng jìn  yì qǐ xiàng qián", "英文": "Better  every day"}
        self.assertEqual(logo.slogan_problems(slogan, self.svg, "t", "tagline"), [])  # 逐音节转曲仍只放登记的标语

    def test_syllables_centered_under_characters(self):
        tracking = float(re.search(r'text="日日精进  一起向前"', self.svg) and
                         re.search(r"tracking=([\d.]+)", self.svg).group(1))
        spans = logo.glyph_spans("source-han-sans-sc-bold", "日日精进  一起向前", 100, tracking)
        chars = [(a + b) / 2 for cl, a, b in spans if cl not in (4, 5)]
        marks = re.findall(r'<g transform="translate\(([-\d.]+) [-\d.]+\)">\s*<!-- outline:[^>]*size=33\.33[^>]*'
                           r'bbox=([-\d.]+),[^,]+,([-\d.]+),', self.svg)
        self.assertEqual(len(marks), 8)
        for c, (tx, x0, x1) in zip(chars, marks):
            self.assertAlmostEqual(float(tx) + (float(x0) + float(x1)) / 2, c, delta=0.02)

    def test_no_ruby_starts_line_by_line(self):
        self.ws.logo("tagline", "version", "demo", "001", "--draft", "--no-ruby", "--font",
                     "中文=source-han-sans-sc-bold,拼音=source-han-sans-sc-bold,英文=inter")
        svg = (self.p / "taglines" / "001-ruby" / "v002" / "tagline.svg").read_text(encoding="utf-8")
        self.assertEqual(len(covers.tagline_lines(svg, "t")), 3)  # 中 / 拼 / 英各一行
        self.assertEqual(re.findall(r'text="([^"]*)"', svg),
                         ["日日精进  一起向前", "Rì rì jīng jìn  yì qǐ xiàng qián", "Better  every day"])

    def test_check_and_readme(self):
        self.ws.logo("latest", "demo")
        self.ws.logo("index")
        out = self.ws.logo("check").stdout
        self.assertNotIn("标语不合规范", out)
        self.assertNotIn("对不上", out)
        readme = (self.ws.projects / "README.md").read_text(encoding="utf-8")
        self.assertIn("<b>日日精进&nbsp; 一起向前</b><br><sub>Rì rì jīng jìn&nbsp; yì qǐ xiàng qián</sub><br>Better&nbsp; every day",
                      readme)

    def test_version_follows_pinyin_case_change(self):
        """新发布只把拼音改成小写：标语图照常生效，但提醒跟进；跟进后 --draft 按新发布的写法起稿。"""
        ws, p = self.ws, self.p
        for f in (p / "taglines").rglob("*.md"):
            fill_doc(f)
        ws.logo("tagline", "select", "demo", "001", "v001", "--decision", "001")
        ws.logo("latest", "demo")
        ws.logo("index")
        r = ws.commit("projects", "[demo] release r1")
        self.assertEqual(r.returncode, 0, ws.blocked(r))
        ws.logo("release", "demo", "--from", "r1")
        md = p / "releases" / "r2" / "release.md"
        md.write_text(md.read_text(encoding="utf-8").replace("- **拼音**：Rì rì", "- **拼音**：rì rì"), encoding="utf-8")
        out = ws.logo("check", ok=False).stdout
        self.assertIn("当前发布 r2 的标语已改", out)
        self.assertNotIn("大小写", out)  # 由跟进流程处理，不重复提醒
        self.assertIn("独立标语图 001-ruby/v001", ws.logo("tagline", "list", "demo").stdout)  # 跟进前旧图照常生效
        toml = p / "taglines" / "001-ruby" / "tagline.toml"
        before = toml.read_bytes()
        ws.logo("tagline", "follow", "demo", "001", "--result", "keep", "--note", "先不改")
        self.assertNotRegex(ws.logo("check", ok=False).stdout, "大小写|标语已改")  # 用户决定不跟进后不再提醒
        toml.write_bytes(before)
        ws.logo("tagline", "follow", "demo", "001", "--result", "follow", "--note", "一起改小写")
        for args, warned in (((), True), (("--draft", "--font", "中文=source-han-sans-sc-bold,"
                                           "拼音=source-han-sans-sc-bold,英文=inter"), False)):
            out = ws.logo("tagline", "version", "demo", "001", "--from", "v001").stdout if not args else \
                ws.logo("tagline", "version", "demo", "001", *args).stdout
            vid = re.search(r"001-ruby/(v\d+)", out).group(1)
            ws.logo("tagline", "select", "demo", "001", vid, "--decision", "001")
            with self.subTest(vid):
                (self.assertIn if warned else self.assertNotIn)("大小写", ws.logo("check", ok=False).stdout)
        svg = (p / "taglines" / "001-ruby" / vid / "tagline.svg").read_text(encoding="utf-8")
        self.assertEqual(re.findall(r'text="([^"]*)"', svg)[1:3], ["rì", "rì"])


@unittest.skipUnless(HAS_RENDER and any(f.name == "Inter-Regular.ttf" for f in FONT_BINARIES), "需要 resvg、magick 与 Inter")
class ReadmeCoverTest(unittest.TestCase):
    """首页展示卡是 readme 平台的封面（宣传资料）：起稿沿用原卡片版式，设为首页头图须引用决策记录，
    latest/ 中的卡片是设计稿去掉参考线；标志与标语只能来自发布与生效的标语图。"""

    @classmethod
    def setUpClass(cls):
        ws = cls.ws = Workspace(with_fonts=True)
        p = cls.p = ws.new_project()
        toml = p / "project.toml"
        toml.write_text(toml.read_text(encoding="utf-8").replace("[fonts]\nused = []", '[fonts]\nused = ["inter"]'),
                        encoding="utf-8")
        ws.new_version()
        assert ws.commit("projects", "[demo] A-v001").returncode == 0
        ws.logo("decision", "demo", "finalize-a-v001", "--title", "定稿")
        fill_doc(next((p / "decisions").glob("*.md")))
        ws.logo("release", "demo", "--from", "A-v001")
        r1 = p / "releases" / "r1"
        (r1 / "layouts" / "primary.svg").write_text(TRIANGLE.format(c=PRIMARY), encoding="utf-8")
        md = r1 / "release.md"
        text = md.read_text(encoding="utf-8")
        for key, value in (("中文", "无"), ("英文", "Open 24 hours"), ("拼音", "Rì rì jīng jìn")):
            text = "\n".join(f"- **{key}**：{value}" if line.startswith(f"- **{key}**：（") else line
                             for line in text.splitlines()) + "\n"
        md.write_text(text + "\n依据：decisions/001-finalize-a-v001.md\n", encoding="utf-8")
        fill_doc(md)
        fill_doc(r1 / "guide.md")
        guide = (r1 / "guide.md").read_text(encoding="utf-8")
        (r1 / "guide.md").write_text(re.sub(r"(?m)^- \*\*最小尺寸\*\*：.*$", "- **最小尺寸**：主标志宽度不小于 150px（印刷 40mm）。",
                                            guide), encoding="utf-8")
        cls.meta = ws.projects / "repository.toml"
        old = cls.meta.read_text(encoding="utf-8") if cls.meta.exists() else '[repository]\nkind = "workspace"\n'
        cls.meta.write_text(old + '\n[readme]\ntitle = "演示仓库"\nnotice = "授权图样：demo/releases/r1"\n',
                            encoding="utf-8")
        ws.logo("latest", "demo")
        cls.commit("[demo] release r1")
        # 标语图：Inter 转曲起稿（两行），另附深色版
        ws.logo("tagline", "new", "demo", "stacked", "--title", "两行标语")
        cls.t = p / "taglines" / "001-stacked"
        fill_doc(cls.t / "tagline.md")
        ws.logo("tagline", "version", "demo", "001")
        fill_doc(cls.t / "v001" / "notes.md")
        out = ws.logo("tagline", "dark", "demo", "001", "v001", "--map", "ink=secondary").stdout
        assert "已生成深色版" in out, out
        ws.logo("decision", "demo", "tagline", "--title", "标语图")
        fill_doc(next((p / "decisions").glob("002-*.md")))
        ws.logo("tagline", "select", "demo", "001", "v001", "--decision", "002")
        ws.logo("latest", "demo")
        cls.commit("[demo] tagline")
        # 首页头图封面
        out = ws.logo("cover", "new", "demo", "home", "--platforms", "readme,readme-narrow", "--title", "首页",
                      "--background", "secondary", "--rule", "primary", "--dark-background", "ink",
                      "--dark-rule", "primary").stdout
        assert "cover select demo 001 --readme" in out, out
        cls.c = p / "covers" / "001-home"
        fill_doc(cls.c / "cover.md")
        ws.logo("decision", "demo", "readme-cover", "--title", "首页头图")
        fill_doc(next((p / "decisions").glob("003-*.md")))
        cls.not_live = ws.logo("cover", "select", "demo", "001", "--readme", "--decision", "003", ok=False).stderr
        ws.logo("cover", "status", "demo", "001", "live")
        cls.selected = ws.logo("cover", "select", "demo", "001", "--readme", "--decision", "003").stdout
        cls.snippet = ws.logo("latest", "demo").stdout
        cls.commit("[demo] readme cover")

    @classmethod
    def commit(cls, msg: str):
        cls.ws.logo("index")
        r = cls.ws.commit("projects", msg)
        assert r.returncode == 0, cls.ws.blocked(r)

    @classmethod
    def tearDownClass(cls):
        cls.ws.cleanup()

    def tearDown(self):  # 每个用例结束后撤销未提交的改动
        self.ws.git("projects", "reset", "-q", "--hard")
        self.ws.git("projects", "clean", "-qfd")

    def design(self, name: str = "readme") -> str:
        return (self.c / f"{name}.svg").read_text(encoding="utf-8")

    def blocked(self, *frags: str):
        self.ws.logo("index", ok=False)
        r = self.ws.commit("projects", "x")
        self.assertNotEqual(r.returncode, 0, "应被拦截")
        text = "\n".join(self.ws.blocked(r))
        for f in frags:
            self.assertIn(f, text)

    def test_starter_reuses_card_layout(self):
        self.assertEqual(sorted(f.name for f in self.c.glob("*.svg")),
                         ["readme-narrow.dark.svg", "readme-narrow.svg", "readme.dark.svg", "readme.svg"])
        light, dark = self.design(), self.design("readme.dark")
        self.assertIn('viewBox="0 0 1280 600" role="img" aria-label="Demo 宣传图"', light)
        self.assertIn('rx="32" fill="#666666"', light)  # 底色 secondary，圆角沿用原卡片
        self.assertIn('<rect x="616" y="', light)  # 朱色短线位置：居中 48 宽
        self.assertIn('<g id="tagline" data-source="taglines/001-stacked/v001">', light)
        self.assertIn('<g id="tagline" data-source="taglines/001-stacked/v001" data-mode="dark">', dark)
        self.assertEqual(re.findall(r'data-line="(\d)"', light), ["1", "2"])
        self.assertNotIn("标语图起稿", light)  # 只随行带走转曲记录，其他注释不进封面
        # 方形主版放进 860×300 的框：平移后按框嵌入（与原卡片的嵌套 <svg> 一样等比居中）
        self.assertRegex(light, r'<g id="logo" data-release="r1" data-layout="primary" data-mode="color" '
                                r'transform="translate\(490 [\d.]+\)"><svg [^>]*width="300" height="300"')
        self.assertIn('fill="#111111"', dark)  # 深色稿底色 ink
        self.assertNotIn('data-mode="dark"', light)
        self.assertIn("须已上线", self.not_live)
        self.assertIn("已把 001-home 设为 demo 的首页头图", self.selected)
        self.assertIn('readme = "decisions/003-readme-cover.md"', (self.c / "cover.toml").read_text(encoding="utf-8"))
        self.assertIn("设为首页头图\n- **决策**：decisions/003-readme-cover.md", (self.c / "cover.md").read_text(encoding="utf-8"))

    def test_latest_cards_are_designs_without_guides(self):
        latest = self.p / "latest"
        self.assertEqual(sorted(f.name for f in latest.glob("demo-card*")),
                         ["demo-card-dark-latest.svg", "demo-card-latest.svg",
                          "demo-card-narrow-dark-latest.svg", "demo-card-narrow-latest.svg"])
        for name, design in (("demo-card-latest.svg", "readme"), ("demo-card-narrow-dark-latest.svg", "readme-narrow.dark")):
            data = (latest / name).read_text(encoding="utf-8")
            self.assertEqual(data, cards.strip_guides(self.design(design)))
            self.assertNotIn('id="guides"', data)
        self.assertIn(f"<!-- {cards.PROMO_NOTE} -->\n<picture>", self.snippet)  # 引用片段注明宣传资料
        readme = (self.ws.projects / "README.md").read_text(encoding="utf-8")
        self.assertIn('<img src="demo/latest/demo-card-latest.svg" alt="Demo 宣传图" width="100%">', readme)
        self.assertIn('srcset="demo/latest/demo-card-narrow-dark-latest.svg"', readme)
        self.assertIn("点击表内标志打开主版 SVG 原件。表格上方的展示卡仅供宣传，不能用作标志或标志组合。", readme)
        self.assertNotIn('height="200"', readme)  # 展示卡取代头图
        self.assertNotIn("demo-tagline-latest.svg", readme)  # 也取代头图下的标语图
        # 手改 latest/ 中的卡片：与封面对不上，提交被拦截
        f = latest / "demo-card-latest.svg"
        f.write_text(f.read_text(encoding="utf-8").replace("#666666", "#111111", 1), encoding="utf-8")
        self.blocked("demo-card-latest.svg", "首页头图的封面")

    def test_table_logo_respects_minimum_width_in_the_guide(self):
        # 信息表里的主版默认高 96，指南规定的最小宽度更大时放大。提交检查以暂存区中的指南为准。
        ws, readme, guide = self.ws, self.ws.projects / "README.md", self.p / "releases/r1/guide.md"
        row = 'alt="Demo" height="{}"></a><br><br><sub>点击表内标志打开主版'
        text = readme.read_text(encoding="utf-8")
        self.assertIn('<td colspan="2" align="center"><br><a href="demo/latest/demo-primary-latest.svg">', text)
        self.assertIn('media="(max-width: 1080px)" srcset="demo/latest/demo-card-narrow-latest.svg"', text)
        self.assertIn('media="(max-width: 1080px) and (prefers-color-scheme: dark)"', text)
        self.assertIn('media="(max-width: 1080px)"', self.snippet)
        check = ("check", "--scope", "projects", "--staged")
        self.assertIn(row.format(150), readme.read_text(encoding="utf-8"))
        with guide.open("a", encoding="utf-8") as f:
            f.write("\n## 勘误\n最小尺寸待重新核定。\n")
        ws.logo(*check)
        ws.git("projects", "add", "demo/releases/r1/guide.md")
        self.assertIn("README.md 不是最新", ws.logo(*check, ok=False).stdout)
        for args in (("index", "--preview"), ("index",), ("check",)):
            self.assertIn("无法确定主标志最小宽度", ws.logo(*args).stdout)
        self.assertIn(row.format(96), readme.read_text(encoding="utf-8"))  # 读不到明确的规定，用默认高度

    def test_card_minimum_in_crlf_guide_matches_staged_readme(self):
        ws = self.ws
        guide = self.p / "releases/r1/guide.md"
        data = guide.read_text().replace("**最小尺寸**：主标志", "**最小尺寸**：\n  主标志")
        guide.write_bytes(data.replace("\n", "\r\n").encode())
        self.assertNotIn("无法确定主标志最小宽度", ws.logo("index", "--preview").stdout)
        ws.git("projects", "add", "demo/releases/r1/guide.md")
        # 已提交的演示指南只允许追加。这里直接对照两种读取方式，不改写其提交历史。
        code = "print(next(s for s in logo.build_readme().splitlines() if '点击表内标志' in s))"
        working = ws.py(code)
        self.assertIn('height="150"', working)
        self.assertEqual(ws.py("logo.STAGED_CHECK = True;" + code), working)

    def test_invalid_card_canvas_stops_index_and_latest_before_writing(self):
        ws = self.ws
        latest = self.p / "latest"
        readme = ws.projects / "README.md"

        def outputs():
            return {f: f.read_bytes() for f in (readme, ws.projects / "PROJECTS.md", *latest.glob("*"))}

        before = outputs()
        # 两处都有待更新内容，最后一份深色稿损坏也不能先写入其他成品。
        self.meta.write_text(self.meta.read_text().replace("演示仓库", "新标题"))
        wide = self.c / "readme.svg"
        wide.write_text(self.design().replace("0 0 1280 600", "0,0,1280,600", 1))
        for name, old, new, reason in (
            ("readme", "0,0,1280,600", "0 0 0 600", "viewBox"),
            ("readme-narrow", "0 0 720 608", "0 0 720 600", "viewBox 须为 0 0 720 608"),
            ("readme.dark", "<svg ", '<svg width="1280" ', "width/height"),
            ("readme-narrow.dark", '<g id="content">', '<g id="content"><svg viewBox="0 0 1 -1"/>', "viewBox"),
            ("readme", '<g id="content">', '<g id="content"><animate attributeName="opacity" dur="1s"/>', "静态封面"),
            ("readme-narrow", '<g id="content">', '<g id="content"><g style="transition:fill 1s"/>', "静态封面"),
            ("readme.dark", '<g id="content">', '<g id="content"><use xmlns:xlink="http://www.w3.org/1999/xlink" '
             'href="#a" xlink:href="#b"/>', "href 冲突"),
            ("readme-narrow.dark", '<g id="content">', '<g id="content"><image href="assets/001.png"/>', "只能用矢量"),
            ("readme", '<g id="content">', '<g id="content"><rect fill="#123456" width="5" height="5"/>', "#123456"),
            ("readme", '<g id="content">', '<g id="content"><g id="guides"/>', "无法完整移除参考线"),
        ):
            path = self.c / f"{name}.svg"
            original = self.design(name)
            self.assertIn(old, original)
            path.write_text(original.replace(old, new, 1))
            for args in (("index",), ("latest", "demo")):
                with self.subTest(name=name, args=args):
                    result = ws.logo(*args, ok=False)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn(path.name, result.stderr)
                    self.assertIn(reason, result.stderr)
                    self.assertEqual(outputs(), before)
            path.write_text(original)
        ws.logo("latest", "demo")
        ws.logo("index")
        self.assertIn("新标题", readme.read_text())
        self.assertEqual((latest / "demo-card-latest.svg").read_text(), cards.strip_guides(self.design()))

    def test_committed_dark_variant_cannot_be_overwritten(self):
        dark = self.t / "v001" / "tagline.dark.svg"
        before = dark.read_bytes()
        r = self.ws.logo("tagline", "dark", "demo", "001", "v001", "--map", "ink=primary", ok=False)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("提交后冻结", r.stderr)
        self.assertEqual(dark.read_bytes(), before)
        self.assertEqual(self.ws.git("projects", "diff", "--name-only").stdout, "")

    def test_tagline_lines_move_but_do_not_change(self):
        good = self.design()
        moved = re.sub(r'(data-line="2" transform=")[^"]*"', r'\1translate(100 500) scale(0.3)"', good, count=1)
        (self.c / "readme.svg").write_text(moved, encoding="utf-8")
        self.ws.logo("latest", "demo")
        self.ws.logo("index")
        r = self.ws.commit("projects", "[demo] 挪动标语第 2 行")
        self.assertEqual(r.returncode, 0, self.ws.blocked(r))
        self.ws.git("projects", "reset", "-q", "--hard", "HEAD~1")
        cases = {
            "标语第 1 行与": re.sub(r'(data-line="1".*?fill=")#111111', r"\1#00897B", good, count=1, flags=re.S),
            "缺少第 2 行": re.sub(r'<g data-line="2".*?</g>', "", good, count=1, flags=re.S),
            "不能带 opacity": good.replace('<g id="tagline"', '<g id="tagline" opacity="0.5"', 1),
            "data-mode 只能": good.replace('<g id="tagline"', '<g id="tagline" data-mode="mono"', 1),
        }
        for msg, text in cases.items():
            with self.subTest(msg=msg):
                self.assertNotEqual(text, good)
                (self.c / "readme.svg").write_text(text, encoding="utf-8")
                self.assertIn(msg, self.ws.logo("check", ok=False).stdout)

    def test_promo_rules(self):
        good = self.design()
        content = '<g id="content">'
        cases = {
            "只能用矢量": good.replace(content, content + '<image href="assets/001-x.png" width="1" height="1"/>', 1),
            "#123456": good.replace(content, content + '<rect width="1" height="1" fill="#123456"/>', 1),
            "只能来自标语分组": good.replace(content, content + '<!-- outline: font=inter size=10 text="Open 24 hours" -->', 1),
            "不能自排": good.replace(content, content + '<!-- outline: font=inter size=10 text="Open 24" -->'
                                             '<!-- outline: font=inter size=10 text="hours" -->', 1),
        }
        for msg, text in cases.items():
            with self.subTest(msg=msg):
                (self.c / "readme.svg").write_text(text, encoding="utf-8")
                self.assertIn(msg, self.ws.logo("check", ok=False).stdout)
        (self.c / "readme.svg").write_text(good, encoding="utf-8")
        (self.c / "readme-narrow.dark.svg").unlink()  # 有深色稿时每个首页头图画幅都要有
        self.assertIn("缺少 readme-narrow.dark.svg", self.ws.logo("check", ok=False).stdout)

    def test_styles_and_guide_references_match_latest_and_hook(self):
        good = self.design()
        source = self.c / "readme.svg"
        content = '<g id="content">'
        layer = good.index(">", good.index('<g id="guides"')) + 1
        with_definition = good[:layer] + '<defs><path id="temporary"/></defs>' + good[layer:]
        for part, problem in (
            ('<rect style="fill /* accent */ : #ff0000"/>', "#ff0000"),
            ('<style>.title{fill /* accent */ : #ff0000}</style>', "#ff0000"),
            ('<rect style="transition /*real*/ : fill 1s"/>', "静态封面"),
            ('<use href="#temporary"/>', "#temporary"),
            ('<rect clip-path="url(#temporary)"/>', "#temporary"),
        ):
            with self.subTest(part=part):
                source.write_text(with_definition.replace(content, content + part, 1))
                self.assertIn(problem, self.ws.logo("latest", "demo", ok=False).stderr)
                self.assertIn(problem, self.ws.logo("check", ok=False).stdout)
        source.write_text(good[:layer] + '<animate attributeName="fill" dur="1s"/>' + good[layer:])
        self.assertIn("静态封面", self.ws.logo("latest", "demo", ok=False).stderr)
        part = """<rect style="--label:'transition: blue'; fill /* accent */ : #00897B"/>"""
        source.write_text(good.replace(content, content + part, 1))
        self.ws.logo("latest", "demo")
        self.ws.logo("index")
        result = self.ws.commit("projects", "[demo] static card style")
        self.assertEqual(result.returncode, 0, self.ws.blocked(result))
        self.ws.git("projects", "reset", "-q", "--hard", "HEAD~1")

    def test_selection_rules(self):
        ws = self.ws
        base = self.meta.read_text(encoding="utf-8")
        self.meta.write_text(base + '\n[readme.hero]\ndemo = "motion:001"\n', encoding="utf-8")
        self.assertIn("头图只记一处", ws.logo("check", ok=False).stdout)
        self.meta.write_text(base + '\n[readme.card.demo]\nfonts = { "英文" = "inter" }\nlight = { background = "ink", text = ["primary"] }\n',
                             encoding="utf-8")
        self.assertIn("[readme.card] 已废弃", ws.logo("index", ok=False).stderr)
        self.meta.write_text(base, encoding="utf-8")
        for args in (("archived",), ("draft",), ("live", "--on", "readme-narrow")):  # 首页头图要一直在线
            with self.subTest(args=args):
                self.assertIn("须在 readme 上保持上线", ws.logo("cover", "status", "demo", "001", *args, ok=False).stderr)
        toml = self.c / "cover.toml"
        live = toml.read_text(encoding="utf-8")
        toml.write_text(live.replace('status = "live"', 'status = "draft"'), encoding="utf-8")  # 手改也查得到
        self.assertIn("首页头图须已上线", ws.logo("check", ok=False).stdout)
        toml.write_text(live, encoding="utf-8")
        self.assertIn("已是首页头图", ws.logo("cover", "select", "demo", "001", "--readme", "--decision", "003", ok=False).stderr)
        out = ws.logo("cover", "select", "demo", "--readme", "--clear", "--decision", "003").stdout
        self.assertIn("已取消首页头图 001-home", out)
        ws.logo("latest", "demo")
        self.assertFalse(list((self.p / "latest").glob("demo-card*")))
        ws.logo("index")
        readme = (ws.projects / "README.md").read_text(encoding="utf-8")
        self.assertIn('height="200"', readme)  # 改回静态主版头图
        self.assertIn("demo-tagline-latest.svg", readme)  # 头图下方恢复标语图

    def test_notice_does_not_list_promo_material(self):
        out = self.ws.logo("check").stdout
        self.assertIn("标语图 001-stacked/v001", out)  # 标语图属于品牌识别，提醒是否纳入授权
        self.assertNotIn("001-home", out)  # 宣传资料不提醒补授权
        self.assertNotIn("封面", out)

    def test_effective_card_source_only_uses_the_staged_release(self):
        ws = self.ws
        ws.logo("release", "demo", "--from", "r1")
        md = self.p / "releases/r2/release.md"
        logo.append_text(md, "\n依据：decisions/001-finalize-a-v001.md\n")
        fill_doc(md)
        fill_doc(md.parent / "guide.md")
        ws.logo("cover", "sync-logo", "demo", "001")
        ws.logo("latest", "demo")
        ws.logo("index")
        ws.git("projects", "add", "-A")
        check = ("check", "--scope", "projects", "--staged")
        tree = lambda: ws.git("projects", "write-tree").stdout
        valid = tree()
        ws.logo(*check)
        original = md.read_text(encoding="utf-8")
        md.write_text(original.replace("Open 24 hours", "Open 12 hours"), encoding="utf-8")
        with self.subTest(staged=24, worktree=12):
            ws.logo(*check)
            self.assertEqual(tree(), valid)

        # 调整登记并刷新固定副本和首页，展示卡的旧标语分组仍指向原来的冻结稿。
        ws.logo("latest", "demo")
        ws.logo("index")
        self.assertIn("Open 12 hours", (ws.projects / "README.md").read_text(encoding="utf-8"))
        self.assertIn("Open 24 hours", self.design())
        ws.git("projects", "add", "-A")
        stale = tree()
        self.assertIn("当前生效的标语图", ws.logo(*check, ok=False).stdout)
        md.write_text(original, encoding="utf-8")
        self.assertEqual(tree(), stale)
        r = ws.commit("projects", "stale tagline", add=False)
        if r.returncode == 0:
            ws.git("projects", "reset", "-q", "--soft", "HEAD~1")
        self.assertIn("当前生效的标语图", "\n".join(ws.blocked(r)))
        self.assertEqual(tree(), stale)

    def test_card_fingerprints_only_use_staged_artwork(self):
        ws = self.ws
        logo.append_text(self.p / "brief.md", "\n追加说明。\n")
        ws.git("projects", "add", "demo/brief.md")
        tree = ws.git("projects", "write-tree").stdout
        check = ("check", "--scope", "projects", "--staged")
        ws.logo(*check)
        # 工作区改了标志、标语和画幅稿，暂存区仍然合法。完全未暂存的封面也不能干扰本次检查。
        ws.logo("cover", "new", "demo", "draft", "--platforms", "readme")
        (self.p / "releases/r1/layouts/primary.svg").write_text(TRIANGLE.format(c="#666666"), encoding="utf-8")
        for f in (self.t / "v001/tagline.svg", self.t / "v001/tagline.dark.svg"):
            f.write_text(f.read_text(encoding="utf-8").replace("24", "12"), encoding="utf-8")
        (self.c / "readme.svg").write_bytes(b"<unfinished")
        self.assertEqual(tree, ws.git("projects", "write-tree").stdout)
        ws.logo(*check)

    def test_missing_referenced_artwork_blocks_refresh(self):
        ws = self.ws
        before = {f: f.read_bytes() for f in (self.p / "latest").iterdir()}
        for f in (self.t / "v001/tagline.dark.svg", self.t / "v001/tagline.svg"):
            original = f.read_bytes()
            f.unlink()
            try:
                for args in (("latest", "demo"), ("index", "--preview")):
                    with self.subTest(file=f.name, command=args):
                        result = ws.logo(*args, ok=False)
                        self.assertNotEqual(result.returncode, 0)
                        self.assertIn(f.name, result.stderr)
                        self.assertEqual(before, {x: x.read_bytes() for x in (self.p / "latest").iterdir()})
            finally:
                f.write_bytes(original)

    def test_committed_selection_cannot_vanish_with_its_directory(self):
        self.c.rename(self.ws.tmp / "absent-cover")
        (self.p / "latest" / "demo-card-latest.svg").unlink()
        for args in (("latest", "demo"), ("index", "--preview")):
            result = self.ws.logo(*args, ok=False)
            self.assertIn("001-home/cover.toml", result.stderr)
            self.assertEqual(len(list((self.p / "latest").glob("demo-card*"))), 3)

    def switch_card(self):
        ws = self.ws
        # 此类共用一次起稿。只在隔离仓库临时推进 HEAD，失败时也要还原夹具。
        head = ws.git("projects", "rev-parse", "HEAD").stdout.strip()
        cache = ws.root / ".cache/index-outputs.json"
        self.addCleanup(cache.write_bytes, cache.read_bytes())
        self.addCleanup(ws.git, "projects", "reset", "-q", "--hard", head)
        ws.logo("decision", "demo", "switch", "--title", "更换头图")
        fill_doc(self.p / "decisions/004-switch.md")
        ws.logo("cover", "new", "demo", "next", "--platforms", "readme", "--background", "secondary")
        second = self.p / "covers/002-next"
        fill_doc(second / "cover.md")
        ws.logo("cover", "status", "demo", "002", "live")
        ws.logo("cover", "select", "demo", "002", "--readme", "--decision", "004")
        ws.logo("latest", "demo")
        ws.logo("index")
        ws.git("projects", "add", "-A")
        return second

    def test_switch_and_clear_require_both_records_and_decisions_in_the_commit(self):
        ws = self.ws
        second = self.switch_card()

        def omit(path):
            r = ws.git("projects", "commit", "--only", "-qm", "incomplete", "--", ".",
                       f":(exclude)demo/{path}", ok=False)
            self.assertNotEqual(r.returncode, 0, path)
            self.assertIn(path, "\n".join(ws.blocked(r)))

        omit("covers/001-home/cover.md")
        omit("covers/002-next/cover.md")
        omit("decisions/004-switch.md")
        # 只交新卡的选定和取消，看似最终配置没变，也不能漏掉原卡的撤下。
        selected = {f: f.read_bytes() for f in second.glob("cover.*")}
        ws.logo("cover", "select", "demo", "--readme", "--clear", "--decision", "004")
        ws.git("projects", "reset", "-q", "--", "demo/covers/001-home", "demo/latest", "README.md")
        ws.git("projects", "add", str(second))
        self.assertIn("001-home/cover.md", ws.logo("check", "--scope", "projects", "--staged", ok=False).stdout)
        for f, data in selected.items():
            f.write_bytes(data)
        ws.git("projects", "add", "-A")
        md = self.c / "cover.md"
        full = md.read_bytes()
        for bad in (full.replace(b"004-switch", b"003-readme-cover"), full.replace(b"002-next", b"003-other")):
            md.write_bytes(bad)
            ws.git("projects", "add", str(md))
            md.write_bytes(full)
            self.assertIn("cover.md", ws.logo("check", "--scope", "projects", "--staged", ok=False).stdout)
        ws.git("projects", "add", str(md))
        old = (second / "cover.md").read_bytes()
        (second / "cover.md").write_bytes(b"")  # 只核对暂存树
        r = ws.commit("projects", "switch", add=False)
        self.assertEqual(r.returncode, 0, ws.blocked(r))
        (second / "cover.md").write_bytes(old)
        ws.logo("decision", "demo", "clear", "--title", "取消头图")
        fill_doc(self.p / "decisions/005-clear.md")
        ws.logo("cover", "select", "demo", "--readme", "--clear", "--decision", "005")
        ws.logo("latest", "demo")
        ws.logo("index")
        ws.git("projects", "add", "-A")
        omit("covers/002-next/cover.md")
        omit("decisions/005-clear.md")
        self.commit("clear")

    def test_clear_after_historical_incomplete_switch_and_repeated_selection(self):
        ws = self.ws
        old = (self.c / "cover.md").read_bytes()
        self.switch_card()
        (self.c / "cover.md").write_bytes(old)
        # 仅为模拟旧版钩子放行的历史。当前选定以 HEAD 的配置为准。
        ws.git("projects", "commit", "--no-verify", "-qam", "legacy incomplete switch")
        with (self.c / "cover.md").open("a") as f:
            f.write("\n补记历史。此前换用 002-next，依据 decisions/004-switch.md。\n")
        self.commit("document the historical switch without repeating it")
        ws.logo("cover", "select", "demo", "--readme", "--clear", "--decision", "004")
        ws.logo("latest", "demo")
        ws.logo("index", "--preview")
        self.assertFalse(list((self.p / "latest").glob("demo-card*")))
        self.commit("clear legacy card")
        for target in ("001", "002", "001", "--clear", "002", "--clear"):
            ws.logo("cover", "select", "demo", target, "--readme", "--decision", "004")
        ws.logo("latest", "demo")
        self.commit("switch repeatedly and clear")

    def test_concurrent_first_selections_cannot_leave_two_readme_covers(self):
        ws = self.ws
        self.switch_card()
        ws.logo("cover", "select", "demo", "--readme", "--clear", "--decision", "004")
        ws.logo("latest", "demo")
        self.commit("two live covers, no selection")
        before = {f: f.read_bytes() for f in self.c.glob("cover.*")}
        # 第一条命令已选好要写入的文件，另一条 CLI 恰在它请求写锁之前完成初选。
        result = ws.py("""
import covers, subprocess
from contextlib import contextmanager
from types import SimpleNamespace
lock = logo.project_lock
@contextmanager
def interleave():
    subprocess.run(["./logo", "cover", "select", "demo", "002", "--readme", "--decision", "004"],
                   check=True)
    with lock():
        yield
logo.project_lock = interleave
try:
    covers.cmd_select(SimpleNamespace(slug="demo", readme=True, cover="001", clear=False, decision="003"))
except logo.LogoError as e:
    print("冲突", e)
""")
        self.assertIn("冲突", result)
        self.assertIn("发生变化", result)
        self.assertEqual(before, {f: f.read_bytes() for f in self.c.glob("cover.*")})
        self.assertEqual(ws.py('import cards; print(cards.the_cover(logo.Project("demo"))[0].name)').strip(), "002-next")
        ws.logo("latest", "demo")
        self.commit("only the winning selection")

    def test_cover_updates_lock_before_reading_the_selected_state(self):
        # 状态、平台和发布同步都会写回整份配置，不能在换卡后写回过期的头图标记。
        out = self.ws.py("""
import covers, fcntl, os
from types import SimpleNamespace
from unittest.mock import patch
class Checked(Exception):
    pass
def probe(*args):
    fd = os.open(logo.PROJECTS, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise Checked
    finally:
        os.close(fd)
    raise AssertionError("读取封面配置时未锁定仓库")
with patch.object(covers, "cover_cfg", probe):
    for command in (covers.cmd_status, covers.cmd_retarget, covers.cmd_sync_logo):
        try:
            command(SimpleNamespace(slug="demo", cover="001"))
        except Checked:
            print(command.__name__)
""")
        self.assertEqual(out.splitlines(), ["cmd_status", "cmd_retarget", "cmd_sync_logo"])

    def test_clear_requires_an_existing_record_and_preserves_copies_on_incomplete_changes(self):
        ws = self.ws
        md, cfg = self.c / "cover.md", self.c / "cover.toml"
        before = md.read_bytes(), cfg.read_bytes()
        copies = {f: f.read_bytes() for f in (self.p / "latest").iterdir()}
        clear = ("cover", "select", "demo", "--readme", "--clear", "--decision", "003")
        md.unlink()
        self.assertIn("cover.md", ws.logo(*clear, ok=False).stderr)
        self.assertFalse(md.exists())
        self.assertEqual(cfg.read_bytes(), before[1])
        md.write_bytes(before[0])
        ws.logo(*clear)
        md.write_bytes(before[0])
        for args in (("latest", "demo"), ("index", "--preview")):
            self.assertIn("cover.md", ws.logo(*args, ok=False).stderr)
        self.assertEqual(copies, {f: f.read_bytes() for f in (self.p / "latest").iterdir()})

    def test_staged_card_cannot_rely_on_unstaged_sources(self):
        ws = self.ws
        # 移动三角形顶点，保证两种底色上都能看见标志，单独检验暂存区的来源。
        primary = self.p / "releases/r1/layouts/primary.svg"
        primary.write_text(TRIANGLE.format(c=PRIMARY).replace("50 10", "60 10"), encoding="utf-8")
        tagline = self.t / "v001/tagline.svg"
        tagline.write_text(tagline.read_text(encoding="utf-8").replace("#111111", "#00897B"), encoding="utf-8")
        ws.logo("cover", "sync-logo", "demo", "001")
        ws.logo("latest", "demo")
        ws.git("projects", "add", "demo/covers", "demo/latest/demo-card*")
        result = ws.logo("check", "--scope", "projects", "--staged", ok=False)
        self.assertIn("Logo 与 r1/primary.svg", result.stdout)
        self.assertIn("标语第 1 行与", result.stdout)

    def test_new_release_needs_sync(self):
        ws = self.ws
        ws.logo("release", "demo", "--from", "r1")
        r2 = self.p / "releases" / "r2"
        fill_doc(r2 / "release.md")
        fill_doc(r2 / "guide.md")
        self.assertIn("不是当前发布 r2", ws.logo("check", ok=False).stdout)
        before = re.findall(r'data-line="\d" transform="[^"]*"', self.design())
        out = ws.logo("cover", "sync-logo", "demo", "001").stdout
        self.assertIn("已同步 001-home 的 Logo 到 r2", out)
        self.assertIn('data-release="r2"', self.design("readme.dark"))  # 深色稿一并更新
        self.assertEqual(re.findall(r'data-line="\d" transform="[^"]*"', self.design()), before)  # 标语各行位置不变
        self.assertNotIn("不是当前发布", ws.logo("check", ok=False).stdout)


if __name__ == "__main__":
    unittest.main()
