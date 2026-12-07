"""Deciding whether two fingerprints are the same content, and which copy is better."""

from __future__ import annotations

import functools
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field

from .fingerprint import Fingerprint


@dataclass(frozen=True, slots=True)
class MatchOptions:
    # Mean per-frame Hamming distance (bits out of 64) at or below which two videos match.
    # Re-encodes score 0-2, trims ~6, unrelated clips 28-32.
    threshold: float = 8.0
    # Up to threshold * audio_rescue_factor, a match also counts when the audio agrees
    # (catches crops and text overlays, which move the frame hashes more).
    audio_rescue_factor: float = 1.5
    audio_similarity: float = 0.85
    min_comparable_frames: int = 6
    # Pixel counts within this ratio count as the same resolution; bitrate decides then.
    same_resolution_ratio: float = 1.05


DEFAULT_MATCH_OPTIONS = MatchOptions()


def duration_tolerance(duration: float) -> float:
    return max(0.6, duration * 0.03)


def frame_distance(a: Sequence[int | None], b: Sequence[int | None], min_frames: int = 6) -> float | None:
    """Mean Hamming distance of two frame-hash sequences, allowing +-1 frame of drift
    (trims shift the sampled positions). None if too few frames are comparable."""
    dists = []
    for i, ha in enumerate(a):
        if ha is None:
            continue
        best = None
        for j in (i - 1, i, i + 1):
            if 0 <= j < len(b) and b[j] is not None:
                d = (ha ^ b[j]).bit_count()
                if best is None or d < best:
                    best = d
        if best is not None:
            dists.append(best)
    if not dists or len(dists) < min(min_frames, len(a), len(b)):
        return None
    return sum(dists) / len(dists)


def audio_similarity(a: Sequence[int] | None, b: Sequence[int] | None, max_offset: int = 8) -> float:
    """Best bit agreement (0..1) of two raw chromaprints over small offsets. Low-entropy
    prints (silence, a single tone) score 0 so they never vouch for a match."""
    if not a or not b or len(set(a)) < len(a) // 4 or len(set(b)) < len(b) // 4:
        return 0.0
    best = 0.0
    for offset in range(-max_offset, max_offset + 1):
        pairs = [(a[i], b[i + offset]) for i in range(len(a)) if 0 <= i + offset < len(b)]
        if len(pairs) < 20:
            continue
        errors = sum((x ^ y).bit_count() for x, y in pairs)
        best = max(best, 1 - errors / (32 * len(pairs)))
    return best


def quick_reject(fa: Fingerprint, fb: Fingerprint, options: MatchOptions = DEFAULT_MATCH_OPTIONS) -> bool:
    """Cheap middle-frame check that rules out most non-matches before the full comparison."""
    mid = len(fa.frames) // 2
    if len(fa.frames) < 3 or len(fb.frames) <= mid + 1 or fa.frames[mid] is None:
        return False
    candidates = [h for h in fb.frames[mid - 1 : mid + 2] if h is not None]
    if not candidates:
        return False
    limit = max(20, options.threshold * 2.5)
    return min((fa.frames[mid] ^ h).bit_count() for h in candidates) > limit


def duplicate_distance(fa: Fingerprint, fb: Fingerprint, options: MatchOptions = DEFAULT_MATCH_OPTIONS) -> float | None:
    """The frame distance if fa and fb are the same content, else None."""
    if (fa.duration == 0) != (fb.duration == 0):
        return None
    if abs(fa.duration - fb.duration) > duration_tolerance(max(fa.duration, fb.duration)):
        return None
    dist = frame_distance(fa.frames, fb.frames, options.min_comparable_frames)
    if dist is None:
        return None
    if dist <= options.threshold:
        return dist
    if (
        dist <= options.threshold * options.audio_rescue_factor
        and audio_similarity(fa.audio, fb.audio) >= options.audio_similarity
    ):
        return dist
    return None


def compare_quality(a: Fingerprint, b: Fingerprint, options: MatchOptions = DEFAULT_MATCH_OPTIONS) -> int:
    """Positive if a is the better copy: resolution (near-equal counts as equal), then
    bitrate, then having audio, then the older file."""
    pa, pb = a.pixels, b.pixels
    if max(pa, pb) > options.same_resolution_ratio * min(pa, pb):
        return 1 if pa > pb else -1
    for x, y in (
        (a.bitrate, b.bitrate),
        (int(a.has_audio), int(b.has_audio)),
        (-(a.mtime or 0), -(b.mtime or 0)),
        (pa, pb),
    ):
        if x != y:
            return 1 if x > y else -1
    return 0


def best_first(members: Iterable[Fingerprint], options: MatchOptions = DEFAULT_MATCH_OPTIONS) -> list[Fingerprint]:
    return sorted(members, key=functools.cmp_to_key(lambda a, b: compare_quality(a, b, options)), reverse=True)


def find_matches(
    fp: Fingerprint, candidates: Iterable[Fingerprint], options: MatchOptions = DEFAULT_MATCH_OPTIONS
) -> list[tuple[Fingerprint, float]]:
    """Candidates that duplicate fp, closest first."""
    found = []
    for other in candidates:
        if other.path == fp.path or quick_reject(fp, other, options):
            continue
        dist = duplicate_distance(fp, other, options)
        if dist is not None:
            found.append((other, dist))
    return sorted(found, key=lambda pair: pair[1])


@dataclass(slots=True)
class Cluster:
    members: list[Fingerprint]  # best copy first
    distances: dict[str, float] = field(default_factory=dict)  # path -> closest link distance

    @property
    def keep(self) -> Fingerprint:
        return self.members[0]

    @property
    def duplicates(self) -> list[Fingerprint]:
        return self.members[1:]


ProgressFn = Callable[[int, int], None]


def cluster(
    fps: Iterable[Fingerprint], options: MatchOptions = DEFAULT_MATCH_OPTIONS, progress: ProgressFn | None = None
) -> list[Cluster]:
    """Group fingerprints into duplicate clusters (union-find over a duration-sorted sweep)."""
    items = sorted(fps, key=lambda f: f.duration)
    total = len(items)
    parent = list(range(total))
    link_distance: dict[str, float] = {}

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i, fa in enumerate(items):
        if progress and i % 500 == 0:
            progress(i, total)
        for j in range(i + 1, total):
            fb = items[j]
            if fb.duration - fa.duration > duration_tolerance(fb.duration):
                break
            if quick_reject(fa, fb, options):
                continue
            dist = duplicate_distance(fa, fb, options)
            if dist is None:
                continue
            ri, rj = find(i), find(j)
            if ri != rj:
                parent[rj] = ri
            for path in (fa.path, fb.path):
                link_distance[path] = min(link_distance.get(path, dist), dist)
    if progress:
        progress(total, total)

    groups: dict[int, list[Fingerprint]] = {}
    for i in range(total):
        groups.setdefault(find(i), []).append(items[i])
    return [
        Cluster(best_first(members, options), {m.path: link_distance.get(m.path, 0.0) for m in members})
        for members in groups.values()
        if len(members) > 1
    ]
