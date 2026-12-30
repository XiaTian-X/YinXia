"""纯函数单元测试：不创建工作区，毫秒级完成。"""
from __future__ import annotations

import datetime as dt
import re
import tempfile
import tomllib
import unittest
from pathlib import Path

from helpers import FONT_BINARIES, REPO, fill_doc, logo


class SystemNameTest(unittest.TestCase):
    def test_public_name_and_handoff_identifiers(self):
        import handoff

        self.assertEqual(logo.SYSTEM_DISPLAY_NAME, "印夏 YìnXià")
        self.assertEqual(handoff.SKILL_ID, "yinxia-handoff")
        self.assertEqual(handoff.PROTOCOL_HEADER, "=== YinXia 交接 v1 · 文件 ")
        readme = (REPO / "README.md").read_text(encoding="utf-8")
        self.assertIn(f">{logo.SYSTEM_DISPLAY_NAME}</h1>", readme)
        self.assertIn(f'alt="{logo.SYSTEM_DISPLAY_NAME} Logo"', readme)

    def test_specific_command_help_explains_effects(self):
        import contextlib
        import io
        root = logo.build_parser()
        for command, words in (("latest", ("删除", "*-latest.svg")), ("outline", ("转曲", "路径")),
                               ("preview", ("模糊", "180")), ("cover status", ("本地", "不会上传"))):
            with self.subTest(command=command):
                with contextlib.redirect_stdout(io.StringIO()) as out, self.assertRaises(SystemExit) as exit_info:
                    root.parse_args([*command.split(), "--help"])
                self.assertEqual(exit_info.exception.code, 0)
                help_text = "".join(out.getvalue().split())
                for word in words:
                    self.assertIn(word, help_text)


class FontCandidatesTest(unittest.TestCase):
    def test_registration_limits_and_han_coverage(self):
        source = REPO / ".agents/skills/logo-workflow/references/font-candidates.toml"
        candidates = tomllib.loads(source.read_text(encoding="utf-8"))["candidate"]
        self.assertTrue(candidates)
        for item in candidates:
            with self.subTest(font=item["name"]):
                url = item["download_url"]
                if not url or url.lower().endswith(".7z") or "cdn.jsdelivr.net/npm/" in url:
                    self.assertIs(item.get("reference_only"), True)
                    self.assertTrue(item["caution"].strip())
                if item["category"].startswith("西文"):
                    self.assertEqual(item.get("han_check"), "不适用")
                    self.assertNotIn("missing", item)


