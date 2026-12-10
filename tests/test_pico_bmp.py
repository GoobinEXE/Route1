"""PNG de fonte não confiável (CDN de capas, arquivo escolhido) não infla a memória."""
import struct
import zlib

import pytest

from core.pico_bmp import decode_png_rgba


def _chunk(tag: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(tag + data) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)


def _png(width: int, height: int, raw: bytes) -> bytes:
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", ihdr)
        + _chunk(b"IDAT", zlib.compress(raw, 9))
        + _chunk(b"IEND", b"")
    )


def test_decompression_is_capped_at_declared_size():
    # 2x2 RGBA declara 18 bytes; o IDAT infla para 64 MiB.
    bomb = _png(2, 2, b"\0" * (64 * 1024 * 1024))
    assert len(bomb) < 200_000
    w, h, rgba = decode_png_rgba(bomb)
    assert (w, h) == (2, 2)
    assert len(rgba) == 2 * 2 * 4


def test_corrupt_idat_raises_value_error():
    ihdr = struct.pack(">IIBBBBB", 2, 2, 8, 6, 0, 0, 0)
    data = (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", ihdr)
        + _chunk(b"IDAT", b"not zlib data")
        + _chunk(b"IEND", b"")
    )
    with pytest.raises(ValueError):
        decode_png_rgba(data)
