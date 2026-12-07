"""Thin wrappers around ffprobe, ffmpeg and fpcalc."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from dataclasses import dataclass

from .phash import FRAME_PIXELS, FRAME_SIZE

PROBE_TIMEOUT = 60
DECODE_TIMEOUT = 300
AUDIO_TIMEOUT = 120
# Media shorter than this is treated as a still image (stills report a one-frame duration).
MIN_VIDEO_DURATION = 0.5


@dataclass(frozen=True, slots=True)
class MediaInfo:
    duration: float  # seconds; 0.0 for still images
    width: int
    height: int
    bitrate: int  # bits per second, 0 if unknown
    has_audio: bool


def have_tool(name: str) -> bool:
    return shutil.which(name) is not None


def probe(path: str) -> MediaInfo:
    out = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration,bit_rate:stream=codec_type,width,height,duration",
            "-of",
            "json",
            path,
        ],
        capture_output=True,
        text=True,
        timeout=PROBE_TIMEOUT,
        check=True,
    )
    data = json.loads(out.stdout or "{}")
    streams = data.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), {})
    fmt = data.get("format", {})
    duration = 0.0
    for value in (fmt.get("duration"), video.get("duration")):  # some MP4s only carry it per stream
        try:
            duration = float(value)
            break
        except (TypeError, ValueError):
            continue
    if duration < MIN_VIDEO_DURATION:
        duration = 0.0
    return MediaInfo(
        duration=duration,
        width=int(video.get("width") or 0),
        height=int(video.get("height") or 0),
        bitrate=int(fmt.get("bit_rate") or 0),
        has_audio=any(s.get("codec_type") == "audio" for s in streams),
    )


def hwaccel_args(setting: str = "auto") -> list[str]:
    """ffmpeg decoder flags. VAAPI decoding gives byte-identical 32x32 frames (scaling
    stays on the CPU) at roughly half the CPU cost. 'auto' uses it when a render node exists."""
    if setting == "none":
        return []
    if setting == "auto":
        return ["-hwaccel", "vaapi"] if os.path.exists("/dev/dri/renderD128") else []
    return ["-hwaccel", setting]


def gray_frames(
    path: str,
    max_frames: int,
    *,
    start: float | None = None,
    span: float | None = None,
    fps: float | None = None,
    hwaccel: str = "auto",
) -> list[bytes]:
    """Decode up to max_frames frames as 32x32 grayscale (1024 bytes each).

    With start/span/fps, frames are sampled evenly across that window. Falls back to
    software decoding when hardware decoding fails or yields nothing.
    """
    pre_input: list[str] = []
    if start is not None and span is not None:
        pre_input = ["-ss", f"{start:.3f}", "-t", f"{span:.3f}"]
    vf_prefix = f"fps={fps:.6f}," if fps else ""

    def run(hw: list[str]) -> bytes:
        cmd = [
            "ffmpeg",
            "-v",
            "error",
            "-nostdin",
            *hw,
            "-threads",
            "2",
            *pre_input,
            "-i",
            path,
            "-an",
            "-sn",
            "-dn",
            "-vf",
            f"{vf_prefix}scale={FRAME_SIZE}:{FRAME_SIZE}:flags=area,format=gray",
            "-frames:v",
            str(max_frames),
            "-f",
            "rawvideo",
            "-",
        ]
        return subprocess.run(cmd, capture_output=True, timeout=DECODE_TIMEOUT, check=True).stdout

    hw = hwaccel_args(hwaccel)
    try:
        raw = run(hw)
        if not raw and hw:
            raw = run([])
    except subprocess.CalledProcessError:
        if not hw:
            raise
        raw = run([])
    return [raw[i : i + FRAME_PIXELS] for i in range(0, len(raw) - FRAME_PIXELS + 1, FRAME_PIXELS)]


def audio_fingerprint(path: str, length: int = 60) -> list[int] | None:
    """Raw chromaprint fingerprint of the first `length` seconds, or None (no fpcalc,
    no audio, or decode failure)."""
    try:
        out = subprocess.run(
            ["fpcalc", "-raw", "-length", str(length), path],
            capture_output=True,
            text=True,
            timeout=AUDIO_TIMEOUT,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    for line in out.stdout.splitlines():
        if line.startswith("FINGERPRINT="):
            values = [int(v) for v in line.split("=", 1)[1].split(",") if v]
            return values or None
    return None