class SnippetSizeTest(unittest.TestCase):
    def test_only_primary_minimum_in_current_guide_applies(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            layouts = folder / "layouts"
            layouts.mkdir()
            doc = folder / "guide.md"
            field = "## 留白与最小尺寸\n- **最小尺寸**："
            (layouts / "primary.svg").write_text('<svg viewBox="0 0 488 389"/>')
            (layouts / "primary.reversed.svg").write_text('<svg viewBox="0 0 100 100"/>')
            self.assertEqual(logo.snippet_height(folder, True), (120, None))
            doc.write_text(field + "主标志宽度不小于 160px（印刷 40mm）。建议宽度 320px。")
            self.assertEqual(logo.snippet_height(folder, False), (128, 160))
            self.assertEqual(logo.snippet_height(folder, True), (160, 160))
            self.assertEqual(logo.snippet_height(folder, False, 96), (128, 160))  # 首页信息表：默认 96，不足时放大
            doc.write_text(field + "主标志宽度不小于 72px。头像上传尺寸不小于 400px。")
            self.assertEqual(logo.snippet_height(folder, True), (120, 72))
            self.assertEqual(logo.snippet_height(folder, False, 96), (96, 72))
            for value in ("印刷尺寸 200mm，图标 300px", "主标志宽度不小于 200mm", "主标志宽度建议 200px"):
                doc.write_text(field + value)
                self.assertEqual(logo.snippet_height(folder, True), (120, None))
            doc.write_text(field + "主标志宽度不小于 180px\n- **最小尺寸**：主标志宽度不小于 200px")
            self.assertEqual(logo.snippet_height(folder, True), (120, None))
            content = field + "\n  主标志宽度不小于 180px"
            for newline in ("\n", "\r\n", "\r"):
                doc.write_bytes(content.replace("\n", newline).encode())
                read_raw = lambda f: f.read_bytes().decode("utf-8")
                self.assertEqual(logo.snippet_height(folder, True, 96, read_raw), (180, 180))
                self.assertEqual(logo.snippet_height(folder, True), (180, 180))
            doc.write_text(content + "\n## 补充与勘误\n仅更正品牌拼音。")
            self.assertEqual(logo.snippet_height(folder, True), (180, 180))
            for extra in ("（原标准）。现改为主标志宽度不小于 240px。",
                          "\n## 2026-10-15 勘误\n适用于 r1。最小尺寸改为 240px。"):
                doc.write_text(content + extra)
                self.assertEqual(logo.snippet_height(folder, True), (120, None))


class SloganTest(unittest.TestCase):
    @staticmethod
    def svg(*lines):
        return "".join(f'<!-- outline: text="{line}" -->' for line in lines)

    def test_registered_syllables_and_content_numbers(self):
        import taglines

        for registered, numeric in (("lǜ", "lü4"), ("yìn xià", "yin4xia4"), ("YìnXià", "Yin4Xia4"),
                                    ("yíng yè 24 xiǎo shí", "ying2 ye4 24 xiao3 shi2")):
            field = {"拼音": registered}
            self.assertTrue(taglines.same_slogan(field, {"拼音": numeric}))
            for layout in ("tagline", "slogan"):
                for lines in ((numeric,), numeric.split(), (registered,)):
                    with self.subTest(lines=lines, layout=layout):
                        self.assertFalse(logo.slogan_problems(field, self.svg(*lines), "x", layout))
        self.assertFalse(taglines.same_slogan({"拼音": "xià 2"}, {"拼音": "xià 3"}))
        self.assertFalse(taglines.same_slogan({"中文": "24", "英文": "12"}, {"中文": "12", "英文": "24"}))
        for wrong in ("y2inxia", "yin4xi3a", "yin4xia 4"):
            self.assertTrue(logo.slogan_problems({"拼音": "yìn xià"}, self.svg(wrong), "x"))
        self.assertTrue(logo.slogan_problems({"中文": "营业", "拼音": "yíng yè 24 xiǎo shí"},
                                            self.svg("营业", "ying2 ye4 12", "xiao3 shi2"), "x"))

    def test_english_number_is_not_pinyin_even_if_spelling_overlaps(self):
        fields = {"拼音": "yìn xià", "英文": "YinXia 3"}
        old = {**fields, "英文": "YinXia4"}
        for records in (("yin4xia4 YinXia4",), ("yìn xià", "YinXia4")):
            self.assertTrue(logo.slogan_problems(fields, self.svg(*records), "x", "tagline", previous=old))
        self.assertFalse(logo.slogan_problems(fields, self.svg("yin4xia4"), "x", "tagline", previous=old))
        for layout in ("slogan", "tagline"):
            for wrong in (("YinXia 2",), ("yin4xia4", "YinXia 2"), ("yìn xià", "YinXia", "2"),
                          ("yìn xià", "YinXia 4"), ("yìn xià", "YinXia2")):
                with self.subTest(layout=layout, wrong=wrong):
                    self.assertTrue(logo.slogan_problems(fields, self.svg(*wrong), "x", layout))
            for right in (("yin4xia4",), ("yin4xia4 YinXia 3",), ("yìn xià", "YinXia 3"),
                          ("yin4", "xia4", "YinXia", "3")):
                self.assertFalse(logo.slogan_problems(fields, self.svg(*right), "x", layout))

    def test_lockup_checks_adjacent_records_and_keeps_brand(self):
        fields = {"中文": "营业", "英文": "Open 12 hours"}
        for lines in (("Open 24", "hours"), ("Open", "24 hours"), ("O", "pen", "2", "4", "hours")):
            with self.subTest(lines=lines):
                self.assertTrue(logo.slogan_problems(fields, self.svg("Demo", "营业", *lines), "x"))
        self.assertFalse(logo.slogan_problems(fields, self.svg("Demo", "营业", "Open", "12", "hours"), "x"))
        self.assertTrue(logo.slogan_problems(fields, self.svg("营业 Open 24", "hours"), "x"))
        self.assertTrue(logo.slogan_problems(fields, self.svg("营业", "Demo Open 24", "hours"), "x", brand="Demo"))
        self.assertFalse(logo.slogan_problems(fields, self.svg("营业", "Demo Open 12", "hours"), "x", brand="Demo"))
        self.assertFalse(logo.slogan_problems({"英文": "Studio 24"}, self.svg("Studio 54", "Studio 24"),
                                             "x", brand="Studio 54"))
        for layout in ("slogan", "tagline"):
            got = logo.slogan_problems({"英文": "Demo 24"}, self.svg("Demo", "Demo 24"), "x", layout)
            self.assertEqual(bool(got), layout == "tagline")

    def test_joined_pinyin_has_real_initials(self):
        import taglines

        for spelling, numeric, wrong in (("Shànghǎi", "Shang4hai3", "Shan4ghai3"),
                                         ("zhōnghuá", "zhong1hua2", "zhon1ghua2"),
                                         ("shēnghuó", "sheng1huo2", "shen1ghuo2"),
                                         ("guǎngzhōu", "guang3zhou1", "guangz3hou1")):
            fields = {"拼音": spelling}
            with self.subTest(spelling=spelling):
                self.assertTrue(taglines.same_slogan(fields, {"拼音": numeric}))
                self.assertFalse(taglines.same_slogan(fields, {"拼音": wrong}))
                for layout in ("tagline", "slogan"):
                    self.assertFalse(logo.slogan_problems(fields, self.svg(numeric), "x", layout))
                    self.assertTrue(logo.slogan_problems(fields, self.svg(wrong), "x", layout))

    def test_number_at_start_of_next_language(self):
        for fields in ({"中文": "上海 24 小时", "英文": "24 hours in Shanghai"},
                       {"中文": "开门 24", "英文": "24 open"},
                       {"拼音": "Shànghǎi", "英文": "24 hours in Shanghai"}):
            for layout in ("tagline", "slogan"):
                with self.subTest(fields=fields, layout=layout):
                    for lines in (list(fields.values()), ["  ".join(fields.values())]):
                        self.assertFalse(logo.slogan_problems(fields, self.svg(*lines), "x", layout))
                    wrong = "  ".join(fields.values()).replace("24 ", "12 ")
                    self.assertTrue(logo.slogan_problems(fields, self.svg(wrong), "x", layout))
        self.assertFalse(logo.slogan_problems({"中文": "营业", "英文": "24 hours"},
                                              self.svg("营业24 hours"), "x", "tagline"))

    def test_compact_language_separators_keep_numeric_meaning(self):
        fields = {"拼音": "yíng yè", "英文": "24 hours"}
        for layout in ("slogan", "tagline"):
            def check(slogan, line, valid):
                with self.subTest(layout=layout, slogan=slogan, line=line):
                    problems = logo.slogan_problems(slogan, self.svg(line), "x", layout)
                    self.assertEqual(not problems, valid, problems)

            for sep in ("/", ":", "／", "：", "—"):
                for join in (sep, " " + sep, sep + " ", f" {sep} "):
                    check(fields, "ying2ye4" + join + "24 hours", True)
                    check(fields, "ying2ye4" + join + "12 hours", False)
                    check({"中文": "营业", "英文": "24 hours"}, "营业" + join + "24 hours", True)
            for bad in ("ying2ye3/24 hours", "ying2ye4/24/7 hours", "ying2ye4− 24 hours",
                        "ying2ye4−24 hours", "ying2ye4 -24 hours"):
                check(fields, bad, False)
            for left, sep, right in (("24", "/", "7"), ("12", ":", "30"), ("3", "-", "6"),
                                     ("3", "–", "6"), ("3", "−", "6"), ("3", "—", "6")):
                number = left + sep + right
                check({"中文": left, "英文": right}, number, False)
                check({"拼音": "yíng yè " + left, "英文": right + " days"}, "ying2ye4 " + number + " days", False)
                check({"拼音": "yíng yè", "英文": number}, "ying2ye4/" + number, True)
            check({"拼音": "yíng yè 4", "英文": "24 hours"}, "ying2ye4 4/24 hours", False)
            check({"中文": "营业", "英文": "5 degrees"}, "营业−5 degrees", False)
            check({"中文": "营业", "英文": "-5 degrees"}, "营业−5 degrees", True)
            for value in ("5 degrees", ".5 degrees"):
                for sep in ("—", "−"):
                    for sign in ("", "−"):
                        slogan = {"拼音": "yíng yè", "英文": sign + value}
                        for lines in (("ying2ye4", sep, value), ("ying2ye4" + sep + value,)):
                            with self.subTest(lines=lines, sign=sign, layout=layout):
                                issues = logo.slogan_problems(slogan, self.svg(*lines), "x", layout)
                                self.assertEqual(not issues, (sep == "−") == bool(sign), issues)

    def test_lockup_partial_brand_does_not_hide_other_language(self):
        fields = {"中文": "营业", "英文": "Open 12 hours"}
        for brand, label in (("演示 Demo", "Demo"), ("Demo", "Demo®"), ("Demo", "Demo™"),
                             ("演示 Demo", "演示"), ("演示 Demo", "演示 Demo")):
            with self.subTest(label=label):
                for number in ("24", "12"):
                    for space in (" ", ""):
                        lines = self.svg("营业", f"{label}{space}Open {number}", "hours")
                        self.assertEqual(bool(logo.slogan_problems(fields, lines, "x", brand=brand)), number != "12")
                        lines = self.svg("营业", f"Open {number}", f"hours{space}{label}")
                        self.assertEqual(bool(logo.slogan_problems(fields, lines, "x", brand=brand)), number != "12")
        for lines in (("Studio 54", "Studio 24"), ("Studio 54 Studio 24",), ("Studio", "54", "Studio 24")):
            with self.subTest(lines=lines):
                self.assertFalse(logo.slogan_problems({"英文": "Studio 24"}, self.svg(*lines),
                                                     "x", brand="工作室 Studio 54"))

    def test_decimal_points_in_content_and_split_number(self):
        import taglines

        for field, words in (("英文", "Save 1.5 hours"), ("中文", "节省 1.5 小时"), ("拼音", "shěng 1.5 xiǎo shí")):
            fields = {field: words}
            with self.subTest(field=field):
                self.assertFalse(taglines.same_slogan(fields, {field: words.replace("1.5", "15")}))
                self.assertTrue(taglines.same_slogan(fields, {field: words.replace("1.5", "１．５") + "!"}))
                for layout in ("tagline", "slogan"):
                    for number in ("1.5", "15", "1.3"):
                        text = words.replace("1.5", number)
                        for lines in ([text], text.split()):
                            self.assertEqual(bool(logo.slogan_problems(fields, self.svg(*lines), "x", layout)),
                                             number != "1.5")
        fields = {"中文": "营业", "英文": "Save 1.5 hours"}
        self.assertTrue(logo.slogan_problems(fields, self.svg("营业", "Save 15 hours"), "x"))
        self.assertFalse(logo.slogan_problems(fields, self.svg("Save 1", ".", "5 hours"), "x", "tagline"))

    def test_numeric_symbols_are_part_of_the_slogan(self):
        import taglines

        for number, alternate, wrong in (("3-6", "３–６", "36"), ("24/7", "２４／７", "247"),
                                         (".5", "．５", "5"), ("-5", "−５", "5"), ("+5", "＋５", "5"),
                                         ("-.5", "−．５", ".5"),
                                         ("15%", "１５％", "15")):
            for field, label in (("中文", "每天"), ("英文", "Save"), ("拼音", "měi tiān")):
                fields = {field: f"{label} {number}"}
                with self.subTest(fields=fields):
                    self.assertTrue(taglines.same_slogan(fields, {field: f"{label} {alternate}!"}))
                    self.assertFalse(taglines.same_slogan(fields, {field: f"{label} {wrong}"}))
                    for layout in ("tagline", "slogan"):
                        good = self.svg(label, *alternate)
                        self.assertFalse(logo.slogan_problems(fields, good, "x", layout))
                        self.assertTrue(logo.slogan_problems(fields, self.svg(label, wrong), "x", layout))
                        self.assertTrue(logo.slogan_problems({field: f"{label} {wrong}"}, good, "x", layout))
                    bilingual = {**fields, "中文" if field != "中文" else "英文": "OK"}
                    self.assertTrue(logo.slogan_problems(bilingual, self.svg("OK", f"{label} {wrong}"), "x"))
            self.assertTrue(logo.slogan_problems({"英文": wrong}, self.svg(number), "x"))
        self.assertTrue(taglines.same_slogan({"英文": "Same-day delivery!"}, {"英文": "Same day delivery"}))
        for number in ("5°C", "0.5", ".5", "15%"):
            fields = {"英文": "Temperature −\u2009" + number}
            positive = "Temperature " + number
            self.assertFalse(taglines.same_slogan(fields, {"英文": positive}))
            self.assertTrue(logo.slogan_problems(fields, self.svg(positive), "x", "tagline"))
            self.assertFalse(logo.slogan_problems(fields, self.svg("Temperature -" + number), "x", "tagline"))
        self.assertFalse(logo.slogan_problems({"英文": "Ages 3-6"}, self.svg("Ages 3 – 6"), "x", "tagline"))
        self.assertFalse(logo.slogan_problems({"中文": "营业", "英文": "24 hours"},
                                             self.svg("营业 — 24 hours"), "x", "tagline"))
        for field, registered, text in (("中文", "开门 24", "开门 24"), ("拼音", "yíng yè", "ying2 ye4")):
            for sep in (" / ", " — ", " : "):
                fields = {field: registered, "英文": "24 hours"}
                for layout in ("slogan", "tagline"):
                    self.assertFalse(logo.slogan_problems(fields, self.svg(text + sep + "24 hours"), "x", layout))
                    self.assertTrue(logo.slogan_problems(fields, self.svg(text + sep + "12 hours"), "x", layout))
        for mark in ("-5", ".5"):
            for field, registered, text in (("中文", "营业", "营业"), ("拼音", "yíng yè", "ying2 ye4")):
                fields = {field: registered, "英文": mark + " degrees"}
                self.assertFalse(logo.slogan_problems(fields, self.svg(text + fields["英文"]), "x", "tagline"))
        for number in ("-5", ".5", "-.5", "3-6", "24/7", "15%"):
            fields = {"拼音": f"yìn xià {number}"}
            with self.subTest(fields=fields):
                text = f"yin4 xia4 {number}"
                self.assertTrue(taglines.same_slogan(fields, {"拼音": text}))
                for lines in ((text,), ("yin4", "xia4", *number)):
                    self.assertFalse(logo.slogan_problems(fields, self.svg(*lines), "x", "tagline"))

    def test_lockup_handles_numeric_and_multiple_word_brand_boundaries(self):
        fields = {"中文": "营业", "英文": "Studio 24"}
        for name in ("Demo Studio", "365", "演示 Demo Studio", "工作室 365"):
            for records in ((name, "营业"), ("营业", name), (*name.split(), "营业"),
                            (name + "营业",), ("营业" + name,), (name, "营业", "Studio 24")):
                with self.subTest(records=records):
                    self.assertFalse(logo.slogan_problems(fields, self.svg(*records), "x", brand=name))
                    self.assertTrue(logo.slogan_problems(fields, self.svg(*records, "Studio 12"), "x", brand=name))
        fields = {"中文": "营业", "英文": "Open 12 hours"}
        for brand in ("Studio 54", "24 Seven", "365", "Demo Studio"):
            for label in (brand, brand + "®"):
                for text in (f"{label}Open {{}} hours", f"Open {{}} hours{label}"):
                    for number in ("12", "24"):
                        with self.subTest(text=text, number=number):
                            self.assertEqual(bool(logo.slogan_problems(fields, self.svg("营业", text.format(number)),
                                                                       "x", brand=brand)), number != "12")
        self.assertTrue(logo.slogan_problems(fields, self.svg("营业", "Open 365 hours"), "x", brand="365"))
        fields = {"中文": "24", "英文": "24 open"}
        self.assertFalse(logo.slogan_problems(fields, self.svg("Open 24", "24"), "x", brand="Open 24"))
        self.assertTrue(logo.slogan_problems(fields, self.svg("Open 24", "24", "12 open"), "x", brand="Open 24"))
        self.assertFalse(logo.slogan_problems({"英文": "Open 24 hours"}, self.svg("Open 24 hours"),
                                             "x", brand="Open 24"))
        for name in ("Yin", "4"):
            self.assertFalse(logo.slogan_problems({"拼音": "yìn xià"}, self.svg(name, "yin4xia4"), "x", brand=name))


class ReleaseMetaTest(unittest.TestCase):
    def test_slogan_numbers_are_content_except_for_pinyin_tones(self):
        import covers
        import taglines

        def svg(text):
            return f'<!-- outline: font=x text="{text}" -->'

        for field, before, after in (("英文", "Open 24 hours", "Open 12 hours"), ("中文", "每天 24 小时", "每天 12 小时"),
                                     ("英文", "Brand24", "Brand2"), ("中文", "001", "002")):
            with self.subTest(field=field, text=before):
                self.assertFalse(taglines.same_slogan({field: before}, {field: after}))
                for layout in ("tagline", "slogan"):
                    self.assertTrue(logo.slogan_problems({field: after}, svg(before), "x", layout))
                    self.assertFalse(logo.slogan_problems({field: before}, svg(before), "x", layout))
        slogan = {"拼音": "yìn xià", "英文": "Open 12 hours"}
        self.assertTrue(taglines.same_slogan(slogan, {**slogan, "拼音": "yin4xia4"}))
        self.assertFalse(logo.slogan_problems(slogan, svg("yin4xia4") + svg("OPEN 12 hours"), "x", "tagline"))
        self.assertTrue(logo.slogan_problems(slogan, svg("yin4xia4") + svg("Open 24 hours"), "x", "tagline"))
        self.assertEqual(covers.outside_slogan(svg("yin4xia4") + svg("Open 24 hours"), slogan), ["yin4xia4"])
        for fields, lines in (({"英文": "Open 24"}, ["Open", "24"]),
                              ({"中文": "开门 24", "英文": "24 open"}, ["开门 24", "24 open"]),
                              ({"拼音": "yìn xià", "英文": "2 hours"}, ["yìn xià", "2 hours"]),
                              ({"拼音": "yìn xià", "英文": "24 hours"}, ["yin4", "xia4", "24 hours"])):
            for layout in ("slogan", "tagline"):
                self.assertFalse(logo.slogan_problems(fields, "".join(map(svg, lines)), "x", layout))
        self.assertTrue(logo.slogan_problems({"英文": "Open"}, svg("Open 24"), "x"))
        self.assertTrue(logo.slogan_problems({"中文": "营业", "英文": "Open 12 hours"},
                                             svg("营业") + svg("Open 24 hours"), "x"))

    def parse(self, text: str) -> dict:
        with tempfile.TemporaryDirectory() as td:
            (Path(td) / "release.md").write_text(text, encoding="utf-8")
            return logo.load_release_meta(Path(td))

    def test_template_format(self):
        meta = self.parse("# 发布：r1\n\n- **基于**: A-v004\n- **日期**: 2026-10-13\n\n- [ ] `icon.svg`\n")
        self.assertEqual(meta, {"based_on": "A-v004", "date": "2026-10-13"})

    def test_plain_and_fullwidth_colon(self):
        self.assertEqual(self.parse("- based_on: r2\n")["based_on"], "r2")
        self.assertEqual(self.parse("- **基于**：`B-v001`\n")["based_on"], "B-v001")


class PlaceholderTest(unittest.TestCase):
    def test_append_sections_are_not_required(self):
        notes = logo.template_placeholders("version-notes.md")
        self.assertIn("（这个版本做了什么设计或修改）", notes)
        self.assertNotIn("（用户意见写在这里）", notes)  # 位于“追加区”
        self.assertNotIn("（对生成的版式的评审意见）", logo.template_placeholders("release.md"))

    def test_every_doc_template_has_placeholders(self):
        for _, tpl in logo.DOC_TEMPLATES:
            self.assertTrue(logo.template_placeholders(tpl), tpl)

    def test_current_and_legacy_guide_name_placeholders(self):
        path = "demo/releases/r1/guide.md"
        old = "（品牌名在文字中的标准写法：中文、英文或拼音，大小写、连写或分写，如“印夏 Yìn Xià”）"
        current = old.replace("Yìn Xià", "YìnXià")
        self.assertIn(current, logo.template_text("release-guide.md").splitlines())
        for hint in (old, current):
            self.assertEqual(logo.unfilled_placeholders(path, hint), [hint])
        self.assertEqual(logo.unfilled_placeholders(path, "历史读音标注为 Yìn Xià。"), [])

    def test_unfilled_guide_size_detected_with_both_templates(self):
        path = "demo/releases/r1/guide.md"
        old = "- **最小尺寸**："
        new = next(s for s in logo.template_text("release-guide.md").splitlines() if s.startswith(old))
        self.assertIn("主标志宽度不小于", new)
        for line in (old, new):
            self.assertIn(line, logo.unfilled_placeholders(path, line))
            self.assertTrue(logo.document_issues(path, "指南\n" + line))
        self.assertFalse(logo.document_issues(path, "指南\n" + old + "\n  另见各版要求"))

    def test_wording_changes_still_detect_unfinished_older_documents(self):
        for path, old, current in (
            ("x/brief.md", "- **英文**：（fonts.toml id，例如 `inter`；不用写“无”）",
             "- **英文**：（填写 fonts.toml 中的字体 ID，例如 `inter`。不使用英文字体时填“无”）"),
            ("_series/x/series.md", "- **背书写法**：（如“cat-dog 出品”）",
             "- **表示方式**：（名称本身能看出品牌关系吗？还需要加什么文字或图形？）"),
            ("x/covers/001-a/cover.md", "- **行动号召**：（如“立即订阅”，没有则写“无”）",
             "- **行动号召**：（希望读者看完后做什么？填入封面上引导读者行动的短句，例如“立即订阅”。没有则填“无”）"),
            ("x/brief.md", "- **参考图**：（已用 ./logo concept 登记的编号，如 001；没有写“无”）",
             "- **参考图**：（已用 ./logo concept 登记的编号，如 001。没有则填“无”）"),
            ("x/releases/r1/release.md", "- **英文**：（英文标语；没有写“无”）", "- **英文**：（英文标语。没有则填“无”）"),
            ("x/releases/r1/guide.md", "- **商标检索**：（是否做过商标检索与近似查询；没做写“未做，正式使用或注册前须由专业机构检索”）",
             "- **商标检索**：（是否做过商标检索与近似查询。没做时填“未做，正式使用或注册前须由专业机构检索”）"),
            ("_series/x/series.md", "- **含义**：（这套动作对整个系列表达什么；暂不规定写“暂不规定”）",
             "- **含义**：（这套动作对整个系列有什么含义？还没约定时填“暂不规定”）"),
        ):
            with self.subTest(path=path, old=old):
                for line in (old, current):
                    self.assertEqual(logo.unfilled_placeholders(path, line), [line])
                    self.assertEqual(logo.unfilled_placeholders(path, line.split("：")[0] + "：无"), [])

    def test_old_direction_and_motion_prompts_stay_required(self):
        for path, template, old in (
            ("x/directions/A-test/direction.md", "direction.md", "（图形和字体的初步设想，以及要避开的行业套路）"),
            ("x/motions/001-a/motion.md", "motion.md",
             "（用在哪里：README / 网页、社交平台 GIF、视频片头、App 开场动画；一遍多长、播放一次还是循环）"),
            ("x/concepts/001-a.md", "concept.md", "（从这张图中我们提取什么元素进入 SVG 矢量化）"),
            ("x/releases/r1/release.md", "release.md",
             "（为什么发起这个发布，比如完成了 A-v004 并确认定稿，现在需要补全各个导出要求的版式）"),
            ("_series/x/series.md", "series-independent.md", "（各品牌之间需要刻意区分的地方，避免互相混淆；没有写“无”）"),
        ):
            self.assertNotIn(old, logo.template_text(template))
            self.assertEqual(logo.unfilled_placeholders(path, old), [old])

    def test_legacy_prompts_differ_from_current_templates(self):
        # 表里若留着仍在用的提示，或模板名写错，旧提示就起不到识别作用。
        names = {tpl for _, tpl in logo.DOC_TEMPLATES}
        for template, lines in logo.LEGACY_PLACEHOLDERS.items():
            with self.subTest(template=template):
                self.assertIn(template, names)
                self.assertEqual(len(lines), len(set(lines)))
                self.assertFalse(set(lines) & set(logo.template_text(template).splitlines()))
                self.assertLessEqual(set(lines), set(logo.template_placeholders(template)))

    def test_fill_doc_clears_all_placeholders(self):
        for pat, tpl in logo.DOC_TEMPLATES:
            with self.subTest(tpl=tpl), tempfile.TemporaryDirectory() as td:
                f = Path(td) / "doc.md"
                f.write_text((REPO / "templates" / tpl).read_text(encoding="utf-8"), encoding="utf-8")
                path = {"brief.md": "x/brief.md", "direction.md": "x/directions/A-a/direction.md",
                        "version-notes.md": "x/directions/A-a/v001/notes.md", "release.md": "x/releases/r1/release.md",
                        "release-guide.md": "x/releases/r1/guide.md", "decision.md": "x/decisions/001-a.md",
                        "concept.md": "x/concepts/001-a.md", "cover.md": "x/covers/001-a/cover.md",
                        "cover-asset.md": "x/covers/001-a/assets/001-p.md", "series-unified.md": "_series/x/series.md",
                        "series-endorsed.md": "_series/x/series.md", "series-independent.md": "_series/x/series.md",
                        "icon.md": "x/icons/001-a/icon.md", "icon-notes.md": "x/icons/001-a/v001/notes.md",
                        "motion.md": "x/motions/001-a/motion.md", "motion-notes.md": "x/motions/001-a/v001/notes.md",
                        "tagline.md": "x/taglines/001-a/tagline.md",
                        "tagline-notes.md": "x/taglines/001-a/v001/notes.md"}[tpl]
                self.assertTrue(logo.unfilled_placeholders(path, f.read_text(encoding="utf-8")))
                fill_doc(f)
                self.assertEqual(logo.unfilled_placeholders(path, f.read_text(encoding="utf-8")), [])


class BriefCompletenessTest(unittest.TestCase):
    def setUp(self):
        with tempfile.TemporaryDirectory() as td:
            brief = Path(td) / "brief.md"
            brief.write_text(logo.render_template("brief.md", name="测试", project_type="独立 Logo",
                                                  series_rules="无", targets="svg、favicon"), encoding="utf-8")
            fill_doc(brief)
            self.text = brief.read_text(encoding="utf-8")

    def issues(self, text: str) -> list[str]:
        return logo.document_issues("demo/brief.md", text)

    def test_complete_brief_and_colon_spacing(self):
        self.assertEqual(self.issues(self.text), [])
        self.assertEqual(self.issues(self.text.replace("**：", "** :  ")), [])

    def test_legacy_brief_hints_with_edited_spacing_are_not_answers(self):
        for label, hint in (("中文", "（fonts.toml id，例如 `source-han-sans-sc-bold`；不用写“无”）"),
                            ("英文", "（fonts.toml id，例如 `inter`；不用写“无”）"),
                            ("Logo 中的文字", "（要放进标志的名称，如“ACME”“猫狗”；不放文字写“无”）"),
                            ("核心关键词", "（3–5 个描述品牌性格的形容词，如“可靠、温暖、利落”，设计时转成视觉线索）")):
            for colon in ("： ", " :  "):
                with self.subTest(label=label, colon=colon):
                    old = self.text.replace(f"**{label}**： 测试内容", f"**{label}**{colon}{hint}")
                    self.assertNotEqual(old, self.text)
                    self.assertTrue(any(label in error for error in self.issues(old)))
                    self.assertEqual(self.issues(old.replace(hint, "已填写")), [])

    def test_legacy_brief_holes_follow_field_order(self):
        first = "- **核心关键词**：（3–5 个描述品牌性格的形容词，如“可靠、温暖、利落”，设计时转成视觉线索）"
        second = "- **品牌故事/愿景**："
        self.assertEqual(logo.unfilled_placeholders("demo/brief.md", first + "\n" + second), [first, second])

    def test_missing_sections_including_empty_legacy_brief(self):
        self.assertIn("缺少章节“需求确认”", self.issues("# 旧简报\n"))
        for section in ("项目类型与架构", "使用场景", "需求确认"):
            with self.subTest(section=section):
                changed = re.sub(rf"(?ms)^## {section}\n.*?(?=^## |\Z)", "", self.text)
                self.assertNotEqual(changed, self.text)
                self.assertIn(f"缺少章节“{section}”", self.issues(changed))

    def test_removed_or_empty_fields_are_not_completion(self):
        for field in ("确认日期", "用户确认的要点", "Logo 中的文字", "参考图", "项目类型", "生成目标"):
            pattern = rf"(?m)^- \*\*{re.escape(field)}\*\*：.*$"
            for replacement in ("", f"- **{field}** :   ", f"- **{field}**：{{{{unresolved}}}}"):
                with self.subTest(field=field, replacement=replacement):
                    changed = re.sub(pattern, lambda _: replacement, self.text)
                    self.assertNotEqual(changed, self.text)
                    self.assertTrue(any(field in issue for issue in self.issues(changed)), self.issues(changed))

    def test_examples_and_comments_do_not_supply_confirmation(self):
        before, confirmation = self.text.split("## 需求确认", 1)
        confirmation = "## 需求确认" + confirmation
        examples = [f"```markdown\n{confirmation}\n```", f"~~~\n{confirmation}\n~~~",
                    f"<!--\n{confirmation}\n-->", "\n".join("> " + line for line in confirmation.splitlines())]
        for example in examples:
            with self.subTest(example=example):
                self.assertIn("缺少章节“需求确认”", self.issues(before + example))

    def test_field_in_wrong_section_does_not_count(self):
        date = re.search(r"(?m)^- \*\*确认日期\*\*[:：].*$", self.text).group(0)
        changed = self.text.replace(date, "").replace("## 字体策略", "## 字体策略\n" + date)
        self.assertIn("需求确认：缺少字段“确认日期”", self.issues(changed))


class LayoutNamesTest(unittest.TestCase):
    def test_known_and_unknown(self):
        for ok in ("primary.svg", "icon.mono.svg", "wordmark-cn.reversed.svg", "wordmark-pinyin.svg",
                   "wordmark-pinyin.mono.svg", "app-icon.svg", "avatar.svg"):
            self.assertTrue(logo.is_layout_file(ok), ok)
        # 旧发布的封面、拼写错误、手工覆盖的配色文件（不会被使用）、非 SVG
        for bad in ("cover-og.svg", "cover-2.7x1.svg", "primay.svg", "wordmark-py.svg", "app-icon.mono.svg",
                    "primary.png"):
            self.assertFalse(logo.is_layout_file(bad), bad)


class PathRulesTest(unittest.TestCase):
    def test_system_allowlist(self):
        ok = ["tools/logo.py", "tools/requirements.txt", "tests/test_unit.py", "templates/projects.gitignore",
              "templates/brief.md", "config/cover-platforms.toml", "assets/fonts/fonts.toml",
              "assets/fonts/inter/LICENSE.txt", ".githooks/projects/pre-commit", ".claude/settings.json",
              ".agents/skills/logo-workflow/SKILL.md", "AGENTS.md", "logo"]
        bad = ["notes.txt", ".env", "trace.py", "tools/run.sh", "tools/debug.log", "config/x.json",
               "assets/fonts/inter/Inter-Regular.ttf", ".claude/settings.local.json", "projects/PROJECTS.md",
               ".agents/skills/demo/node_modules/pkg/package.json", ".agents/skills/demo/.cache/trace.py",
               ".agents/skills/demo/.aws/config.json", ".agents/skills/demo/notes.tmp.md"]
        for p in ok:
            self.assertTrue(logo.path_allowed(p, "system"), p)
        for p in bad:
            self.assertFalse(logo.path_allowed(p, "system"), p)

    def test_projects_allowlist(self):
        ok = ["PROJECTS.md", "README.md", ".gitignore", "acme/project.toml", "acme/brief.md", "acme/concepts/001-ref.png",
              "acme/concepts/001-ref.md", "acme/directions/A-mountain/direction.md",
              "acme/directions/A-mountain/v001/logo.svg", "acme/decisions/001-secret-garden.md",
              "acme/releases/r1/layouts/cover-2.7x1.svg", "acme/releases/r1/layouts/icon.mono.svg",
              "acme/latest/acme-primary-latest.svg", "acme/latest/acme-icon-reversed-latest.svg",
              "_series/pets/series.toml", "_series/pets/series.md", "_series/pets/covers/001-fam/cover.toml",
              "_series/pets/covers/001-fam/3x1.svg", "_series/pets/covers/001-fam/assets/001-photo.png"]
        bad = ["notes.txt", "acme/trace.py", "acme/directions/A-mountain/v001/debug.png",
               "acme/releases/r1/notes.txt", "acme/concepts/ref.gif", "Acme/project.toml", ".final-build/a",
               "acme/final/png/general/x@64.png", "acme/dist/r1/ios/AppIcon-1024.png",
               "_series/pets/notes.txt", "_series/series.md", "_series/Pets/series.md", "_series/pets/x/series.md",
               "_series/pets/covers/001-fam/notes.txt", "_series/pets/dist/covers/001-fam/x.png", "_series/pets/project.toml",
               "acme/latest/primary.svg", "acme/latest/notes.md", "acme/latest/r1/acme-primary-latest.svg",
               "_series/pets/latest/pets-primary-latest.svg"]
        for p in ok:
            self.assertTrue(logo.path_allowed(p, "projects"), p)
        for p in bad:
            self.assertFalse(logo.path_allowed(p, "projects"), p)


class SecretRulesTest(unittest.TestCase):
    FAKES = {
        "private key": "-----BEGIN " + "OPENSSH PRIVATE KEY-----",  # 运行时拼接，源码本身不触发扫描
        "certificate": "-----BEGIN " + "CERTIFICATE-----",
        "pgp private key": "-----BEGIN " + "PGP PRIVATE KEY BLOCK-----",
        "aws": "AKIA" + "ABCDEFGHIJKLMNOP",
        "github": "ghp_" + "a" * 36,
        "anthropic": "sk-ant-" + "a" * 24,
        "openai": "sk-proj-" + "a" * 40,
        "slack": "xoxb-" + "1" * 12,
        "google": "AIza" + "b" * 35,
    }

    def test_content_patterns_match_fakes(self):
        for name, fake in self.FAKES.items():
            self.assertTrue(logo.SECRET_CONTENT_RE.search(f"x = '{fake}'"), name)

    def test_content_patterns_ignore_normal_text_and_own_source(self):
        self.assertIsNone(logo.SECRET_CONTENT_RE.search("fill: url(#grad); sk-short; AKIA-not"))
        self.assertIsNone(logo.SECRET_CONTENT_RE.search((REPO / "tools" / "logo.py").read_text(encoding="utf-8")))

    def test_file_names(self):
        for n in (".env", ".env.local", "server.pem", "a.key", "id_rsa", "id_ed25519.pub", ".npmrc",
                  ".EnV.local", "client.crt", "CLIENT.CER", "private.der", ".git-credentials", "auth.json",
                  "service-account-prod.json", "service_account.json", "id_rsa.backup.md"):
            self.assertTrue(logo.SECRET_NAME_RE.match(n), n)
        for n in ("logo.py", "001-secret-garden.md", "env.md", "keys.svg"):
            self.assertFalse(logo.SECRET_NAME_RE.match(n), n)
        self.assertTrue(logo.SECRET_KEYWORD_RE.search("aws-credentials.toml"))

    def test_sensitive_assignments_without_provider_prefix(self):
        for field in ("api_key", "apiKey", "access_token", "refresh-token", "client_secret", "aws_secret_access_key"):
            with self.subTest(field=field):
                self.assertTrue(logo.SECRET_CONTENT_RE.search(f'"{field}": "' + "Q" * 32 + '"'))
        for text in ('api_key = os.environ["API_KEY"]', 'client_secret = "example"', 'api_key = "${API_KEY}"'):
            self.assertIsNone(logo.SECRET_CONTENT_RE.search(text), text)


class SvgRulesTest(unittest.TestCase):
    PALETTE = {"#00897B"}

    def errors_for(self, body: str, root_attrs: str = 'viewBox="0 0 10 10"') -> list[str]:
        with tempfile.TemporaryDirectory() as td:
            f = Path(td) / "t.svg"
            f.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" {root_attrs}>{body}</svg>', encoding="utf-8")
            errors: list[str] = []
            logo.check_svg(f, self.PALETTE, errors, [])
            return errors

    def test_valid(self):
        self.assertEqual(self.errors_for('<path fill="#00897B" d="M0 0h1v1z"/>'), [])
        self.assertEqual(self.errors_for('<defs><linearGradient id="g"><stop stop-color="#00897B"/></linearGradient>'
                                         '</defs><path fill="url(#g)" d="M0 0h1v1z"/>'), [])

    def test_viewbox_requires_four_finite_numbers_and_positive_dimensions(self):
        for vb in ("0 0 100 40", "-10.5,+4,.5,2.", "  -1e-2, 0  2.5E+2,4.0  "):
            with self.subTest(vb=vb):
                self.assertEqual(self.errors_for("", f'viewBox="{vb}"'), [])
        for vb in ("  ", "0 0 100", "0 0 100 40 50", "0 0 -1 40", "0 0 0 40", "0 0 40 -0",
                   "0 0 40 1e-999", "1e999 0 100 40", "NaN 0 100 40", "0 0 inf 40",
                   "0 0 4_0 20", "0 0 10px 20", "0,,0,10,20", "0 0 100 20,", ",0 0 10 20"):
            with self.subTest(vb=vb):
                self.assertIn("viewBox", " ".join(self.errors_for("", f'viewBox="{vb}"')))
        self.assertIn("viewBox", " ".join(self.errors_for('<svg viewBox="0 0 0 1"/>')))
        self.assertIn("width/height", " ".join(self.errors_for("", 'viewBox="0 0 10 10" width=""')))
        self.assertEqual(self.errors_for("<svg/>"), [])

    def test_violations(self):
        cases = {
            "off palette": '<path fill="#FF0000" d="M0 0h1v1z"/>',
            "named color": '<path fill="red" d="M0 0h1v1z"/>',
            "text": "<text>A</text>",
            "image": '<image href="#x"/>',
            "script": "<script>1</script>",
            "external href": '<use href="https://x.example/a.svg#a"/>',
            "event attr": '<path onclick="x()" fill="#00897B" d="M0 0h1v1z"/>',
            "css import": "<style>@import url(https://x.example/a.css);</style>",
            "css url": '<path style="filter:url(https://x.example/f)" d="M0 0h1v1z"/>',
        }
        for name, body in cases.items():
            self.assertTrue(self.errors_for(body), name)
        self.assertTrue(self.errors_for("", 'viewBox="0 0 10 10" width="10"'))
        self.assertTrue(self.errors_for("", 'onload="x()" viewBox="0 0 10 10"'))
        self.assertTrue(self.errors_for("", ""))  # 缺 viewBox


    def test_recolor_changes_paints_only(self):
        text = """<svg xmlns="http://www.w3.org/2000/svg">
<!-- fill="#abc123" --> <title>#abc123</title>
<defs><linearGradient id="abc123"><stop stop-color='#abc123'/></linearGradient></defs>
<style><![CDATA[#abc123:hover { fill /* note */ : #abc123 !important;stroke:url(#abc123) }]]></style>
<use href="#abc123" data-label="#abc123" style="--name:'stroke:#abc123'; fill: #abc123"/>
<path fill="url('#abc123')" stroke=" #abc123 "/></svg>"""
        self.assertEqual(logo.svg_colors(text), ["#abc123"] * 4)
        changed = logo.recolor_text(text, {"#ABC123": "#00897B"})
        self.assertEqual(changed.count("#00897B"), 4)
        self.assertEqual(changed.replace("#00897B", "#abc123"), text)
        for token in ("<!-- fill=", "#abc123:hover", "href=", "data-label=", "--name:", "url("):
            self.assertEqual(changed.split(token)[1][:9], text.split(token)[1][:9])
        self.assertEqual(logo.recolor_text(text, {"#111111": "#00897B"}), text)

    def test_xml_attribute_whitespace_preserves_paint_offsets(self):
        import xml.etree.ElementTree as ET
        for gap in ("\n", "\r\n", "\r", "\t"):
            text = f"""<path style="font-family:'Example{gap}Sans';fill:&#35;00897B;--label:'Rain;fill:#FF0000;'"/>"""
            with self.subTest(gap=gap):
                self.assertEqual(logo.style_colors(ET.fromstring(text).get("style")), [("fill", "#00897B")])
                self.assertEqual(logo.svg_colors(text), ["#00897B"])
                self.assertEqual(logo.recolor_text(text, {"#00897B": "#FFFFFF", "#FF0000": "#000000"}),
                                 text.replace("&#35;00897B", "#FFFFFF"))
        # 字符引用与样式表里的换行仍会打断 CSS 字符串，只有属性原文中的换行折为空格。
        css = "--label:'Rain\n;fill:#00897B;--note:'blue'"
        for text in ('<path style="' + css.replace("\n", "&#10;") + '"/>',
                     "<style>path{" + css + "}</style>"):
            with self.subTest(text=text):
                self.assertEqual(logo.svg_colors(text), ["#00897B"])

    def test_style_values_can_span_xml_text_nodes(self):
        text = """<svg><style>
        rect { fill:<![CDATA[#FF6600]]>; stroke:#FF<![CDATA[66]]>00 }
        .x { color:&#35;FF<!-- keep -->6600; --text:'<![CDATA[;fill:#FF6600;]]>' }
        </style></svg>"""
        self.assertEqual(logo.svg_colors(text), ["#FF6600"] * 3)
        result = logo.recolor_text(text, {"#FF6600": "#112233"})
        self.assertIn("fill:<![CDATA[#112233]]>; stroke:#11<![CDATA[22]]>33", result)
        self.assertIn("color:#11<!-- keep -->2233; --text:'<![CDATA[;fill:#FF6600;]]>'", result)
        self.assertEqual(logo.svg_colors(result), ["#112233"] * 3)

    def test_filter_color_spans_preserve_ids_and_non_paint_text(self):
        text = r"""<svg><g id="ff6600"/><!-- filter="drop-shadow(1px 0 #ff6600)" -->
<style>#ff6600:hover { fi\6c ter: url('#ff6600') DROP-SHADOW(#ff<!--keep-->6600 -1px 0)
    blur(1px)drop-shadow(.5em 0 3px /* #ff6600 */ <![CDATA[#ABC123]]>) !important;
    --label: "filter:drop-shadow(1px 0 #ff6600)" }</style>
<path filter="url(#ff6600) drop-shadow(2px 0 &#35;ff6600)" data-label="#ff6600"
    style="filter:drop-shadow(#ABC123 0 0) drop-shadow(5px 0px 0px #ff6600)"/></svg>"""
        self.assertEqual(logo.svg_colors(text), ["#ff6600", "#ABC123", "#ff6600", "#ABC123", "#ff6600"])
        expected = (text.replace("#ff<!--keep-->6600", "#11<!--keep-->2233").replace("#ABC123", "#00897B")
                    .replace("&#35;ff6600", "#112233").replace("0px #ff6600)", "0px #112233)"))
        self.assertEqual(logo.recolor_text(text, {"#FF6600": "#112233", "#ABC123": "#00897B"}), expected)

    def test_filters_are_checked_and_mapped_like_other_colors(self):
        import xml.etree.ElementTree as ET
        from types import SimpleNamespace
        import covers
        import importer
        import motions
        p = SimpleNamespace(palette={"primary": "#00897B"})
        for body in ('<path filter="drop-shadow(1px 0 #FF6600)"/>',
                     '<path style="filter:drop-shadow(5px 0px 0px #FF6600)"/>',
                     '<style>path {filter:drop-shadow(#FF6600 0 0)}</style><path/>'):
            with self.subTest(body=body):
                self.assertIn("#FF6600", " ".join(self.errors_for(body)))
                errors = []
                svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10">{body}</svg>'
                covers.check_cover_elements(ET.fromstring(svg), "card", errors, assets=set(), colors=self.PALETTE)
                self.assertIn("#FF6600", " ".join(errors))
                white = ET.fromstring(svg.replace("#FF6600", "#FFFFFF"))
                self.assertTrue(motions.mask_color_problems(white, self.PALETTE))
                report = importer.analyze(p, svg.encode(), "svg", False, {}, False)
                self.assertEqual(report["unresolved"], ["#FF6600"])
                resolved = importer.analyze(p, svg.encode(), "svg", False, {"#FF6600": ("map", "primary")}, False)
                self.assertEqual(resolved["final"], svg.replace("#FF6600", "#00897B"))
        for color in ("#f60", "rgb(255, 102, 0)"):
            normalized, _ = importer.normalize(
                f'<svg xmlns="http://www.w3.org/2000/svg"><path filter="drop-shadow(1px 0 {color})"/></svg>')
            self.assertEqual(logo.svg_colors(normalized), ["#FF6600"])

    def test_uncertain_shadow_colors_are_rejected_without_partial_replacement(self):
        self.assertEqual(self.errors_for('<path filter="blur(1px) drop-shadow(1px 0)"/>'), [])
        for shadow in ("drop-shadow(0 0 var(--ink, #00897B))", "drop-shadow(#00897B 0 0 #FFFFFF)",
                       "drop-shadow(0 0 rgba(0,0,0,.5))", "drop-shadow(0 0 #00897B"):
            body = f'<path style="filter:{shadow}"/>'
            self.assertIn("不合规", " ".join(self.errors_for(body)), shadow)
            self.assertEqual(logo.recolor_text(body, {"#00897B": "#FF6600"}), body)

    def test_class_normalization_preserves_css_only_properties_and_shared_selectors(self):
        import importer
        for prop in ("-webkit-filter", "FILTER", "backdrop-filter", "-webkit-backdrop-filter", r"fi\6c ter"):
            for extra in ("", "<style>.a{fill:#00897B}</style>"):
                svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10">{extra}'
                       f'<style>.a{{{prop}:drop-shadow(0 1px #FF6600)}}</style><path class="a"/></svg>')
                with self.subTest(prop=prop, extra=extra):
                    self.assertEqual(importer.normalize(svg), (svg, []))
                    self.assertEqual(logo.recolor_text(svg, {"#FF6600": "#111111"}), svg.replace("#FF6600", "#111111"))

    def test_xml_escapes_and_paint_fallbacks(self):
        import xml.etree.ElementTree as ET
        import covers
        import motions
        text = """<svg xmlns="http://www.w3.org/2000/svg"><g id="abc123"/>
<path style="--label:&quot;blue;fill:#ff0000;test&quot;;fill:URL(&quot;#abc123&quot;) #abc123"/>
<style>.x{stroke:&#35;abc123;--label:&apos;;fill:#ff0000;&apos;}</style>
<path fill="URL(#abc123) #FFFFFF"/></svg>"""
        self.assertEqual(logo.svg_colors(text), ["#abc123", "#abc123", "#FFFFFF"])
        changed = logo.recolor_text(text, {"#ABC123": "#00897B", "#FF0000": "#000000"})
        self.assertEqual(changed, text.replace(") #abc123", ") #00897B").replace("&#35;abc123", "#00897B"))
        self.assertEqual(logo.recolor_text(text, {"#FF0000": "#000000"}), text)
        root = covers.isolate(ET.fromstring(changed), "logo")
        self.assertEqual(logo.svg_reference_errors(root, "test"), [])
        self.assertIn("#FFFFFF", " ".join(motions.mask_color_problems(root, {"#00897B"})))
        self.assertEqual(logo.paint_color('url("#abc123") #FFFFFF'), "#FFFFFF")
        css = """.x { /* url(old.css) */ --label:"}@import old {"; fill:#00897B }"""
        self.assertEqual(covers.cover_css_problems(css), [])
        self.assertEqual(self.errors_for(f"<style>{css}</style>"), [])
        self.assertTrue(self.errors_for('<style>.x{filter:url("old.css")}</style>'))

    def test_unfinished_css_is_read_like_a_browser(self):
        """字符串没写完时遇到换行就中断，转义的引号不开始字符串，后面的颜色和外链照常生效。"""
        paint, url = "fill:#ABC123", "background:url(https://x.example/a.png)"
        for css in ('.a{content:"x\n;%s}.b{content:"y"}', ".a{content:'x\r\n;%s}.b{content:'y'}",
                    r'.a{--x:\";%s;--y:\"}', '.a{%s;content:"x', ".a{%s}/* x"):
            with self.subTest(css=css):
                self.assertEqual(logo.svg_colors(f"<svg><style>{css % paint}</style></svg>"), ["#ABC123"])
                self.assertTrue(logo.external_css(css % url))
        for css in ('.a{content:";%s"}', r'.a{content:"\";%s"}', '.a{content:"x\\\n;%s"}', "/* ' */.a{content:';%s'}"):
            with self.subTest(css=css):
                self.assertEqual(logo.svg_colors(f"<svg><style>{css % paint}</style></svg>"), [])
                self.assertFalse(logo.external_css(css % url))

    def test_special_style_text_does_not_hang(self):
        import time
        css = ".a{fill:#ABC123;" + r"\a" * 25 + "}"
        start = time.process_time()
        self.assertEqual(logo.svg_colors(f"<svg><style>{css}</style></svg>"), ["#ABC123"])
        self.assertFalse(logo.animated_style(css))
        self.assertLess(time.process_time() - start, 1)

    def test_css_and_fragment_checks_match_static_artwork(self):
        self.assertEqual(self.errors_for("""<g id="abc123"/><use href="#abc123"/>
            <path style="--label:'transition: blue; url(#old)';fill: url( '#abc123' )"/>
            <style>/* url(#none) */ .animation:hover {fill: #00897B!important}</style>"""), [])
        for body in ('<path fill="url(#absent)"/>', '<use href="#absent"/>',
                     '<path style="clip-path:url( #absent )"/>', '<style>.x{stroke:url(#absent)}</style>'):
            self.assertIn("#absent", " ".join(self.errors_for(body)), body)
        for body in ('<g style="fill /* accent */ : #ff0000"/>', '<style>.s { STROKE: /*x*/ #FF0000 }</style>',
                     '<path style="color:#FF0000 !important"/>'):
            self.assertIn("#FF0000", " ".join(self.errors_for(body)).upper(), body)
        for body in ('<style>@-webkit-keyframes slide {}</style>', '<g style="transition/**/:fill 1s"/>',
                     r'<g style="anim\61 tion: spin 1s"/>'):
            self.assertIn("动画", " ".join(self.errors_for(body)), body)


