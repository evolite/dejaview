"""Synthetic test media, generated once per session with ffmpeg."""

import shutil
import subprocess

import pytest

needs_ffmpeg = pytest.mark.skipif(
    not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="ffmpeg/ffprobe not installed"
)


def _ffmpeg(*args):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *args], check=True)


@pytest.fixture(scope="session")
def clips(tmp_path_factory):
    """original: 12 s 640x360 slow mandelbrot zoom with audio. Variants of it, plus unrelated clips.
    (A slow source like real footage: fast test patterns change too much in a 0.4 s trim.)"""
    if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
        pytest.skip("ffmpeg/ffprobe not installed")
    d = tmp_path_factory.mktemp("media")
    paths = {
        name: str(d / f"{name}.mp4")
        for name in ("original", "reencoded", "trimmed", "unrelated", "unrelated_same_length")
    }
    x264 = ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac"]
    _ffmpeg(
        "-f",
        "lavfi",
        "-t",
        "12",
        "-i",
        "mandelbrot=size=640x360:rate=25",
        "-f",
        "lavfi",
        "-i",
        "anoisesrc=d=12:c=pink:seed=7",
        *x264,
        "-crf",
        "18",
        "-shortest",
        paths["original"],
    )
    _ffmpeg("-i", paths["original"], "-vf", "scale=320:180", *x264, "-crf", "35", paths["reencoded"])
    _ffmpeg("-ss", "0.4", "-i", paths["original"], *x264, "-crf", "23", paths["trimmed"])
    _ffmpeg(
        "-f",
        "lavfi",
        "-i",
        "testsrc2=size=640x360:rate=25:duration=12",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        paths["unrelated"],
    )
    _ffmpeg(
        "-f",
        "lavfi",
        "-i",
        "life=size=640x360:rate=25:mold=10:ratio=0.5:seed=3",
        "-t",
        "12",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        paths["unrelated_same_length"],
    )
    still = str(d / "still.png")
    _ffmpeg("-f", "lavfi", "-i", "testsrc2=size=320x240", "-frames:v", "1", still)
    paths["still"] = still
    return paths
