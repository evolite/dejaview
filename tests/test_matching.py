"""Unit tests that need no media files."""

import random

from dejaview import Fingerprint, MatchOptions, best_first, cluster, compare_quality, duplicate_distance
from dejaview.match import audio_similarity, frame_distance, quick_reject
from dejaview.phash import phash_pixels


def fp(path, frames, *, duration=10.0, w=1920, h=1080, bitrate=8_000_000, audio=None, mtime=0.0):
    return Fingerprint(
        path=path,
        size=1,
        mtime=mtime,
        duration=duration,
        width=w,
        height=h,
        bitrate=bitrate,
        has_audio=audio is not None,
        thumb=frames[0],
        frames=frames,
        audio=audio,
    )


def rand_frames(seed, n=16):
    rng = random.Random(seed)
    return [rng.getrandbits(64) for _ in range(n)]


def flip(h, bits):
    for b in bits:
        h ^= 1 << b
    return h


def test_phash_flat_frame_is_none():
    assert phash_pixels([128] * 1024) is None


def test_phash_is_stable_under_small_noise():
    rng = random.Random(1)
    base = [(x * 7 + y * 3) % 256 for y in range(32) for x in range(32)]
    noisy = [min(255, max(0, p + rng.randint(-4, 4))) for p in base]
    assert (phash_pixels(base) ^ phash_pixels(noisy)).bit_count() <= 4


def test_frame_distance_tolerates_one_frame_drift():
    frames = rand_frames(1, 17)
    a, shifted = frames[:16], frames[1:]  # same content, sampled one frame later
    assert frame_distance(a, shifted) < 4  # only the edge frame has no partner
    assert frame_distance(a, shifted, min_frames=6) is not None


def test_frame_distance_none_when_too_few_frames():
    assert (
        frame_distance([1, None, None, None, None, None, None, None], [1, None, None, None, None, None, None, None])
        is None
    )


def test_duplicate_and_unrelated():
    a = rand_frames(1)
    near = [flip(h, (3, 17)) for h in a]
    assert duplicate_distance(fp("a", a), fp("b", near)) == 2
    assert duplicate_distance(fp("a", a), fp("c", rand_frames(2))) is None


def test_duration_mismatch_is_not_a_duplicate():
    a = rand_frames(1)
    assert duplicate_distance(fp("a", a, duration=10), fp("b", a, duration=20)) is None
    assert duplicate_distance(fp("a", a, duration=10), fp("b", a, duration=0)) is None


def test_audio_rescues_a_borderline_match():
    a = rand_frames(1)
    borderline = [flip(h, range(10)) for h in a]  # distance 10: over 8, within 8 * 1.5
    rng = random.Random(5)
    audio = [rng.getrandbits(32) for _ in range(200)]
    assert duplicate_distance(fp("a", a), fp("b", borderline)) is None
    assert duplicate_distance(fp("a", a, audio=audio), fp("b", borderline, audio=audio)) == 10


def test_low_entropy_audio_never_vouches():
    assert audio_similarity([7] * 200, [7] * 200) == 0.0


def test_quick_reject_only_rejects_far_middles():
    a = rand_frames(1)
    assert not quick_reject(fp("a", a), fp("b", a))
    assert quick_reject(fp("a", a), fp("b", [h ^ (2**64 - 1) for h in a]))


def test_quality_prefers_resolution_then_bitrate():
    hd = fp("hd", [1], w=1920, h=1080, bitrate=3_000_000)
    sd = fp("sd", [1], w=1280, h=720, bitrate=9_000_000)
    assert compare_quality(hd, sd) > 0
    # Within 5% of the pixels, bitrate decides: 1922x1080 does not beat a sharper 1920x1080.
    wide = fp("wide", [1], w=1922, h=1080, bitrate=5_725_000)
    sharp = fp("sharp", [1], w=1920, h=1080, bitrate=7_132_000)
    assert compare_quality(sharp, wide) > 0
    assert best_first([wide, sd, sharp])[0] is sharp


def test_quality_tiebreak_audio_then_older():
    silent = fp("s", [1])
    loud = fp("l", [1], audio=[1, 2, 3])
    assert compare_quality(loud, silent) > 0
    old, new = fp("o", [1], mtime=1.0), fp("n", [1], mtime=2.0)
    assert compare_quality(old, new) > 0


def test_cluster_groups_transitively_and_keeps_best():
    a = rand_frames(1)
    copies = [
        fp("low", a, w=640, h=360),
        fp("hd", [flip(h, (1,)) for h in a]),
        fp("mid", [flip(h, (2, 3)) for h in a], w=1280, h=720),
    ]
    other = fp("other", rand_frames(9))
    groups = cluster([*copies, other])
    assert len(groups) == 1
    assert groups[0].keep.path == "hd"
    assert {d.path for d in groups[0].duplicates} == {"low", "mid"}


def test_threshold_is_configurable():
    a = rand_frames(1)
    b = [flip(h, range(5)) for h in a]
    assert duplicate_distance(fp("a", a), fp("b", b), MatchOptions(threshold=4)) is None
    assert duplicate_distance(fp("a", a), fp("b", b), MatchOptions(threshold=5)) == 5
