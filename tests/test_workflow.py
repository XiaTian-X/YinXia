"""端到端流程测试：在隔离工作区里经由真实的 ./logo 命令与 Git 钩子走完整流程。"""
from __future__ import annotations

import hashlib
import json
import shutil
import struct
import subprocess
import tempfile
import tomllib
import unittest
from pathlib import Path

from helpers import FONT_BINARIES, HAS_RENDER, PRIMARY, TRIANGLE, Workspace, fill_doc, logo

ALL_TARGETS = '["svg", "favicon", "ios", "android", "avatar"]'


def set_targets(p: Path, targets: str = ALL_TARGETS) -> None:
    toml = p / "project.toml"
    text = toml.read_text(encoding="utf-8")
    new = text.replace('targets = ["svg", "favicon"]', f"targets = {targets}")
    assert new != text, "模板中找不到 targets 行"
    toml.write_text(new, encoding="utf-8")


def prepare_release(ws: Workspace, slug: str = "demo", extra: dict[str, str] | None = None) -> str:
    """在已有 A-v001 的项目上完成定稿决策与 r1 发布（只放主版 primary.svg 与 extra 中的文件），并提交。"""
    p = ws.projects / slug
    ws.logo("decision", slug, "finalize-a-v001", "--title", "定稿 A-v001")
    fill_doc(next((p / "decisions").glob("*.md")))
    ws.logo("release", slug, "--from", "A-v001")
    rdir = p / "releases" / "r1"
    (rdir / "layouts" / "primary.svg").write_text(TRIANGLE.format(c=PRIMARY), encoding="utf-8")
    for name, text in (extra or {}).items():
        (rdir / "layouts" / name).write_text(text, encoding="utf-8")
    fill_doc(rdir / "release.md")
    with (rdir / "release.md").open("a", encoding="utf-8") as f:
        f.write("\n依据：decisions/001-finalize-a-v001.md\n")
    fill_doc(rdir / "guide.md")
    ws.logo("index")
    r = ws.commit("projects", f"[{slug}] release r1")
    assert r.returncode == 0, ws.blocked(r)
    return "r1"


def pixel(png: Path, x: str, y: str) -> str:
    """读取 PNG 某点颜色（RRGGBBAA）；x/y 可用 fx 表达式，如 "w/2"。"""
    return subprocess.run(["magick", str(png), "-format", f"%[hex:p{{%[fx:{x}],%[fx:{y}]}}]", "info:"],
                          capture_output=True, text=True, check=True).stdout.strip().upper()


# 标志与标语组合版：Inter 转曲的英文标语（outline 注释记录原文，检查据此核对登记的标语）
SLOGAN_SVG = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 100">'
              '<!-- outline: font=inter size=10 text="{text}" -->'
              f'<path fill="{PRIMARY}" d="M10 90 50 10 90 90Z"/><path fill="{PRIMARY}" d="M110 40h80v20h-80z"/></svg>\n')


TAGLINE_SVG = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 40">'
               '<!-- outline: font=inter size=10 text="{text}" -->'
               f'<path fill="{PRIMARY}" d="M10 10h180v20h-180z"/></svg>\n')


