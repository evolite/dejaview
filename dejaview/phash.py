"""64-bit DCT perceptual hash of a 32x32 grayscale frame, in pure Python."""

from __future__ import annotations

import io
import math
import operator
from collections.abc import Sequence

FRAME_SIZE = 32
FRAME_PIXELS = FRAME_SIZE * FRAME_SIZE
# Frames whose pixel variance is below this (black, white, fades) carry no signal.
FLAT_FRAME_VARIANCE = 36

_DCT_COS = [[math.cos((2 * x + 1) * u * math.pi / (2 * FRAME_SIZE)) for x in range(FRAME_SIZE)] for u in range(8)]


def phash_pixels(pixels: Sequence[int], flat_variance: float = FLAT_FRAME_VARIANCE) -> int | None:
    """Hash 1024 grayscale values (row-major 32x32). Returns None for a flat frame."""
    if len(pixels) != FRAME_PIXELS:
        raise ValueError(f"expected {FRAME_PIXELS} pixels, got {len(pixels)}")
    mean = sum(pixels) / FRAME_PIXELS
    if sum((p - mean) ** 2 for p in pixels) / FRAME_PIXELS < flat_variance:
        return None
    rows = [pixels[y * FRAME_SIZE : (y + 1) * FRAME_SIZE] for y in range(FRAME_SIZE)]
    row_coeffs = [[sum(map(operator.mul, row, cos_u)) for cos_u in _DCT_COS] for row in rows]
    coeffs = [sum(cos_v[y] * row_coeffs[y][u] for y in range(FRAME_SIZE)) for cos_v in _DCT_COS for u in range(8)]
    ordered = sorted(coeffs)
    median = (ordered[31] + ordered[32]) / 2
    bits = 0
    for c in coeffs:
        bits = (bits << 1) | (c > median)
    return bits


def phash_image(data: bytes, flat_variance: float = FLAT_FRAME_VARIANCE) -> int | None:
    """Hash an encoded image (JPEG, PNG, ...). Needs Pillow: pip install dejaview[images]."""
    try:
        from PIL import Image  # noqa: PLC0415  (optional dependency)
    except ImportError as e:
        raise ImportError("phash_image needs Pillow: pip install 'dejaview[images]'") from e
    with Image.open(io.BytesIO(data)) as img:
        gray = img.convert("L").resize((FRAME_SIZE, FRAME_SIZE), Image.Resampling.BOX)
        return phash_pixels(list(gray.getdata()), flat_variance)


def hamming(a: int, b: int) -> int:
    return (a ^ b).bit_count()
