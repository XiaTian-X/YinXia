"""用合成文件复验 GIF。所有样例、仓库和配置均在临时目录中。"""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from helpers import HAS_RENDER, Workspace
import gif_check
import motions


# 3×2 画布，右下角仅更新一个像素。最小码长 2，清表、颜色 0、结束码。
HEADER = b"GIF89a" + bytes.fromhex("0300 0200 80 00 00 000000 ffffff")
FRAME = bytes.fromhex("2c 0200 0100 0100 0100 00 02 02 4401 00")
GIF = HEADER + FRAME + b";"


class GifCheckTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "intro.gif"

    def check(self, data, status):
        self.path.write_bytes(data)
        result = gif_check.verify(self.path, 3, 2)
        self.assertEqual(result["status"], status, result)
        self.assertEqual(result["sha256"], hashlib.sha256(data).hexdigest())
        return result

    def test_partial_frames_local_palette_and_split_blocks(self):
        # 交错排列的局部帧使用局部色表，结束码跨越两个数据子块。
        local = FRAME[:9] + bytes.fromhex("c0 000000 ffffff 02 01 44 01 01 00")
        ext = bytes.fromhex("21 fe 03 3b2c21 00 21 f9 04 00 0100 0000")
        result = self.check(HEADER + FRAME + ext + local + b";", "pass")
        self.assertEqual(result["actual"], dict(format="GIF", width=3, height=2, decoded_frames=2))
        self.check(GIF.replace(b"89a", b"87a"), "pass")

    def test_ffmpeg_padding_only_after_byte_aligned_end_code(self):
        # 128 色局部表，最小码长 7。清表、颜色 0、结束码各占一字节。
        frame = FRAME[:9] + b"\x86" + bytes(3 * 128) + b"\x07"
        for blocks in ("03 800081 00", "04 80008100 00"):
            with self.subTest(blocks=blocks):
                result = self.check(HEADER + frame + bytes.fromhex(blocks) + FRAME + b";", "pass")
                self.assertEqual(result["actual"]["decoded_frames"], 2)
        for blocks in ("04 80008101 00",      # 非零
                       "05 8000810000 00",    # 多个零
                       "03 800081 01 00 00",  # 另起子块
                       "04 80008100",         # 缺子块终止符
                       "03 808100 00"):       # 像素不足
            with self.subTest(blocks=blocks):
                self.check(HEADER + frame + bytes.fromhex(blocks) + b";", "mismatch")
        # 原帧的结束码未对齐，即使多出的字节为零也拒绝。
        self.check(HEADER + FRAME[:10] + bytes.fromhex("02 03 440100 00") + b";", "mismatch")

    def test_ffmpeg_zero_in_a_separate_block_only_after_a_full_block(self):
        # 清表码、像素和结束码均为 8 位。填满 255 字节后，FFmpeg 将补零写进下一块。
        frame = HEADER + FRAME[:9] + b"\x86" + bytes(3 * 128) + b"\x07"
        full = b"\xff" + b"\x80" * 253 + b"\x00\x81"
        short = b"\xfe" + full[2:]
        for blocks in (full + b"\0", full + b"\x01\0\0", short + b"\0"):
            result = self.check(frame + blocks + FRAME + b";", "pass")
            self.assertEqual(result["actual"]["decoded_frames"], 2)
        for blocks in (short + b"\x01\0\0", full + b"\x01\x01\0", full + b"\x02\0\0\0",
                       full + b"\x01\0\x01\0\0", full + b"\x01\0", full[:-2] + b"\x80\x81\x01\0\0"):
            with self.subTest(tail=blocks[-8:]):
                self.check(frame + blocks + b";", "mismatch")

    def test_wrong_format_or_broken_stream_cannot_pass(self):
        for data in (b"", b"\x89PNG\r\n\x1a\n", HEADER + b";", GIF[:-1], GIF + GIF,
                     HEADER[:10] + bytes(3) + FRAME + b";",  # 无全局色表，也无局部色表
                     HEADER + b"!\xf9\x02\0\0\0" + FRAME + b";", HEADER + FRAME[:-1] + b";",
                     HEADER + FRAME.replace(b"\x2c\x02", b"\x2c\x03") + b";"):
            with self.subTest(data=data):
                self.assertIsNone(self.check(data, "mismatch")["actual"])

    def test_bad_second_frame_even_when_first_frame_decodes(self):
        for tail in ("02 01 44 00",      # 已输出一个像素，但缺结束码
                     "02 01 2c 00",      # 结束过早，没有像素
                     "02 02 5401 00",    # 索引 2 超出两色表
                     "02 02 7c01 00",    # 未定义的字典编码
                     "02 02 040a 00",    # 一个像素的位置解出两个
                     "09 02 4401 00",    # 非法初始码长
                     "02 04 4401 00"):   # 数据子块截断
            with self.subTest(tail=tail):
                self.check(HEADER + FRAME + FRAME[:10] + bytes.fromhex(tail) + b";", "mismatch")

    def test_same_name_reexport_is_new_evidence(self):
        old = self.check(GIF, "pass")
        new = self.check(GIF[:6] + b"\x04" + GIF[7:], "mismatch")
        self.assertNotEqual(old["sha256"], new["sha256"])
        self.assertEqual(new["actual"]["width"], 4)
        self.assertEqual(new["expected"]["width"], 3)

    def test_no_verdict_on_unreadable_oversized_or_replaced_file(self):
        def unverified(path):
            result = gif_check.verify(path, 3, 2)
            self.assertEqual(result["status"], "unverified")
            self.assertIsNone(result["sha256"])

        unverified(self.path)
        self.path.write_bytes(GIF)
        link = self.path.with_suffix(".link")
        link.symlink_to(self.path)
        unverified(link)
        with patch.object(gif_check, "MAX_BYTES", len(GIF) - 1):
            unverified(self.path)
        with patch.object(Path, "lstat", return_value=self.path.parent.stat()):
            unverified(self.path)

    @unittest.skipUnless(HAS_RENDER, "需要 resvg 与 magick 生成真实导出样例")
    def test_motion_export(self):
        svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 50">'
               '<circle cx="24" cy="24" r="23" fill="#00897B">'
               '<animateTransform attributeName="transform" type="translate" '
               'values="0 0;50 0" dur="0.4s"/></circle></svg>')
        for bg in ("none", "#FFFFFF"):
            cfg = dict(motions.motion_config(), gif_size=100, fps=10, gif_background=bg)
            motions.build_gif(svg, self.path, cfg)
            result = gif_check.verify(self.path, 100, 50)
            self.assertEqual(result["status"], "pass", result)
            self.assertGreater(result["actual"]["decoded_frames"], 1)

    def test_cli_uses_only_explicit_file(self):
        ws = Workspace(setup=False)
        self.addCleanup(ws.cleanup)
        ws.write(".yinxia/repositories.toml", "[broken")
        ws.write(".cache", "不可用")
        path = self.path.with_suffix(".bin")
        path.write_bytes(GIF)
        args = ["verify-gif", str(path), "--width", "3", "--height"]
        before = set(ws.root.rglob("*"))
        for height, status, code in (("2", "pass", 0), ("3", "mismatch", 1)):
            run = ws.logo(*args, height, ok=False)
            self.assertEqual(run.returncode, code, run.stderr)
            self.assertEqual(json.loads(run.stdout)["status"], status)
        path.unlink()
        run = ws.logo(*args, "2", ok=False)
        self.assertEqual(run.returncode, 2)
        self.assertEqual(json.loads(run.stdout)["status"], "unverified")
        for call in (args + ["0"], args + ["65536"], ["--repo", "default", *args, "2"]):
            self.assertNotEqual(ws.logo(*call, ok=False).returncode, 0)
        self.assertEqual(set(ws.root.rglob("*")), before)
