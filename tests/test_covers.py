"""封面模块（第二期）：平台登记的拆分、校验与查看。"""
from __future__ import annotations

import re
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zlib
from pathlib import Path

from helpers import PRIMARY, TRIANGLE, Workspace, fill_doc, logo
from test_series import SeriesBase

import covers  # noqa: E402  helpers 已把 tools/ 加入 sys.path

GOOD = '''
[ratios]
"3x1" = { width = 1500, height = 500 }
[[platform]]
id = "x"
name = "X"
ratio = "3x1"
width = 1500
height = 500
safe = [0, 0, 1500, 500]
occlusions = [[0, 200, 400, 300]]
verified_on = "2099-01-01"
source = "https://example.com"
'''


class PlatformConfigTest(unittest.TestCase):
    def check(self, text: str) -> tuple[list[str], list[str]]:
        with tempfile.TemporaryDirectory() as td:
            f = Path(td) / "cover-platforms.toml"
            f.write_text(text, encoding="utf-8")
            original, covers.PLATFORMS_TOML = covers.PLATFORMS_TOML, f
            try:
                errors, warnings = [], []
                covers.check_platforms(errors, warnings)
                return errors, warnings
            finally:
                covers.PLATFORMS_TOML = original

    def test_real_config_is_clean(self):
        errors, warnings = [], []
        covers.check_platforms(errors, warnings)
        self.assertEqual((errors, warnings), ([], []))
        cfg = covers.load_config()
        self.assertEqual(len(cfg["platform"]), 18)
        self.assertEqual({k: p["id"] for k, p in covers.readme_platforms().items()},
                         {"wide": "readme", "narrow": "readme-narrow"})  # 首页头图（展示卡）
        self.assertNotIn("generic", {k for p in cfg["platform"] for k in p})  # 通用比例只在 [ratios]
        self.assertTrue({"4x3", "3x4", "1x1"} <= set(cfg["ratios"]))

    def test_logo_config_has_no_covers(self):
        self.assertFalse((logo.CONFIG / "export-profiles.toml").exists())
        self.assertFalse(hasattr(logo, "load_profiles"))

    def test_valid_minimal(self):
        self.assertEqual(self.check(GOOD), ([], []))

    def test_errors(self):
        cases = {
            "id 重复": GOOD + GOOD[GOOD.index("[[platform]]"):],
            "未在 [ratios] 中定义": GOOD.replace('ratio = "3x1"', 'ratio = "5x1"'),
            "safe": GOOD.replace("safe = [0, 0, 1500, 500]", "safe = [0, 0, 1600, 500]"),
            "occlusions": GOOD.replace("[[0, 200, 400, 300]]", "[[1200, 200, 400, 300]]"),
            "width/height 须为正整数": GOOD.replace("width = 1500\nheight = 500\nsafe", "width = 0\nheight = 500\nsafe"),
            "id 须为小写字母": GOOD.replace('id = "x"', 'id = "X_1"'),
            "缺少 name": GOOD.replace('name = "X"\n', ""),
            "readme 只能是": GOOD.replace('ratio = "3x1"', 'ratio = "3x1"\nreadme = "tall"'),
            "尺寸须等于画幅": GOOD.replace('"3x1" = { width = 1500, height = 500 }',
                                     '"3x1" = { width = 3000, height = 1000 }').replace('ratio = "3x1"', 'ratio = "3x1"\nreadme = "wide"'),
            "只能登记一个平台": GOOD.replace('ratio = "3x1"', 'ratio = "3x1"\nreadme = "wide"')
                                + GOOD[GOOD.index("[[platform]]"):].replace('id = "x"', 'id = "y"').replace('ratio = "3x1"', 'ratio = "3x1"\nreadme = "wide"'),
        }
        for frag, text in cases.items():
            with self.subTest(frag):
                errors, _ = self.check(text)
                self.assertTrue(any(frag in e for e in errors), errors)

    def test_spec_basis_warnings(self):
        _, warnings = self.check(GOOD.replace('source = "https://example.com"', 'basis = "common"'))
        self.assertTrue(any("cover.x" in w and "verify_note" in w for w in warnings), warnings)

    def test_crop_ratio(self):
        self.assertEqual(covers.crop_ratio({"width": 1500, "height": 500}, {"width": 1500, "height": 500}), 0)
        wechat = covers.crop_ratio({"width": 900, "height": 383}, {"width": 1640, "height": 624})
        self.assertAlmostEqual(wechat, 0.106, places=2)  # 2.35:1 从 2.63:1 画布左右共裁约 11%