class ImagePairTest(unittest.TestCase):
    def test_partial_copy_rolls_back_without_removing_another_writers_file(self):
        import os
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as td, patch.object(logo, "PROJECTS", Path(td)):
            d = Path(td) / "assets"
            src = Path(td) / "image.png"
            src.write_bytes(b"original")
            link = os.link

            def race(tmp, target):
                if target.suffix == ".md":
                    target.write_text("已有说明")
                link(tmp, target)

            with patch.object(os, "link", side_effect=race), self.assertRaises(logo.LogoError):
                logo.register_image_pair(d, src, "art", lambda *_: "本次登记")
            self.assertEqual([f.name for f in d.iterdir()], ["001-art.md"])
            self.assertEqual((d / "001-art.md").read_text(), "已有说明")
            with self.assertRaises(logo.LogoError):
                logo.register_image_pair(d, src, "art", lambda *_: "禁止复用缺图的编号")


class PreviewAndModesTest(unittest.TestCase):
    class FakeProject:
        palette = {"primary": "#00897B", "ink": "#1A1A1A"}

        def mode_map(self, mode):
            return {"#00897B": "#000000", "#1A1A1A": "#000000"} if mode == "mono" else {}

    def test_override_wins_over_recolor(self):
        p = self.FakeProject()
        with tempfile.TemporaryDirectory() as td:
            ldir = Path(td)
            (ldir / "icon.svg").write_text('<path fill="#00897B"/>', encoding="utf-8")
            self.assertIn("#000000", logo.layout_mode_text(p, ldir, "icon", "mono"))
            (ldir / "icon.mono.svg").write_text("OVERRIDE", encoding="utf-8")
            self.assertEqual(logo.layout_mode_text(p, ldir, "icon", "mono"), "OVERRIDE")
            self.assertIn("#00897B", logo.layout_mode_text(p, ldir, "icon", "color"))  # color 不可覆盖

    def test_override_palette_allows_black_and_white(self):
        p, base = self.FakeProject(), {"#00897B"}
        self.assertEqual(logo.layout_palette(p, Path("icon.svg"), base), base)  # 普通版式只能用色板
        self.assertEqual(logo.layout_palette(p, Path("cover-2.7x1.svg"), base), base)  # 比例里的点不算配色模式
        mono = logo.layout_palette(p, Path("icon.mono.svg"), base)
        self.assertTrue({"#000000", "#FFFFFF", "#00897B"} <= mono)
        self.assertNotIn("#FF0000", mono)

    def test_dark_background(self):
        self.assertEqual(logo.dark_background(self.FakeProject()), "#1A1A1A")
        light = self.FakeProject()
        light.palette = {"a": "#FFFFFF", "b": "#CCCCCC"}
        self.assertEqual(logo.dark_background(light), "#111111")