@unittest.skipUnless(HAS_RENDER, "需要 resvg 与 magick")
class SloganTest(unittest.TestCase):
    """标语随发布冻结：release.md 登记，slogan.svg 组合版须与之一致，指南、首页与交接说明书带上标语。"""

    def setUp(self):
        self.ws = Workspace(with_fonts=True)
        self.addCleanup(self.ws.cleanup)
        ws = self.ws
        self.p = ws.new_project()
        toml = self.p / "project.toml"
        toml.write_text(toml.read_text(encoding="utf-8").replace("[fonts]\nused = []", '[fonts]\nused = ["inter"]'),
                        encoding="utf-8")
        ws.new_version()
        self.assertEqual(ws.commit("projects", "[demo] A-v001").returncode, 0)
        ws.logo("decision", "demo", "finalize-a-v001", "--title", "定稿")
        fill_doc(next((self.p / "decisions").glob("*.md")))
        ws.logo("release", "demo", "--from", "A-v001")
        self.r1 = self.p / "releases" / "r1"
        (self.r1 / "layouts" / "primary.svg").write_text(TRIANGLE.format(c=PRIMARY), encoding="utf-8")
        md = self.r1 / "release.md"
        text = md.read_text(encoding="utf-8")
        for key, value in (("中文", "日日精进"), ("英文", "Better every day"), ("拼音", "无"),
                           ("副标语", "每天多做一点"), ("副标语拼音", "无")):
            text = "\n".join(f"- **{key}**：{value}" if line.startswith(f"- **{key}**：（") else line
                             for line in text.splitlines()) + "\n"
        md.write_text(text + "\n依据：decisions/001-finalize-a-v001.md\n", encoding="utf-8")
        fill_doc(md)
        fill_doc(self.r1 / "guide.md")

    def commit(self, msg: str):
        self.ws.logo("index")
        return self.ws.commit("projects", msg)

    @unittest.skipUnless({"Inter-Regular.ttf", "SourceHanSansSC-Bold.otf"} <= {f.name for f in FONT_BINARIES},
                         "需要 Inter 与思源黑体")
    def test_split_lockup_numbers_and_brand_in_delivery(self):
        ws, md = self.ws, self.r1 / "release.md"
        cfg = self.p / "project.toml"
        cfg.write_text(cfg.read_text().replace('name = "Demo"', 'name = "演示 Demo"'))
        source = md.read_text(encoding="utf-8").replace("日日精进", "营业")
        md.write_text(source.replace("Better every day", "Open 12 hours"), encoding="utf-8")
        parts = {s: ws.logo("outline", "--project", "demo", "--text", s, "--fill", PRIMARY,
                            "--font", "inter" if s.isascii() else "source-han-sans-sc-bold").stdout
                 for s in ("营业", "Open 24", "Demo Open 24", "hours", "Demo", "Demo 24")}

        def lockup(*lines):
            body = "".join(f'<g transform="translate(0 {120 * i})">{parts[s]}</g>' for i, s in enumerate(lines))
            return f'<svg xmlns="{logo.SVG_NS}" viewBox="0 -100 600 400">{body}</svg>\n'

        paths = [self.r1 / "layouts" / name for name in ("slogan.svg", "slogan.mono.svg")]
        for f, label in zip(paths, ("Open 24", "Demo Open 24")):
            f.write_text(lockup("营业", label, "hours"), encoding="utf-8")
        check = ws.logo("check").stdout
        for command in (("latest", "demo"), ("export", "demo", "svg")):
            self.assertIn("对不上", ws.logo(*command, ok=False).stderr)
        reasons = ws.blocked(self.commit("wrong split number"))
        for f in paths:
            for output in (check.splitlines(), reasons):
                self.assertTrue(any(f.name in line and "对不上" in line for line in output), output)

        md.write_text(source.replace("Better every day", "Demo 24"), encoding="utf-8")
        for f in paths:
            f.write_text(lockup("Demo", "Demo 24"), encoding="utf-8")
        self.assertNotIn("对不上", ws.logo("check").stdout)
        ws.logo("latest", "demo")
        r = self.commit("brand and slogan")
        self.assertEqual(r.returncode, 0, ws.blocked(r))
        ws.logo("render", "demo", "primary", "--format", "svg")
        ws.logo("export", "demo", "svg")
        self.assertEqual((self.p / "latest/demo-slogan-latest.svg").read_bytes(), paths[0].read_bytes())
        self.assertEqual((self.p / "dist/r1/svg/demo-slogan-mono.svg").read_bytes(), paths[1].read_bytes())

    @unittest.skipUnless(any(f.name == "Inter-Regular.ttf" for f in FONT_BINARIES), "需要 Inter")
    def test_stale_english_number_in_selected_pinyin_and_english_tagline(self):
        ws, md = self.ws, self.r1 / "release.md"
        md.write_text(md.read_text(encoding="utf-8").replace("日日精进", "无")
                      .replace("- **拼音**：无", "- **拼音**：yìn xià")
                      .replace("Better every day", "YinXia 2"), encoding="utf-8")
        r = self.commit("register pinyin and english")
        self.assertEqual(r.returncode, 0, ws.blocked(r))
        ws.logo("tagline", "new", "demo", "both", "--title", "双语")
        tdir = self.p / "taglines/001-both"
        fill_doc(tdir / "tagline.md")
        ws.logo("tagline", "version", "demo", "001")
        fill_doc(tdir / "v001/notes.md")
        ws.logo("tagline", "select", "demo", "001", "v001", "--decision", "001")
        ws.logo("latest", "demo")
        latest = self.p / "latest/demo-tagline-latest.svg"
        self.assertEqual(logo.OUTLINE_TEXT_RE.findall(latest.read_text(encoding="utf-8")), ["yìn xià", "YinXia 2"])
        r = self.commit("select bilingual tagline")
        self.assertEqual(r.returncode, 0, ws.blocked(r))

        ws.logo("release", "demo", "--from", "r1")
        r2 = self.p / "releases/r2"
        md = r2 / "release.md"
        md.write_text(md.read_text(encoding="utf-8").replace("YinXia 2", "YinXia 3") +
                      "\n依据：decisions/001-finalize-a-v001.md\n", encoding="utf-8")
        fill_doc(md)
        fill_doc(r2 / "guide.md")
        fallback = r2 / "layouts/tagline.svg"
        fallback.write_text(TAGLINE_SVG.format(text="YinXia 3"), encoding="utf-8")
        ws.logo("latest", "demo")
        ws.logo("export", "demo", "svg")
        self.assertEqual(latest.read_bytes(), fallback.read_bytes())
        self.assertEqual((self.p / "dist/r2/svg/demo-tagline-color.svg").read_bytes(), fallback.read_bytes())
        self.assertIn("- 英文：YinXia 3", (self.p / "dist/r2/guide.md").read_text(encoding="utf-8"))

    def test_inherited_number_is_not_reinterpreted_as_pinyin(self):
        ws, md = self.ws, self.r1 / "release.md"
        md.write_text(md.read_text().replace("- **拼音**：无", "- **拼音**：yìn xià")
                      .replace("Better every day", "YinXia4"))
        names = ("tagline.svg", "slogan.svg", "slogan.mono.svg")
        for name in names:
            (self.r1 / "layouts" / name).write_text(TAGLINE_SVG.format(text="YinXia4"))
        self.assertEqual(self.commit("register number").returncode, 0)
        ws.logo("release", "demo", "--from", "r1")
        r2 = self.p / "releases/r2"
        md = r2 / "release.md"
        md.write_text(md.read_text().replace("YinXia4", "YinXia3") + "\n依据：decisions/001-finalize-a-v001.md\n")
        fill_doc(md)
        fill_doc(r2 / "guide.md")
        for command in (("latest", "demo"), ("export", "demo", "svg")):
            self.assertIn("YinXia4", ws.logo(*command, ok=False).stderr)
        ws.logo("index")
        ws.git("projects", "add", "-A")
        for name in names:
            value = "yin4xia4" if name == "tagline.svg" else "YinXia3"
            (r2 / "layouts" / name).write_text(TAGLINE_SVG.format(text=value))
        reasons = ws.blocked(ws.commit("projects", "inherited number", add=False))
        for name in names:
            self.assertTrue(any(name in msg and "YinXia4" in msg for msg in reasons), reasons)
        self.assertEqual(self.commit("current text and pinyin").returncode, 0)
        ws.logo("export", "demo", "svg")

    @unittest.skipUnless(any(f.name == "Inter-Regular.ttf" for f in FONT_BINARIES), "需要 Inter")
    def test_new_override_and_missing_source_cannot_hide_inherited_numbers(self):
        ws, md = self.ws, self.r1 / "release.md"
        md.write_text(md.read_text().replace("- **拼音**：无", "- **拼音**：yìn xià")
                      .replace("Better every day", "YinXia4"))

        def outline(number):
            body = "".join(ws.logo("outline", "--project", "demo", "--text", line,
                                   "--fill", PRIMARY, "--font", "inter").stdout
                           for line in ("yìn xià", f"YinXia{number}"))
            return f'<svg xmlns="{logo.SVG_NS}" viewBox="0 -100 600 400">{body}</svg>\n'

        old = self.r1 / "layouts/tagline.svg"
        old.write_text(outline(4))
        self.assertEqual(self.commit("old number in base layout").returncode, 0)
        ws.logo("release", "demo", "--from", "r1")
        r2 = self.p / "releases/r2"
        md = r2 / "release.md"
        md.write_text(md.read_text().replace("YinXia4", "YinXia3") + "\n依据：decisions/001-finalize-a-v001.md\n")
        fill_doc(md)
        fill_doc(r2 / "guide.md")
        original = old.read_bytes()
        commands = (("latest", "demo"), ("export", "demo", "svg"))
        for source in (old, self.r1 / "release.md"):
            data = source.read_bytes()
            try:
                source.unlink()
                check = ws.py("print(logo.layout_slogan_problems(logo.PROJECTS / 'demo/releases/r2/layouts/tagline.svg'))")
                self.assertIn(str(source.relative_to(self.p)), check)
                for command in commands:
                    self.assertIn(str(source.relative_to(self.p)), ws.logo(*command, ok=False).stderr)
            finally:
                source.write_bytes(data)

        base, override = r2 / "layouts/tagline.svg", r2 / "layouts/tagline.reversed.svg"
        base.write_text(outline(3))
        override.write_bytes(original)
        for command in commands:
            self.assertIn("YinXia4", ws.logo(*command, ok=False).stderr)
        ws.logo("index")
        ws.git("projects", "add", "-A")
        override.write_bytes(base.read_bytes())
        reasons = ws.blocked(ws.commit("projects", "old text in staged override", add=False))
        self.assertTrue(any(override.name in msg and "YinXia4" in msg for msg in reasons), reasons)

        ws.logo("latest", "demo")
        self.assertEqual(self.commit("current number in both layouts").returncode, 0)
        ws.logo("export", "demo", "svg")
        for f in (self.p / "latest/demo-tagline-reversed-latest.svg", self.p / "dist/r2/svg/demo-tagline-reversed.svg"):
            self.assertEqual(logo.OUTLINE_TEXT_RE.findall(f.read_text()), ["yìn xià", "YinXia3"])

    @unittest.skipUnless({"Inter-Regular.ttf", "SourceHanSansSC-Bold.otf"} <= {f.name for f in FONT_BINARIES},
                         "需要 Inter 与思源黑体")
    def test_partial_language_lockup_and_numeric_range_in_delivery(self):
        ws, md = self.ws, self.r1 / "release.md"
        cfg = self.p / "project.toml"
        cfg.write_text(cfg.read_text().replace('name = "Demo"', 'name = "Demo Studio"'))
        md.write_text(md.read_text().replace("日日精进", "营业").replace("Better every day", "Studio 24"))

        def outline(*lines):
            body = []
            for i, line in enumerate(lines):
                paths = ws.logo("outline", "--project", "demo", "--text", line, "--fill", PRIMARY,
                                "--font", "inter" if line.isascii() else "source-han-sans-sc-bold").stdout
                body.append(f'<g transform="translate(15 {120 + i * 125})">{paths}</g>')
            return f'<svg xmlns="{logo.SVG_NS}" viewBox="0 0 1000 320">{"".join(body)}</svg>\n'

        lockup = self.r1 / "layouts/slogan.svg"
        lockup.write_text(outline("Demo Studio", "营业"))
        self.assertEqual(self.commit("only Chinese slogan with full brand name").returncode, 0)
        ws.logo("latest", "demo")
        ws.logo("render", "demo", "primary", "--format", "svg")
        ws.logo("export", "demo", "svg")
        self.assertEqual((self.p / "dist/r1/svg/demo-slogan-color.svg").read_bytes(), lockup.read_bytes())

        ws.logo("release", "demo", "--from", "r1")
        r2 = self.p / "releases/r2"
        md = r2 / "release.md"
        md.write_text(md.read_text().replace("Studio 24", "Ages 3-6") + "\n依据：decisions/001-finalize-a-v001.md\n")
        fill_doc(md)
        fill_doc(r2 / "guide.md")
        tagline = r2 / "layouts/tagline.svg"
        tagline.write_text(outline("Ages 36"))
        for command in (("latest", "demo"), ("export", "demo", "svg"), ("render", "demo", "primary", "--format", "svg")):
            self.assertIn("对不上", ws.logo(*command, ok=False).stderr)
        self.assertIn("对不上", "\n".join(ws.blocked(self.commit("wrong range"))))
        tagline.write_text(outline("Ages 3-6"))
        ws.logo("latest", "demo")
        self.assertEqual(self.commit("correct range").returncode, 0)
        ws.logo("export", "demo", "svg")
        self.assertEqual((self.p / "dist/r2/svg/demo-tagline-color.svg").read_bytes(), tagline.read_bytes())

    @unittest.skipUnless(any(f.name == "Inter-Regular.ttf" for f in FONT_BINARIES), "需要 Inter")
    def test_copied_tagline_keeps_original_content_number(self):
        ws, md = self.ws, self.r1 / "release.md"
        md.write_text(md.read_text().replace("日日精进", "无").replace("- **拼音**：无", "- **拼音**：yìn xià")
                      .replace("Better every day", "YinXia4"))
        ws.logo("tagline", "new", "demo", "both")
        group = self.p / "taglines/001-both"
        fill_doc(group / "tagline.md")
        ws.logo("tagline", "version", "demo", "001")
        fill_doc(group / "v001/notes.md")
        ws.logo("tagline", "select", "demo", "001", "v001", "--decision", "001")
        self.assertEqual(self.commit("original number").returncode, 0)

        ws.logo("release", "demo", "--from", "r1")
        r2 = self.p / "releases/r2"
        md = r2 / "release.md"
        text = md.read_text().replace("YinXia4", "YinXia3")
        md.write_text("\n".join("- **中文**：无" if line.startswith("- **中文**：") else line
                                for line in text.splitlines()) + "\n依据：decisions/001-finalize-a-v001.md\n")
        fill_doc(md)
        fill_doc(r2 / "guide.md")
        fallback = r2 / "layouts/tagline.svg"
        fallback.write_text(TAGLINE_SVG.format(text="YinXia3"))
        ws.logo("tagline", "follow", "demo", "001", "--result", "follow", "--note", "确认更新数字")
        for version, args in (("v002", ["--from", "v001"]), ("v003", [])):
            out = ws.logo("tagline", "version", "demo", "001", *args).stdout
            self.assertIn("文字与 r2 登记的标语不一致", out)
            fill_doc(group / version / "notes.md")
            bad = ws.logo("tagline", "select", "demo", "001", version, "--decision", "001", ok=False)
            self.assertIn("YinXia4", bad.stderr)
            state = tomllib.loads((group / "tagline.toml").read_text())["state"]
            self.assertEqual((state["selected"], state["pending"]), ("v001", "r2"))

        for source in (self.r1 / "release.md", group / "v001/notes.md", group / "v001/tagline.svg"):
            original = source.read_bytes()
            try:
                source.unlink()
                bad = ws.logo("tagline", "select", "demo", "001", "v003", "--decision", "001", ok=False)
                self.assertIn(str(source.relative_to(self.p)), bad.stderr)
                self.assertEqual(tomllib.loads((group / "tagline.toml").read_text())["state"], state)
            finally:
                source.write_bytes(original)
        ws.logo("latest", "demo")
        ws.logo("export", "demo", "svg")
        dist = self.p / "dist/r2"
        self.assertEqual((self.p / "latest/demo-tagline-latest.svg").read_bytes(), fallback.read_bytes())
        self.assertEqual((dist / "svg/demo-tagline-color.svg").read_bytes(), fallback.read_bytes())
        self.assertEqual(json.loads((dist / "manifest.json").read_text())["targets"]["svg"]["sources"]["tagline"],
                         {"layout": "r2/tagline.svg"})
        self.assertIn("- 英文：YinXia3", (dist / "guide.md").read_text())
        ws.logo("index")
        ws.git("projects", "add", "-A")
        for version in ("v002", "v003"):
            (group / version / "tagline.svg").write_bytes(fallback.read_bytes())
        # 工作区里的基础稿也有变化，钩子仍须按暂存区中连续沿用的原文判断。
        base = group / "v001/tagline.svg"
        original = base.read_bytes()
        try:
            base.write_bytes(fallback.read_bytes())
            reasons = ws.blocked(ws.commit("projects", "copied number", add=False))
        finally:
            base.write_bytes(original)
        for version in ("v002", "v003"):
            self.assertTrue(any(version in msg and "YinXia4" in msg for msg in reasons), reasons)
        ws.logo("tagline", "select", "demo", "001", "v003", "--decision", "001")
        ws.logo("latest", "demo")
        r = self.commit("replace the old outlines")
        self.assertEqual(r.returncode, 0, ws.blocked(r))

    @unittest.skipUnless({"Inter-Regular.ttf", "SourceHanSansSC-Bold.otf"} <= {f.name for f in FONT_BINARIES},
                         "需要 Inter 与思源黑体")
    def test_joined_languages_and_pinyin_survive_inheritance(self):
        ws, md = self.ws, self.r1 / "release.md"
        md.write_text(md.read_text().replace("日日精进", "上海 24 小时").replace("- **拼音**：无", "- **拼音**：Shànghǎi")
                      .replace("Better every day", "24 hours in Shanghai"))
        for layout, line in (("tagline", "上海 24 小时  24 hours in Shanghai"), ("slogan", "Demo Shang4hai3")):
            body = ws.logo("outline", "--project", "demo", "--text", line, "--fill", PRIMARY,
                           "--font", "inter" if line.isascii() else "source-han-sans-sc-bold").stdout
            (self.r1 / f"layouts/{layout}.svg").write_text(
                f'<svg xmlns="{logo.SVG_NS}" viewBox="0 -100 1800 500">{body}</svg>\n')
        self.assertEqual(self.commit("mixed languages").returncode, 0)
        ws.logo("latest", "demo")
        ws.logo("export", "demo", "svg")
        ws.logo("render", "demo", "primary", "--format", "svg")
        ws.logo("release", "demo", "--from", "r1")
        r2 = self.p / "releases/r2"
        md = r2 / "release.md"
        md.write_text(md.read_text() + "\n依据：decisions/001-finalize-a-v001.md\n")
        fill_doc(md)
        fill_doc(r2 / "guide.md")
        r = self.commit("same outlines")
        self.assertEqual(r.returncode, 0, ws.blocked(r))

    @unittest.skipUnless(any(f.name == "Inter-Regular.ttf" for f in FONT_BINARIES), "需要 Inter")
    def test_compact_pinyin_and_numeric_english_survive_delivery(self):
        ws, md = self.ws, self.r1 / "release.md"
        md.write_text(md.read_text().replace("日日精进", "无").replace("**拼音**：无", "**拼音**：yíng yè")
                      .replace("Better every day", "24 hours"))
        line = "ying2ye4/24 hours"
        body = ws.logo("outline", "--project", "demo", "--text", line, "--fill", PRIMARY, "--font", "inter").stdout
        src = self.r1 / "layouts/tagline.svg"
        src.write_text(f'<svg xmlns="{logo.SVG_NS}" viewBox="0 -100 1400 320">{body}</svg>\n')
        original = src.read_bytes()
        self.assertEqual(logo.OUTLINE_TEXT_RE.findall(src.read_text()), [line])
        for rid in ("r1", "r2"):
            if rid == "r2":
                ws.logo("release", "demo", "--from", "r1")
                md = self.p / "releases/r2/release.md"
                md.write_text(md.read_text() + "\n依据：decisions/001-finalize-a-v001.md\n")
                fill_doc(md)
                fill_doc(md.parent / "guide.md")
                md.write_text(md.read_text().replace("**中文**： 测试内容", "**中文**：无"))
            ws.logo("latest", "demo")
            result = self.commit("keep compact bilingual layout")
            self.assertEqual(result.returncode, 0, ws.blocked(result))
            ws.logo("export", "demo", "svg")
            ws.logo("render", "demo", "tagline", "--format", "svg")
            for f in ("latest/demo-tagline-latest.svg", f"dist/{rid}/svg/demo-tagline-color.svg",
                      f"dist/render/{rid}/demo-tagline-color.svg"):
                self.assertEqual((self.p / f).read_bytes(), original)

    @unittest.skipUnless(any(f.name == "Inter-Regular.ttf" for f in FONT_BINARIES), "需要 Inter")
    def test_decimal_slogan_in_delivery(self):
        ws, md = self.ws, self.r1 / "release.md"
        md.write_text(md.read_text().replace("Better every day", "Save 1.5 hours"))
        svg = self.r1 / "layouts/tagline.svg"
        for number in ("15", "1.5"):
            line = f"Save {number} hours"
            body = ws.logo("outline", "--project", "demo", "--text", line, "--fill", PRIMARY, "--font", "inter").stdout
            svg.write_text(f'<svg xmlns="{logo.SVG_NS}" viewBox="0 -100 1200 200">{body}</svg>\n')
            if number == "15":
                for command in (("latest", "demo"), ("export", "demo", "svg")):
                    self.assertIn("对不上", ws.logo(*command, ok=False).stderr)
                self.assertIn("对不上", "\n".join(ws.blocked(self.commit("missing decimal point"))))
        ws.logo("latest", "demo")
        self.assertEqual(self.commit("decimal point restored").returncode, 0)
        ws.logo("export", "demo", "svg")
        dist = self.p / "dist/r1"
        for output in (self.p / "latest/demo-tagline-latest.svg", dist / "svg/demo-tagline-color.svg"):
            self.assertEqual(logo.OUTLINE_TEXT_RE.findall(output.read_text()), ["Save 1.5 hours"])
        self.assertIn("- 英文：Save 1.5 hours", (dist / "guide.md").read_text())

    def test_slogan_layout_flows_to_exports_and_readme(self):
        ws = self.ws
        (self.r1 / "layouts" / "slogan.svg").write_text(SLOGAN_SVG.format(text="Better every day"), encoding="utf-8")
        self.assertNotIn("标语", ws.logo("check").stdout)  # 英文标语与转曲文字一致
        r = self.commit("[demo] release r1")
        self.assertEqual(r.returncode, 0, ws.blocked(r))
        ws.logo("export", "demo", "svg")
        dist = self.p / "dist" / "r1"
        self.assertTrue((dist / "svg" / "demo-slogan-color.svg").exists())
        guide = (dist / "guide.md").read_text(encoding="utf-8")
        self.assertIn("## 附录：标语（自动生成）", guide)
        self.assertIn("- 中文：日日精进", guide)
        self.assertNotIn("- 拼音：", guide)  # 写“无”的项不列
        ws.logo("latest", "demo")
        self.assertTrue((self.p / "latest" / "demo-slogan-latest.svg").exists())
        meta = ws.projects / "repository.toml"
        old = meta.read_text(encoding="utf-8") if meta.exists() else '[repository]\nkind = "workspace"\n'
        meta.write_text(old + '\n[readme]\ntitle = "演示仓库"\n', encoding="utf-8")
        ws.logo("index")
        self.assertIn("<tr><td nowrap><b>标语</b></td><td><b>日日精进</b><br>Better every day</td></tr>\n"
                      "<tr><td nowrap><b>副标语</b></td><td>每天多做一点</td></tr>",
                      (ws.projects / "README.md").read_text(encoding="utf-8"))
        self.assertIn("- 副标语：每天多做一点", guide)
        self.assertIn("标语（当前发布 r1）：中文 日日精进 / 英文 Better every day", ws.logo("handoff", "brief", "demo").stdout)
        out = ws.logo("release", "demo", "--from", "r1").stdout  # 新发布带上上一版的标语，提交前可改
        self.assertIn("已创建发布：r2", out)
        r2 = (self.p / "releases" / "r2" / "release.md").read_text(encoding="utf-8")
        self.assertIn("- **中文**：日日精进", r2)
        self.assertIn("- **拼音**：（", r2)  # 上一版写“无”的项保留提示，重新确认
        self.assertIn("- **副标语**：每天多做一点", r2)
        self.assertIn("- **副标语拼音**：（", r2)
        self.assertTrue((self.p / "releases" / "r2" / "layouts" / "slogan.svg").exists())

    def test_slogan_layout_must_match_registered_text(self):
        ws = self.ws
        slogan = self.r1 / "layouts" / "slogan.svg"
        slogan.write_text(SLOGAN_SVG.format(text="Something else"), encoding="utf-8")
        self.assertIn("对不上", ws.logo("check").stdout)
        slogan.write_text(SLOGAN_SVG.format(text="日 日 精 进"), encoding="utf-8")  # 空格不影响比对
        self.assertNotIn("对不上", ws.logo("check").stdout)
        two_lines = '<!-- outline: font=x text="日日精进" --><!-- outline: font=x text="久久为功" -->'
        self.assertEqual(logo.slogan_problems({"中文": "日日精进，久久为功"}, two_lines, "x"), [])  # 分行转曲没有标点
        self.assertEqual(logo.slogan_problems({"拼音": "Rì rì jīng jìn"}, '<!-- outline: text="Ri4ri4jing1jin4" -->', "x"), [])
        md = self.r1 / "release.md"
        md.write_text(md.read_text(encoding="utf-8").replace("- **中文**：日日精进", "- **中文**：无")
                      .replace("- **英文**：Better every day", "- **英文**：无"), encoding="utf-8")
        r = self.commit("[demo] release r1")
        self.assertNotEqual(r.returncode, 0)  # 新的标语组合版没有登记标语：提交被拦
        self.assertIn("没有登记标语", "\n".join(ws.blocked(r)))

    def test_override_must_match_slogan_in_index_and_before_delivery(self):
        ws, layouts = self.ws, self.r1 / "layouts"
        good = TAGLINE_SVG.format(text="Better every day")
        for name in ("tagline", "slogan"):
            (layouts / f"{name}.svg").write_text(good, encoding="utf-8")
        r = self.commit("valid base layouts")
        self.assertEqual(r.returncode, 0, ws.blocked(r))
        overrides = [layouts / "tagline.reversed.svg", layouts / "slogan.mono.svg"]
        for path in overrides:
            path.write_text(TAGLINE_SVG.format(text="Wrong message"), encoding="utf-8")
        for command in (("export", "demo", "svg"), ("latest", "demo"), ("render", "demo", "tagline", "--mode", "reversed")):
            with self.subTest(command=command):
                self.assertIn("对不上", ws.logo(*command, ok=False).stderr)
        ws.git("projects", "add", "demo/releases")
        for path in overrides:
            path.write_text(good, encoding="utf-8")  # 只修工作区
        r = ws.commit("projects", "wrong override", add=False)
        for path in overrides:
            self.assertTrue(any(path.name in line and "对不上" in line for line in ws.blocked(r)), ws.blocked(r))
        r = self.commit("valid overrides")
        self.assertEqual(r.returncode, 0, ws.blocked(r))
        ws.logo("export", "demo", "svg")
        self.assertEqual((self.p / "dist/r1/svg/demo-tagline-reversed.svg").read_text(encoding="utf-8"), good)

    def test_appended_review_cannot_change_frozen_slogan(self):
        ws, md = self.ws, self.r1 / "release.md"
        source = md.read_text(encoding="utf-8").replace("日日精进", "无").replace("每天多做一点", "无")
        md.write_text(source, encoding="utf-8")
        r = self.commit("freeze r1")
        self.assertEqual(r.returncode, 0, ws.blocked(r))
        for field in ("中文", "副标语"):
            with self.subTest(field=field):
                md.write_text(source + f"\n## 标语\n- **{field}**：改写\n", encoding="utf-8")
                ws.git("projects", "add", str(md))
                md.write_text(source + "\n用户同意保留当前发布。\n", encoding="utf-8")
                self.assertIn("标语随发布冻结", "\n".join(ws.blocked(ws.commit("projects", "change r1", add=False))))
        r = self.commit("append review")
        self.assertEqual(r.returncode, 0, ws.blocked(r))

    def test_release_requires_staged_guide_and_source_chain(self):
        ws, md = self.ws, self.r1 / "release.md"
        valid = md.read_bytes()
        md.write_bytes(valid.replace(b"A-v001", b"Z-v099"))
        ws.logo("index")
        ws.git("projects", "add", "-A")
        ws.git("projects", "reset", "-q", "demo/releases/r1/guide.md")
        md.write_bytes(valid)
        r = ws.commit("projects", "wrong staged source and missing guide", add=False)
        reasons = "\n".join(ws.blocked(r))
        self.assertIn("无法追溯到这次发布所依据的设计稿", reasons)
        self.assertIn("guide.md", reasons)
        ws.new_version()  # 未暂存的 A-v002 也不能当作已提交的来源
        md.write_bytes(valid.replace(b"A-v001", b"A-v002"))
        ws.git("projects", "add", "demo/releases")
        self.assertIn("无法追溯到这次发布所依据的设计稿", "\n".join(ws.blocked(ws.commit("projects", "missing base", add=False))))
        md.write_bytes(valid)
        ws.git("projects", "add", str(md))
        md.write_bytes(b"broken in worktree only")
        r = ws.commit("projects", "valid staged release", add=False)
        self.assertEqual(r.returncode, 0, ws.blocked(r))
        self.assertIn("A-v001", ws.git("projects", "show", "HEAD:demo/releases/r1/release.md").stdout)

    def test_tagline_and_lockup_on_readme_and_reference_snippet(self):
        ws = self.ws
        layouts = self.r1 / "layouts"
        tagline = layouts / "tagline.svg"
        tagline.write_text(TAGLINE_SVG.format(text="Demo 日日精进"), encoding="utf-8")
        self.assertIn("另有“demo”", ws.logo("check").stdout)  # 仅标语版式不放品牌名
        tagline.write_text(TAGLINE_SVG.format(text="日日精进"), encoding="utf-8")
        (layouts / "slogan.svg").write_text(SLOGAN_SVG.format(text="日日精进"), encoding="utf-8")
        self.assertNotIn("标语", ws.logo("check").stdout)
        out = ws.logo("latest", "demo").stdout
        self.assertTrue((self.p / "latest" / "demo-tagline-latest.svg").exists())
        # 引用片段：居中主版（深色模式换反白版），其下是仅标语版式；没有 GitHub 远程时用相对路径
        self.assertIn("没有 GitHub 远程", out)
        self.assertIn('<source media="(prefers-color-scheme: dark)" srcset="demo/latest/demo-primary-reversed-latest.svg">',
                      out)
        self.assertIn('<img src="demo/latest/demo-tagline-latest.svg" alt="日日精进" height="40">', out)
        ws.git("projects", "remote", "add", "origin", "git@github.com:acme/demo-logo.git")
        branch = ws.git("projects", "symbolic-ref", "--short", "HEAD").stdout.strip()
        out = ws.logo("latest", "demo").stdout
        self.assertIn(f'src="https://raw.githubusercontent.com/acme/demo-logo/{branch}/demo/latest/demo-primary-latest.svg"',
                      out)
        tagline.unlink()  # 没有仅标语版式时，片段用登记的标语文字
        self.assertIn('<p align="center">日日精进<br>Better every day</p>', ws.logo("latest", "demo").stdout)
        tagline.write_text(TAGLINE_SVG.format(text="日日精进"), encoding="utf-8")
        ws.logo("latest", "demo")

        meta = ws.projects / "repository.toml"
        old = meta.read_text(encoding="utf-8") if meta.exists() else '[repository]\nkind = "workspace"\n'
        meta.write_text(old + '\n[readme]\ntitle = "演示仓库"\n', encoding="utf-8")
        r = self.commit("[demo] release r1")
        self.assertEqual(r.returncode, 0, ws.blocked(r))
        readme = (ws.projects / "README.md").read_text(encoding="utf-8")
        hero = '<a href="demo/latest/demo-primary-latest.svg"><img src="demo/latest/demo-primary-latest.svg"'
        img = '<img src="demo/latest/demo-tagline-latest.svg" alt="日日精进" height="48">'
        source = '<source media="(prefers-color-scheme: dark)" srcset="demo/latest/demo-tagline-reversed-latest.svg">'
        line = f'<a href="demo/latest/demo-tagline-latest.svg"><picture>{source}{img}</picture></a>'
        self.assertLess(readme.index(hero), readme.index(line))  # 标语图紧跟头图
        self.assertLess(readme.index(line), readme.index("<b>标语</b></td><td><b>日日精进"))
        lockup = "demo/latest/demo-slogan-latest.svg"
        self.assertIn(f'<tr><td nowrap><b>标语组合版</b></td><td><a href="{lockup}"><img src="{lockup}" '
                      f'alt="Demo 日日精进" height="64"></a><br><a href="{lockup}">标志与标语</a></td></tr>', readme)
        # 没有反白版时只放一张；改回单张后提交检查按暂存区判断，与工作区一致
        toml = self.p / "project.toml"
        cfg = toml.read_text(encoding="utf-8")
        self.assertIn('modes = ["color", "mono", "reversed"]', cfg)
        toml.write_text(cfg.replace('modes = ["color", "mono", "reversed"]', 'modes = ["color", "mono"]'), encoding="utf-8")
        ws.logo("latest", "demo")
        self.assertIn("README", ws.logo("check", ok=False).stdout)  # 首页还是带反白版的旧内容
        r = self.commit("[demo] drop reversed")
        self.assertEqual(r.returncode, 0, ws.blocked(r))
        readme = (ws.projects / "README.md").read_text(encoding="utf-8")
        self.assertIn(f'<a href="demo/latest/demo-tagline-latest.svg">{img}</a>', readme)
        self.assertNotIn("tagline-reversed", readme)