class FinishedSvgTest(unittest.TestCase):
    """成品 SVG 里的图片：类型按内容判断（扩展名写错的图片，有的软件会显示不出来），只带画面数据。"""
    PLATFORM = {"id": "x", "ratio": "3x1", "width": 1500, "height": 500}

    @unittest.skipUnless(logo.shutil.which("resvg") and logo.shutil.which("magick"), "需要 resvg 与 magick")
    def test_visibility_ignores_rounding_but_keeps_alpha_and_small_marks(self):
        platform = dict(self.PLATFORM, width=30, height=10)
        for background, color, visible in ((PRIMARY, "#008A7B", False), (PRIMARY, "#008B7B", True),
                                           ("none", "#000000", True)):
            with self.subTest(background=background, color=color):
                root = ET.fromstring(f'<svg xmlns="{logo.SVG_NS}" viewBox="0 0 30 10">'
                                     f'<rect width="30" height="10" fill="{background}"/>'
                                     f'<g id="logo"><rect width="1" height="1" fill="{color}"/></g></svg>')
                errors = covers.visibility_errors(root, "demo", platform, ["logo"], {}, read_only=True)
                self.assertEqual(not errors, visible, errors)

    @classmethod
    def setUpClass(cls):
        if logo.shutil.which("magick"):
            cls.JPEG = subprocess.check_output(["magick", "-size", "8x8", "xc:red", "jpg:-"])

    def embed(self, attrs: str, **files: bytes) -> str:
        with tempfile.TemporaryDirectory() as td:
            (Path(td) / "assets").mkdir()
            for name, data in files.items():
                (Path(td) / "assets" / f"001-{name}.png").write_bytes(data)
            root = ET.fromstring(f'<svg xmlns="{logo.SVG_NS}" xmlns:xlink="{logo.XLINK_NS}" '
                                 f'viewBox="0 0 1500 500"><image {attrs}/></svg>')
            before = ET.tostring(root)
            text, used = covers.finished_svg(Path(td), root, self.PLATFORM)
            self.assertEqual(ET.tostring(root), before)  # 同一画幅的平台共用这份设计稿，不能改动它
            self.assertEqual(used, {"001-a.png"})
            return text

    @unittest.skipUnless(logo.shutil.which("magick"), "需要 magick")
    def test_type_follows_content(self):
        import base64
        data = base64.b64encode(self.JPEG).decode()
        self.assertIn(f'xlink:href="data:image/jpeg;base64,{data}"', self.embed('href="assets/001-a.png"', a=self.JPEG))

    @unittest.skipUnless(logo.shutil.which("magick"), "需要 magick")
    def test_href_must_agree_and_is_written_once(self):
        for ref in ("assets/001-b.png", "#local"):
            for attrs in (f'xlink:href="{ref}" href="assets/001-a.png"', f'href="assets/001-a.png" xlink:href="{ref}"',
                          f'href="{ref}" xlink:href="assets/001-a.png"'):
                with self.subTest(attrs), self.assertRaisesRegex(logo.LogoError, "href 冲突"):
                    self.embed(attrs, a=self.JPEG, b=self.JPEG)
        for attrs in ('xlink:href="assets/001-a.png"', 'xlink:href="assets/001-a.png" href="assets/001-a.png"'):
            text = self.embed(attrs, a=self.JPEG)
            self.assertEqual(text.count("href="), 1)
            self.assertIn("data:image/jpeg", text)
            self.assertNotIn("assets/", text)

    def test_animation_check_distinguishes_selectors_and_strings(self):
        for css in (".animation:hover{fill:red}", "--label:'transition: blue'", 'font-family:"@keyframes"'):
            self.assertFalse(logo.animated_style(css), css)
        for css in ("--label:'transition: blue';animation:flash 2s", ".box{fill:red;transition:fill 1s}",
                    "@-webkit-keyframes flash {}", r"anim\61 tion:flash 1s"):
            self.assertTrue(logo.animated_style(css), css)

    def test_animated_images_are_not_embedded(self):
        for data in (b"\x89PNG\r\n\x1a\n\0\0\0\x08acTL" + b"\0" * 12,
                     b"RIFF\x0c\0\0\0WEBPANIM\0\0\0\0",
                     b"RIFF\x16\0\0\0WEBPVP8X\x0a\0\0\0\x02" + b"\0" * 9):
            with self.assertRaisesRegex(logo.LogoError, "单帧"):
                self.embed('href="assets/001-a.png"', a=data)

    @unittest.skipUnless(logo.shutil.which("magick"), "需要 magick")
    def test_static_image_requires_complete_pixels(self):
        png = subprocess.check_output(["magick", "-size", "8x8", "xc:red", "-set", "comment", "acTLANIM", "png:-"])
        self.assertIn(b"acTLANIM", png)
        self.assertIsNone(covers.check_static_image(png, "测试"))
        webp = subprocess.check_output(["magick", "-size", "8x8", "xc:red", "webp:-"])
        for data in (png[:33], png[:50], self.JPEG[:-2], webp[:-8]):
            with self.subTest(data=data[:8]), self.assertRaisesRegex(logo.LogoError, "无法完整解码"):
                covers.check_static_image(data, "测试")

    @unittest.skipUnless(logo.shutil.which("magick"), "需要 magick")
    def test_irregular_but_complete_images_are_accepted(self):
        """附带信息或写法不规范、画面完整的图片照常使用。会改变画面或渲染不出来的仍要拒绝。"""
        def chunk(name: bytes, body: bytes, crc: int | None = None) -> bytes:
            crc = zlib.crc32(name + body) if crc is None else crc
            return len(body).to_bytes(4, "big") + name + body + crc.to_bytes(4, "big")

        png = subprocess.check_output(["magick", "-size", "8x8", "xc:red", "-define", "png:color-type=2", "png:-"])
        head, rest = png[:33], png[33:]
        month_13, gamma = chunk(b"tIME", bytes((7, 234, 13, 1, 0, 0, 0))), chunk(b"gAMA", (45455).to_bytes(4, "big"))
        scan = self.JPEG.index(b"\xff\xda")
        spectral_end = scan + 5 + 2 * self.JPEG[scan + 4] + 1
        for name, data in {
            "时间": head + month_13 + rest, "重复的伽马": head + gamma * 2 + rest, "结束段校验": png[:-4] + b"\0" * 4,
            "JFIF 版本": self.JPEG.replace(b"JFIF\0\1", b"JFIF\0\2", 1),
            "扫描参数": self.JPEG[:spectral_end] + b"\0" + self.JPEG[spectral_end + 1:],
        }.items():
            with self.subTest(name):
                self.assertNotIn(data, (png, self.JPEG))
                self.assertIsNone(covers.check_static_image(data, name, registering=True))
        for name in (b"tRNS", b"PLTE"):  # 透明信息失效会改变画面。调色板校验错时渲染器画不出图
            with self.subTest(name), self.assertRaisesRegex(logo.LogoError, "无法完整解码.*" + name.decode()):
                covers.check_static_image(head + chunk(name, b"\0\xff\0\0\0\0", 1) + rest, "测试")
        # 预览直接读原件，原件解不开时不能因为去掉附带信息后能解就放行。
        webp = subprocess.check_output(["magick", "-size", "8x8", "xc:red", "webp:-"])
        body = b"EXIF\x04\0\0\0MM\0*" + webp[12:]
        with self.assertRaisesRegex(logo.LogoError, "无法完整解码"):
            covers.check_static_image(b"RIFF" + (4 + len(body)).to_bytes(4, "little") + b"WEBP" + body, "测试")

    @unittest.skipUnless(logo.shutil.which("magick"), "需要 magick")
    def test_photo_with_trailing_bytes_is_reported_once(self):
        """照片末尾有多余字节时，登记时请用户看图，之后的检查不反复提醒。拒绝时说明原因，不带本机路径。"""
        cmyk = subprocess.check_output(["magick", "-size", "8x8", "xc:yellow", "-colorspace", "CMYK", "jpg:-"])
        padded, both = (data[:-2] + b"\0" * 16 + data[-2:] for data in (self.JPEG, cmyk))
        self.assertIsNone(covers.check_static_image(padded, "照片.jpg"))
        self.assertEqual(covers.check_static_image(padded, "照片.jpg", registering=True), f"照片.jpg: {covers.EXTRA_BYTES}")
        self.assertRegex(covers.check_static_image(both, "照片.jpg", registering=True), "^照片.jpg: CMYK.*末尾有多余字节")
        with self.assertRaises(logo.LogoError) as caught:
            covers.check_static_image(self.JPEG[:-2], "照片.jpg")
        self.assertRegex(str(caught.exception), r"解码器提示：\w")
        self.assertNotRegex(str(caught.exception), "magick|/|`")

    def test_only_picture_data_is_kept(self):
        """拍摄方向、位置、色彩配置和文件末尾残留的内容都不带出去，画面数据逐字节不变。"""
        seg = lambda mark, body: bytes([0xFF, mark]) + (len(body) + 2).to_bytes(2, "big") + body  # noqa: E731
        jfif, adobe, table = seg(0xE0, b"JFIF\0"), seg(0xEE, b"Adobe"), seg(0xDB, b"\1" * 64)
        scan = seg(0xDA, b"\0" * 6) + b"\x12\xff\x00\x34\xff\xd0\x56"  # 画面数据里也会出现 FF
        self.assertEqual(covers.bare_image(
            b"\xff\xd8" + jfif + seg(0xE1, b"Exif\0\0GPS") + seg(0xE2, b"ICC_PROFILE\0") + adobe + seg(0xFE, b"note")
            + b"\xff" + table + scan + seg(0xC4, b"\2" * 20) + scan + b"\xff\xd9" + b"video with GPS", "jpg"),
            b"\xff\xd8" + jfif + adobe + b"\xff" + table + scan + seg(0xC4, b"\2" * 20) + scan + b"\xff\xd9")
        chunk = lambda name, body: len(body).to_bytes(4, "big") + name + body + b"crc."  # noqa: E731
        head, clear, body, end = chunk(b"IHDR", b"\0" * 13), chunk(b"tRNS", b"\0"), chunk(b"IDAT", b"abc"), chunk(b"IEND", b"")
        self.assertEqual(covers.bare_image(
            b"\x89PNG\r\n\x1a\n" + head + chunk(b"iCCP", b"p3") + chunk(b"eXIf", b"GPS") + clear + body
            + chunk(b"tEXt", b"note") + end + chunk(b"IDAT", b"uncropped"), "png"),
            b"\x89PNG\r\n\x1a\n" + head + clear + body + end)
        part = lambda name, body: name + len(body).to_bytes(4, "little") + body + b"\0" * (len(body) % 2)  # noqa: E731
        riff = lambda *parts: b"RIFF" + (4 + sum(map(len, parts))).to_bytes(4, "little") + b"WEBP" + b"".join(parts)  # noqa: E731
        self.assertEqual(covers.bare_image(
            riff(part(b"VP8X", b"\x3c" + b"\0" * 9), part(b"ICCP", b"p3."), part(b"ALPH", b"a"), part(b"VP8 ", b"abc"),
                 part(b"EXIF", b"GPS"), part(b"XMP ", b"note"), part(b"NOTE", b"note")) + part(b"VP8 ", b"uncropped"), "webp"),
            riff(part(b"VP8X", b"\x10" + b"\0" * 9), part(b"ALPH", b"a"), part(b"VP8 ", b"abc")))  # 透明标记保留

    def test_unknown_image_is_refused(self):
        with self.assertRaisesRegex(logo.LogoError, "认不出图片格式"):
            self.embed('href="assets/001-a.png"', a=b"not an image")


class CoverCliTest(unittest.TestCase):
    def setUp(self):
        self.ws = Workspace()
        self.addCleanup(self.ws.cleanup)

    def test_list(self):
        out = self.ws.logo("cover", "platforms").stdout
        self.assertEqual(sum(1 for ln in out.splitlines() if "2026-" in ln), 18)
        self.assertIn("wechat-mp", out)
        only = self.ws.logo("cover", "platforms", "--ratio", "3x1").stdout
        self.assertEqual({ln.split()[0] for ln in only.splitlines() if "2026-" in ln}, {"x", "weibo", "zhihu"})
        self.assertIn("未知画幅", self.ws.logo("cover", "platforms", "--ratio", "7x2", ok=False).stderr)

    def test_broken_config_blocks_system_commit(self):
        cfg = self.ws.root / "config" / "cover-platforms.toml"
        cfg.write_text(cfg.read_text(encoding="utf-8").replace('ratio = "16x9"', 'ratio = "16x10"', 1),
                       encoding="utf-8")
        r = self.ws.commit("system", "x")
        self.assertNotEqual(r.returncode, 0)
        self.assertTrue(any("16x10" in ln for ln in self.ws.blocked(r)))

    def test_staged_config_is_what_gets_checked(self):
        """系统提交检查暂存区里的配置：暂存了坏配置、只在工作区改好，仍要拦截；反之工作区的未完成改动不拦截。"""
        cfg = self.ws.root / "config" / "cover-platforms.toml"
        good = cfg.read_text(encoding="utf-8")
        bad = good.replace('ratio = "16x9"', 'ratio = "16x10"', 1)
        cfg.write_text(bad, encoding="utf-8")
        self.ws.git("system", "add", "config/cover-platforms.toml")
        cfg.write_text(good, encoding="utf-8")
        r = self.ws.commit("system", "x", add=False)
        self.assertNotEqual(r.returncode, 0)
        self.assertTrue(any("16x10" in ln for ln in self.ws.blocked(r)))
        self.ws.git("system", "reset", "-q")
        cfg.write_text(bad, encoding="utf-8")
        self.ws.write("README.md", self.ws.read("README.md") + "\n<!-- note -->\n")
        self.ws.git("system", "add", "README.md")
        r = self.ws.commit("system", "docs", add=False)
        self.assertEqual(r.returncode, 0, self.ws.blocked(r))

    def test_single_logo_module_when_run_as_script(self):
        code = ("import runpy, sys\n"
                "sys.path.insert(0, 'tools')  # 与直接运行脚本一致：脚本所在目录在搜索路径中\n"
                "sys.argv = ['logo', 'cover', 'platforms']\n"
                "try:\n    runpy.run_path('tools/logo.py', run_name='__main__')\n"
                "except SystemExit:\n    pass\n"
                "print('SAME' if sys.modules['covers'].logo is sys.modules['logo'] "
                "and sys.modules['logo'].__name__ == '__main__' else 'DIFFERENT')\n")
        r = subprocess.run([str(self.ws.root / ".venv" / "bin" / "python"), "-c", code], cwd=self.ws.root,
                           env=self.ws.env, capture_output=True, text=True)
        self.assertEqual(r.stdout.strip().splitlines()[-1], "SAME", r.stderr)


class CoverConfigFileTest(unittest.TestCase):
    def test_title_with_quotes_round_trips(self):
        cfg = {"cover": {"name": "spring", "title": '春季"上新"\\活动', "created": "2026-10-14", "release": "r1",
                         "platforms": ["x"]},
               "state": {"status": "draft", "live_on": [], "live_since": "", "updated": "2026-10-14"}}
        with tempfile.TemporaryDirectory() as td:
            covers.write_cover_cfg(Path(td), cfg)
            self.assertEqual(covers.cover_cfg(Path(td)), cfg)