class AppBackgroundTest(unittest.TestCase):
    class P:
        palette = {"primary": "#00897B", "ink": "#1A1A1A"}

        def __init__(self, export):
            self.cfg = {"export": export}

    def test_resolution_and_alias(self):
        self.assertEqual(logo.app_background(self.P({"app_background": "ink"})), "#1A1A1A")
        self.assertEqual(logo.app_background(self.P({"android_background": "primary"})), "#00897B")  # 旧名兼容
        self.assertEqual(logo.app_background(self.P({"app_background": "ink", "android_background": "primary"})),
                         "#1A1A1A")  # 新名优先
        for bad in ({}, {"app_background": "nope"}):
            with self.assertRaises(logo.LogoError):
                logo.app_background(self.P(bad))


class ProfileWarningsTest(unittest.TestCase):
    TODAY = dt.date.today().isoformat()

    def warn(self, item: dict) -> list[str]:
        return logo.spec_warnings("t", item)

    def test_official(self):
        self.assertEqual(self.warn({"verified_on": self.TODAY, "source": "https://x"}), [])
        self.assertTrue(self.warn({"source": "https://x"}))  # 未核实
        self.assertTrue(self.warn({"verified_on": self.TODAY}))  # 缺来源
        self.assertTrue(self.warn({"verified_on": "2020-01-01", "source": "https://x"}))  # 过期

    def test_common_and_generic(self):
        for basis in ("common", "generic"):
            self.assertEqual(self.warn({"basis": basis, "verified_on": self.TODAY, "verify_note": "依据"}), [])
            self.assertTrue(self.warn({"basis": basis, "verified_on": self.TODAY}))  # 缺依据
            self.assertTrue(self.warn({"basis": basis, "verified_on": "2020-01-01", "verify_note": "依据"}))
            self.assertTrue(self.warn({"basis": basis, "verify_note": "依据"}))  # 缺复核日期
        self.assertTrue(self.warn({"basis": "guess", "verified_on": self.TODAY, "verify_note": "x"}))

    def test_real_configs_are_clean(self):
        self.assertEqual(logo.profile_warnings(), [])
        t = logo.load_targets()
        self.assertTrue({"compose", "favicon", "ios", "android", "avatar"} <= set(t))
        self.assertNotIn("social", t)  # 封面不属于 Logo 资产


