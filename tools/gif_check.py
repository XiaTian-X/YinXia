"""只读复验指定 GIF 的格式、每帧图像数据和逻辑画布。无需设计仓或渲染工具。"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import stat
import struct
from pathlib import Path

MAX_BYTES = 32 * 1024 * 1024


def _read(stream: io.BytesIO, size: int) -> bytes:
    data = stream.read(size)
    if len(data) != size:
        raise ValueError("GIF 数据不完整")
    return data


def _blocks(stream: io.BytesIO):
    while size := _read(stream, 1)[0]:
        yield _read(stream, size)


def _decode(stream: io.BytesIO, colors: int, pixels: int) -> None:
    """按 GIF 的低位优先顺序逐码展开像素索引。只保留字典，不分配整幅画布。"""
    minimum = _read(stream, 1)[0]
    if not 2 <= minimum <= 8:
        raise ValueError("GIF 帧的 LZW 初始码长无效")
    clear = 1 << minimum
    initial = [bytes([i]) for i in range(clear)] + [b"", b""]  # 清表码、结束码
    table = initial.copy()
    width = minimum + 1
    previous = b""
    bits = count = 0
    blocks = _blocks(stream)
    block = b""
    pos = 0
    while True:
        if pos == len(block):
            block = next(blocks, b"")
            if not block:
                raise ValueError("GIF 帧缺少 LZW 结束码")
            pos = 0
        byte = block[pos]
        pos += 1
        bits |= byte << count
        count += 8
        while count >= width:
            code = bits & ((1 << width) - 1)
            bits >>= width
            count -= width
            if code == clear:
                table = initial.copy()
                width, previous = minimum + 1, b""
                continue
            if code == clear + 1:
                # FFmpeg 9.0.2 只在字节对齐时补一个零。当前块已满时，它会单独占下一块。
                tail = next(blocks, b"") if pos == 255 else block[pos:]
                bad_padding = bool(tail) and (count != 0 or tail != b"\0")
                if pixels or bad_padding or next(blocks, None) is not None:
                    raise ValueError("GIF 帧的像素不足或结束码后仍有数据")
                return
            if code < clear and code >= colors:
                raise ValueError("GIF 像素索引超出色表")
            if code < len(table):
                entry = table[code]
            elif code == len(table) and previous:
                entry = previous + previous[:1]
            else:
                raise ValueError("GIF 帧含无效的 LZW 编码")
            pixels -= len(entry)
            if pixels < 0:
                raise ValueError("GIF 帧的像素多于声明尺寸")
            if previous and len(table) < 4096:
                table.append(previous + entry[:1])
                if len(table) == 1 << width and width < 12:
                    width += 1
            previous = entry


def _inspect(data: bytes) -> dict:
    stream = io.BytesIO(data)
    if stream.read(6) not in (b"GIF87a", b"GIF89a"):
        raise ValueError("文件头不是 GIF87a 或 GIF89a")

    def palette(flags):
        size = 2 << (flags & 7) if flags & 128 else 0
        _read(stream, 3 * size)
        return size

    width, height, flags = struct.unpack("<HHBxx", _read(stream, 7))
    if not width or not height:
        raise ValueError("GIF 画布尺寸无效")
    colors = palette(flags)
    frames = 0
    while (marker := _read(stream, 1)) != b";":
        if marker == b"!":
            label = _read(stream, 1)[0]
            blocks = _blocks(stream)
            size = {0xF9: 4, 0xFF: 11, 0x01: 12}.get(label)
            if size and len(next(blocks, b"")) != size:
                raise ValueError("GIF 扩展块长度无效")
            for _ in blocks:
                if label == 0xF9:
                    raise ValueError("GIF 图形控制扩展未正确结束")
            continue
        if marker != b",":
            raise ValueError("GIF 数据块标记无效")
        x, y, w, h, flags = struct.unpack("<HHHHB", _read(stream, 9))
        if not w or not h or x + w > width or y + h > height:
            raise ValueError("GIF 帧为空或超出画布")
        frame_colors = palette(flags) or colors
        if not frame_colors:
            raise ValueError("GIF 缺少独立解码所需的色表")
        _decode(stream, frame_colors, w * h)
        frames += 1
    if not frames or stream.read(1):
        raise ValueError("GIF 缺少图像帧或结束标记后仍有数据")
    return dict(format="GIF", width=width, height=height, decoded_frames=frames)


def _snapshot(path: Path) -> bytes:
    # 摘要和解码共用同一份字节。避免管道阻塞、跟随文件链接或读取仍在改写的文件。
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW), "rb") as src:
        before = os.fstat(src.fileno())
        if not stat.S_ISREG(before.st_mode) or before.st_size > MAX_BYTES:
            raise OSError("只接受不超过 32 MiB 的普通文件")
        data = src.read(MAX_BYTES + 1)
        after = path.lstat()
        if (not os.path.samestat(before, after) or len(data) != before.st_size
                or before.st_mtime_ns != after.st_mtime_ns or before.st_ctime_ns != after.st_ctime_ns):
            raise OSError("读取期间文件发生变化，请重新核对")
        return data


def verify(path: Path, width: int, height: int) -> dict:
    result = dict(method="GIF87a/89a 逐帧 LZW 解码，核对逻辑画布", sha256=None,
                  expected=dict(format="GIF", width=width, height=height), actual=None,
                  scope="仅限本次文件的格式、解码和画布尺寸，不判断透明度、视觉效果或成片采用，不销项")
    try:
        data = _snapshot(path)
        result["sha256"] = hashlib.sha256(data).hexdigest()
        actual = result["actual"] = _inspect(data)
    except OSError as error:
        return dict(result, status="unverified", reason=error.strerror or str(error))
    except ValueError as error:
        return dict(result, status="mismatch", reason=str(error))
    if (actual["width"], actual["height"]) != (width, height):
        return dict(result, status="mismatch", reason="实际画布尺寸与约定不符")
    return dict(result, status="pass")


def _dimension(value: str) -> int:
    n = int(value)
    if not 1 <= n <= 65535:
        raise argparse.ArgumentTypeError("画布边长须为 1 至 65535 像素")
    return n


def _command(args) -> None:
    result = verify(args.file, args.width, args.height)
    print(json.dumps(result, ensure_ascii=False))
    raise SystemExit({"pass": 0, "mismatch": 1, "unverified": 2}[result["status"]])


def register(sub) -> None:
    summary = "只读复验 GIF 格式、全部图像帧和画布尺寸，输出 JSON，不选择设计仓或更新状态"
    cmd = sub.add_parser("verify-gif", help=summary, description=summary, allow_abbrev=False)
    cmd.add_argument("file", type=Path, help="待核对的普通文件，最多 32 MiB")
    cmd.add_argument("--width", type=_dimension, required=True, help="约定的画布宽度（像素）")
    cmd.add_argument("--height", type=_dimension, required=True, help="约定的画布高度（像素）")
    cmd.set_defaults(fn=_command)