@unittest.skipUnless(HAS_RENDER and any(f.name == "Inter-Regular.ttf" for f in FONT_BINARIES), "需要 resvg、magick 与 Inter")
class TaglineTest(unittest.TestCase):
    """标语图两种来源：发布版式 tagline.svg 随发布冻结；独立标语图 ./logo tagline 单独迭代、选定后优先生效。"""

    def setUp(self):
        self.ws = Workspace(with_fonts=True)
        self.addCleanup(self.ws.cleanup)
        ws = self.ws
        self.p = ws.new_project()
        toml = self.p / "project.toml"
        toml.write_text(toml.read_text(encoding="utf-8").replace("[fonts]\nused = []", '[fonts]\nused = ["inter"]'),
                        encoding="utf-8")
        ws.new_version()
        self.assertEqual(ws.commit("projects", "[demo] A-v001").returncode, 0)
        ws.logo("decision", "demo", "finalize-a-v001", "--title", "定稿")
        fill_doc(next((self.p / "decisions").glob("*.md")))
        ws.logo("release", "demo", "--from", "A-v001")
        self.r1 = self.p / "releases" / "r1"
        (self.r1 / "layouts" / "primary.svg").write_text(TRIANGLE.format(c=PRIMARY), encoding="utf-8")
        (self.r1 / "layouts" / "tagline.svg").write_text(TAGLINE_SVG.format(text="日日精进"), encoding="utf-8")
        md = self.r1 / "release.md"
        text = md.read_text(encoding="utf-8")
        for key, value in (("中文", "日日精进"), ("英文", "Better every day"), ("拼音", "无")):
            text = "\n".join(f"- **{key}**：{value}" if line.startswith(f"- **{key}**：（") else line
                             for line in text.splitlines()) + "\n"
        md.write_text(text + "\n依据：decisions/001-finalize-a-v001.md\n", encoding="utf-8")
        fill_doc(md)
        fill_doc(self.r1 / "guide.md")
        meta = ws.projects / "repository.toml"
        old = meta.read_text(encoding="utf-8") if meta.exists() else '[repository]\nkind = "workspace"\n'
        meta.write_text(old + '\n[readme]\ntitle = "演示仓库"\n', encoding="utf-8")
        ws.logo("latest", "demo")
        r = self.commit("[demo] release r1")
        self.assertEqual(r.returncode, 0, ws.blocked(r))
        ws.logo("decision", "demo", "tagline", "--title", "标语图")
        fill_doc(next((self.p / "decisions").glob("002-*.md")))

    def commit(self, msg: str):
        self.ws.logo("index")
        return self.ws.commit("projects", msg)

    def new_tagline(self, name: str) -> Path:
        out = self.ws.logo("tagline", "new", "demo", name, "--title", name).stdout
        self.assertNotIn("旧模板", out)  # 设计仓库 .gitignore 已放行 taglines/
        tdir = next((self.p / "taglines").glob(f"*-{name}"))
        fill_doc(tdir / "tagline.md")
        return tdir

    def test_tagline_reminders_follow_actual_selection_history(self):
        ws = self.ws
        first = self.new_tagline("first")
        second = self.new_tagline("second")
        choose = ("tagline", "select", "demo")
        decision = ("--decision", "002")
        for group in (first, second):
            ws.logo("tagline", "version", "demo", group.name[:3])
            fill_doc(group / "v001/notes.md")
        ws.logo(*choose, "001", "v001", *decision)
        ws.logo("tagline", "version", "demo", "001")
        fill_doc(first / "v002/notes.md")
        # 评语提到“取消选定”并不代表已按决策切回发布版。
        md = second / "tagline.md"
        initial = md.read_text()
        md.write_text(initial + "\n### 2025-01-01 取消选定 v001，改用发布版式\n- **用户意见**：仅讨论，未决定。\n")
        self.assertIn("标语图 002-second：已有 1 个版本，尚未选定", ws.logo("status", "demo").stdout)
        md.write_text(initial)
        ws.logo("repo", "new", "studio")
        ws.logo("repo", "use", "studio")
        repo = ("--repo", "default")
        out = ws.logo(*repo, *choose, "002", "v001", *decision).stdout
        for command in ("latest demo", "index --preview", "index 更新"):
            self.assertIn(f"./logo --repo default {command}", out)
        self.assertNotIn("尚未选定", ws.logo(*repo, "status", "demo").stdout)
        out = ws.logo(*repo, *choose, "--release", *decision).stdout
        self.assertIn("./logo --repo default latest demo", out)
        ws.logo("repo", "use", "default")
        listing = ws.logo("tagline", "list", "demo").stdout
        self.assertIn("改用 002-second/v001", listing)
        self.assertIn("改用发布版式", listing)
        self.assertIn("当前生效（r1）：发布版式", listing)
        # 模拟以前生成的记录，没有取消时最新稿号。
        original = md.read_text()
        md.write_text(original.replace("- **取消时最新版本**：v001\n", ""))
        self.assertNotEqual(md.read_text(), original)
        result = self.commit("[demo] keep previous tagline designs")
        self.assertEqual(result.returncode, 0, ws.blocked(result))
        for cmd in ("status", "check"):
            report = ws.logo(cmd, "demo").stdout
            self.assertNotRegex(report, "尚未选定|请与用户确认是否采用|tagline select")
        ws.logo("tagline", "version", "demo", "001")
        ws.logo("tagline", "version", "demo", "002")
        for cmd in ("status", "check"):
            report = ws.logo(cmd, "demo").stdout
            self.assertIn("另有较新的稿件 v003", report)
            self.assertIn("另有较新的稿件 v002", report)
            self.assertNotIn("尚未选定", report)

    def test_cancelled_design_requires_an_explicit_follow_to_restart(self):
        ws = self.ws
        group = self.new_tagline("first")
        ws.logo("tagline", "version", "demo", "001")
        fill_doc(group / "v001/notes.md")
        ws.logo("tagline", "select", "demo", "001", "v001", "--decision", "002")
        ws.logo("tagline", "select", "demo", "--release", "--decision", "002")
        ws.logo("release", "demo", "--from", "r1")
        md = self.p / "releases/r2/release.md"
        md.write_text(md.read_text().replace("- **英文**：Better every day", "- **英文**：Keep going"))
        for cmd in ("status", "check"):
            self.assertNotIn("tagline follow", ws.logo(cmd, "demo").stdout)
        ws.logo("tagline", "follow", "demo", "001", "--result", "follow", "--note", "重新起稿")
        for cmd in ("status", "check"):
            self.assertIn("已决定跟进 r2 的标语", ws.logo(cmd, "demo").stdout)

    def test_cancel_selection_preserves_pending_until_user_stops_it(self):
        ws = self.ws
        group = self.new_tagline("first")
        ws.logo("tagline", "version", "demo", "001")
        fill_doc(group / "v001/notes.md")
        ws.logo("tagline", "select", "demo", "001", "v001", "--decision", "002")
        ws.logo("release", "demo", "--from", "r1")
        md = self.p / "releases/r2/release.md"
        text = md.read_text().replace("- **英文**：Better every day", "- **英文**：Keep going")
        md.write_text(text + "\n依据：decisions/001-finalize-a-v001.md\n")
        fill_doc(md)
        fill_doc(md.with_name("guide.md"))
        cmd = ("tagline", "follow", "demo", "001", "--result")
        ws.logo(*cmd, "follow", "--note", "跟进新标语")
        out = ws.logo("tagline", "select", "demo", "--release", "--decision", "002").stdout
        self.assertIn("仍保留", out)
        ws.logo("latest", "demo")
        r = self.commit("cancel selection but keep pending")
        self.assertEqual(r.returncode, 0, ws.blocked(r))
        for action in ("status", "check"):
            self.assertIn("--result keep", ws.logo(action, "demo").stdout)
        self.assertIn("无需跟进", ws.logo(*cmd, "follow", "--note", "重复操作", ok=False).stderr)
        ws.logo(*cmd, "keep", "--note", "用户决定停止跟进")
        self.assertIn("用户决定停止跟进", (group / "tagline.md").read_text())
        for action in ("status", "check"):
            self.assertNotIn("已决定跟进", ws.logo(action, "demo").stdout)
        self.assertIn("无需跟进", ws.logo(*cmd, "keep", "--note", "重复操作", ok=False).stderr)
        r = self.commit("record change of plan")
        self.assertEqual(r.returncode, 0, ws.blocked(r))

    def test_selected_tagline_checks_palette_in_the_correct_view(self):
        ws, p = self.ws, self.p
        tdir = self.new_tagline("oneline")
        ws.logo("tagline", "version", "demo", "001")
        fill_doc(tdir / "v001/notes.md")
        choose = ("tagline", "select", "demo", "001", "v001", "--decision", "002")
        ws.logo(*choose)
        ws.logo("latest", "demo")
        ws.git("projects", "add", "-A")
        moved = ws.tmp / "staged-tagline"
        tdir.rename(moved)
        try:
            for command in (("latest", "demo"), ("export", "demo", "svg")):
                self.assertIn("tagline.toml", ws.logo(*command, ok=False).stderr)
        finally:
            moved.rename(tdir)
        r = self.commit("select draft in original palette")
        self.assertEqual(r.returncode, 0, ws.blocked(r))
        export = ("export", "demo", "svg")
        render = ("render", "demo", "tagline", "--format", "svg")
        ws.logo(*export)
        ws.logo(*render)

        def snapshot():
            return {f: f.read_bytes() for root in (p / "latest", p / "dist", tdir)
                    for f in root.rglob("*") if f.is_file()}

        before = snapshot()
        svg, cfg = tdir / "v001/tagline.svg", p / "project.toml"
        original = cfg.read_text(encoding="utf-8")
        self.assertIn(b"#111111", before[svg])
        cfg.write_text(original.replace('ink = "#111111"', 'ink = "#121212"'), encoding="utf-8")
        for command in (("latest", "demo"), export, render, ("index", "--preview"), choose):
            with self.subTest(command=command):
                self.assertIn("#111111 未在项目色板中登记", ws.logo(*command, ok=False).stderr)
                self.assertEqual(snapshot(), before)
        # 工作区修改过的色板或图稿都不能污染暂存区验证。
        check = ("check", "--scope", "projects", "--staged")
        ws.logo(*check)
        ws.logo("export", "demo", "favicon")
        cfg.write_text(original, encoding="utf-8")
        svg.write_bytes(before[svg].replace(b"#111111", b"#999999"))
        ws.logo(*check)
        # 只剩图形、没有转曲依据时，不应把损坏当作发布改字并回退。
        svg.write_text(TRIANGLE.format(c=PRIMARY), encoding="utf-8")
        broken = snapshot()
        for command in (("latest", "demo"), export):
            self.assertIn("没有转曲记录", ws.logo(*command, ok=False).stderr)
            self.assertEqual(snapshot(), broken)
        svg.write_text(TAGLINE_SVG.format(text="Wrong words"))
        broken = snapshot()
        for command in (("latest", "demo"), export, render):
            self.assertIn("对不上", ws.logo(*command, ok=False).stderr)
            self.assertEqual(snapshot(), broken)
        for encoding in (b"unknown", b"UTF-7"):
            svg.write_bytes(b'<?xml version="1.0" encoding="' + encoding + b'"?>' + before[svg])
            rejected = ws.logo("latest", "demo", ok=False)
            self.assertNotEqual(rejected.returncode, 0)
            self.assertIn("tagline.svg: XML 解析失败", rejected.stderr)
            self.assertNotIn("Traceback", rejected.stderr)
        svg.write_bytes(before[svg])
        ws.logo("latest", "demo")
        ws.logo(*export)

    def test_invalid_viewbox_blocks_release_switch_and_delivery_without_mutation(self):
        ws, p = self.ws, self.p
        group = self.new_tagline("classic")
        ws.logo("tagline", "version", "demo", "001")
        fill_doc(group / "v001/notes.md")
        ws.logo("tagline", "select", "demo", "001", "v001", "--decision", "002")
        ws.logo("latest", "demo")
        self.assertEqual(self.commit("selected independent version").returncode, 0)
        ws.logo("release", "demo", "--from", "r1")
        r2 = p / "releases/r2"
        with (r2 / "release.md").open("a") as f:
            f.write("\n依据：decisions/002-tagline.md\n")
        fill_doc(r2 / "release.md")
        fill_doc(r2 / "guide.md")
        target = r2 / "layouts/tagline.svg"
        good = target.read_bytes()
        self.assertIn(b'viewBox="0 0 200 40"', good)
        cancel = ("tagline", "select", "demo", "--release", "--decision", "002")
        render = ("render", "demo", "tagline", "--format", "svg")
        ws.logo("latest", "demo")
        ws.logo("export", "demo", "svg")
        ws.logo(*render)
        ws.logo("index")

        def snapshot():
            return {f: f.read_bytes() for d in (p / "latest", p / "dist", group) for f in d.rglob("*") if f.is_file()}

        before = snapshot()
        for invalid in (b"0 0 0 40", b"0 0 200 -1", b"0 0 200", b"0 0 inf 40"):
            target.write_bytes(good.replace(b"0 0 200 40", invalid))
            failed = ws.logo(*cancel, ok=False)
            self.assertNotEqual(failed.returncode, 0)
            self.assertIn("viewBox", failed.stderr)
            self.assertEqual(snapshot(), before)
        for args in (("latest", "demo"), ("export", "demo", "svg"), render, ("check", "demo")):
            result = ws.logo(*args, ok=False)
            self.assertNotEqual(result.returncode, 0, args)
            self.assertIn("viewBox", result.stdout + result.stderr)
            self.assertNotIn("Traceback", result.stderr)
            self.assertEqual(snapshot(), before)
        ws.git("projects", "add", "-A")
        target.write_bytes(good)  # 工作区修好仍须拒绝暂存的坏稿
        blocked = ws.commit("projects", "invalid canvas", add=False)
        self.assertIn("viewBox", "\n".join(ws.blocked(blocked)))
        ws.logo(*cancel)
        ws.logo("latest", "demo")
        ws.logo("export", "demo", "svg")
        self.assertEqual((p / "dist/r2/svg/demo-tagline-color.svg").read_bytes(), good)
        result = self.commit("valid canvas")
        self.assertEqual(result.returncode, 0, ws.blocked(result))

    def test_switch_to_release_validates_each_target_before_writing(self):
        ws = self.ws
        group = self.new_tagline("oneline")
        ws.logo("tagline", "version", "demo", "001")
        fill_doc(group / "v001/notes.md")
        ws.logo("tagline", "select", "demo", "001", "v001", "--decision", "002")
        base = self.r1 / "layouts/tagline.svg"
        override = base.with_name("tagline.reversed.svg")
        override.write_bytes(base.read_bytes().replace(PRIMARY.encode(), b"#FFFFFF"))
        ws.logo("latest", "demo")
        r = self.commit("independent and release versions")
        self.assertEqual(r.returncode, 0, ws.blocked(r))
        records = {f: f.read_bytes() for f in group.glob("tagline.*")}
        cancel = ("tagline", "select", "demo", "--release", "--decision", "002")
        for svg in (base, override):
            good = svg.read_bytes()
            for value in (None, b"", b'<?xml version="1.0" encoding="unknown"?><svg/>',
                          good.replace(b"0 0 200 40", b"0 0 200 0"),
                          TAGLINE_SVG.format(text="Wrong words").encode(),
                          TAGLINE_SVG.format(text="日日精进").replace(PRIMARY, "#ABCDEF").encode()):
                with self.subTest(file=svg.name, value=value):
                    if value is None:
                        svg.unlink()
                    else:
                        svg.write_bytes(value)
                    try:
                        rejected = ws.logo(*cancel, ok=False)
                        self.assertNotEqual(rejected.returncode, 0)
                        self.assertIn(svg.name, rejected.stderr)
                        self.assertNotIn("Traceback", rejected.stderr)
                        self.assertEqual({f: f.read_bytes() for f in records}, records)
                    finally:
                        svg.write_bytes(good)
        ws.logo(*cancel)
        ws.logo("latest", "demo")
        self.assertEqual((self.p / "latest/demo-tagline-reversed-latest.svg").read_bytes(), override.read_bytes())
        override.unlink()
        render = ("render", "demo", "tagline", "--format", "svg", "--mode")
        ws.logo(*render, "color")
        ws.logo(*render, "mono")
        self.assertIn(override.name, ws.logo(*render, "reversed", ok=False).stderr)

    def test_selected_assets_require_matching_staged_decisions(self):
        ws, p = self.ws, self.p
        groups = {"icon": p / "icons/001-app", "motion": p / "motions/001-intro",
                  "tagline": self.new_tagline("oneline")}
        ws.logo("icon", "new", "demo", "app", "--uses", "app")
        ws.logo("motion", "new", "demo", "intro")
        for kind, directory in groups.items():
            fill_doc(directory / f"{kind}.md")
            ws.logo(kind, "version", "demo", "001")
            fill_doc(directory / "v001/notes.md")
        r = self.commit("drafts")
        self.assertEqual(r.returncode, 0, ws.blocked(r))
        for kind in groups:
            ws.logo(kind, "select", "demo", "001", "v001", "--decision", "002")
        ws.logo("latest", "demo")
        ws.logo("index")
        ws.git("projects", "add", "demo/latest", "README.md", *(str(d / f"{k}.toml") for k, d in groups.items()))
        reasons = ws.blocked(ws.commit("projects", "only selected flags", add=False))
        for kind in groups:
            self.assertTrue(any(f"{kind}.md" in line and "选定 v001" in line for line in reasons), reasons)
        md = groups["icon"] / "icon.md"
        good = md.read_bytes()
        md.write_bytes(good.replace("选定 v001".encode(), "选定 v002".encode()))
        ws.git("projects", "add", "demo")
        md.write_bytes(good)
        self.assertIn("选定 v001", "\n".join(ws.blocked(ws.commit("projects", "wrong record", add=False))))
        r = self.commit("select with existing decision")
        self.assertEqual(r.returncode, 0, ws.blocked(r))
        ws.logo("tagline", "select", "demo", "--release", "--decision", "002")
        ws.logo("latest", "demo")
        ws.logo("index")
        ws.git("projects", "add", "demo/latest", "README.md", str(groups["tagline"] / "tagline.toml"))
        self.assertIn("取消选定", "\n".join(ws.blocked(ws.commit("projects", "missing cancellation", add=False))))
        r = self.commit("switch back to release")
        self.assertEqual(r.returncode, 0, ws.blocked(r))
        ws.logo("release", "demo", "--from", "r1")
        ws.logo("icon", "follow", "demo", "001", "--result", "keep", "--note", "保留")
        ws.git("projects", "add", "demo/icons")
        r = ws.commit("projects", "follow unstaged release", add=False)
        self.assertTrue(any("r2" in line and "未暂存" in line for line in ws.blocked(r)), ws.blocked(r))

    def test_independent_tagline_takes_precedence_and_can_switch_back(self):
        ws, p = self.ws, self.p
        latest = p / "latest" / "demo-tagline-latest.svg"
        release_layout = (self.r1 / "layouts" / "tagline.svg").read_bytes()
        self.assertEqual(latest.read_bytes(), release_layout)  # 只有发布版式时用它
        self.assertIn("当前生效（r1）：发布版式 r1/tagline.svg", ws.logo("tagline", "list", "demo").stdout)
        tdir = self.new_tagline("oneline")
        out = ws.logo("tagline", "version", "demo", "001").stdout  # 首版按登记的标语转曲起稿
        self.assertIn("已跳过“中文：日日精进”。请用 --font 指定合适的字体，并加 --draft 重新排版。", out)  # Inter 没有汉字
        v1 = tdir / "v001" / "tagline.svg"
        self.assertIn('text="Better every day"', v1.read_text(encoding="utf-8"))
        fill_doc(tdir / "v001" / "notes.md")
        self.assertIn("尚未选定", ws.logo("check").stdout)
        self.assertIn("决策记录不存在", ws.logo("tagline", "select", "demo", "001", "v001", "--decision", "009", ok=False).stderr)
        token = ws.logo("index", "--preview").stdout.split("预览摘要：")[1].split()[0]
        out = ws.logo("tagline", "select", "demo", "001", "v001", "--decision", "002").stdout
        # 首页文字不变（仍引用 latest/）时，换选定的标语图也要让预览摘要失效
        self.assertNotEqual(token, ws.logo("index", "--preview").stdout.split("预览摘要：")[1].split()[0])
        self.assertIn("当前生效（r1）：独立标语图 001-oneline/v001", out)
        self.assertIn("demo-tagline-latest.svg", ws.logo("check", ok=False).stdout)  # latest/ 还是发布版式
        ws.logo("latest", "demo")
        self.assertEqual(latest.read_bytes(), v1.read_bytes())
        self.assertTrue((p / "latest" / "demo-tagline-reversed-latest.svg").exists())
        snippet = ws.logo("latest", "demo").stdout
        self.assertIn('<img src="demo/latest/demo-tagline-latest.svg" alt="日日精进" height="40">', snippet)
        r = self.commit("[demo] tagline 001-oneline/v001")
        self.assertEqual(r.returncode, 0, ws.blocked(r))
        tracked = ws.git("projects", "ls-files", "demo/taglines").stdout.split()
        self.assertEqual(tracked, [f"demo/taglines/001-oneline/{n}" for n in
                                   ("tagline.md", "tagline.toml", "v001/notes.md", "v001/tagline.svg")])
        self.assertIn('<img src="demo/latest/demo-tagline-latest.svg" alt="日日精进" height="48">',
                      (ws.projects / "README.md").read_text(encoding="utf-8"))
        ws.logo("export", "demo", "svg")
        dist = p / "dist" / "r1"
        self.assertEqual((dist / "svg" / "demo-tagline-color.svg").read_bytes(), v1.read_bytes())
        manifest = json.loads((dist / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["targets"]["svg"]["sources"],
                         {"tagline": {"tagline": "001-oneline", "version": "v001", "release": "r1"}})
        ws.logo("render", "demo", "tagline", "--mode", "mono", "--format", "svg")
        self.assertTrue((p / "dist" / "render" / "r1" / "demo-tagline-mono.svg").exists())

        # 新版本文字不对：check 提醒，选定被拒，提交被拦
        ws.logo("tagline", "version", "demo", "001")
        v2 = tdir / "v002" / "tagline.svg"
        v2.write_text(TAGLINE_SVG.format(text="Something else"), encoding="utf-8")
        fill_doc(tdir / "v002" / "notes.md")
        self.assertIn("对不上", ws.logo("check").stdout)
        self.assertIn("不能选定", ws.logo("tagline", "select", "demo", "001", "v002", "--decision", "002", ok=False).stderr)
        r = self.commit("[demo] tagline v002")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("对不上", "\n".join(ws.blocked(r)))
        ws.git("projects", "reset", "-q")
        shutil.rmtree(tdir / "v002")

        # 另一个标语图选定后，原来的自动取消并留下记录
        other = self.new_tagline("stacked")
        ws.logo("tagline", "version", "demo", "002")
        fill_doc(other / "v001" / "notes.md")
        ws.logo("tagline", "select", "demo", "002", "v001", "--decision", "002")
        self.assertIn("取消选定 v001，改用 002-stacked/v001", (tdir / "tagline.md").read_text(encoding="utf-8"))
        self.assertEqual(tomllib.loads((tdir / "tagline.toml").read_text(encoding="utf-8"))["state"]["selected"], "")
        # 改回发布版式
        out = ws.logo("tagline", "select", "demo", "--release", "--decision", "002").stdout
        self.assertIn("已取消对独立标语图 002-stacked/v001 的选定", out)
        self.assertIn("当前生效（r1）：发布版式 r1/tagline.svg", out)
        ws.logo("latest", "demo")
        self.assertEqual(latest.read_bytes(), release_layout)
        self.assertIn("现在没有选定", ws.logo("tagline", "select", "demo", "--release", "--decision", "002", ok=False).stderr)
        self.assertIn("现在有 001-oneline/v001、002-stacked/v001", self.both_selected(tdir, other))

    def both_selected(self, a: Path, b: Path) -> str:
        """手改出两个选定（命令不会这样做）时，check 报错。"""
        for d in (a, b):
            f = d / "tagline.toml"
            f.write_text(f.read_text(encoding="utf-8").replace('selected = ""', 'selected = "v001"'), encoding="utf-8")
        return self.ws.logo("check", ok=False).stdout

    def test_changed_slogan_falls_back_until_followed(self):
        ws, p = self.ws, self.p
        tdir = self.new_tagline("oneline")
        ws.logo("tagline", "version", "demo", "001")
        fill_doc(tdir / "v001" / "notes.md")
        ws.logo("tagline", "select", "demo", "001", "v001", "--decision", "002")
        ws.logo("release", "demo", "--from", "r1")  # r2 换英文标语
        md = p / "releases" / "r2" / "release.md"
        md.write_text(md.read_text(encoding="utf-8").replace("- **英文**：Better every day", "- **英文**：Keep going"),
                      encoding="utf-8")
        out = ws.logo("tagline", "list", "demo").stdout
        self.assertIn("当前生效（r2）：发布版式 r2/tagline.svg", out)  # 旧文字与 r2 不一致：不生效
        check = ws.logo("check").stdout
        self.assertIn("与当前发布 r2 登记的标语不一致，暂不生效（改用发布里的 tagline.svg）", check)
        self.assertIn("当前发布 r2 的标语已改", check)
        self.assertIn("标语图 001-oneline：当前发布 r2 的标语已改", ws.logo("status", "demo").stdout)
        ws.logo("tagline", "follow", "demo", "001", "--result", "follow", "--note", "跟进新标语")
        self.assertIn("001 --draft 出版本并选定，或 ./logo tagline select demo --release", ws.logo("check").stdout)
        out = ws.logo("tagline", "version", "demo", "001", "--draft").stdout
        self.assertNotIn("不一致", out)
        self.assertIn('text="Keep going"', (tdir / "v002" / "tagline.svg").read_text(encoding="utf-8"))
        ws.logo("tagline", "select", "demo", "001", "v002", "--decision", "002")
        cfg = (tdir / "tagline.toml").read_text(encoding="utf-8")
        self.assertIn('pending = ""', cfg)
        self.assertIn("当前生效（r2）：独立标语图 001-oneline/v002", ws.logo("tagline", "list", "demo").stdout)
        self.assertIn("标语 r1 → r2：跟进", (tdir / "tagline.md").read_text(encoding="utf-8"))


class LatestBatchTest(unittest.TestCase):
    """针对固定副本整批写入的故障测试。"""

    def test_no_space_during_preparation_or_recovery(self):
        import errno
        import indexing
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            first, second, old, new = (d / f"{name}-latest.svg" for name in ("one", "two", "old", "new"))
            before = {first: b"a", second: b"b", old: b"old", new: None}
            after = {first: b"A", second: b"B", old: None, new: b"new"}
            for path, data in before.items():
                if data is not None:
                    path.write_bytes(data)
                    path.chmod(0o640)

            def snapshot():
                return {p: (p.read_bytes(), p.stat().st_mode, p.stat().st_ino) for p in d.iterdir()}

            original = snapshot()
            mkstemp = tempfile.mkstemp
            calls = 0
            capacity = 1

            def fill_disk(*args, **kwargs):
                nonlocal calls
                calls += 1
                if calls > capacity:
                    raise OSError(errno.ENOSPC, "磁盘已满")
                return mkstemp(*args, **kwargs)

            with patch.object(tempfile, "mkstemp", fill_disk), self.assertRaises(OSError) as error:
                with indexing.replace_group(before, after, remove_obsolete=True):
                    self.fail("新稿尚未备齐")
            self.assertEqual(error.exception.errno, errno.ENOSPC)
            self.assertEqual(snapshot(), original)

            calls, capacity = 0, 3
            with patch.object(tempfile, "mkstemp", fill_disk), self.assertRaisesRegex(OSError, "复核失败"):
                with indexing.replace_group(before, after, remove_obsolete=True):
                    self.assertEqual({p: indexing._read(p) for p in after}, after)
                    self.assertEqual(first.stat().st_mode & 0o777, 0o640)
                    raise OSError("复核失败")
            self.assertEqual(snapshot(), original)

    def test_external_replacement_with_identical_content_survives_rollback(self):
        import indexing

        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            first, second = d / "one-latest.svg", d / "two-latest.svg"
            first.write_bytes(b"old")
            before = {first: b"old", second: None}
            after = {first: b"new", second: b"added"}
            with self.assertRaisesRegex(logo.LogoError, "two-latest.svg"):
                with indexing.replace_group(before, after, remove_obsolete=True):
                    other = d / "other"
                    other.write_bytes(after[second])
                    other.replace(second)
                    raise OSError("复核失败")
            self.assertEqual({p: p.read_bytes() for p in d.iterdir()}, {first: b"old", second: b"added"})


class LatestTest(unittest.TestCase):
    """latest/：当前发布的固定地址副本，由 ./logo latest 生成，提交时必须与当前发布一致。"""

    def setUp(self):
        self.ws = Workspace()
        self.addCleanup(self.ws.cleanup)
        self.p = self.ws.new_project()
        self.ws.new_version()
        assert self.ws.commit("projects", "[demo] A-v001").returncode == 0

    def test_snippet_respects_current_guide_without_resizing_artwork(self):
        ws = self.ws
        prepare_release(ws)
        self.assertIn("未能自动确定", ws.logo("latest", "demo").stdout)
        ws.logo("release", "demo", "--from", "r1")
        release = self.p / "releases/r2"
        guide = release / "guide.md"
        fill_doc(guide)
        guide.write_text(guide.read_text().replace("- **最小尺寸**： 测试内容", "- **最小尺寸**：主标志宽度不小于 180px。"))
        source = (release / "layouts/primary.svg").read_bytes()
        text = ws.logo("latest", "demo").stdout
        self.assertIn("实际显示宽度至少为 180px", text)
        self.assertIn('demo-primary-latest.svg" alt="Demo" height="180"', text)
        self.assertNotIn("复制即用", text)
        self.assertEqual((self.p / "latest/demo-primary-latest.svg").read_bytes(), source)

    def test_missing_committed_layouts_cannot_replace_deliveries(self):
        ws, p = self.ws, self.p
        prepare_release(ws, extra={"icon.svg": TRIANGLE.format(c=PRIMARY),
                                   "primary.mono.svg": TRIANGLE.format(c="#FFFFFF")})
        commands = [("latest", "demo"), ("export", "demo", "svg")]
        render = ("render", "demo", "primary", "--mode", "mono", "--format", "svg")
        for args in [*commands, render]:
            ws.logo(*args)

        def snapshot():
            return {f: f.read_bytes() for d in (p / "dist", p / "latest") for f in d.rglob("*") if f.is_file()}

        before = snapshot()
        for name in ("icon.svg", "primary.mono.svg"):
            source = p / "releases/r1/layouts" / name
            data = source.read_bytes()
            source.unlink()
            try:
                for args in commands:
                    self.assertIn(name, ws.logo(*args, ok=False).stderr)
                if name == "primary.mono.svg":
                    self.assertIn(name, ws.logo(*render, ok=False).stderr)
                else:
                    ws.logo(*render)  # 单独渲染主版不依赖 icon.svg
                self.assertEqual(snapshot(), before)
            finally:
                source.write_bytes(data)
        ws.logo("latest", "demo")
        self.assertEqual(snapshot(), before)

    def test_latest_rejects_readonly_and_rolls_back_deletions(self):
        ws = self.ws
        prepare_release(ws)
        ws.logo("latest", "demo")
        latest = self.p / "latest"
        changed = latest / "demo-primary-latest.svg"
        locked = latest / "demo-primary-reversed-latest.svg"
        changed.write_bytes(b"previous")
        locked.write_bytes(b"previous")
        for name in ("first", "second"):
            (latest / f"demo-{name}-latest.svg").write_bytes(name.encode())

        def snapshot():
            return {f.name: (f.read_bytes(), f.stat().st_mode) for f in latest.iterdir()}

        mode = locked.stat().st_mode
        locked.chmod(0o444)
        before = snapshot()
        self.assertIn("不可写", ws.logo("latest", "demo", ok=False).stderr)
        self.assertEqual(snapshot(), before)
        locked.chmod(mode)
        before = snapshot()
        ws.py("""
from unittest.mock import patch
from pathlib import Path
unlink = Path.unlink
def fail(path, *args, **kwargs):
    if path.name == 'demo-second-latest.svg':
        raise OSError('模拟删除第二份旧文件时失败')
    return unlink(path, *args, **kwargs)
with patch.object(Path, 'unlink', fail):
    try:
        logo.main(['latest', 'demo'])
    except SystemExit as e:
        assert e.code == 1
    else:
        raise AssertionError('未拦截删除失败')
""")
        self.assertEqual(snapshot(), before)
        ws.logo("latest", "demo")
        self.assertEqual(len(snapshot()), 3)
        self.assertEqual(changed.read_bytes(), (self.p / "releases/r1/layouts/primary.svg").read_bytes())

    def test_latest_follows_current_release(self):
        ws, p = self.ws, self.p
        self.assertIn("current_release", ws.logo("latest", "demo", ok=False).stderr)
        prepare_release(ws, extra={"icon.svg": TRIANGLE.format(c=PRIMARY)})
        d = p / "latest"
        ws.logo("latest", "demo")
        self.assertEqual(sorted(f.name for f in d.iterdir()),
                         sorted(f"demo-{n}{m}-latest.svg" for n in ("primary", "icon") for m in ("", "-mono", "-reversed")))
        self.assertEqual((d / "demo-primary-latest.svg").read_bytes(),
                         (p / "releases" / "r1" / "layouts" / "primary.svg").read_bytes())
        self.assertNotIn(PRIMARY, (d / "demo-primary-mono-latest.svg").read_text(encoding="utf-8"))
        r = ws.commit("projects", "[demo] latest")
        self.assertEqual(r.returncode, 0, ws.blocked(r))

        # 新发布去掉了 icon，却没更新 latest/：提交被拦截
        self.assertIn("latest demo", ws.logo("release", "demo", "--from", "r1").stdout)
        rdir = p / "releases" / "r2"
        (rdir / "layouts" / "icon.svg").unlink()
        fill_doc(rdir / "release.md")
        with (rdir / "release.md").open("a", encoding="utf-8") as f:
            f.write("\n依据：decisions/001-finalize-a-v001.md\n")
        fill_doc(rdir / "guide.md")
        ws.logo("index")
        r = ws.commit("projects", "[demo] release r2")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("与当前发布 r2（含选定的应用图标、动态标志、标语图与展示卡）不一致", "\n".join(ws.blocked(r)))
        ws.logo("latest", "demo")
        self.assertFalse((d / "demo-icon-latest.svg").exists())
        r = ws.commit("projects", "[demo] release r2")
        self.assertEqual(r.returncode, 0, ws.blocked(r))

        # 手改 latest/ 也会被发现
        f = d / "demo-primary-latest.svg"
        f.write_text(f.read_text(encoding="utf-8").replace(PRIMARY, "#123456"), encoding="utf-8")
        self.assertIn("内容与发布不一致", ws.logo("check", ok=False).stdout)
        ws.git("projects", "add", "-A")
        self.assertNotEqual(ws.commit("projects", "[demo] 手改 latest", add=False).returncode, 0)

    def test_loss_of_every_committed_fixed_link_is_detected(self):
        ws = self.ws
        prepare_release(ws)
        ws.logo("latest", "demo")
        self.assertEqual(ws.commit("projects", "固定地址").returncode, 0)
        ws.git("projects", "rm", "-qr", "demo/latest")
        self.assertIn("固定地址全部缺失", ws.logo("check", ok=False).stdout)
        ws.logo("latest", "demo")  # 工作区已恢复，暂存区仍缺失
        r = ws.commit("projects", "漏提交固定地址", add=False)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("固定地址全部缺失", "\n".join(ws.blocked(r)))

    def test_latest_without_release_is_rejected(self):
        ws, p = self.ws, self.p
        (p / "latest").mkdir()
        (p / "latest" / "demo-primary-latest.svg").write_text(TRIANGLE.format(c=PRIMARY), encoding="utf-8")
        self.assertIn("还没有当前发布", ws.logo("check", ok=False).stdout)


class EmptyReadmeTest(unittest.TestCase):
    def test_skip_empty_brand_and_series_sections(self):
        ws = Workspace()
        self.addCleanup(ws.cleanup)
        ws.write("projects/repository.toml", '[repository]\nkind = "workspace"\n[readme]\ntitle = "青林"\n')
        ws.logo("series", "new", "empty", "--architecture", "independent")
        ws.logo("index")
        text = ws.read("projects/README.md")
        self.assertNotIn("## 品牌", text)
        self.assertNotIn("## 系列", text)
        self.assertIn("[PROJECTS.md](PROJECTS.md)", text)
        self.assertIn("暂无成员", ws.read("projects/PROJECTS.md"))


class ReadmeTest(unittest.TestCase):
    """设计仓库首页 README：repository.toml 有 [readme] 时由 ./logo index 生成，提交时必须是最新。"""

    def setUp(self):
        self.ws = Workspace()
        self.addCleanup(self.ws.cleanup)
        self.p = self.ws.new_project()
        self.ws.new_version()
        assert self.ws.commit("projects", "[demo] A-v001").returncode == 0
        self.meta = self.ws.projects / "repository.toml"
        self.readme = self.ws.projects / "README.md"

    def configure(self) -> None:
        old = self.meta.read_text(encoding="utf-8") if self.meta.exists() else '[repository]\nkind = "workspace"\n'
        self.meta.write_text(old + '\n[readme]\ntitle = "Demo 标志仓库"\ndescription = "演示用简介"\n'
                             'notice = """\n保留所有权利。\n"""\n\n[readme.names]\ndemo = "Démo"\n', encoding="utf-8")

    def test_release_history_is_not_an_unpublished_project(self):
        self.configure()
        prepare_release(self.ws)
        self.ws.logo("state", "demo", "stage=iterating", "current_release=", "selected_version=")
        self.ws.logo("index")
        self.assertIn("未指定当前发布。", self.readme.read_text())
        self.assertIn("未指定当前发布", self.ws.logo("status", "demo").stdout)
        self.assertNotIn("尚未发布。", self.readme.read_text())
        self.assertTrue((self.p / "releases/r1/layouts/primary.svg").is_file())
        self.assertEqual(self.ws.commit("projects", "[demo] remove current selection").returncode, 0)

    def test_readme_generated_and_kept_current(self):
        ws = self.ws
        ws.logo("index")
        self.assertFalse(self.readme.exists())  # 没有 [readme] 不生成
        self.configure()
        ws.logo("index")
        text = self.readme.read_text(encoding="utf-8")
        for part in ("# Demo 标志仓库", "演示用简介", "### Demo Démo", "尚未发布", "## 使用声明", "保留所有权利。"):
            self.assertIn(part, text)
        r = ws.commit("projects", "[repo] readme")
        self.assertEqual(r.returncode, 0, ws.blocked(r))

        prepare_release(ws)  # 发布后 README 引用发布版式，并列出所用字体（无转曲文字时不列）
        text = self.readme.read_text(encoding="utf-8")
        self.assertIn('src="demo/releases/r1/layouts/primary.svg"', text)
        self.assertIn('<a href="demo/releases/r1/release.md">r1 发布说明</a>', text)
        self.assertNotIn("<table>\n<tr><td align", text)  # 只有一个品牌时不放品牌导航
        self.assertNotIn("## 标志所用字体", text)
        ws.logo("latest", "demo")
        ws.logo("index")
        text = self.readme.read_text(encoding="utf-8")
        self.assertIn('src="demo/latest/demo-primary-latest.svg"', text)
        self.assertIn('<b>查看文件</b>', text)
        self.assertIn('href="demo/latest/demo-primary-reversed-latest.svg">反白（用于深色背景）</a>', text)
        self.assertIn('href="demo/latest/">当前版本文件</a>', text)
        self.assertEqual(ws.commit("projects", "[demo] latest").returncode, 0)
        ws.new_project("alpha")  # 未发布的品牌排在已发布的之后，即使短名靠前
        text = self.readme.read_text(encoding="utf-8")
        self.assertLess(text.index("### Demo Démo"), text.index("### Alpha"))

        self.readme.write_text(self.readme.read_text(encoding="utf-8") + "手改\n", encoding="utf-8")
        self.assertIn("README.md 不是最新", ws.logo("check").stdout)
        r = ws.commit("projects", "[repo] 手改 README")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("README.md 不是最新", "\n".join(ws.blocked(r)))

    def test_brand_and_series_names_are_literal_and_consistent(self):
        ws = self.ws
        prepare_release(ws)
        ws.logo("series", "new", "grove", "--architecture", "independent", "--name", "青林")
        ws.logo("series", "new", "empty", "--architecture", "independent", "--name", "空 | 林\n## 标题")
        ws.logo("series", "add", "grove", "demo", "--role", "master")
        toml = self.p / "project.toml"
        base = toml.read_text(encoding="utf-8")
        toml.write_text(base.replace('name = "Demo"', 'name = "青禾"', 1), encoding="utf-8")
        config = ('[repository]\nkind = "workspace"\n[readme]\ntitle = "仓库 [A&B] <图>"\n'
                  'description = "**简介**"\nnotice = "[声明](terms.md)"\n')
        self.meta.write_text(config, encoding="utf-8")
        ws.logo("index")
        text = self.readme.read_text(encoding="utf-8")
        self.assertIn(r"# 仓库 \[A&amp;B\] &lt;图&gt;", text.splitlines())
        self.assertIn("**简介**", text)
        self.assertIn("[声明](terms.md)", text)
        self.assertIn('<tr><td nowrap><b>品牌关系</b></td><td><a href="_series/grove/series.md">青林（grove）</a> 系列的母品牌</td></tr>', text)
        self.assertIn('<tr><td nowrap><b>系列</b></td><td><a href="_series/grove/series.md">青林（grove）</a></td></tr>\n'
                      '<tr><td nowrap><b>设计约定</b></td><td>各品牌独立取名、设计标志，只放在一起管理，外观不要求统一。</td></tr>\n'
                      '<tr><td nowrap><b>母品牌</b></td><td><a href="#brand-demo">青禾</a></td></tr>', text)
        self.assertNotIn("_series/empty", text)
        self.assertIn(r"## 系列：空 &#124; 林 \#\# 标题（empty，独立型）", ws.read("projects/PROJECTS.md"))

        raw = 'A&B_1 [图](fake) | "晴"\n## 标题'
        toml.write_text(base.replace('"Demo"', json.dumps(raw, ensure_ascii=False), 1), encoding="utf-8")
        self.meta.write_text(config + '[readme.names]\ndemo = "Démo"\n[readme.series]\ngrove = "G_[林]"\n',
                             encoding="utf-8")
        ws.logo("index")
        text = self.readme.read_text(encoding="utf-8")
        name = r'A&amp;B\_1 \[图\](fake) &#124; "晴" \#\# 标题 Démo'
        self.assertIn(f"### {name}", text.splitlines())
        self.assertIn('<b>母品牌</b></td><td><a href="#brand-demo">A&amp;B_1 [图](fake) | "晴" ## 标题 Démo</a>', text)
        self.assertIn('alt="A&amp;B_1 [图](fake) | &quot;晴&quot; ## 标题 Démo"', text)
        self.assertEqual(text.count("青林 G_[林]"), 2)
        self.assertIn(r'"晴"<br>\#\# 标题', ws.read("projects/PROJECTS.md"))

        # 预组字与组合音标等价，保留主名原文，不重复追加。
        toml.write_text(base.replace('"Demo"', '"De\u0301mo"', 1), encoding="utf-8")
        ws.logo("index")
        text = self.readme.read_text(encoding="utf-8")
        self.assertIn("### De\u0301mo", text.splitlines())
        self.assertIn('alt="De\u0301mo"', text)
        self.assertNotIn("Démo", text)

    def test_notice_listing_assets_flags_uncovered_releases(self):
        """使用声明逐项列出授权图样时，漏掉的当前发布会被提醒；简单声明不做核对。"""
        ws = self.ws
        self.configure()
        prepare_release(ws)
        self.assertNotIn("使用声明逐项列出了授权图样", ws.logo("check").stdout)  # 简单声明：不核对
        text = self.meta.read_text(encoding="utf-8").replace(
            "保留所有权利。", "下列图样按许可提供：other/releases/r1")
        self.meta.write_text(text, encoding="utf-8")
        ws.logo("index")
        self.assertIn("没有提到：demo 发布 r1", ws.logo("check").stdout)
        self.meta.write_text(text.replace("other/releases/r1", "other/releases/r1、xdemo/releases/r1、demo/releases/r10、demo/releases/r1beta"),
                             encoding="utf-8")  # 相似的短名或发布号不算提到
        ws.logo("index")
        self.assertIn("没有提到：demo 发布 r1", ws.logo("check").stdout)
        self.meta.write_text(text.replace("other/releases/r1", "other/releases/r1、demo/releases/r1"), encoding="utf-8")
        ws.logo("index")
        self.assertNotIn("使用声明逐项列出了授权图样", ws.logo("check").stdout)

    def test_readme_without_config_is_rejected(self):
        ws = self.ws
        self.readme.write_text("# 手写\n", encoding="utf-8")
        self.assertIn("只能由", ws.logo("check").stdout)
        r = ws.commit("projects", "[repo] 手写 README")
        self.assertNotEqual(r.returncode, 0)
        self.configure()
        config = self.meta.read_text(encoding="utf-8")
        self.meta.write_text(config.replace('title = "Demo 标志仓库"', 'title = ""'), encoding="utf-8")
        self.assertIn("[readme] 需要非空的 title", ws.logo("check", ok=False).stdout)
        for invalid in (config.replace("Demo 标志仓库", "Demo\\n## 标题"),
                        config.replace("Démo", "Démo\\r标题"),
                        config + '[readme.series]\ngrove = "青林\\u2028标题"\n'):
            self.meta.write_text(invalid, encoding="utf-8")
            self.assertIn("单行文字", ws.logo("check", ok=False).stdout)

    def test_download_conditions_precede_direct_links_only_for_the_named_brand(self):
        ws = self.ws
        self.configure()
        config = self.meta.read_text()
        prompt = '[readme.before_download]\ndemo = "仅限 A&B 预览。"\n'
        self.meta.write_text(config + prompt)
        ws.logo("index")
        self.assertNotIn("仅限", self.readme.read_text())  # 尚无获取入口
        prepare_release(ws)
        ws.new_project("other")
        text = self.readme.read_text()
        line = "> 仅限 A&amp;B 预览。详见[使用声明](#yinxia-usage-notice)。"
        self.assertEqual(text.count(line), 1)
        self.assertLess(text.index("### Demo"), text.index(line))
        self.assertLess(text.index(line), text.index('<a href="demo/'))  # 早于第一个原件入口
        nav = text.split("<table>")[1].split("</table>")[0]  # 品牌导航的缩略图只跳到品牌的固定锚点，不打开原件
        self.assertIn('<a href="#brand-demo"><img src="demo/releases/r1/layouts/primary.svg"', nav)
        self.assertNotIn('<a href="demo/', nav)
        self.assertEqual(text.count("## 使用声明"), 1)
        self.assertIn('<a name="yinxia-usage-notice"></a>\n\n## 使用声明', text)
        self.meta.write_text('[repository]\nkind="workspace"\n[readme]\ntitle="示例"\n' + prompt)
        self.assertIn("notice", ws.logo("index", ok=False).stderr)
        self.assertEqual(self.readme.read_text(), text)

    def test_download_prompt_targets_notice_even_with_matching_brand_heading(self):
        self.configure()
        with self.meta.open("a", encoding="utf-8") as f:
            f.write('[readme.before_download]\ndemo = "查看限制"\n'
                    '[readme.links]\ndemo = [{label="图样", url="https://example.org/demo"}]\n')
        self.ws.logo("new", "another", "--name", "使用声明")
        self.ws.logo("index")
        text = self.readme.read_text()
        self.assertIn("### 使用声明\n", text)
        self.assertIn("> 查看限制。详见[使用声明](#yinxia-usage-notice)。", text)  # 提示末尾没有句号时补上
        anchor = '<a name="yinxia-usage-notice"></a>'
        self.assertEqual(text.count(anchor), 1)
        self.assertLess(text.index("### 使用声明"), text.index(anchor))
        self.assertIn(anchor + "\n\n## 使用声明\n\n保留所有权利。", text)

    def test_brand_usage_and_ordered_links_across_release(self):
        ws = self.ws
        self.configure()
        ws.logo("index")
        original = self.readme.read_bytes()
        with self.meta.open("a", encoding="utf-8") as f:
            f.write("\n[readme.links]\ndemo = []\n")
        ws.logo("index")
        self.assertEqual(self.readme.read_bytes(), original)

        config = self.meta.read_text(encoding="utf-8").replace("demo = []", '''demo = [
  { label = "主仓库", url = "https://example.org/main" },
  { label = "模板 [旧版]", url = "https://example.org/a(b)?a=1&copy;=2" },
]''')
        self.meta.write_text(config + '\n[readme.usage]\ndemo = "使用 *头像* 与 <标记>"\n', encoding="utf-8")
        ws.logo("index")
        draft = self.readme.read_text(encoding="utf-8")
        self.assertIn("尚未发布。", draft)
        usage_line, = [line for line in draft.splitlines() if "<b>用途</b>" in line]
        self.assertIn("使用 *头像* 与 &lt;标记&gt;", usage_line)  # HTML 信息表中按字面显示
        self.assertNotIn("<标记>", usage_line)
        link_line, = [line for line in draft.splitlines() if "<b>链接</b>" in line]
        self.assertIn('<a href="https://example.org/main">主仓库</a>', link_line)
        self.assertLess(link_line.index("主仓库"), link_line.index("模板"))
        self.assertIn(">模板 [旧版]</a>", link_line)
        self.assertIn("a(b)?a=1&amp;copy;=2", link_line)

        prepare_release(ws)
        ws.new_project("alpha")
        released = self.readme.read_text(encoding="utf-8")
        demo, alpha = released.split("### Alpha", 1)
        self.assertIn(usage_line, demo)
        self.assertIn(link_line, demo)
        self.assertIn('<a href="demo/releases/r1/layouts/primary.svg"><img', demo)
        self.assertNotIn("<b>用途</b>", alpha)
        self.assertNotIn("<b>链接</b>", alpha)

    def test_brand_heading_must_not_take_a_fixed_anchor(self):
        self.configure()
        self.ws.logo("index")
        readme = self.readme.read_bytes()
        self.ws.logo("new", "another", "--name", "Brand Demo")  # GitHub 会为该标题生成 brand-demo
        self.assertIn("品牌固定锚点 brand-demo", self.ws.logo("index", ok=False).stderr)
        self.assertEqual(self.readme.read_bytes(), readme)

    def test_legacy_anchors_follow_brand_and_preserve_existing_output(self):
        ws = self.ws
        self.configure()
        prepare_release(ws)
        ws.new_project("alpha")
        original = self.readme.read_bytes()
        config = self.meta.read_text()
        self.meta.write_text(config + '[readme.legacy_anchors]\n'
                             'demo = ["示例-shì-lì", "demo_old"]\nalpha = ["early-alpha"]\n')
        preview = ws.logo("index", "--preview").stdout
        self.assertIn('name="示例-shì-lì"', preview)
        self.assertEqual(self.readme.read_bytes(), original)
        ws.logo("index")
        text = self.readme.read_text()
        self.assertIn('<a name="brand-demo"></a>\n\n<a name="示例-shì-lì"></a>\n\n<a name="demo_old"></a>\n\n'
                      '### Demo Démo\n', text)  # 固定锚点在前，旧锚点随后
        self.assertIn('<a name="brand-alpha"></a>\n\n<a name="early-alpha"></a>\n\n### Alpha\n', text)
        self.assertIn('alt="Demo Démo"', text)
        self.assertEqual(text.count('<a name='), original.decode().count('<a name=') + 3)
        self.assertIn('<a href="#brand-alpha">Alpha</a>', text)  # 品牌导航链接到固定锚点
        self.assertIn("不变", ws.logo("index").stdout)
        self.assertEqual(ws.commit("projects", "兼容旧入口").returncode, 0)
        self.meta.write_text(config)
        ws.logo("index")
        self.assertEqual(self.readme.read_bytes(), original)

    def test_invalid_brand_metadata_preserves_both_indexes(self):
        self.configure()
        self.ws.logo("index")
        base = self.meta.read_text(encoding="utf-8")
        readme = self.readme.read_bytes()
        board = self.ws.projects / "PROJECTS.md"
        for field, value in (
            ("links", '"不是映射"'),
            ("links", '{ unknown = [] }'),
            ("links", '{ demo = "不是数组" }'),
            ("links", '{ demo = [{ url = "https://example.org" }] }'),
            ("links", '{ demo = [{ label = " ", url = "https://example.org" }] }'),
            ("links", '{ demo = [{ label = "项目", url = "relative/path" }] }'),
            ("links", '{ demo = [{ label = "项目", url = "https://" }] }'),
            ("links", '{ demo = [{ label = "项目", url = "file:///project" }] }'),
            ("links", '{ demo = [{ label = "项目", url = "https://example^org/project" }] }'),
            ("links", '{ demo = [{ label = "项目", url = "https://example%org/project" }] }'),
            ("links", '{ demo = [{ label = "项目", url = "https://example%5Eorg/project" }] }'),
            ("links", '{ demo = [{ label = "项目", url = "https://256.0.0.1/project" }] }'),
            ("links", '{ demo = [{ label = "项目", url = "https://4294967296/project" }] }'),
            ("usage", '{ unknown = "头像" }'),
            ("legacy_anchors", '"旧入口"'),
            ("legacy_anchors", '{ unknown = ["old"] }'),
            ("legacy_anchors", '{ demo = "old" }'),
            ("legacy_anchors", '{ demo = [5] }'),
            ("legacy_anchors", '{ demo = [""] }'),
            ("legacy_anchors", '{ demo = ["#old"] }'),
            ("legacy_anchors", '{ demo = ["x\\"><img>"] }'),
            ("legacy_anchors", '{ demo = ["dup", "DUP"] }'),
            ("legacy_anchors", '{ demo = ["demo-démo"] }'),
            ("legacy_anchors", '{ demo = ["使用声明"] }'),
            ("legacy_anchors", '{ demo = ["yinxia-usage-notice"] }'),
            ("legacy_anchors", '{ demo = ["user-content-old"] }'),
            ("legacy_anchors", '{ demo = ["brand-demo"] }'),  # 品牌固定锚点
            ("before_download", '{ unknown = "用途" }'),
            ("before_download", '{ demo = "第一行\\n第二行" }'),
            ("usage", '{ demo = "第一行\\n第二行" }'),
        ):
            with self.subTest(field=field, value=value):
                config = base.replace("[readme]\n", f"[readme]\n{field} = {value}\n")
                self.meta.write_text(config, encoding="utf-8")
                self.readme.write_bytes(readme)
                board.write_bytes(b"previous board\n")  # 每项独立核对是否在出错前重写看板
                result = self.ws.logo("index", ok=False)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(f"readme.{field}", result.stderr)
                self.assertEqual(self.readme.read_bytes(), readme)
                self.assertEqual(board.read_bytes(), b"previous board\n")

    def test_valid_brand_link_hosts_keep_original_spelling(self):
        self.configure()
        urls = ("https://例子.中国/项目", "https://%65xample.org/demo",
                "https://192.0.2.1/demo", "https://0xc0.000.513/demo")
        with self.meta.open("a", encoding="utf-8") as f:
            f.write("\n[readme.links]\ndemo = [\n")
            for url in urls:
                f.write(f'  {{ label = "项目", url = "{url}" }},\n')
            f.write('  { label = "站点 [IPv6]", url = "http://[2001:db8::1]:8443/demo?a=1&b=2" },\n')
            f.write("]\n")
        self.ws.logo("index")
        line = "<tr><td nowrap><b>链接</b></td><td>" + " · ".join(f'<a href="{url}">项目</a>' for url in urls)
        line += ' · <a href="http://[2001:db8::1]:8443/demo?a=1&amp;b=2">站点 [IPv6]</a></td></tr>'
        self.assertIn(line, self.readme.read_text(encoding="utf-8").splitlines())

    def test_text_navigation_keeps_anchors_and_originals(self):
        ws = self.ws
        self.configure()
        with self.meta.open("a") as f:
            f.write('[readme.legacy_anchors]\ndemo = ["demo-old"]\n'
                    '[readme.before_download]\ndemo = "请先阅读声明"\n')
        prepare_release(ws)
        ws.logo("new", "other", "--name", "A&B")
        fill_doc(ws.projects / "other/brief.md")
        ws.logo("index")
        config = self.meta.read_text()
        original = self.readme.read_text()
        self.assertIn('height="56"', original.split("</table>")[0])
        self.meta.write_text(config.replace("[readme]", '[readme]\nnavigation = "text"'))
        self.assertIn('height="56"', ws.logo("index", "--preview").stdout)
        self.assertEqual(self.readme.read_text(), original)
        ws.logo("index")
        nav, rest = self.readme.read_text().split("</table>", 1)
        self.assertNotIn("<img", nav)
        self.assertEqual(nav.count('width="50%"'), 2)
        self.assertIn('<a href="#brand-demo">Demo Démo</a>', nav)
        self.assertIn('<a href="#brand-other">A&amp;B</a>', nav)
        self.assertEqual(rest, original.split("</table>", 1)[1])
        self.assertIn('name="demo-old"', rest)
        self.assertIn('请先阅读声明', rest)
        ws.git("projects", "add", "-A")
        self.meta.write_text(config)
        ws.logo("check", "--scope", "projects", "--staged")
        ws.git("projects", "add", "repository.toml")
        self.assertIn("README.md 不是最新", ws.logo("check", "--scope", "projects", "--staged", ok=False).stdout)
        ws.logo("index")
        self.assertEqual(self.readme.read_text(), original)

    def test_bad_navigation_cannot_change_either_index(self):
        self.configure()
        self.ws.logo("index")
        board = self.ws.projects / "PROJECTS.md"
        before = board.read_bytes(), self.readme.read_bytes()
        config = self.meta.read_text()
        for value in ('"image"', 'false', '["text"]', '{}'):
            with self.subTest(value=value):
                self.meta.write_text(config.replace("[readme]", f"[readme]\nnavigation = {value}"))
                self.assertIn("navigation", self.ws.logo("index", ok=False).stderr)
                self.assertEqual((board.read_bytes(), self.readme.read_bytes()), before)

    def test_guide_uses_display_name_before_creating_release(self):
        ws = self.ws
        self.configure()
        config = self.meta.read_text()
        self.meta.write_text(config.replace("Démo", "坏名\\n# 标题"))
        self.assertIn("单行", ws.logo("release", "demo", "--from", "A-v001", ok=False).stderr)
        releases = ws.projects / "demo/releases"
        self.assertFalse((releases / "r1").exists())
        self.meta.write_text(config.replace("Démo", "A&B_1 [图](fake)"))
        prepare_release(ws)
        title = r"# Demo A&amp;B\_1 \[图\](fake) - 品牌视觉规范指南"
        self.assertEqual((releases / "r1/guide.md").read_text().splitlines()[0], title)
        self.meta.write_text(config)
        ws.logo("release", "demo", "--from", "r1")
        self.assertEqual((releases / "r2/guide.md").read_text().splitlines()[0], "# Demo Démo - 品牌视觉规范指南")

    def test_export_expands_only_the_old_template_heading(self):
        ws = self.ws
        prepare_release(ws)
        project = ws.projects / "demo"
        src = project / "releases/r1/guide.md"
        old = src.read_bytes()
        short = "# Demo - 品牌视觉规范指南"
        self.assertEqual(old.decode().splitlines()[0], short)
        self.configure()
        with src.open("a") as f:
            f.write(f"\n## 勘误\n原文引用\n\n{short}\n")
        source = src.read_bytes()
        ws.logo("export", "demo", "svg")
        dist = project / "dist/r1"
        out = (dist / "guide.md").read_text()
        self.assertIn(source.decode().replace(short, "# Demo Démo - 品牌视觉规范指南", 1), out)
        self.assertEqual(src.read_bytes(), source)
        self.assertEqual(json.loads((dist / "manifest.json").read_bytes())["files"]["guide.md"],
                         hashlib.sha256(out.encode()).hexdigest())
        ws.logo("release", "demo", "--from", "r1")
        r2 = project / "releases/r2"
        fill_doc(r2 / "release.md")
        guide = r2 / "guide.md"
        fill_doc(guide)
        custom = short + "（定制）"
        guide.write_text(custom + "\n" + guide.read_text().split("\n", 1)[1])
        ws.logo("export", "demo", "svg")
        self.assertIn(guide.read_text(), (project / "dist/r2/guide.md").read_text())

    def test_guide_escaped_title_and_legacy_missing_name(self):
        ws = self.ws
        config = self.p / "project.toml"
        original = config.read_text()
        config.write_text(original.replace('"Demo"', '"A&B_1"', 1))
        prepare_release(ws)
        src = self.p / "releases/r1/guide.md"
        before = src.read_bytes()
        self.assertEqual(before.decode().splitlines()[0], r"# A&amp;B\_1 - 品牌视觉规范指南")
        self.configure()
        out = self.p / "dist/r1/guide.md"
        ws.logo("export", "demo", "svg")
        self.assertIn(r"# A&amp;B\_1 Démo - 品牌视觉规范指南", out.read_text().splitlines())
        self.assertEqual(src.read_bytes(), before)
        # 旧项目缺少名称时仍可导出原稿，但不能据此给新指南起名。
        config.write_text(config.read_text().replace('name = "A&B_1"', 'old_name = "A&B_1"', 1))
        self.assertNotIn("name", tomllib.loads(config.read_text())["project"])
        ws.logo("export", "demo", "svg")
        self.assertIn(before.decode(), out.read_text())
        error = ws.logo("release", "demo", "--from", "r1", ok=False)
        self.assertIn("[project] 缺少有效的 name", error.stderr)
        self.assertFalse((self.p / "releases/r2").exists())

    def test_brand_links_checked_from_staged_config(self):
        ws = self.ws
        self.configure()
        with self.meta.open("a", encoding="utf-8") as f:
            f.write('\n[readme.links]\ndemo = [{ label = "主仓库", url = "https://example.org/one" }]\n')
        ws.logo("index")
        ws.git("projects", "add", "repository.toml", "README.md")
        self.meta.write_text(self.meta.read_text(encoding="utf-8").replace("example.org/one", "example.org/two"),
                             encoding="utf-8")
        ws.logo("check", "--scope", "projects", "--staged")
        ws.git("projects", "add", "repository.toml")
        stale = ws.logo("check", "--scope", "projects", "--staged", ok=False)
        self.assertNotEqual(stale.returncode, 0)
        self.assertIn("README.md 不是最新", stale.stdout)


class LifecycleTest(unittest.TestCase):
    def setUp(self):
        self.ws = Workspace()
        self.addCleanup(self.ws.cleanup)
        self.p = self.ws.new_project()

    def state(self) -> dict:
        return tomllib.loads((self.p / "project.toml").read_text(encoding="utf-8"))["state"]

    def test_missing_concept_record_never_reuses_the_image(self):
        src = self.ws.tmp / "ref.png"
        src.write_bytes(b"first")
        args = ("concept", "demo", str(src), "--name", "ref", "--prompt", "参考")
        self.ws.logo(*args)
        image = self.p / "concepts/001-ref.png"
        image.with_suffix(".md").unlink()
        src.write_bytes(b"second")
        self.assertNotEqual(self.ws.logo(*args, ok=False).returncode, 0)
        self.assertEqual(image.read_bytes(), b"first")
        self.assertFalse(image.with_suffix(".md").exists())
        image.with_suffix(".md").write_text("已恢复原说明")
        self.ws.logo(*args)
        self.assertEqual((image.parent / "002-ref.png").read_bytes(), b"second")

    def test_concept_pair_checked_in_index_before_any_version_uses_it(self):
        ws = self.ws
        src = ws.tmp / "ref.png"
        src.write_bytes(b"first")
        ws.logo("concept", "demo", str(src), "--name", "ref", "--prompt", "reference")
        image = self.p / "concepts/001-ref.png"
        md = image.with_suffix(".md")
        fill_doc(md)
        original = md.read_text()
        for name in ("001-wrong.png", ""):
            md.write_text(original.replace("`001-ref.png`", name) + "\n- **图片**: `001-ref.png`\n")
            self.assertIn("图片文件名", ws.logo("check", "demo", ok=False).stdout)
        md.write_text(original.replace("`001-ref.png`", "001-ref.png") + "\n- **图片**: 旧稿\n")
        for only, reason in [(image, "缺少 001-ref.md"), (md, "缺少同名图片")]:
            ws.git("projects", "add", str(only))
            failed = ws.commit("projects", "only one", add=False)
            self.assertNotEqual(failed.returncode, 0)
            self.assertIn(reason, " ".join(ws.blocked(failed)))
            ws.git("projects", "reset", "-q", "--", str(only))
        image.write_bytes(b"wrong")
        ws.git("projects", "add", str(image), str(md))
        image.write_bytes(src.read_bytes())
        failed = ws.commit("projects", "wrong image", add=False)
        self.assertIn("SHA256 不符", " ".join(ws.blocked(failed)))
        ws.git("projects", "add", str(image))
        image.write_bytes(b"another change")
        self.assertIn("SHA256 不符", ws.logo("check", "demo", ok=False).stdout)
        self.assertEqual(ws.commit("projects", "both files", add=False).returncode, 0)

    def test_concept_ambiguous_number_and_wrong_extension(self):
        ws = self.ws
        src = ws.tmp / "ref.png"
        src.write_bytes(b"ref")
        ws.logo("concept", "demo", str(src), "--name", "ref", "--prompt", "test")
        img = self.p / "concepts/001-ref.png"
        img.rename(img.with_suffix(".jpg"))
        self.assertIn("图片文件名", ws.logo("check", "demo", ok=False).stdout)
        img.write_bytes(b"ref")
        self.assertIn("同名图片不止一份", ws.logo("check", "demo", ok=False).stdout)
        img.with_suffix(".jpg").rename(img.with_name("001-conflict.jpg"))
        self.assertIn("编号 001", ws.logo("check", "demo", ok=False).stdout)

    def test_concept_and_inspired_version(self):
        ws = self.ws
        img = ws.tmp / "ref.png"
        img.write_bytes(b"\x89PNG\r\n")
        ws.logo("concept", "demo", str(img), "--name", "ref", "--tool", "user-upload", "--prompt", "用户参考图")
        fill_doc(self.p / "concepts" / "001-ref.md")
        ws.logo("direction", "demo", "A", "mountain")
        fill_doc(self.p / "directions" / "A-mountain" / "direction.md")
        r = ws.logo("version", "demo", "A", "--inspired-by", "009", ok=False)
        self.assertIn("概念图未登记", r.stderr)
        self.assertFalse((self.p / "directions" / "A-mountain" / "v001").exists())  # 不留半成品目录
        vdir = ws.new_version(extra=("--inspired-by", "001"))
        self.assertIn("concepts/001-ref.md", (vdir / "notes.md").read_text(encoding="utf-8"))
        r = ws.commit("projects", "[demo] A-v001")
        self.assertEqual(r.returncode, 0, ws.blocked(r))

    def test_state_alignment(self):
        ws = self.ws
        ws.new_version()
        ws.new_version(letter="B", name="wave")
        ws.logo("state", "demo", "selected_version=B-v001")
        self.assertEqual(self.state()["selected_direction"], "B")
        r = ws.logo("state", "demo", "selected_direction=A", "selected_version=B-v001", ok=False)
        self.assertIn("不属于", r.stderr)

    def test_selected_version_was_in_an_earlier_release(self):
        ws = self.ws
        ws.new_version()
        prepare_release(ws)
        ws.new_version()
        ws.logo("release", "demo", "--from", "A-v002")
        ws.logo("state", "demo", "selected_version=A-v001")
        out = ws.logo("check").stdout
        self.assertIn("选定版本 A-v001 曾用于 r1", out)
        self.assertIn("当前发布 r2 基于 A-v002", out)
        self.assertNotIn("A-v001 尚未发布", out)

    def test_release_needs_only_primary(self):
        ws = self.ws
        ws.new_version()
        self.assertEqual(ws.commit("projects", "[demo] A-v001").returncode, 0)
        prepare_release(ws)  # 只放 primary.svg 也能提交
        st = self.state()
        self.assertEqual((st["stage"], st["selected_version"], st["current_release"]), ("releasing", "A-v001", "r1"))
        self.assertNotIn("缺少", ws.logo("check").stdout)
        ws.logo("release", "demo", "--from", "r1")
        self.assertEqual(self.state()["selected_version"], "A-v001")  # r2 → r1 → A-v001
        (self.p / "releases" / "r2" / "layouts" / "primary.svg").unlink()
        self.assertIn("缺少主版 primary.svg", ws.logo("check", ok=False).stdout)

    def test_release_numbers_include_history_index_and_worktree_for_this_project_only(self):
        ws = self.ws
        ws.write("projects/demo/releases/r9/release.md", "已撤下")
        ws.write("projects/demo-other/releases/r99/release.md", "同仓其他项目")
        ws.git("projects", "add", "-A")
        ws.git("projects", "commit", "-q", "--no-verify", "-m", "模拟旧版占号")
        ws.git("projects", "rm", "-qr", "demo/releases/r9", "demo-other")
        ws.git("projects", "commit", "-q", "--no-verify", "-m", "模拟撤下")
        ws.new_version()
        for rid in ("r10", "r11"):  # 已撤下的 r9，随后只有工作树里有 r10
            ws.logo("release", "demo", "--from", "A-v001")
            self.assertEqual(self.state()["current_release"], rid)
        staged = ws.write("projects/demo/releases/r14/release.md", "仅暂存")
        ws.git("projects", "add", "demo/releases/r14")
        staged.unlink()
        staged.parent.rmdir()
        ws.logo("release", "demo", "--from", "A-v001")
        self.assertEqual(self.state()["current_release"], "r15")

    def test_release_numbers_include_other_refs_and_local_rollback(self):
        ws = self.ws
        for number, ref in ((4, "branch"), (7, "tag"), (9, "reflog")):
            ws.git("projects", "checkout", "-q", "--detach")
            ws.write(f"projects/demo/releases/r{number}/release.md", ref)
            ws.git("projects", "add", "-A")
            ws.git("projects", "commit", "-q", "--no-verify", "-m", ref)
            if ref != "reflog":
                ws.git("projects", ref, "old-" + ref)
            ws.git("projects", "checkout", "-q", "main")
            if ref != "reflog":  # 仅保留分支或标签，避免 reflog 也指向这条提交。
                ws.git("projects", "reflog", "expire", "--expire=now", "--all")
            result = ws.py('print(logo.next_release_id(logo.Project("demo")))')
            self.assertEqual(result.strip(), f"r{number + 1}")

    def test_release_shallow_warning_and_git_failure(self):
        ws = self.ws
        ws.new_version()
        ws.write("projects/.git/shallow", ws.git("projects", "rev-parse", "HEAD").stdout)
        self.assertIn("浅克隆", ws.logo("release", "demo", "--from", "A-v001").stdout)
        ws.write("projects/.git/index", "模拟临时仓库的暂存区损坏")
        failed = ws.logo("release", "demo", "--from", "A-v001", ok=False)
        self.assertIn("无法核对 demo 的发布号", failed.stderr)
        self.assertFalse((self.p / "releases" / "r2").exists())
        self.assertEqual(self.state()["current_release"], "r1")

    def test_noncanonical_release_ids_block_new_commits_only(self):
        import shutil
        ws = self.ws
        ws.new_version()
        prepare_release(ws)
        releases = self.p / "releases"
        for rid in ("r0", "r01"):
            shutil.copytree(releases / "r1", releases / rid)
        ws.git("projects", "add", "-A")
        shutil.rmtree(releases / "r01")  # 暂存后工作树中不再可见
        result = ws.commit("projects", "非规范发布号", add=False)
        self.assertNotEqual(result.returncode, 0)
        for rid in ("r0", "r01"):
            self.assertIn(f"demo/releases/{rid}: 新发布号", "\n".join(ws.blocked(result)))
        ws.git("projects", "commit", "-q", "--no-verify", "-m", "模拟已有的旧编号")
        ws.git("projects", "checkout", "--", "demo/releases/r01")
        self.assertNotIn("新发布号", ws.logo("check", "--scope", "projects", "--staged").stdout)
        ws.logo("release", "demo", "--from", "r01")
        self.assertEqual(self.state()["current_release"], "r2")

    def test_release_seeds_primary_from_version(self):
        ws = self.ws
        square = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><path fill="{PRIMARY}" d="M10 10h80v80H10Z"/></svg>\n'
        logo_svg = ws.new_version(svg=square) / "logo.svg"
        ws.logo("release", "demo", "--from", "A-v001")
        primary = self.p / "releases" / "r1" / "layouts" / "primary.svg"
        self.assertEqual(primary.read_bytes(), logo_svg.read_bytes())
        primary.write_text(TRIANGLE.format(c=PRIMARY), encoding="utf-8")  # 发布版式可另行调整
        ws.logo("release", "demo", "--from", "r1")  # 基于发布：继承上一个发布的版式，而不是版本稿
        self.assertEqual((self.p / "releases" / "r2" / "layouts" / "primary.svg").read_text(encoding="utf-8"),
                         TRIANGLE.format(c=PRIMARY))

    def test_legacy_config_warning(self):
        toml = self.p / "project.toml"
        modern = toml.read_text(encoding="utf-8")
        self.assertNotIn("旧写法", self.ws.logo("check").stdout)
        toml.write_text(modern.replace('targets = ["svg", "favicon"]', 'profiles = ["general", "social"]')
                        .replace('app_background = "primary"', 'android_background = "primary"')
                        + '\n[layouts]\nlogo = ["primary"]\n', encoding="utf-8")
        out = self.ws.logo("check").stdout
        self.assertIn("使用了旧写法", out)
        for part in ("[layouts] 已不起作用", 'profiles 改为 targets = ["svg", "avatar"]',
                     "android_background 改名为 app_background"):
            self.assertIn(part, out)
        self.assertNotIn("android_foreground_mode", out)
        toml.write_text(modern.replace('targets = ["svg", "favicon"]',
                                       'targets = ["svg"]\nprofiles = ["general"]'), encoding="utf-8")
        self.assertIn("profiles 已被 targets 取代", self.ws.logo("check").stdout)

    def test_paused_stage(self):
        ws = self.ws
        ws.new_version()
        ws.logo("state", "demo", "stage=paused")
        ws.logo("version", "demo", "A")  # 暂停中的项目继续出稿不会自动恢复阶段
        self.assertEqual(self.state()["stage"], "paused")
        ws.logo("index")
        self.assertIn("| paused |", (ws.projects / "PROJECTS.md").read_text(encoding="utf-8"))
        self.assertNotIn("✗", ws.logo("check").stdout)

    def test_export_refuses_unfilled_guide(self):
        ws = self.ws
        ws.new_version()
        ws.commit("projects", "[demo] A-v001")
        ws.logo("release", "demo", "--from", "A-v001")
        (self.p / "releases" / "r1" / "layouts" / "primary.svg").write_text(TRIANGLE.format(c=PRIMARY), encoding="utf-8")
        r = ws.logo("export", "demo", ok=False)
        self.assertIn("guide.md", r.stderr)
        self.assertIn("请先填完再导出", r.stderr)  # 还没提交：直接填完即可，不必新建发布
        self.assertFalse((self.p / "dist").exists())

    @unittest.skipUnless(HAS_RENDER, "需要 resvg 与 magick")
    def test_guide_trademark_section_and_palette_rgb(self):
        ws = self.ws
        ws.new_version()
        ws.commit("projects", "[demo] A-v001")
        toml = self.p / "project.toml"
        toml.write_text(toml.read_text(encoding="utf-8").replace("[fonts]\nused = []", '[fonts]\nused = ["inter"]'),
                        encoding="utf-8")
        icon = TRIANGLE.format(c=PRIMARY).replace("<path", "<!-- outline: font=inter size=10 text=\"A\" -->\n<path")
        prepare_release(ws, extra={"icon.svg": icon})  # icon 带 outline 注释：视为用 Inter 转曲的文字
        guide = self.p / "releases" / "r1" / "guide.md"
        template = (ws.root / "templates" / "release-guide.md").read_text(encoding="utf-8")
        hole = next(ln for ln in template.splitlines() if ln.startswith("- **商标检索**"))
        filled = guide.read_text(encoding="utf-8")
        self.assertIn("## 商标与授权", filled)
        self.assertIn("## 名称写法", filled)
        guide.write_text(filled.replace("- **商标检索**： 测试内容", hole), encoding="utf-8")
        self.assertIn("guide.md", ws.logo("export", "demo", ok=False).stderr)  # 商标检索没写不能导出
        guide.write_text(filled, encoding="utf-8")
        ws.logo("export", "demo", "svg")
        text = (self.p / "dist" / "r1" / "guide.md").read_text(encoding="utf-8")
        self.assertIn("| 色名 | HEX | RGB |", text)
        self.assertIn("| `#00897B` | 0, 137, 123 |", text)
        self.assertIn("不能由 RGB 直接换算", text)
        self.assertIn("## 附录：标志所用字体（自动生成）", text)
        self.assertIn("- [Inter Regular](https://github.com/rsms/inter) · [OFL-1.1](https://openfontlicense.org)", text)
        self.assertNotIn("所用字体**", (self.p / "releases" / "r1" / "guide.md").read_text(encoding="utf-8"))  # 不用手填

    @unittest.skipUnless(HAS_RENDER, "需要 resvg 与 magick")
    def test_guide_erratum_is_append_only_and_reaches_delivery(self):
        ws = self.ws
        ws.new_version()
        self.assertEqual(ws.commit("projects", "[demo] A-v001").returncode, 0)
        prepare_release(ws)
        ws.logo("export", "demo")
        rdir = self.p / "releases" / "r1"
        guide = rdir / "guide.md"
        original = guide.read_bytes()
        frozen = (rdir / "layouts" / "primary.svg").read_bytes()
        dist = self.p / "dist" / "r1"
        before = json.loads((dist / "manifest.json").read_text(encoding="utf-8"))
        correction = "\n## 2026-10-23 勘误\n适用于 r1：主版画布为 1:1，以实际 SVG 为准。\n"
        with guide.open("a", encoding="utf-8") as f:
            f.write(correction)
        result = ws.commit("projects", "[demo] append guide erratum")
        self.assertEqual(result.returncode, 0, ws.blocked(result))
        self.assertTrue(guide.read_bytes().startswith(original))
        self.assertEqual((rdir / "layouts" / "primary.svg").read_bytes(), frozen)
        ws.logo("export", "demo", "svg")
        self.assertIn(correction, (dist / "guide.md").read_text(encoding="utf-8"))
        after = json.loads((dist / "manifest.json").read_text(encoding="utf-8"))
        self.assertNotEqual(before["files"]["guide.md"], after["files"]["guide.md"])
        for name, digest in before["files"].items():
            if name != "guide.md":
                self.assertEqual(after["files"][name], digest)
        self.assertEqual(after["files"]["guide.md"], hashlib.sha256((dist / "guide.md").read_bytes()).hexdigest())
        # 改写已提交指南仍然被同一个钩子拦截。
        guide.write_text("# 改写原文\n" + guide.read_text(encoding="utf-8"), encoding="utf-8")
        result = ws.commit("projects", "[demo] invalid rewrite")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("只允许在末尾追加", "\n".join(ws.blocked(result)))

    def test_targets_declaration_and_legacy_profiles(self):
        ws = self.ws
        listing = ws.logo("export", "demo", "--list").stdout
        self.assertRegex(listing, r"svg\s+已声明")
        self.assertRegex(listing, r"ios\s+—")
        toml = self.p / "project.toml"
        toml.write_text(toml.read_text(encoding="utf-8").replace(
            'targets = ["svg", "favicon"]', 'profiles = ["general", "favicon", "ios", "android", "social"]'),
            encoding="utf-8")
        listing = ws.logo("export", "demo", "--list").stdout
        for t in ("svg", "favicon", "ios", "android", "avatar"):  # 旧写法自动换算
            self.assertRegex(listing, rf"{t}\s+已声明")
        set_targets_raw = toml.read_text(encoding="utf-8").replace(
            'profiles = ["general", "favicon", "ios", "android", "social"]', 'targets = ["svg", "cover"]')
        toml.write_text(set_targets_raw, encoding="utf-8")
        self.assertIn("未知目标", ws.logo("export", "demo", "--list", ok=False).stderr)


@unittest.skipUnless(HAS_RENDER, "需要 resvg 与 magick")
class ExportTest(unittest.TestCase):
    EXPECTED = {
        "svg": {"demo-primary-color.svg", "demo-primary-mono.svg", "demo-primary-reversed.svg"},
        "favicon": {"favicon-16.png", "favicon-32.png", "favicon-48.png", "favicon.ico", "apple-touch-icon.png"},
        "ios": {"AppIcon-1024.png"},
        "android": {f"mipmap-{d}/ic_launcher.png" for d in ("mdpi", "hdpi", "xhdpi", "xxhdpi", "xxxhdpi")}
        | {"play-store-512.png", "adaptive/ic_launcher_background.png", "adaptive/ic_launcher_foreground.png",
           "adaptive/ic_launcher_monochrome.png"},
        "avatar": {"demo-avatar@400.png", "demo-avatar@800.png", "demo-avatar@1080.png"},
    }

    @classmethod
    def setUpClass(cls):
        cls.ws = Workspace()
        cls.p = cls.ws.new_project()
        set_targets(cls.p)
        cls.ws.new_version()
        assert cls.ws.commit("projects", "[demo] A-v001").returncode == 0
        prepare_release(cls.ws)
        cls.dist = cls.p / "dist" / "r1"
        cls.out = cls.ws.logo("export", "demo")

    @classmethod
    def tearDownClass(cls):
        cls.ws.cleanup()

    def manifest(self) -> dict:
        return json.loads((self.dist / "manifest.json").read_text(encoding="utf-8"))

    def test_outputs_per_target(self):
        files = set(self.manifest()["files"])
        expected = {f"{t}/{n}" for t, names in self.EXPECTED.items() for n in names} | {"guide.md"}
        self.assertEqual(files, expected)  # 只有声明目标的产物，没有通用 PNG 套装与封面
        self.assertEqual(sorted(self.manifest()["targets"]), sorted(self.EXPECTED))

    def test_manifest_traceability(self):
        m = self.manifest()
        self.assertEqual((m["release"], m["based_on"], m["design_version"]), ("r1", "A-v001", "A-v001"))
        origin = {"git_head": self.ws.git("projects", "rev-parse", "--short", "HEAD").stdout.strip(),
                  "system_head": self.ws.git("system", "rev-parse", "--short", "HEAD").stdout.strip(),
                  "renderer": subprocess.run(["resvg", "--version"], capture_output=True, text=True).stdout.strip()}
        for target in self.EXPECTED:  # 每个目标记录生成它的版本，图标类目标另记各用途的图形来源
            entry = dict(m["targets"][target])
            sources = entry.pop("sources", None)
            self.assertEqual(entry, origin, target)
            self.assertEqual(sorted(sources or {}), sorted({"favicon": ["app", "favicon"], "ios": ["app"],
                                                             "android": ["app"], "avatar": ["avatar"]}.get(target, [])), target)
        for name, digest in m["files"].items():
            self.assertEqual(hashlib.sha256((self.dist / name).read_bytes()).hexdigest(), digest, name)

    def test_deterministic_without_metadata(self):
        before = self.manifest()["files"]
        self.ws.logo("export", "demo")
        self.assertEqual(self.manifest()["files"], before)  # 同一发布再导出，逐字节相同
        for png in self.dist.rglob("*.png"):
            data, i = png.read_bytes(), 8
            while i < len(data):
                n, kind = struct.unpack(">I", data[i:i + 4])[0], data[i + 4:i + 8]
                self.assertNotIn(kind, (b"tEXt", b"zTXt", b"iTXt", b"tIME"), png.name)
                i += 12 + n

    def test_ico_is_valid(self):
        data = (self.dist / "favicon" / "favicon.ico").read_bytes()
        reserved, kind, count = struct.unpack("<HHH", data[:6])
        self.assertEqual((reserved, kind, count), (0, 1, 3))
        sizes = []
        for k in range(count):
            w, h, _, _, _, _, length, offset = struct.unpack("<BBBBHHII", data[6 + 16 * k:22 + 16 * k])
            self.assertEqual(data[offset:offset + 8], b"\x89PNG\r\n\x1a\n")
            sizes.append(w)
        self.assertEqual(sizes, [16, 32, 48])

    def test_auto_composition(self):
        bg, white = PRIMARY[1:] + "FF", "FFFFFFFF"  # 模板：app_background=primary，icon_mode=reversed
        for f in ("ios/AppIcon-1024.png", "favicon/apple-touch-icon.png", "android/play-store-512.png",
                  "avatar/demo-avatar@400.png"):
            self.assertEqual(pixel(self.dist / f, "2", "2"), bg, f)               # 品牌底色铺满
            self.assertEqual(pixel(self.dist / f, "w/2", "h*0.6"), white, f)      # 图形居中且可见
        fg = self.dist / "android/adaptive/ic_launcher_foreground.png"
        self.assertTrue(pixel(fg, "2", "2").endswith("00"))                       # 前景层四周透明
        self.assertEqual(pixel(fg, "w/2", "h*0.55"), white)
        out = self.ws.logo("check").stdout
        self.assertNotIn("无法区分", out)
        self.assertNotIn("✗", out)

    def test_dist_untracked_and_stage_unchanged(self):
        self.assertEqual(self.ws.git("projects", "status", "--porcelain").stdout.strip(), "")
        st = tomllib.loads((self.p / "project.toml").read_text(encoding="utf-8"))["state"]
        self.assertEqual(st["stage"], "releasing")  # 导出不再自动改阶段

    def test_compare(self):
        out = self.ws.logo("compare", "demo").stdout
        self.assertIn("A-v001", out)
        self.assertTrue((self.ws.root / ".cache" / "demo" / "compare" / "A-v001.png").exists())
        self.assertIn("方向不存在：Z", self.ws.logo("compare", "demo", "A-v001", "Z-v001", ok=False).stderr)
        out = self.ws.logo("compare", "demo", "--mode", "mono").stdout  # 先看单色结构
        self.assertIn("（mono 配色）", out)
        mono = self.ws.root / ".cache" / "demo" / "compare" / "A-v001-mono.png"
        self.assertEqual(pixel(mono, "w/2", "h/2")[:6], "000000")  # 主色换成单色的黑
        self.assertIn("未知配色模式", self.ws.logo("compare", "demo", "--mode", "sepia", ok=False).stderr)

    def test_partial_export_keeps_target_origin(self):
        mpath = self.dist / "manifest.json"
        original = mpath.read_text(encoding="utf-8")
        try:
            m = json.loads(original)
            m["targets"]["ios"] = {"git_head": "old1234", "system_head": "old5678", "renderer": "resvg 0.1"}
            mpath.write_text(json.dumps(m), encoding="utf-8")
            self.ws.logo("export", "demo", "svg")
            m = self.manifest()
            self.assertEqual(m["targets"]["ios"]["git_head"], "old1234")  # 没重新生成的目标保留原来源
            self.assertNotEqual(m["targets"]["svg"]["git_head"], "old1234")
            legacy = dict(m, targets=sorted(m["targets"]))  # 旧格式：目标列表，没有逐目标来源
            mpath.write_text(json.dumps(legacy), encoding="utf-8")
            self.ws.logo("export", "demo", "svg")
            m = self.manifest()
            self.assertEqual(m["targets"]["ios"], {"git_head": None, "system_head": None, "renderer": None})
            self.assertIsNotNone(m["targets"]["svg"]["git_head"])
        finally:
            self.ws.logo("export", "demo")

    def test_partial_export_and_atomic_failure(self):
        ws = self.ws
        fav_before = (self.dist / "favicon" / "favicon.ico").read_bytes()
        ws.logo("export", "demo", "svg")
        self.assertEqual((self.dist / "favicon" / "favicon.ico").read_bytes(), fav_before)  # 其他目标保留
        self.assertIn("favicon/favicon.ico", self.manifest()["files"])
        ios_before = (self.dist / "ios" / "AppIcon-1024.png").read_bytes()
        toml = self.p / "project.toml"
        original = toml.read_text(encoding="utf-8")
        broken = original.replace('app_background = "primary"', 'app_background = "nope"')
        self.assertNotEqual(broken, original)
        toml.write_text(broken, encoding="utf-8")
        try:
            self.assertNotEqual(ws.logo("export", "demo", "ios", ok=False).returncode, 0)
            self.assertEqual((self.dist / "ios" / "AppIcon-1024.png").read_bytes(), ios_before)  # 失败不动旧产物
            self.assertFalse(any(d.name.startswith((".build", ".old")) for d in (self.p / "dist").rglob(".*")))
        finally:
            toml.write_text(original, encoding="utf-8")

    def test_override_wins_and_visibility(self):
        ws = self.ws
        override = self.p / "releases" / "r1" / "layouts" / "app-icon.svg"
        override.write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10">'
                            '<rect width="10" height="10" fill="#111111"/></svg>', encoding="utf-8")
        toml = self.p / "project.toml"
        original = toml.read_text(encoding="utf-8")
        try:
            ws.logo("export", "demo", "ios")
            self.assertEqual(pixel(self.dist / "ios/AppIcon-1024.png", "w/2", "h/2"), "111111FF")  # 用手工覆盖
            override.unlink()
            toml.write_text(original.replace('icon_mode = "reversed"', 'icon_mode = "color"'), encoding="utf-8")
            self.assertIn("自动排版的 app-icon 中图形与底色几乎无法区分", ws.logo("check").stdout)
        finally:
            override.unlink(missing_ok=True)
            toml.write_text(original, encoding="utf-8")
            ws.logo("export", "demo", "ios")

    def test_render(self):
        ws = self.ws
        ws.logo("render", "demo", "--mode", "mono", "--size", "300")
        out = self.p / "dist" / "render" / "r1" / "demo-primary-mono@300.png"  # 不在交付目录 dist/r1/ 里
        self.assertEqual(subprocess.run(["magick", "identify", "-format", "%wx%h", str(out)],
                                        capture_output=True, text=True).stdout, "300x300")
        ws.logo("render", "demo", "app-icon", "--format", "svg")
        self.assertIn("<rect", (out.parent / "demo-app-icon-color.svg").read_text(encoding="utf-8"))
        self.assertIn("没有版式", ws.logo("render", "demo", "horizontal", ok=False).stderr)
        self.assertIn("--mode 不适用", ws.logo("render", "demo", "avatar", "--mode", "mono", ok=False).stderr)
        legacy = self.dist / "render" / "old.png"  # 旧版 render 留在交付目录里的文件不计入 manifest
        legacy.parent.mkdir(exist_ok=True)
        legacy.write_bytes(b"x")
        ws.logo("export", "demo", "svg")
        self.assertFalse([f for f in self.manifest()["files"] if f.startswith("render/")])
        self.assertFalse((self.dist / "render" / "demo-primary-mono@300.png").exists())

    def test_android_safe_zone(self):
        ap = logo.load_targets()["android"]

        class P:
            cfg = {"export": {}}

            def optional_artwork(self, path):
                return path.read_bytes() if path.is_file() else None

            def mode_map(self, mode):
                return {}
        with tempfile.TemporaryDirectory() as td:
            tdir = Path(td)
            (tdir / "primary.svg").write_text(TRIANGLE.format(c=PRIMARY), encoding="utf-8")
            ok = logo.render_text(logo.android_foreground_text(P(), tdir, "color"), tdir / "ok.png", ap["adaptive_size"])
            self.assertIsNone(logo.android_safe_warning(ok, ap))
            (tdir / "primary.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
                                              f'<path fill="{PRIMARY}" d="M0 0h100v100H0z"/></svg>', encoding="utf-8")
            bad = logo.render_text(logo.android_foreground_text(P(), tdir, "color"), tdir / "bad.png", ap["adaptive_size"])
            self.assertIsNotNone(logo.android_safe_warning(bad, ap))  # 铺满方块的四角超出 66dp 圆