class LogoAssetsTest(unittest.TestCase):
    class P:
        palette = {"primary": "#00897B", "ink": "#1A1A1A"}

        def __init__(self, export):
            self.cfg = {"export": export}

    def test_targets_and_legacy_profiles(self):
        self.assertEqual(logo.project_targets(self.P({"targets": ["ios", "svg"]})), ["svg", "ios"])  # 固定顺序
        self.assertEqual(logo.project_targets(self.P({"profiles": ["general", "social", "favicon"]})),
                         ["svg", "favicon", "avatar"])
        self.assertEqual(logo.project_targets(self.P({})), [])
        with self.assertRaises(logo.LogoError):
            logo.project_targets(self.P({"targets": ["cover"]}))

    def test_icon_mode_alias(self):
        self.assertEqual(logo.icon_mode(self.P({"icon_mode": "mono", "android_foreground_mode": "reversed"})), "mono")
        self.assertEqual(logo.icon_mode(self.P({"android_foreground_mode": "reversed"})), "reversed")
        self.assertEqual(logo.icon_mode(self.P({})), "color")

    def test_compose_geometry(self):
        import xml.etree.ElementTree as ET
        src = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 50 100"><path d="M0 0h1v1z"/></svg>'
        root = ET.fromstring(logo.compose_svg(src, 0.64, "#00897B"))
        ns = "{http://www.w3.org/2000/svg}"
        self.assertEqual(root.get("viewBox"), "0 0 1000 1000")
        rect, inner = list(root)
        self.assertEqual((rect.tag, rect.get("fill"), rect.get("width")), (f"{ns}rect", "#00897B", "1000"))
        self.assertEqual([inner.get(k) for k in ("x", "y", "width", "height")], ["180", "180", "640", "640"])
        self.assertEqual(inner.get("preserveAspectRatio"), "xMidYMid meet")  # 等比，不拉伸
        self.assertEqual(len(ET.fromstring(logo.compose_svg(src, 0.5, None))), 1)  # 不铺底色时只有图形
        with self.assertRaises(logo.LogoError):
            logo.compose_svg('<svg xmlns="http://www.w3.org/2000/svg"/>', 0.5, None)

    def test_write_ico(self):
        import struct
        def fake_png(w, h):
            return b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + struct.pack(">II", w, h) + b"\0" * 9
        with tempfile.TemporaryDirectory() as td:
            pngs = []
            for s in (16, 256):
                f = Path(td) / f"{s}.png"
                f.write_bytes(fake_png(s, s))
                pngs.append(f)
            data = logo.write_ico(pngs, Path(td) / "a.ico").read_bytes()
            self.assertEqual(struct.unpack("<HHH", data[:6]), (0, 1, 2))
            e1, e2 = data[6:22], data[22:38]
            self.assertEqual(e1[0], 16)
            self.assertEqual(e2[0], 0)  # 256 在 ICO 目录中记为 0
            off2 = struct.unpack("<I", e2[12:16])[0]
            self.assertEqual(data[off2:off2 + 8], b"\x89PNG\r\n\x1a\n")


