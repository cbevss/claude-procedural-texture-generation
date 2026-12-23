#!/usr/bin/env python3
"""Read and write 8-bit and 16-bit PNG files, and convert to and from sRGB.

Pillow cannot save 16-bit RGB, and reads it back as 8-bit, so texture data that
needs the precision goes through this module instead. NumPy plus the standard
library.

    python png_io.py info map.png folder/ ...   bit depth, channels, colour chunks
"""
from __future__ import annotations

import argparse
import struct
import sys
import zlib
from pathlib import Path

import numpy as np

SIGNATURE = b"\x89PNG\r\n\x1a\n"
CHANNELS = {0: 1, 2: 3, 4: 2, 6: 4}          # PNG colour type -> samples per pixel
COLOUR_TYPE = {1: 0, 3: 2, 2: 4, 4: 6}


def srgb_encode(linear):
    """Linear light 0..1 to sRGB-encoded 0..1 (IEC 61966-2-1 piecewise curve)."""
    x = np.clip(linear, 0.0, 1.0)
    return np.where(x <= 0.0031308, x * 12.92, 1.055 * np.power(x, 1 / 2.4) - 0.055)


def srgb_decode(encoded):
    """sRGB-encoded 0..1 back to linear light."""
    x = np.clip(encoded, 0.0, 1.0)
    return np.where(x <= 0.04045, x / 12.92, np.power((x + 0.055) / 1.055, 2.4))


def quantise(values, bits: int = 8, dither_seed: int | None = None) -> np.ndarray:
    """Floats in 0..1 to uint8 or uint16, rounding to nearest.

    With dither_seed, adds triangular noise of one code peak before rounding,
    which hides banding in smooth 8-bit colour gradients.
    """
    if bits not in (8, 16):
        raise ValueError("bits must be 8 or 16")
    top = (1 << bits) - 1
    x = np.asarray(values, dtype=np.float64) * top
    if dither_seed is not None:
        rng = np.random.default_rng(dither_seed)
        x = x + rng.random(x.shape) - rng.random(x.shape)
    return np.clip(np.rint(x), 0, top).astype(np.uint8 if bits == 8 else np.uint16)


def _chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def write_png(path, array, *, srgb: bool = False) -> None:
    """Write a uint8 or uint16 array shaped (H, W) or (H, W, 1..4).

    srgb=True adds an sRGB chunk: use it for base colour only. Data maps (normal,
    roughness, height, AO) are written with no colour chunk at all, because their
    values are numbers, not colours.
    """
    a = np.asarray(array)
    if a.dtype not in (np.uint8, np.uint16):
        raise ValueError(f"expected uint8 or uint16, got {a.dtype}; use quantise()")
    if a.ndim == 2:
        a = a[:, :, None]
    if a.ndim != 3 or a.shape[2] not in COLOUR_TYPE:
        raise ValueError(f"unsupported shape {np.shape(array)}")
    height, width, channels = a.shape
    bits = 8 * a.dtype.itemsize
    raw = a.astype(">u2" if bits == 16 else np.uint8).tobytes()
    rows = np.frombuffer(raw, np.uint8).reshape(height, -1)
    bpp = channels * a.dtype.itemsize
    # PNG filters work on bytes. Try None, Sub and Up per row and keep the smallest residual.
    sub = rows.copy()
    sub[:, bpp:] = rows[:, bpp:] - rows[:, :-bpp]
    up = rows.copy()
    up[1:] = rows[1:] - rows[:-1]
    candidates = np.stack([rows, sub, up])
    cost = np.abs(candidates.astype(np.int8).astype(np.int32)).sum(axis=2)
    best = cost.argmin(axis=0)
    body = np.empty((height, rows.shape[1] + 1), np.uint8)
    body[:, 0] = best
    body[:, 1:] = candidates[best, np.arange(height)]
    out = SIGNATURE + _chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, bits, COLOUR_TYPE[channels], 0, 0, 0))
    if srgb:
        out += _chunk(b"sRGB", b"\x00")  # rendering intent: perceptual
    out += _chunk(b"IDAT", zlib.compress(body.tobytes(), 6)) + _chunk(b"IEND", b"")
    Path(path).write_bytes(out)


