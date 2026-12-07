"""What dejaview remembers about one media file."""

from __future__ import annotations

import os
from dataclasses import dataclass, field

from . import media
from .phash import FLAT_FRAME_VARIANCE, phash_pixels

# Bump when the way fingerprints are computed changes; stores recompute older ones.
FP_VERSION = 1


@dataclass(slots=True)
class Fingerprint:
    path: str
    size: int
    mtime: float
    duration: float  # 0.0 for still images
    width: int
    height: int
    bitrate: int
    has_audio: bool
    thumb: int | None  # pHash of the first frame
    frames: list[int | None] = field(default_factory=list)  # pHash per sampled frame, None = flat
    audio: list[int] | None = None  # raw chromaprint

    @property
    def pixels(self) -> int:
        return self.width * self.height


@dataclass(frozen=True, slots=True)
class FingerprintOptions:
    frames: int = 16  # sampled evenly over 5%..95% of the duration
    hwaccel: str = "auto"  # "auto", "none", or an ffmpeg -hwaccel name
    audio: bool = True  # chromaprint via fpcalc, when installed
    flat_variance: float = FLAT_FRAME_VARIANCE


DEFAULT_FINGERPRINT_OPTIONS = FingerprintOptions()


def compute_fingerprint(
    path: str,
    options: FingerprintOptions = DEFAULT_FINGERPRINT_OPTIONS,
    thumb: int | None = None,
) -> Fingerprint:
    """Fingerprint one file. `thumb` overrides the first-frame hash (e.g. a known poster hash)."""
    st = os.stat(path)
    info = media.probe(path)

    def first_frame_hash() -> int | None:
        first = media.gray_frames(path, 1, hwaccel=options.hwaccel)
        return phash_pixels(first[0], options.flat_variance) if first else None

    if info.duration:
        start, span = info.duration * 0.05, info.duration * 0.9
        raw = media.gray_frames(
            path, options.frames, start=start, span=span, fps=options.frames / span, hwaccel=options.hwaccel
        )
        if thumb is None:
            thumb = first_frame_hash()
    else:
        raw = media.gray_frames(path, 1, hwaccel=options.hwaccel)
        if thumb is None and raw:
            thumb = phash_pixels(raw[0], options.flat_variance)
    return Fingerprint(
        path=path,
        size=st.st_size,
        mtime=st.st_mtime,
        duration=info.duration,
        width=info.width,
        height=info.height,
        bitrate=info.bitrate,
        has_audio=info.has_audio,
        thumb=thumb,
        frames=[phash_pixels(f, options.flat_variance) for f in raw],
        audio=media.audio_fingerprint(path) if info.has_audio and options.audio else None,
    )