class GeometryTest(unittest.TestCase):
    CANVAS = {"width": 1500, "height": 500}

    def test_crop_window(self):
        self.assertEqual(covers.crop_window({"width": 1500, "height": 500}, self.CANVAS), (0, 0, 1500, 500))
        x, y, w, h = covers.crop_window({"width": 980, "height": 300}, self.CANVAS)  # 微博更宽：上下裁
        self.assertEqual((x, w), (0, 1500))
        self.assertAlmostEqual(h, 1500 * 300 / 980)
        self.assertAlmostEqual(y, (500 - h) / 2)
        x, y, w, h = covers.crop_window({"width": 1000, "height": 500}, self.CANVAS)  # 更窄：左右裁
        self.assertEqual((x, y, w, h), (250, 0, 1000, 500))

    def test_map_box_and_common_safe(self):
        plat = {"width": 750, "height": 250, "safe": [75, 25, 600, 200]}
        win = covers.crop_window(plat, self.CANVAS)
        self.assertEqual(covers.map_box(plat["safe"], plat, win), (150, 50, 1200, 400))  # 放大 2 倍
        weibo = {"width": 980, "height": 300}
        cs = covers.common_safe([plat, weibo], self.CANVAS)
        wy = covers.crop_window(weibo, self.CANVAS)[1]
        self.assertEqual(cs, (150, 50, 1200, 400) if wy <= 50 else cs)
        self.assertIsNone(covers.common_safe([{"width": 100, "height": 100, "safe": [0, 0, 10, 10]},
                                              {"width": 100, "height": 100, "safe": [90, 90, 10, 10]}],
                                             {"width": 100, "height": 100}))

    def test_platform_names_are_drawn_last(self):
        """平台名较长时会伸进安全框，画在所有框线之后才不会被盖住。"""
        guides = covers.guides_xml([
            {"id": "a", "width": 1500, "height": 500, "safe": [100, 50, 1300, 400]},
            {"id": "b", "width": 980, "height": 300, "occlusions": [[0, 0, 100, 100]]}], self.CANVAS)
        tags = [el.tag for el in ET.fromstring(guides)]
        self.assertEqual(tags, ["rect"] * 5 + ["text"] * 2)  # 两个裁切窗口、安全区、遮挡区、共同安全区，再到平台名