# 依赖颜色区分结构的设计：方块上的圆，单色化后成为一整块
COLOR_RELIANT = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
                 f'<rect x="5" y="5" width="90" height="90" fill="{PRIMARY}"/>'
                 '<circle cx="50" cy="50" r="30" fill="#FFB300"/></svg>\n')


@unittest.skipUnless(HAS_RENDER, "需要 resvg 与 magick")
class MonoStructureTest(unittest.TestCase):
    def setUp(self):
        self._cache = logo.STRUCTURE_CACHE
        logo.STRUCTURE_CACHE = Path(tempfile.mkdtemp()) / "structure.json"  # 不写入真实仓库的缓存
        self.addCleanup(setattr, logo, "STRUCTURE_CACHE", self._cache)
        self.ws = Workspace()
        self.addCleanup(self.ws.cleanup)
        self.p = self.ws.new_project()
        toml = self.p / "project.toml"
        toml.write_text(toml.read_text(encoding="utf-8").replace('secondary = "#666666"', 'secondary = "#FFB300"', 1),
                        encoding="utf-8")

    @staticmethod
    def recolor(text: str, mapping: dict) -> str:
        return logo.HEX_IN_TEXT_RE.sub(lambda m: mapping.get(m.group(0).upper(), m.group(0)), text)

    def test_metric(self):
        black = {PRIMARY: "#000000", "#FFB300": "#000000"}
        keep = {PRIMARY: "#000000", "#FFB300": "#FFFFFF"}  # 修法：次色在单色版中留白
        tri = TRIANGLE.format(c=PRIMARY)
        self.assertIsNone(logo.structure_warning("tri", lambda m: tri if m == "color" else self.recolor(tri, black),
                                                 ["color", "mono"], ""))
        w = logo.structure_warning("blob", lambda m: COLOR_RELIANT if m == "color" else self.recolor(COLOR_RELIANT, black),
                                   ["color", "mono"], "")
        self.assertIn("单色版约", w)
        self.assertIsNone(logo.structure_warning(
            "fixed", lambda m: COLOR_RELIANT if m == "color" else self.recolor(COLOR_RELIANT, keep), ["color", "mono"], ""))

    def test_preview_structure_row(self):
        ws = self.ws
        ws.new_version(svg=TRIANGLE.format(c=PRIMARY))
        out = ws.logo("preview", "demo", "A-v001").stdout
        self.assertIn("第三行：剪影 / 眯眼（模糊）/ 水平镜像 / 旋转 180°", out)
        sheet = ws.root / out.split("预览：", 1)[1].split()[0]
        self.assertEqual(subprocess.run(["magick", "identify", "-format", "%w %h", str(sheet)], capture_output=True,
                                        text=True, check=True).stdout, "1560 1092")

        def at(x: int, y: int) -> str:
            return pixel(sheet, str(x), str(y))[:6]

        top = 4 + 520 + 4 + 200 + 4  # 第三行的起点；每格 390×360，图形 300px 居中
        self.assertEqual(at(195, top + 180), "000000")  # 剪影：只剩纯黑外形
        # 三角形尖朝上：靠上、偏左的点在原图（镜像格与原图相同）中是留白，倒转后底边朝上，同一点落在图形内
        self.assertEqual(at(390 * 2 + 95, top + 90), "FFFFFF")
        self.assertNotEqual(at(390 * 3 + 95, top + 90), "FFFFFF")

    def test_check_preview_and_palette_fix(self):
        ws = self.ws
        ws.new_version(svg=COLOR_RELIANT)
        self.assertEqual(ws.commit("projects", "[demo] A-v001").returncode, 0)
        ws.logo("state", "demo", "selected_version=A-v001")
        self.assertIn("选定版本 A-v001", ws.logo("check").stdout)
        self.assertIn("非彩色版只保留", ws.logo("preview", "demo", "A-v001").stdout)
        toml = self.p / "project.toml"
        text = toml.read_text(encoding="utf-8")
        mono, rev = text.index("[color_modes.mono]"), text.index("[color_modes.reversed]")
        text = (text[:mono] + text[mono:rev].replace('secondary = "#000000"', 'secondary = "#FFFFFF"')
                + text[rev:].replace('secondary = "#FFFFFF"', 'secondary = "#000000"'))
        toml.write_text(text, encoding="utf-8")
        self.assertNotIn("非彩色版只保留", ws.logo("check").stdout)

    def test_release_layouts_grouped_and_override_fix(self):
        ws = self.ws
        ws.new_version()
        ws.commit("projects", "[demo] A-v001")
        ws.logo("release", "demo", "--from", "A-v001")
        ldir = self.p / "releases" / "r1" / "layouts"
        logos = ["primary", "horizontal", "icon", "wordmark-cn", "wordmark-en", "wordmark-pinyin"]
        for n in logos:
            (ldir / f"{n}.svg").write_text(COLOR_RELIANT, encoding="utf-8")
        out = ws.logo("check").stdout
        self.assertIn("primary.svg（同内容：icon、horizontal、wordmark-cn、wordmark-en、wordmark-pinyin）", out)
        kept = COLOR_RELIANT.replace("#FFB300", "#FFFFFF").replace(PRIMARY, "#000000")
        for n in logos:
            for mode, txt in (("mono", kept), ("reversed", kept.replace("#000000", "#X").replace("#FFFFFF", "#000000")
                                                         .replace("#X", "#FFFFFF"))):
                (ldir / f"{n}.{mode}.svg").write_text(txt, encoding="utf-8")
        self.assertNotIn("非彩色版只保留", ws.logo("check").stdout)


    def test_auto_icons_warn_when_icon_mode_collapses_mark(self):
        ws = self.ws
        set_targets(self.p, '["svg", "android"]')
        ws.new_version()
        ws.commit("projects", "[demo] A-v001")
        ws.logo("release", "demo", "--from", "A-v001")
        (self.p / "releases" / "r1" / "layouts" / "primary.svg").write_text(COLOR_RELIANT, encoding="utf-8")
        self.assertIn("app-icon、Android 前景层（icon_mode=reversed）", ws.logo("check").stdout)  # 模板默认 reversed
        toml = self.p / "project.toml"
        toml.write_text(toml.read_text(encoding="utf-8").replace('icon_mode = "reversed"', 'icon_mode = "color"'),
                        encoding="utf-8")
        self.assertNotIn("Android 前景层（icon_mode", ws.logo("check").stdout)