class FeatureParsingTest(unittest.TestCase):
    def test_defaults_keep_glyphs(self):
        f = logo.parse_features(None)
        self.assertEqual(f, {"kern": True, "liga": False, "clig": False, "calt": False, "dlig": False})

    def test_syntax(self):
        f = logo.parse_features("calt, -kern, ss02, cv05=2, +liga")
        self.assertEqual((f["calt"], f["kern"], f["ss02"], f["cv05"], f["liga"]), (True, False, True, 2, True))
        self.assertFalse(logo.parse_features(None, no_kern=True)["kern"])  # --no-kern 等同 -kern
        for bad in ("bad tag", "toolong", "ss0", "cv05=x"):
            with self.assertRaises(logo.LogoError):
                logo.parse_features(bad)


@unittest.skipUnless(any(f.name == "Inter-Regular.ttf" for f in FONT_BINARIES), "Inter 未下载（./logo fonts fetch inter）")
class ShapingTest(unittest.TestCase):
    # HarfBuzz 14.6.0（hb-shape --features=-liga,-calt）对 Inter Regular 的总前进宽度，单位为字体单位
    HARFBUZZ = {"AV": 2686, "To": 2390, "AVATAR": 7664, "Cat&Dog": 8597, "->": 2297}

    def shape(self, text, spec=None):
        return logo.shape_text(next(f for f in FONT_BINARIES if f.name == "Inter-Regular.ttf"), text, logo.parse_features(spec))

    def test_matches_harfbuzz_reference(self):
        for text, expected in self.HARFBUZZ.items():
            self.assertEqual(sum(g[2] for g in self.shape(text)), expected, text)

    def test_substitution_only_when_requested(self):
        self.assertEqual(len(self.shape("->")), 2)                  # 默认：两个字形，保持原样
        self.assertEqual(len(self.shape("->", "calt")), 1)          # 开启 calt：替换成箭头
        self.assertEqual(sum(g[2] for g in self.shape("->", "calt")), 1954)

    def test_clusters_are_character_indices(self):
        glyphs = self.shape("A猫B")
        self.assertEqual([(g[0] == 0, g[1]) for g in glyphs], [(False, 0), (True, 1), (False, 2)])