@unittest.skipUnless(logo.shutil.which("resvg"), "需要 resvg")
class CoverWorkflowTest(unittest.TestCase):
    """立项、元数据、设计稿规则、Logo 指纹、素材登记、状态，均经由真实命令与提交钩子。"""

    @classmethod
    def setUpClass(cls):
        cls.ws = Workspace()
        ws, cls.p = cls.ws, cls.ws.new_project()
        ws.new_version()
        assert ws.commit("projects", "[demo] A-v001").returncode == 0
        ws.logo("decision", "demo", "finalize", "--title", "定稿")
        fill_doc(next((cls.p / "decisions").glob("*.md")))
        ws.logo("release", "demo", "--from", "A-v001")
        r = cls.p / "releases" / "r1"
        (r / "layouts" / "primary.svg").write_text(TRIANGLE.format(c=PRIMARY), encoding="utf-8")
        fill_doc(r / "release.md")
        with (r / "release.md").open("a", encoding="utf-8") as f:
            f.write("\n依据：decisions/001-finalize.md\n")
        fill_doc(r / "guide.md")
        ws.logo("index")
        assert ws.commit("projects", "[demo] r1").returncode == 0
        ws.logo("cover", "new", "demo", "spring", "--platforms", "youtube,x,weibo,xiaohongshu", "--title", "春季活动")
        cls.c = cls.p / "covers" / "001-spring"
        fill_doc(cls.c / "cover.md")
        ws.logo("index")
        r = ws.commit("projects", "[demo] cover 001")
        assert r.returncode == 0, ws.blocked(r)

    @classmethod
    def tearDownClass(cls):
        cls.ws.cleanup()

    def tearDown(self):  # 每个用例结束后撤销未提交的改动
        self.ws.git("projects", "reset", "-q", "--hard")
        self.ws.git("projects", "clean", "-qfd")

    def svg(self, key: str = "3x1") -> Path:
        return self.c / f"{key}.svg"

    def blocked(self, *frags: str):
        r = self.ws.commit("projects", "x")
        self.assertNotEqual(r.returncode, 0, "应被拦截")
        text = "\n".join(self.ws.blocked(r))
        for f in frags:
            self.assertIn(f, text)

    def test_new_derives_ratios_and_starters(self):
        self.assertEqual(sorted(f.name for f in self.c.glob("*.svg")), ["16x9.svg", "3x1.svg", "3x4.svg"])
        cfg = covers.cover_cfg(self.c)
        self.assertEqual((cfg["cover"]["release"], cfg["state"]["status"]), ("r1", "draft"))
        text = self.svg().read_text(encoding="utf-8")
        for part in ('id="background"', 'id="logo"', 'data-release="r1"', 'data-mode="reversed"', 'id="content"',
                     'id="guides"', 'id="common-safe"'):
            self.assertIn(part, text)
        self.assertIn("weibo", text)  # 参考线标注了同画幅的各平台

    def test_unfilled_brief_blocked_on_new_cover(self):
        self.ws.logo("cover", "new", "demo", "summer", "--platforms", "og")
        self.ws.logo("index")
        self.blocked("002-summer/cover.md", "模板占位")

    def test_logo_tamper_blocked_but_move_allowed(self):
        import re as _re
        text = self.svg().read_text(encoding="utf-8")
        moved = _re.sub(r'(id="logo"[^>]*transform=")[^"]*"', r'\1translate(500 120) scale(0.5)"', text, count=1)
        self.assertNotEqual(moved, text)
        self.svg().write_text(moved, encoding="utf-8")
        self.assertEqual(self.ws.commit("projects", "[demo] move logo").returncode, 0)  # 移动、缩放允许
        self.addCleanup(self.ws.git, "projects", "reset", "-q", "--hard", "HEAD~1")
        self.svg().write_text(moved.replace('d="M10 90 50 10 90 90Z"', 'd="M10 90 50 20 90 90Z"'), encoding="utf-8")
        self.blocked("Logo 与 r1/primary.svg", "不能改动内部")

    def test_logo_frame_is_protected(self):
        """Logo 分组内部不变还不够：分组本身、外层分组与封面样式都不能改变 Logo 的外观。"""
        good = self.svg().read_text(encoding="utf-8")
        a0, a1 = covers.group_span(good, "logo")
        content = '<g id="content">'
        cases = {
            "不能带 opacity": good.replace('<g id="logo"', '<g id="logo" opacity="0"', 1),
            "transform 只能是": re.sub(r'(<g id="logo"[^>]*transform="[^"]*)"', r'\1 rotate(30)"', good, count=1),
            "外层 <g> 带有 opacity": good[:a0] + '<g opacity="0">' + good[a0:a1] + "</g>" + good[a1:],
            "只能用类选择器": good.replace(content, "<style>#logo path{fill:#FF0000}</style>" + content, 1),
            "收到 '#logo path'": good.replace(content, '<g id="logo-x" data-release="r1"><style>#logo path{fill:#FF0000}'
                                                    "</style></g>" + content, 1),  # 别名分组躲不过样式检查
        }
        for msg, text in cases.items():
            with self.subTest(msg=msg):
                self.assertNotEqual(text, good)
                self.svg().write_text(text, encoding="utf-8")
                self.blocked(msg)
                self.ws.git("projects", "reset", "-q", "--hard")
        allowed = good[:a0] + '<g id="row">' + good[a0:a1] + "</g>" + good[a1:]  # 不带效果的分组、类样式可以
        self.svg().write_text(allowed.replace(content, "<style>.title{fill:#FFFFFF}</style>" + content, 1), encoding="utf-8")
        self.assertFalse([ln for ln in self.ws.logo("check").stdout.splitlines() if "3x1.svg" in ln and "✗" in ln])

    def test_cover_files_checked_in_index(self):
        """目标平台需要的画幅稿须在暂存区；整个未暂存的封面不在提交中，不拦截别的提交。"""
        ws = self.ws
        ws.logo("cover", "new", "demo", "summer", "--platforms", "x", "--title", "夏")
        c = self.p / "covers" / "002-summer"
        fill_doc(c / "cover.md")
        ws.logo("index")
        ws.git("projects", "add", "-A")
        ws.git("projects", "reset", "-q", str(c / "3x1.svg"))
        self.assertIn("002-summer: 缺少画幅稿 3x1.svg（目标平台需要）（未暂存）", "\n".join(ws.blocked(ws.commit("projects", "x", add=False))))
        ws.git("projects", "reset", "-q")
        notes = self.c / "cover.md"
        notes.write_text(notes.read_text(encoding="utf-8") + "\n- 2026-10-27 用户：可以\n", encoding="utf-8")
        ws.git("projects", "add", str(notes))
        r = ws.commit("projects", "[demo] cover review", add=False)
        self.assertEqual(r.returncode, 0, ws.blocked(r))
        ws.git("projects", "reset", "-q", "--soft", "HEAD~1")  # 撤销这次提交，保持类级工作区不变

    def test_text_rules(self):
        text = self.svg().read_text(encoding="utf-8")
        self.svg().write_text(text.replace('<g id="content">', '<g id="content"><text>标题</text>'), encoding="utf-8")
        self.blocked("文字须转曲")
        self.svg().write_text(text, encoding="utf-8")
        self.assertIn("<text", text)  # 参考线层里的标注文字允许
        self.svg().write_text(text.replace('viewBox="0 0 1500 500"', 'viewBox="0 0 1500 600"', 1), encoding="utf-8")
        self.blocked("viewBox 须为 0 0 1500 500")

    def test_static_cover_rules(self):
        original = self.svg().read_text()
        for part in ('<animate attributeName="fill" dur="1s"/>', '<set attributeName="x" to="1"/>',
                     '<style>.box{animation:flash 2s}</style>', '<style>@keyframes flash {}</style>',
                     '<rect style="-webkit-animation-name:flash"/>', '<g style="transition/**/:fill 2s"/>',
                     r'<g style="anim\61 tion:flash 2s"/>'):
            self.svg().write_text(original.replace('<g id="content">', '<g id="content">' + part))
            errors = []
            covers.check_cover_svg(self.svg(), covers.load_config()["ratios"]["3x1"], set(), errors, False)
            self.assertIn("静态封面不能含动画", str(errors), part)
        self.blocked("静态封面不能含动画")

    def test_invalid_viewbox_cannot_be_used_as_a_cover_source(self):
        primary = self.p / "releases/r1/layouts/primary.svg"
        original = primary.read_bytes()
        primary.write_bytes(original.replace(b"0 0 100 100", b"0 0 0 100"))
        before = {f.name: f.read_bytes() for f in self.c.glob("*.svg")}
        for args in (("new", "demo", "bad", "--platforms", "readme"),
                     ("new", "demo", "bad", "--platforms", "og"), ("sync-logo", "demo", "001")):
            result = self.ws.logo("cover", *args, ok=False)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("viewBox", result.stderr)
            self.assertNotIn("Traceback", result.stderr)
        self.assertFalse((self.p / "covers/002-bad").exists())
        self.assertEqual({f.name: f.read_bytes() for f in self.c.glob("*.svg")}, before)
        primary.write_bytes(original)
        text = self.svg().read_text()
        self.svg().write_text(text.replace('viewBox="0 0 1500 500"', 'viewBox="0 0 wide 500"', 1))
        self.blocked("viewBox")

    def test_assets_registration(self):
        text = self.svg().read_text(encoding="utf-8")
        img = self.ws.tmp / "photo.png"
        subprocess.run(["resvg", "-w", "8", str(self.svg()), str(img)], check=True)
        with_img = text.replace('<g id="content">', '<image href="assets/001-photo.png" width="10" height="10"/>'
                                                    '<g id="content">')
        self.svg().write_text(with_img, encoding="utf-8")
        self.blocked("位图 assets/001-photo.png 未登记")
        self.ws.logo("cover", "asset", "demo", "001", str(img), "--name", "photo", "--source", "自摄", "--license", "自有版权")
        fill_doc(self.c / "assets" / "001-photo.md")
        r = self.ws.commit("projects", "[demo] cover asset")
        self.assertEqual(r.returncode, 0, self.ws.blocked(r))
        (self.c / "assets" / "001-photo.png").write_bytes(img.read_bytes() + b"\0")
        self.blocked("已冻结的文件被修改")  # 登记后不可替换
        self.ws.git("projects", "reset", "-q", "--hard", "HEAD~1")  # 撤销本用例的提交，不影响其他用例

    def test_unreferenced_asset_needs_both_files_in_the_checked_tree(self):
        ws = self.ws
        src = ws.tmp / "photo.png"
        subprocess.run(["resvg", "-w", "8", str(self.svg()), str(src)], check=True)
        ws.logo("cover", "asset", "demo", "001", str(src), "--name", "photo", "--source", "测试", "--license", "自有")
        img = self.c / "assets/001-photo.png"
        md = img.with_suffix(".md")
        fill_doc(md)
        check = ("check", "--scope", "projects", "--staged")
        for only, missing in ((md, img), (img, md)):
            with self.subTest(only=only.name):
                ws.git("projects", "reset", "-q")
                ws.git("projects", "add", str(only))
                self.assertIn(only.name, ws.logo(*check, ok=False).stdout)
                blocked = ws.commit("projects", "incomplete", add=False)
                self.assertNotEqual(blocked.returncode, 0)
                self.assertIn(only.name, "\n".join(ws.blocked(blocked)))
                data = missing.read_bytes()
                missing.unlink()
                self.assertIn(only.name, ws.logo("check", ok=False).stdout)
                missing.write_bytes(data)
        ws.git("projects", "add", str(md), str(img))
        original = md.read_text()
        md.write_text(original.replace(img.name, "001-other.png"))
        ws.logo(*check)  # 工作区改动不影响拟提交的完整登记
        self.assertIn("文件名", ws.logo("check", ok=False).stdout)
        md.write_text(original.replace("**文件**：", "**文件** ：").replace(img.name, "001-other.png"))
        ws.git("projects", "add", str(md))
        self.assertIn("文件名", ws.logo(*check, ok=False).stdout)
        md.write_text(original + "\n- **文件**：旧稿说明\n")
        ws.git("projects", "add", str(md))
        ws.logo(*check)

    def test_selected_dark_card_must_keep_a_visible_logo(self):
        ws = self.ws
        repo = ws.projects / "repository.toml"
        existing = repo.read_text() if repo.exists() else '[repository]\nkind = "workspace"\n'
        repo.write_text(existing + '\n[readme]\ntitle = "演示仓库"\n')
        ws.logo("cover", "new", "demo", "home", "--platforms", "readme,readme-narrow",
                "--background", "secondary", "--dark-background", "ink")
        ws.logo("cover", "status", "demo", "002", "live")
        ws.logo("cover", "select", "demo", "002", "--readme", "--decision", "001")
        ws.logo("latest", "demo")
        cache = ws.root / ".cache/structure-cache.json"
        cache.unlink(missing_ok=True)
        ws.logo("index", "--preview")
        self.assertFalse(cache.exists())  # 冷缓存也要只读
        before = {f.name: f.read_bytes() for f in (self.p / "latest").iterdir()}
        dark = self.p / "covers/002-home/readme-narrow.dark.svg"
        orig = dark.read_text()
        i, j = covers.group_span(orig, "logo")
        for text, expected in (
                (orig[:i] + "<symbol>" + orig[i:j] + "</symbol>" + orig[j:], "<symbol>"),
                (orig.replace("#111111", PRIMARY), "没有可见像素"),  # 同色三角形的抗锯齿边沿有一级色差
                (orig[:j] + '<rect width="720" height="608" fill="#111111"/>' + orig[j:], "没有可见像素")):
            dark.write_text(text)
            for args in (("latest", "demo"), ("index", "--preview")):
                with self.subTest(args=args, expected=expected):
                    result = ws.logo(*args, ok=False)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn(dark.name, result.stderr)
                    self.assertIn(expected, result.stderr)
                    self.assertEqual(before, {f.name: f.read_bytes() for f in (self.p / "latest").iterdir()})
                    self.assertFalse(cache.exists())

    @unittest.skipUnless(logo.shutil.which("magick"), "需要 magick")
    def test_asset_registration_keeps_both_halves(self):
        from concurrent.futures import ThreadPoolExecutor
        originals = []
        for color in ("red", "blue"):
            src = self.ws.tmp / (color + ".png")
            subprocess.run(["magick", "-size", "8x8", f"xc:{color}", str(src)], check=True)
            originals.append(src)

        def register(src, ok=True):
            return self.ws.logo("cover", "asset", "demo", "001", str(src), "--name", "same",
                                "--source", "测试", "--license", "测试", ok=ok)

        with ThreadPoolExecutor(max_workers=2) as workers:
            list(workers.map(register, originals))
        folder = self.c / "assets"
        self.assertEqual({x.read_bytes() for x in folder.glob("*.png")}, {x.read_bytes() for x in originals})
        for ext in ("md", "png"):
            missing = folder / f"002-same.{ext}"
            data = missing.read_bytes()
            missing.unlink()
            before = {f.name: f.read_bytes() for f in folder.iterdir()}
            self.assertIn("恢复", register(originals[0], ok=False).stderr)
            self.assertEqual({f.name: f.read_bytes() for f in folder.iterdir()}, before)
            missing.write_bytes(data)

    def test_mark_and_references_must_survive_guide_removal(self):
        source = self.svg()
        text = self.svg().read_text()
        i, j = covers.group_span(text, "guides")
        text = text[:i] + text[j:]
        i, j = covers.group_span(text, "logo")
        source.write_text(text[:i] + '<g id="guides">' + text[i:j] + '</g>' + text[j:])
        self.blocked('须有且只有一个 <g id="logo">')
        for ref in ('<use href="#shape"/>', '<rect fill="url(#shape)"/>', '<style>.accent{mask:url(#shape)}</style>'):
            extra = '<g id="guides"><defs><path id="shape"/></defs></g>' + ref
            source.write_text(text.replace('<g id="content">', '<g id="content">' + extra))
            self.assertIn("#shape", self.ws.logo("cover", "export", "demo", "001", "x", ok=False).stderr)
        source.write_text(text.replace('<g id="content">', '<g id="content"><use href="#shape"/><path id="shape"/>'))
        self.ws.logo("cover", "export", "demo", "001", "x", "--format", "svg")

    def test_ratio_files(self):
        self.svg("3x4").unlink()
        self.blocked("缺少画幅稿 3x4.svg")
        self.ws.git("projects", "reset", "-q", "--hard")  # blocked() 已暂存删除，需回到 HEAD
        self.ws.logo("cover", "retarget", "demo", "001", "--platforms", "youtube,x,weibo,xiaohongshu,douyin")
        self.ws.logo("cover", "retarget", "demo", "001", "--platforms", "youtube,x,weibo,xiaohongshu")
        self.assertIn("不需要画幅 9x16", self.ws.logo("check").stdout)  # 合规的预备画幅只提醒

    def test_every_design_file_is_checked(self):
        bad = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1080 1080"><script>alert(1)</script>'
               '<image href="https://example.com/x.png"/></svg>\n')
        (self.c / "1x1.svg").write_text(bad, encoding="utf-8")  # 目标平台用不到的画幅也不能夹带脚本与外链
        self.blocked("1x1.svg: 禁止 <script>", "1x1.svg: 位图 https://example.com/x.png 未登记", "1x1.svg: 须有且只有一个")
        self.ws.git("projects", "reset", "-q", "--hard")
        (self.c / "5x5.svg").write_text(self.svg().read_text(encoding="utf-8"), encoding="utf-8")
        self.blocked("5x5 不是已登记的画幅")

    def test_retarget(self):
        ws = self.ws
        before = {k: self.svg(k).read_text(encoding="utf-8") for k in ("16x9", "3x1", "3x4")}
        md_before = (self.c / "cover.md").read_text(encoding="utf-8")
        self.assertIn("未登记的平台：nope", ws.logo("cover", "retarget", "demo", "001", "--platforms", "x,nope",
                                                ok=False).stderr)
        g0, g1 = covers.group_span(before["3x4"], "guides")
        self.svg("3x4").write_text(before["3x4"][:g0] + before["3x4"][g1:], encoding="utf-8")  # 参考线层被删掉
        out = ws.logo("cover", "retarget", "demo", "001", "--platforms",
                      "youtube,x,zhihu,xiaohongshu,wechat-channels,og").stdout
        self.assertIn("1.91x1.svg：新起稿", out)
        self.assertEqual(covers.cover_cfg(self.c)["cover"]["platforms"],
                         ["youtube", "x", "zhihu", "xiaohongshu", "wechat-channels", "og"])
        after = self.svg().read_text(encoding="utf-8")
        a0, a1 = covers.group_span(before["3x1"], "guides")
        b0, b1 = covers.group_span(after, "guides")
        self.assertEqual((before["3x1"][:a0], before["3x1"][a1:]), (after[:b0], after[b1:]))  # 只有参考线变化
        self.assertIn("zhihu", after[b0:b1])
        self.assertNotIn("weibo", after[b0:b1])
        portrait = self.svg("3x4").read_text(encoding="utf-8")
        c0, c1 = covers.group_span(portrait, "guides")  # 被删掉的参考线层补回
        self.assertIn("wechat-channels", portrait[c0:c1])
        self.assertEqual(self.svg("16x9").read_text(encoding="utf-8"), before["16x9"])  # 平台组合没变的画幅不动
        md = (self.c / "cover.md").read_text(encoding="utf-8")
        self.assertTrue(md.startswith(md_before.rstrip("\n")))
        self.assertIn("目标平台调整：youtube, x, weibo, xiaohongshu → youtube, x, zhihu", md)
        ws.logo("index")
        r = ws.commit("projects", "[demo] cover retarget")
        self.assertEqual(r.returncode, 0, ws.blocked(r))
        self.addCleanup(ws.git, "projects", "reset", "-q", "--hard", "HEAD~1")
        ws.logo("cover", "status", "demo", "001", "live", "--on", "zhihu")
        self.assertIn("zhihu 正在上线，不能移除", ws.logo("cover", "retarget", "demo", "001", "--platforms", "x",
                                                     ok=False).stderr)
        out = ws.logo("cover", "retarget", "demo", "001", "--platforms", "zhihu").stdout
        self.assertIn("不再需要的画幅稿已保留", out)
        self.assertTrue(self.svg("16x9").exists())

    def test_status_and_list(self):
        self.assertIn("不是该封面的目标平台", self.ws.logo("cover", "status", "demo", "001", "live", "--on", "douyin",
                                                ok=False).stderr)
        self.ws.logo("cover", "status", "demo", "001", "live", "--on", "x,youtube")
        st = covers.cover_cfg(self.c)["state"]
        self.assertEqual((st["status"], st["live_on"]), ("live", ["x", "youtube"]))
        self.assertTrue(st["live_since"])
        self.assertIn("x, youtube", self.ws.logo("cover", "list", "demo").stdout)
        self.assertEqual(self.ws.commit("projects", "[demo] cover live").returncode, 0)
        self.addCleanup(self.ws.git, "projects", "reset", "-q", "--hard", "HEAD~1")
        self.ws.logo("cover", "status", "demo", "001", "archived")
        self.assertEqual(covers.cover_cfg(self.c)["state"]["live_on"], [])
        self.assertIn("--on 只用于 live", self.ws.logo("cover", "status", "demo", "001", "draft", "--on", "x",
                                                     ok=False).stderr)

    def test_cover_fonts_counted(self):
        text = self.svg().read_text(encoding="utf-8")
        self.svg().write_text(text.replace('<g id="content">', '<g id="content"><!-- outline: font=inter size=10 '
                                           'text="A" bbox=0,0,1,1 advance=1 -->'), encoding="utf-8")
        self.blocked("SVG 中用字体 inter 转曲", "001-spring/3x1.svg")

    def test_gitignore_allowlist(self):
        for rel in ("covers/001-spring/notes.txt", "covers/001-spring/assets/raw.psd", "covers/scratch.svg",
                    "covers/001-spring/export/x.png"):
            self.ws.write(f"projects/demo/{rel}", "x")
        self.assertEqual(self.ws.git("projects", "add", "-A", "--dry-run").stdout.strip(), "")