@unittest.skipUnless(any(f.name == "Inter-Regular.ttf" for f in FONT_BINARIES), "Inter 未下载")
class OutlineTest(unittest.TestCase):
    def setUp(self):
        self.ws = Workspace(with_fonts=True)
        self.addCleanup(self.ws.cleanup)
        self.ws.new_project()

    def test_palette_and_kerning(self):
        ws = self.ws
        r = ws.logo("outline", "--font", "inter", "--text", "AV", "--fill", "#FF0000", "--project", "demo", ok=False)
        self.assertIn("不在 demo 的色板中", r.stderr)
        on = ws.logo("outline", "--font", "inter", "--text", "A--V", "--size", "2048", "--fill", PRIMARY,
                     "--project", "demo").stdout
        off = ws.logo("outline", "--font", "inter", "--text", "A--V", "--size", "2048", "--fill", PRIMARY,
                      "--project", "demo", "--no-kern").stdout
        self.assertIn("shaper=harfbuzz-", on)
        self.assertIn("features=calt=0,clig=0,dlig=0,kern=1,liga=0", on)
        self.assertIn("kern=0", off)
        self.assertNotIn('text="A--V"', on)  # 注释中的 “--” 已转义
        self.assertNotEqual(on.split("advance=")[1], off.split("advance=")[1])
        same = ws.logo("outline", "--font", "inter", "--text", "A--V", "--size", "2048", "--fill", PRIMARY,
                       "--project", "demo", "--features=-kern").stdout  # 以 - 开头的值须用 = 连写
        self.assertEqual(same, off)  # --no-kern 与 --features -kern 等价
        self.assertEqual(ws.logo("outline", "--font", "inter", "--text", "A--V", "--size", "2048", "--fill", PRIMARY,
                                 "--project", "demo").stdout, on)  # 同样参数，结果逐字相同

    def test_opt_in_features_and_missing_chars(self):
        ws = self.ws
        plain = ws.logo("outline", "--font", "inter", "--text=1x2", "--fill", PRIMARY).stdout
        alt = ws.logo("outline", "--font", "inter", "--text=1x2", "--fill", PRIMARY, "--features", "calt").stdout
        self.assertNotEqual(plain.splitlines()[1], alt.splitlines()[1])  # calt 把 x 换成乘号，路径不同
        self.assertIn("calt=1", alt)
        r = ws.logo("outline", "--font", "inter", "--text", "A猫B狗", "--fill", PRIMARY, ok=False)
        self.assertIn("不包含这些字符：猫狗", r.stderr)
        r = ws.logo("outline", "--font", "inter", "--text", "A", "--fill", PRIMARY, "--lang", "zh --><script>", ok=False)
        self.assertIn("--lang 须为语言标签", r.stderr)  # 不合法的值不能写进 SVG 注释

    def test_combining_marks(self):
        def outline(text, tracking="0"):
            out = self.ws.logo("outline", "--font", "inter", "--text", text, "--size", "2048", "--fill", PRIMARY,
                               "--tracking", tracking).stdout
            bbox = [float(v) for v in out.split("bbox=")[1].split()[0].split(",")]
            return bbox, float(out.split("advance=")[1].split()[0])
        (_, top_x, _, _), _ = outline("X")
        (_, top_acc, _, _), _ = outline("X\u0301")
        self.assertLess(top_acc, top_x - 300)  # 附加符号按 HarfBuzz 的 y 偏移抬到大写字母上方（SVG 中 y 向下）
        (_, _, right_x, _), _ = outline("x")
        (_, _, right_acc, _), _ = outline("x\u0301")
        self.assertLessEqual(right_acc, right_x + 50)  # 附加符号按 x 偏移回到字母上方，不越出字母右侧
        _, adv = outline("x\u0301", tracking="100")
        self.assertEqual(adv, 1118 + 100)  # 零宽附加符号后不再加字间距

    @unittest.skipUnless(any(f.name == "SourceHanSansSC-Bold.otf" for f in FONT_BINARIES), "思源黑体未下载")
    def test_cjk_and_latin(self):
        out = self.ws.logo("outline", "--font", "source-han-sans-sc-bold", "--text", "猫狗 Cat&Dog", "--fill", PRIMARY,
                           "--lang", "zh-Hans").stdout
        self.assertIn("lang=zh-Hans", out)
        self.assertIn('<path fill="', out)

    def test_missing_font_points_to_fetch(self):
        ws = Workspace()
        self.addCleanup(ws.cleanup)
        r = ws.logo("outline", "--font", "inter", "--text", "A", "--fill", PRIMARY, ok=False)
        self.assertIn("./logo fonts fetch inter", r.stderr)


if __name__ == "__main__":
    unittest.main()
