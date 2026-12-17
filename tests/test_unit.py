"""纯函数单元测试：不创建工作区，毫秒级完成。"""
from __future__ import annotations

import datetime as dt
import re
import tempfile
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


class ReleaseMetaTest(unittest.TestCase):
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
        self.assertNotIn("（客户或 AI 的自审意见写在这里）", notes)  # 位于“追加区”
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
    """展示卡的纯函数：嵌入原件逐字保留、拼装可重复、标语路径只在转曲记录对得上时复用。"""

    MOTION = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 100" fill="#112233">'
              '<!-- outline: font=inter size=100.0 text="A" -->'
              '<rect id="r" width="200" height="100"><animate attributeName="opacity" values="0;1" dur="1s"/></rect>'
              '<use href="#r"/></svg>\n')

    def card(self, **kw) -> dict:
        import cards
        line = {"field": "英文", "text": "Hi", "font": "inter", "color": "#445566"}
        return {"name": "demo-card-motion-latest.svg", "size": "wide", "theme": "light", "motion": True,
                "logo": self.MOTION, "source": "demo/motions/001-x/v001/motion.svg", "background": "#FFFFFF",
                "rule": None, "lines": [line], "label": "Demo · Hi", **kw}, cards

    def frag(self, cards, card) -> tuple[str, str]:
        head, mid = cards.expected_comment(card["lines"][0])
        return f"{head}harfbuzz-0{mid}1,-70,90,2 advance=95 -->", "M0 0H10V10Z"

    def test_embed_keeps_source_verbatim(self):
        card, cards = self.card()
        data = cards.compose(card, [self.frag(cards, card)])
        text = data.decode("utf-8")
        self.assertEqual(data, cards.compose(card, [self.frag(cards, card)]))  # 同样的输入，同样的字节
        body = self.MOTION[self.MOTION.index(">") + 1:self.MOTION.rindex("</svg>")]
        self.assertIn('<svg x="340" y="64" width="600" height="300" xmlns="http://www.w3.org/2000/svg" '
                      'viewBox="0 0 200 100" fill="#112233">' + body + "</svg>", text)  # 根属性与内容都保留
        self.assertIn('viewBox="0 0 1280 543"', text)  # 一行标语：高度随内容
        with tempfile.TemporaryDirectory() as td:
            svg = Path(td) / "c.svg"
            svg.write_bytes(data)
            errors: list[str] = []
            logo.check_svg(svg, {"#FFFFFF", "#445566", "#112233"}, errors, [], animated=True)
            self.assertEqual(errors, [])
        # 已有卡片里的标语路径：与登记的文字、字体对得上才复用
        self.assertEqual(cards.fragments(data, card), [self.frag(cards, card)])
        other = {**card, "lines": [{**card["lines"][0], "text": "Hello"}]}
        self.assertIsNone(cards.fragments(data, other))
        self.assertIsNone(cards.fragments(data.replace(b'd="M0 0H10V10Z"', b'd="M0 0" onload="x"'), card))
        self.assertIsNone(cards.fragments(None, card))

    def test_names_and_config(self):
        import cards
        self.assertEqual(cards.card_name("demo", "narrow", "dark", True), "demo-card-narrow-dark-motion-latest.svg")
        self.assertTrue(cards.is_card("demo", "demo-card-latest.svg"))
        self.assertFalse(cards.is_card("demo", "demo-primary-latest.svg"))
        self.assertFalse(cards.is_card("demo", "demo-icon-001-card-latest.svg"))  # 名为 card 的图标不是展示卡
        good = {"fonts": {"英文": "inter"}, "light": {"background": "a", "text": ["b"]}}
        self.assertEqual(cards.configs({"card": {"demo": good}}, {"demo"})["demo"]["layout"], "center")
        for bad, msg in (({**good, "light": {"background": "a", "text": []}}, "text 须为 1～3 个色名"),
                         ({**good, "fonts": {"English": "inter"}}, "键只能是"),
                         ({"fonts": good["fonts"]}, "缺少 light"),
                         ({**good, "size": 3}, "不认识的键：size")):
            with self.assertRaises(logo.LogoError) as e:
                cards.configs({"card": {"demo": bad}}, {"demo"})
            self.assertIn(msg, str(e.exception))


if __name__ == "__main__":
    unittest.main()