PHOTO = "#E76F51"


@unittest.skipUnless(logo.shutil.which("resvg") and logo.shutil.which("magick"), "需要 resvg 与 magick")
class FamilyArtworkTest(SeriesBase):
    def test_each_mark_survives_guide_removal(self):
        self.released_family()
        self.ws.logo("cover", "new", "series:pets", "fam", "--platforms", "x", "--members", "food,brand")
        svg = self.ws.projects / "_series/pets/covers/001-fam/3x1.svg"
        text = svg.read_text()
        i, j = covers.group_span(text, "guides")
        text = text[:i] + text[j:]
        i, j = covers.group_span(text, "logo-food")
        svg.write_text(text[:i] + '<g id="guides">' + text[i:j] + '</g>' + text[j:])
        result = self.ws.logo("cover", "export", "series:pets", "001", ok=False)
        self.assertIn('成员 food 的 Logo 分组 <g id="logo-food"> 应有 1 个，实有 0 个', result.stderr)
        svg.write_text(re.sub(r'(<g id="logo-food"[^>]*transform=")[^"]*', r'\1translate(-9000 0)', text))
        result = self.ws.logo("cover", "export", "series:pets", "001", ok=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('id="logo-food"> 在 x 成品中没有可见像素', result.stderr)
        self.assertNotIn('id="logo-brand"', result.stderr)


@unittest.skipUnless(logo.shutil.which("resvg") and logo.shutil.which("magick"), "需要 resvg 与 magick")
class CoverOutputTest(unittest.TestCase):
    """第 2 步：预览与导出（去参考线、按平台裁切、照片渲染、结果可重复）。"""

    @classmethod
    def setUpClass(cls):
        cls.ws = Workspace()
        ws, cls.p = cls.ws, cls.ws.new_project()
        ws.new_version()
        assert ws.commit("projects", "[demo] A-v001").returncode == 0
        ws.logo("release", "demo", "--from", "A-v001")
        (cls.p / "releases" / "r1" / "layouts" / "primary.svg").write_text(TRIANGLE.format(c=PRIMARY), encoding="utf-8")
        ws.logo("cover", "new", "demo", "spring", "--platforms", "x,weibo,xiaohongshu")
        cls.c = cls.p / "covers" / "001-spring"
        photo = ws.tmp / "photo.png"
        subprocess.run(["magick", "-size", "200x100", f"xc:{PHOTO}", str(photo)], check=True)
        ws.logo("cover", "asset", "demo", "001", str(photo), "--name", "photo", "--source", "测试", "--license", "自有版权")
        svg = cls.c / "3x1.svg"
        svg.write_text(svg.read_text(encoding="utf-8").replace(
            '<g id="content">', '<image href="assets/001-photo.png" x="700" y="60" width="700" height="380" '
                                'preserveAspectRatio="none"/><g id="content">'), encoding="utf-8")
        cls.dist = cls.p / "dist" / "covers" / "001-spring"
        cls.out = ws.logo("cover", "export", "demo", "001")

    @classmethod
    def tearDownClass(cls):
        cls.ws.cleanup()

    @staticmethod
    def px(png: Path, x: int, y: int) -> str:
        return subprocess.run(["magick", str(png), "-format", f"%[hex:p{{{x},{y}}}]", "info:"],
                              capture_output=True, text=True, check=True).stdout.strip().upper()[:6]

    @staticmethod
    def size(png: Path) -> str:
        return subprocess.run(["magick", "identify", "-format", "%wx%h", str(png)],
                              capture_output=True, text=True, check=True).stdout

    def manifest(self) -> dict:
        import json
        return json.loads((self.dist / "manifest.json").read_text(encoding="utf-8"))

    def test_files_and_sizes(self):
        expected = {"x-1500x500.png", "weibo-980x300.png", "xiaohongshu-1080x1440.png"}
        self.assertEqual(set(self.manifest()["files"]), expected | {"x.svg", "weibo.svg", "xiaohongshu.svg"})
        for name in expected:
            png = self.dist / name
            w, h = (int(v) for v in self.size(png).split("x"))
            self.assertEqual(f"{w}x{h}", name.rsplit("-", 1)[1][:-4])
            for x, y in ((1, h // 2), (w - 2, h // 2), (w // 2, 1), (w // 2, h - 2)):  # 铺满裁切：四边都是不透明底色，没有留边
                hexa = subprocess.run(["magick", str(png), "-format", f"%[hex:p{{{x},{y}}}]", "info:"],
                                      capture_output=True, text=True, check=True).stdout.strip().upper()
                self.assertEqual(hexa[:6], PRIMARY[1:], (name, x, y))
                self.assertTrue(len(hexa) == 6 or hexa.endswith("FF"), (name, x, y, hexa))

    def test_guides_removed_and_photo_rendered(self):
        x = self.dist / "x-1500x500.png"
        self.assertEqual(self.px(x, 750, 21), PRIMARY[1:])   # 共同安全区参考线所在位置：只剩底色
        self.assertEqual(self.px(x, 1495, 15), PRIMARY[1:])  # 平台标注文字所在位置：只剩底色
        self.assertEqual(self.px(x, 1050, 250), PHOTO[1:])   # 已登记的照片被渲染进成品

    def test_required_mark_contributes_to_each_finished_platform(self):
        src = self.c / "3x1.svg"
        text = src.read_text()
        self.addCleanup(src.write_text, text)
        i, j = covers.group_span(text, "logo")
        saved = {f.name: f.read_bytes() for f in self.dist.iterdir()}
        for wrapper in ("defs", "symbol"):
            src.write_text(text[:i] + f"<{wrapper}>" + text[i:j] + f"</{wrapper}>" + text[j:])
            result = self.ws.logo("cover", "export", "demo", "001", "x", ok=False)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(f"<{wrapper}>", result.stderr)

        def placed(transform):
            return re.sub(r'(<g id="logo"[^>]*transform=")[^"]*', rf'\1{transform}', text)

        # 一张图上有照片和底色也不够。标志被照片完全遮住，或落在微博裁切区时，须阻止整批替换。
        for transform, platform in (("translate(900 100)", "x"), ("translate(500 0) scale(0.15)", "weibo")):
            src.write_text(placed(transform))
            for action in ("preview", "export"):
                result = self.ws.logo("cover", action, "demo", "001", ok=False)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(f"在 {platform} 成品中没有可见像素", result.stderr)
                if platform == "weibo":
                    self.assertNotIn("在 x 成品中没有可见像素", result.stderr)
        self.assertEqual(saved, {f.name: f.read_bytes() for f in self.dist.iterdir()})
        src.write_text(placed("translate(500 0) scale(0.55)"))  # 局部裁切继续提醒，不能误挡
        self.assertIn("weibo 上会被裁掉", self.ws.logo("cover", "preview", "demo", "001", "weibo").stdout)

    def test_finished_svg_stands_alone(self):
        """成品 SVG 拿到别处也能用：没有参考线和外部图片，画面与 PNG 逐像素一致。"""
        import base64
        photo = base64.b64encode(covers.bare_image((self.c / "assets" / "001-photo.png").read_bytes(), "png")).decode()
        canvas = {"x": "0 0 1500 500", "weibo": "0 0 980 300", "xiaohongshu": "0 0 1200 1600"}
        for png in ("x-1500x500.png", "weibo-980x300.png", "xiaohongshu-1080x1440.png"):
            name = png.split("-")[0]
            with self.subTest(name):
                text = (self.dist / f"{name}.svg").read_text(encoding="utf-8")
                root = ET.fromstring(text)
                self.assertEqual(root.attrib, {"viewBox": canvas[name]})
                self.assertNotIn('"guides"', text)
                self.assertNotIn("assets/", text)
                self.assertEqual(text.count(photo), 0 if name == "xiaohongshu" else 1)  # 照片只在 3:1 设计稿里
                w, h = (int(v) for v in self.size(self.dist / png).split("x"))
                with tempfile.TemporaryDirectory() as td:  # 换个目录打开，旁边没有 assets/
                    shown = logo.render_text(text, Path(td) / "shown.png", width=w, height=h)
                    self.assertEqual(shown.read_bytes(), (self.dist / png).read_bytes())
        layers = {el.get("id") for el in ET.parse(self.dist / "x.svg").getroot()}
        self.assertTrue({"background", "logo", "content"} <= layers, layers)  # 不裁切时图层都在最外层
        self.assertIn("SVG 里带有整张图片 001-photo.png，发给别人前请核对素材说明里的授权", self.out.stdout)

    def test_double_href_preview_and_export(self):
        src = self.c / "3x1.svg"
        original = src.read_text()
        ref = 'href="assets/001-photo.png"'
        self.addCleanup(self.ws.logo, "cover", "export", "demo", "001", "x")
        self.addCleanup(src.write_text, original)
        src.write_text(original.replace(ref, 'href="#local" xlink:' + ref))
        for action in ("preview", "export"):
            r = self.ws.logo("cover", action, "demo", "001", "x", ok=False)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("href 冲突", r.stderr)
        src.write_text(original.replace(ref, "xlink:" + ref + " " + ref))
        self.ws.logo("cover", "preview", "demo", "001", "x")
        preview = self.ws.root / ".cache/demo/covers/001-spring"
        self.assertEqual(self.px(preview / "x-thumb.png", 252, 60), PHOTO[1:])
        out = self.ws.logo("cover", "export", "demo", "001", "x", "x").stdout
        self.assertEqual(out.count("x.svg"), 1)
        text = (self.dist / "x.svg").read_text()
        self.assertNotIn("assets/", text)
        self.assertEqual(text.count("data:image/"), 1)
        shown = logo.render_text(text, self.ws.tmp / "shown.png", width=1500, height=500)
        self.assertEqual(shown.read_bytes(), (self.dist / "x-1500x500.png").read_bytes())
        self.assertEqual(self.px(shown, 1050, 250), PHOTO[1:])

    def test_animated_asset_and_cmyk(self):
        animated, cmyk = self.ws.tmp / "motion.webp", self.ws.tmp / "four.jpg"
        subprocess.run(["magick", "-size", "16x16", "xc:red", "xc:blue", str(animated)], check=True)
        subprocess.run(["magick", "-size", "16x16", "xc:yellow", "-colorspace", "CMYK", str(cmyk)], check=True)
        args = ("--name", "other", "--source", "测试", "--license", "自有版权")
        original = animated.read_bytes()
        r = self.ws.logo("cover", "asset", "demo", "001", str(animated), *args, ok=False)
        self.assertIn("单帧", r.stderr)
        self.assertEqual(animated.read_bytes(), original)
        self.assertFalse(list((self.c / "assets").glob("002-*")))
        r = self.ws.logo("cover", "asset", "demo", "001", str(cmyk), *args)
        self.assertIn("CMYK", r.stdout)
        self.assertIn("RGB", r.stdout)
        for f in (self.c / "assets").glob("002-*"):
            self.addCleanup(f.unlink)

    def test_damaged_photo_stops_registration_preview_and_export(self):
        import hashlib
        photo = self.c / "assets/001-photo.png"
        damaged = self.ws.tmp / "damaged.png"
        damaged.write_bytes(photo.read_bytes()[:33])
        r = self.ws.logo("cover", "asset", "demo", "001", str(damaged), "--name", "broken",
                         "--source", "测试", "--license", "测试", ok=False)
        self.assertIn("damaged.png: 图片无法完整解码", r.stderr)
        self.assertFalse(list(photo.parent.glob("002-*")))
        # 模拟旧版登记的截断原件，登记摘要正确。未引用时保留，引用后必须报出文件名。
        old = photo.with_name("002-broken.png")
        old.write_bytes(photo.read_bytes()[:50])
        record = old.with_suffix(".md")
        record.write_text("**sha256**: " + hashlib.sha256(old.read_bytes()).hexdigest())
        self.addCleanup(old.unlink)
        self.addCleanup(record.unlink)
        self.ws.logo("cover", "export", "demo", "001", "x")
        source = self.c / "3x1.svg"
        self.addCleanup(source.write_bytes, source.read_bytes())
        source.write_text(source.read_text().replace(photo.name, old.name))
        before = {f.name: f.read_bytes() for f in self.dist.iterdir()}
        for action in ("preview", "export"):
            result = self.ws.logo("cover", action, "demo", "001", "x", ok=False)
            self.assertIn("002-broken.png: 图片无法完整解码", result.stderr)
        self.assertEqual({f.name: f.read_bytes() for f in self.dist.iterdir()}, before)

    def test_export_uses_checked_inputs_and_rolls_back_external_saves(self):
        before = {f.name: f.read_bytes() for f in self.dist.iterdir()}
        self.ws.py("""
import covers, indexing
from unittest.mock import patch
c = logo.PROJECTS / 'demo/covers/001-spring'
source, photo = c / '3x1.svg', c / 'assets/001-photo.png'
dist = logo.PROJECTS / 'demo/dist/covers/001-spring'
before = {f.name: f.read_bytes() for f in dist.iterdir()}
def interrupt(module, name, path):
    original = getattr(module, name)
    data = path.read_bytes()
    def save(*args, **kwargs):
        result = original(*args, **kwargs)
        path.write_bytes(data + b' ')
        return result
    with patch.object(module, name, side_effect=save) as injected:
        try:
            logo.main(['cover', 'export', 'demo', '001', 'x'])
        except SystemExit as e:
            assert e.code == 1 and injected.called
        else:
            raise AssertionError('输入已改变，不能报告成功')
        finally:
            path.write_bytes(data)
    assert before == {f.name: f.read_bytes() for f in dist.iterdir()}
interrupt(covers, 'cover_warnings', source)
interrupt(covers, 'render_platform', photo)
svg = source.read_bytes()
source.write_bytes(svg + b' ')
try:
    interrupt(indexing, '_replace', photo)
finally:
    source.write_bytes(svg)

# 在两个渲染步骤之间短暂更换原件，完成前恢复。两个成品都应使用先前检查过的图片。
render, finish = covers.render_platform, covers.finished_svg
original = photo.read_bytes()
def swap(*args, **kwargs):
    path = render(*args, **kwargs)
    photo.write_bytes(b'not the original')
    return path
def restore(*args, **kwargs):
    try:
        return finish(*args, **kwargs)
    finally:
        photo.write_bytes(original)
with patch.object(covers, 'render_platform', swap), patch.object(covers, 'finished_svg', restore):
    logo.main(['cover', 'export', 'demo', '001', 'x'])
""")
        self.assertEqual({f.name: f.read_bytes() for f in self.dist.iterdir()}, before)
        for name in ("x.svg", "x-1500x500.png"):
            self.assertEqual(self.manifest()["files"][name]["assets"],
                             {"assets/001-photo.png": logo.sha256_file(self.c / "assets/001-photo.png")})

    def test_export_failure_keeps_the_whole_batch(self):
        src, svg = self.c / "3x1.svg", self.dist / "x.svg"
        original = src.read_text()
        self.addCleanup(src.write_text, original)
        src.write_text(original.replace('<g id="content">', '<g id="content"><rect width="32" height="32" fill="#FF1100"/>'))
        self.assertNotEqual(src.read_text(), original)
        unrelated = self.dist / "keep.txt"
        unrelated.write_text("保留")
        self.addCleanup(unrelated.unlink)
        snapshot = lambda: {f.name: f.read_bytes() for f in self.dist.iterdir() if f.is_file()}  # noqa: E731
        old = snapshot()
        svg.unlink()
        svg.mkdir()
        try:
            r = self.ws.logo("cover", "export", "demo", "001", "x", ok=False)
            self.assertIn("不是普通文件", r.stderr)
        finally:
            svg.rmdir()
            svg.write_bytes(old[svg.name])
        self.assertEqual(snapshot(), old)
        # 透明度检测报错、清单已经写入才收到异常，都必须保持整批原样。
        self.ws.py("""
import covers, indexing
from unittest.mock import patch
replace = indexing._replace
failed = False
def fail_after_manifest(path, before, after):
    global failed
    replace(path, before, after)
    if path.name == 'manifest.json' and not failed:
        failed = True
        raise OSError('清单写入后中断')
for module, name, fail in ((covers, 'has_transparency', OSError('透明度检测失败')),
                           (indexing, '_replace', fail_after_manifest)):
    with patch.object(module, name, side_effect=fail) as injected:
        try:
            logo.main(['cover', 'export', 'demo', '001', 'x'])
        except SystemExit as e:
            assert e.code == 1 and injected.called, e
        else:
            raise AssertionError('应导出失败')
assert failed
""")
        self.assertEqual(snapshot(), old)

    def test_preview_checks_actual_files(self):
        import json
        svg, png, manifest = self.dist / "x.svg", self.dist / "x-1500x500.png", self.dist / "manifest.json"
        gone = self.dist / "weibo.svg"
        for path in (svg, gone, manifest):
            self.addCleanup(path.write_bytes, path.read_bytes())
        svg.write_text("被外部改动")
        gone.unlink()
        records = self.manifest()
        del records["files"][png.name]
        manifest.write_text(json.dumps(records))
        out = self.ws.logo("cover", "preview", "demo", "001", "x").stdout
        self.assertIn("x.svg：来源不明（成品已被修改", out)
        self.assertIn("x-1500x500.png：来源不明（没有有效的导出记录", out)
        self.assertNotIn("weibo.svg", out)
        self.assertNotIn("weibo-980x300.png", out)

    def test_single_format(self):
        png, svg = self.dist / "x-1500x500.png", self.dist / "x.svg"
        before = {f.name: f.read_bytes() for f in (png, svg)}
        for fmt, made, other in (("svg", svg, png), ("png", png, svg)):
            png.unlink(missing_ok=True)
            svg.unlink(missing_ok=True)
            self.ws.logo("cover", "export", "demo", "001", "x", "--format", fmt)
            self.assertEqual(made.read_bytes(), before[made.name])
            self.assertFalse(other.exists())
            self.assertNotIn(other.name, self.manifest()["files"])
            self.assertIn("weibo.svg", self.manifest()["files"])
        self.ws.logo("cover", "export", "demo", "001", "x")
        self.assertEqual({f.name: f.read_bytes() for f in (png, svg)}, before)

    def test_manifest_and_determinism(self):
        import hashlib
        m = self.manifest()
        self.assertEqual((m["cover"], m["title"]), ("001-spring", "spring"))
        rec = m["files"]["weibo-980x300.png"]  # 每张图记录自己的来源
        self.assertEqual((rec["platform"], rec["design"], rec["release"]), ("weibo", "3x1.svg", "r1"))
        self.assertEqual(rec["design_sha256"], hashlib.sha256((self.c / "3x1.svg").read_bytes()).hexdigest())
        self.assertEqual(rec["sha256"], hashlib.sha256((self.dist / "weibo-980x300.png").read_bytes()).hexdigest())
        self.assertEqual(rec["renderer"], subprocess.run(["resvg", "--version"], capture_output=True,
                                                         text=True).stdout.strip())
        before = m["files"]
        self.ws.logo("cover", "export", "demo", "001")
        self.assertEqual(self.manifest()["files"], before)
        for png in self.dist.glob("*.png"):
            data, i = png.read_bytes(), 8
            while i < len(data):
                n, kind = int.from_bytes(data[i:i + 4], "big"), data[i + 4:i + 8]
                self.assertNotIn(kind, (b"tEXt", b"zTXt", b"iTXt", b"tIME"), png.name)
                i += 12 + n

    def test_partial_export_keeps_others(self):
        weibo = (self.dist / "weibo-980x300.png").read_bytes()
        self.assertIn("x-1500x500.png", self.ws.logo("cover", "export", "demo", "001", "x").stdout)
        self.assertEqual((self.dist / "weibo-980x300.png").read_bytes(), weibo)
        self.assertIn("weibo-980x300.png", self.manifest()["files"])

    def test_stale_exports_after_design_change(self):
        import json
        svg = self.c / "3x1.svg"
        original = svg.read_text(encoding="utf-8")
        old_weibo = self.manifest()["files"]["weibo-980x300.png"]
        try:
            svg.write_text(original.replace('<g id="content">', '<g id="content"><rect x="700" y="200" width="20" '
                                            'height="20" fill="#FFFFFF"/>'), encoding="utf-8")
            out = self.ws.logo("cover", "export", "demo", "001", "x").stdout
            m = self.manifest()["files"]
            self.assertEqual(m["weibo-980x300.png"], old_weibo)  # 没重新导出的图保留原记录，不冒用新稿
            self.assertNotEqual(m["x-1500x500.png"]["design_sha256"], old_weibo["design_sha256"])
            self.assertIn("weibo-980x300.png：由旧版设计稿 3x1.svg 导出", out)
            self.assertIn("weibo.svg：由旧版设计稿 3x1.svg 导出", out)
            self.assertNotIn("x-1500x500.png：由旧版", out)
            self.assertIn("weibo-980x300.png：由旧版", self.ws.logo("cover", "preview", "demo", "001", "x").stdout)
            (self.dist / "xiaohongshu-1080x1440.png").unlink()  # 已删除的文件不再登记
            legacy = {"files": {k: v["sha256"] for k, v in self.manifest()["files"].items()}}  # 旧格式
            (self.dist / "manifest.json").write_text(json.dumps(legacy), encoding="utf-8")
            out = self.ws.logo("cover", "export", "demo", "001", "x").stdout
            m = self.manifest()["files"]
            self.assertNotIn("xiaohongshu-1080x1440.png", m)
            self.assertIsNone(m["weibo-980x300.png"]["design"])
            self.assertIn("weibo-980x300.png：来源不明", out)
        finally:
            svg.write_text(original, encoding="utf-8")
            out = self.ws.logo("cover", "export", "demo", "001").stdout
        self.assertNotIn("⚠", out)  # 全部重新导出后没有过期提醒

    def test_refusals_and_transparency(self):
        r = self.ws.logo("cover", "export", "demo", "001", "douyin", ok=False)
        self.assertIn("不是该封面的目标平台", r.stderr)
        svg = self.c / "3x1.svg"
        original = svg.read_text(encoding="utf-8")
        try:
            svg.write_text(original.replace('d="M10 90 50 10 90 90Z"', 'd="M10 90 50 20 90 90Z"'), encoding="utf-8")
            self.assertIn("封面未通过检查", self.ws.logo("cover", "export", "demo", "001", ok=False).stderr)
            import re as _re
            svg.write_text(_re.sub(r'<rect id="background"[^>]*/>', "", original), encoding="utf-8")
            self.assertIn("含透明区域", self.ws.logo("cover", "export", "demo", "001", "x").stdout)
        finally:
            svg.write_text(original, encoding="utf-8")
            self.ws.logo("cover", "export", "demo", "001")

    def test_preview(self):
        out = self.ws.logo("cover", "preview", "demo", "001").stdout
        self.assertIn("3x1：画布 | x 裁切 | weibo 裁切 | x 缩略图 | weibo 缩略图", out)
        d = self.ws.root / ".cache" / "demo" / "covers" / "001-spring"
        for name in ("preview.png", "3x1-canvas.png", "x.png", "x-thumb.png", "xiaohongshu-thumb.png"):
            self.assertTrue((d / name).exists(), name)
        self.assertEqual(self.size(d / "x-thumb.png"), "360x120")          # 横幅：手机常见宽度
        self.assertEqual(self.size(d / "xiaohongshu-thumb.png"), "180x240")  # 竖版
        self.assertNotEqual(self.px(d / "x.png", 30, 150), PRIMARY[1:])     # X 左下头像遮挡区叠了红色


@unittest.skipUnless(logo.shutil.which("resvg") and logo.shutil.which("magick"), "需要 resvg 与 magick")
class CoverReviewTest(unittest.TestCase):
    """第 3 步：关键内容越界、Logo 过小、Logo 过时（只提醒）与 sync-logo。"""

    @classmethod
    def setUpClass(cls):
        cls.ws = Workspace()
        ws, cls.p = cls.ws, cls.ws.new_project()
        ws.new_version()
        assert ws.commit("projects", "[demo] A-v001").returncode == 0
        ws.logo("decision", "demo", "finalize", "--title", "定稿")
        fill_doc(next((cls.p / "decisions").glob("*.md")))
        ws.logo("release", "demo", "--from", "A-v001")
        r = cls.p / "releases" / "r1"
        (r / "layouts" / "primary.svg").write_text(TRIANGLE.format(c=PRIMARY), encoding="utf-8")
        fill_doc(r / "release.md")
        with (r / "release.md").open("a", encoding="utf-8") as f:
            f.write("\n依据：decisions/001-finalize.md\n")
        fill_doc(r / "guide.md")
        ws.logo("cover", "new", "demo", "spring", "--platforms", "x,weibo")
        cls.c = cls.p / "covers" / "001-spring"
        fill_doc(cls.c / "cover.md")
        ws.logo("index")
        assert ws.commit("projects", "[demo] r1 + cover").returncode == 0

    @classmethod
    def tearDownClass(cls):
        cls.ws.cleanup()

    def tearDown(self):
        self.ws.git("projects", "reset", "-q", "--hard")
        self.ws.git("projects", "clean", "-qfd")

    @property
    def svg(self) -> Path:
        return self.c / "3x1.svg"

    def put_content(self, inner: str) -> None:
        self.svg.write_text(self.svg.read_text(encoding="utf-8").replace('<g id="content">', f'<g id="content">{inner}'),
                            encoding="utf-8")

    def review(self) -> list[str]:
        return [ln for ln in self.ws.logo("check").stdout.splitlines() if "001-spring" in ln]

    def test_starter_is_clean(self):
        self.assertEqual([w for w in self.review() if "Logo" in w or "关键内容" in w], [])

    def test_occlusion_on_x_only(self):
        self.put_content('<rect x="50" y="300" width="200" height="150" fill="#FFFFFF"/>')  # X 左下头像位置
        out = self.review()
        self.assertTrue(any("关键内容在 x 上会被遮挡" in w for w in out), out)
        self.assertFalse(any("weibo" in w for w in out), out)

    def test_cropped_on_weibo_only(self):
        self.put_content('<rect x="600" y="4" width="300" height="10" fill="#FFFFFF"/>')  # 只有微博会裁掉顶边
        out = self.review()
        self.assertTrue(any("关键内容在 weibo 上会被裁掉或超出安全区" in w for w in out), out)
        self.assertFalse(any(" x 上" in w for w in out), out)

    def test_decoration_outside_is_ignored(self):
        text = self.svg.read_text(encoding="utf-8")
        self.svg.write_text(text.replace('<g id="content">', '<rect x="0" y="0" width="1500" height="8" fill="#FFFFFF"/>'
                                                            '<g id="content">'), encoding="utf-8")
        self.assertEqual([w for w in self.review() if "关键内容" in w or "Logo" in w], [])

    def test_logo_too_small_and_rules(self):
        import re as _re
        text = self.svg.read_text(encoding="utf-8")
        self.svg.write_text(_re.sub(r'(id="logo"[^>]*transform="translate\([^)]*\) )scale\([^)]*\)', r"\1scale(0.05)",
                                    text, count=1), encoding="utf-8")
        out = self.review()
        self.assertTrue(any("Logo 在 x 手机显示（360px 宽）中只有约" in w and "低于 16px" in w for w in out), out)
        cfg = self.ws.root / "config" / "cover-platforms.toml"
        original = cfg.read_text(encoding="utf-8")
        try:
            cfg.write_text(original.replace("min_logo_display_px = 16", "min_logo_display_px = 0"), encoding="utf-8")
            self.assertIn("min_logo_display_px 须为正整数", self.ws.logo("check", ok=False).stdout)
        finally:
            cfg.write_text(original, encoding="utf-8")

    def test_sync_logo_updates_unneeded_ratios(self):
        self.ws.logo("cover", "retarget", "demo", "001", "--platforms", "x,weibo,og")
        self.ws.logo("cover", "retarget", "demo", "001", "--platforms", "x,weibo")  # 1.91x1.svg 留作预备
        self.new_release()
        self.assertIn("1.91x1：r1/primary → r2/primary", self.ws.logo("cover", "sync-logo", "demo", "001").stdout)
        self.assertIn('data-release="r2"', (self.c / "1.91x1.svg").read_text(encoding="utf-8"))
        out = self.ws.logo("check").stdout
        self.assertNotIn("✗", out)
        self.assertIn("不需要画幅 1.91x1", out)

    def new_release(self) -> None:
        """新建 r2：主版换成更宽的图形（宽高比 2:1），成为当前发布。"""
        self.ws.logo("release", "demo", "--from", "r1")
        wide = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 200">'  # 画框高度与 r1（100）不同
                f'<path fill="{PRIMARY}" d="M0 200 200 0 400 200Z"/></svg>\n')
        (self.p / "releases" / "r2" / "layouts" / "primary.svg").unlink()
        (self.p / "releases" / "r2" / "layouts" / "primary.svg").write_text(wide, encoding="utf-8")

    def test_outdated_warnings(self):
        self.new_release()
        self.assertTrue(any("使用的 Logo 发布 r1 不是当前发布 r2" in w and "./logo cover sync-logo demo 001" in w
                            for w in self.review()))
        out = self.ws.logo("cover", "export", "demo", "001").stdout
        self.assertIn("./logo cover sync-logo demo 001", out)
        self.ws.logo("cover", "status", "demo", "001", "live", "--on", "x")
        self.assertTrue(any("上线中的封面（x）仍在使用旧 Logo r1" in w and "./logo cover sync-logo demo 001" in w
                            for w in self.review()))
        self.ws.logo("cover", "status", "demo", "001", "archived")
        self.assertFalse(any("旧 Logo" in w or "不是当前发布" in w for w in self.review()))

    def test_release_record_mismatch_is_error(self):
        self.ws.logo("release", "demo", "--from", "r1")  # r2 的 Logo 与 r1 完全相同：指纹能通过，只有记录不一致
        self.svg.write_text(self.svg.read_text(encoding="utf-8").replace('data-release="r1"', 'data-release="r2"'),
                            encoding="utf-8")
        out = self.ws.logo("check", ok=False).stdout
        self.assertIn("Logo 标注的发布 r2 与 cover.toml 记录的 r1 不一致", out)
        self.assertNotIn("Logo 与 r2/primary.svg", out)

    def test_sync_logo(self):
        self.put_content('<!-- 设计备注：标题区 --><rect x="700" y="200" width="300" height="80" fill="#FFFFFF"/>')
        before = self.svg.read_text(encoding="utf-8")
        a0, a1 = covers.group_span(before, "logo")
        old_group = ET.fromstring(before[a0:a1])
        self.new_release()
        out = self.ws.logo("cover", "sync-logo", "demo", "001").stdout
        self.assertIn("3x1：r1/primary → r2/primary", out)
        after = self.svg.read_text(encoding="utf-8")
        b0, b1 = covers.group_span(after, "logo")
        self.assertEqual((before[:a0], before[a1:]), (after[:b0], after[b1:]))  # 其余内容逐字保留（含注释）
        new_group = ET.fromstring(after[b0:b1])
        self.assertEqual(new_group.get("transform"), old_group.get("transform"))  # 位置与缩放不变
        self.assertEqual(new_group.get("data-mode"), old_group.get("data-mode"))
        self.assertEqual(list(new_group)[0].get("height"), list(old_group)[0].get("height"))  # 显示高度不变
        self.assertEqual(list(new_group)[0].get("width"), "200")  # 保持原显示高度 100，宽度随新比例（2:1）
        self.assertEqual(covers.cover_cfg(self.c)["cover"]["release"], "r2")
        out = self.ws.logo("check").stdout
        self.assertNotIn("✗", "\n".join(ln for ln in out.splitlines() if "001-spring" in ln))
        self.assertFalse(any("不是当前发布" in ln for ln in out.splitlines()))
        self.assertIn("无需同步", self.ws.logo("cover", "sync-logo", "demo", "001").stdout)


def wide_logo(aspect: int, fill: float) -> str:
    """宽 aspect:1 的版式，图形只占 viewBox 高度的 fill（字标常见：上下带留白）。"""
    w, h = 100 * aspect, 100
    top = h * (1 - fill) / 2
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}">'
            f'<path fill="{PRIMARY}" d="M0 {top:g}H{w}V{h - top:g}H0Z"/></svg>\n')