def _unfilter(data: bytes, height: int, stride: int, bpp: int) -> np.ndarray:
    out = np.zeros((height, stride), np.uint8)
    previous = np.zeros(stride, np.uint8)
    offset = 0
    for y in range(height):
        kind = data[offset]
        line = np.frombuffer(data, np.uint8, stride, offset + 1).copy()
        offset += stride + 1
        if kind == 1:    # Sub: a running sum down each byte lane
            for lane in range(bpp):
                line[lane::bpp] = np.cumsum(line[lane::bpp], dtype=np.uint8)
        elif kind == 2:  # Up
            line = line + previous
        elif kind in (3, 4):  # Average and Paeth depend on the byte just decoded
            cur, prev = bytearray(line.tobytes()), previous.tobytes()
            for i in range(stride):
                left = cur[i - bpp] if i >= bpp else 0
                above = prev[i]
                if kind == 3:
                    cur[i] = (cur[i] + (left + above) // 2) & 255
                else:
                    corner = prev[i - bpp] if i >= bpp else 0
                    p = left + above - corner
                    pa, pb, pc = abs(p - left), abs(p - above), abs(p - corner)
                    pred = left if pa <= pb and pa <= pc else above if pb <= pc else corner
                    cur[i] = (cur[i] + pred) & 255
            line = np.frombuffer(bytes(cur), np.uint8)
        elif kind != 0:
            raise ValueError(f"unknown PNG filter type {kind}")
        out[y] = line
        previous = out[y]
    return out


def read_png(path):
    """Return (array, info). The array keeps its stored bit depth: uint8 or uint16.

    Supports 8 and 16 bit, non-interlaced grey, grey+alpha, RGB and RGBA.
    """
    raw = Path(path).read_bytes()
    if not raw.startswith(SIGNATURE):
        raise ValueError(f"{path}: not a PNG file")
    pos, header, idat, chunks = 8, None, [], []
    while pos + 8 <= len(raw):
        length = struct.unpack(">I", raw[pos:pos + 4])[0]
        kind = raw[pos + 4:pos + 8]
        data = raw[pos + 8:pos + 8 + length]
        if zlib.crc32(kind + data) != struct.unpack(">I", raw[pos + 8 + length:pos + 12 + length])[0]:
            raise ValueError(f"{path}: CRC error in chunk {kind!r}")
        chunks.append(kind.decode("latin-1"))
        if kind == b"IHDR":
            header = struct.unpack(">IIBBBBB", data)
        elif kind == b"IDAT":
            idat.append(data)
        elif kind == b"IEND":
            break
        pos += 12 + length
    if header is None:
        raise ValueError(f"{path}: no IHDR chunk")
    width, height, bits, colour, _, _, interlace = header
    if bits not in (8, 16) or colour not in CHANNELS or interlace:
        raise ValueError(f"{path}: only non-interlaced 8 or 16 bit grey/RGB(A) is supported "
                         f"(bit depth {bits}, colour type {colour}, interlace {interlace})")
    channels = CHANNELS[colour]
    bpp = channels * bits // 8
    pixels = _unfilter(zlib.decompress(b"".join(idat)), height, width * bpp, bpp)
    if bits == 16:
        array = np.frombuffer(pixels.tobytes(), ">u2").astype(np.uint16)
    else:
        array = pixels
    array = array.reshape(height, width, channels)
    if channels == 1:
        array = array[:, :, 0]
    return array, {"width": width, "height": height, "bits": bits, "channels": channels, "chunks": chunks}


def read_float(path) -> np.ndarray:
    """PNG samples scaled to 0..1 floats, without any transfer-function conversion."""
    array, info = read_png(path)
    return array.astype(np.float64) / ((1 << info["bits"]) - 1)


def expand_paths(paths) -> list[Path]:
    """PNG files for a mix of files, folders and wildcards.

    PowerShell and cmd pass *.png through unexpanded, so patterns are resolved here.
    A name that matches nothing is kept, and fails later with a clear message.
    """
    found: list[Path] = []
    for path in map(Path, paths):
        if path.is_dir():
            matches = sorted(path.glob("*.png"))
        elif "*" in path.name and not path.exists():
            matches = sorted(path.parent.glob(path.name))
        else:
            matches = []
        found.extend(matches or [path])
    return found


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    info_cmd = sub.add_parser("info", help="print size, bit depth, channels and chunks")
    info_cmd.add_argument("files", nargs="+", type=Path, help="PNG files, folders or wildcards")
    args = parser.parse_args(argv)
    status = 0
    for path in expand_paths(args.files):
        try:
            _, info = read_png(path)
        except (OSError, ValueError, zlib.error) as problem:
            print(f"error: {problem}", file=sys.stderr)
            status = 2
            continue
        print(f"{path.name}: {info['width']}x{info['height']} {info['bits']}-bit "
              f"{info['channels']}ch chunks={','.join(info['chunks'])}")
    return status


if __name__ == "__main__":
    sys.exit(main())