class LabelFontTest(unittest.TestCase):
    def test_label_font_is_a_ready_cjk_font_or_default(self):
        """拼图标注要能显示中文：有已下载的中文登记字体就用它，否则回到 magick 默认字体。"""
        args = logo.label_font_args()
        if args:
            self.assertEqual(args[0], "-font")
            self.assertTrue(Path(args[1]).is_file())
            self.assertIn(Path(args[1]).name, {"SourceHanSansSC-Bold.otf", "LXGWWenKai-Medium.ttf"})
        else:
            self.assertFalse(any(f.name in {"SourceHanSansSC-Bold.otf", "LXGWWenKai-Medium.ttf"} for f in FONT_BINARIES))


class SkillDocsTest(unittest.TestCase):
    """技能与参考文档之间的相对链接必须有效：设计方法、中文排版等参考文件被技能正文引用。"""

    def test_relative_links_resolve(self):
        root = REPO
        docs = sorted((root / ".agents" / "skills").rglob("*.md"))
        self.assertIn(root / ".agents/skills/logo-workflow/references/design-method.md", docs)
        self.assertIn(root / ".agents/skills/logo-workflow/references/chinese-typography.md", docs)
        for doc in docs:
            for target in re.findall(r"\]\(([^)\s]+)\)", doc.read_text(encoding="utf-8")):
                if re.match(r"[a-z]+:", target) or target.startswith("#"):
                    continue
                with self.subTest(doc=doc.relative_to(root).as_posix(), link=target):
                    self.assertTrue((doc.parent / target.split("#", 1)[0]).exists())



class CardUnitTest(unittest.TestCase):
    """展示卡文件名：宽窄 × 浅深，名为 card 的图标不算展示卡。"""

    def test_names(self):
        import cards
        self.assertEqual(cards.card_name("demo", "narrow", True), "demo-card-narrow-dark-latest.svg")
        self.assertEqual(cards.card_name("demo", "wide", False), "demo-card-latest.svg")
        self.assertTrue(cards.is_card("demo", "demo-card-latest.svg"))
        self.assertFalse(cards.is_card("demo", "demo-primary-latest.svg"))
        self.assertFalse(cards.is_card("demo", "demo-icon-001-card-latest.svg"))  # 名为 card 的图标不是展示卡


if __name__ == "__main__":
    unittest.main()