@unittest.skipUnless(logo.shutil.which("resvg") and logo.shutil.which("magick"), "需要 resvg 与 magick")
class StarterPlacementTest(unittest.TestCase):
    """起稿按 Logo 图形的实际高度排版：各画幅起稿即满足手机显示的最小高度，并避开遮挡区。"""

    def setUp(self):
        self.ws = Workspace()
        self.addCleanup(self.ws.cleanup)
        self.p = self.ws.new_project()
        self.ws.new_version()
        self.ws.logo("release", "demo", "--from", "A-v001")

    def use_logo(self, svg: str) -> None:
        (self.p / "releases" / "r1" / "layouts" / "primary.svg").write_text(svg, encoding="utf-8")

    def starter(self, platforms: str) -> tuple[str, list[str]]:
        out = self.ws.logo("cover", "new", "demo", "t", "--platforms", platforms).stdout
        cid = sorted((self.p / "covers").iterdir())[-1].name
        warns = [ln for ln in self.ws.logo("check").stdout.splitlines()
                 if cid in ln and ("Logo" in ln or "关键内容" in ln)]
        return out, warns

    def test_every_ratio_is_clean_with_wide_logo(self):
        # 展示卡默认用 primary 底色和彩色标志，几何样例用另一种色板色，避免同色矩形消失。
        self.use_logo(wide_logo(4, 0.6).replace(PRIMARY, "#666666"))
        by_ratio: dict[str, list[str]] = {}
        for pl in covers.load_config()["platform"]:
            by_ratio.setdefault(pl["ratio"], []).append(pl["id"])
        for ratio, ids in by_ratio.items():
            out, warns = self.starter(",".join(ids))
            self.assertNotIn("⚠", out, ratio)
            self.assertEqual(warns, [], ratio)

    def test_avoids_occlusion(self):
        self.use_logo(wide_logo(4, 0.3))  # 放大后会伸进 X 左下角的头像区，须换到右侧
        out, warns = self.starter("x")
        self.assertNotIn("⚠", out)
        self.assertEqual(warns, [])

    def test_too_narrow_is_reported(self):
        self.use_logo(wide_logo(10, 0.3))
        out, warns = self.starter("bilibili")
        self.assertIn("画幅太窄", out)
        self.assertTrue(any("Logo 在 bilibili 手机显示" in w for w in warns), warns)


if __name__ == "__main__":
    unittest.main()
