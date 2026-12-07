"""Keeping a store's fingerprints in step with a set of files."""

from __future__ import annotations

import concurrent.futures
import os
import subprocess
from collections.abc import Callable, Iterable
from dataclasses import dataclass

from .fingerprint import DEFAULT_FINGERPRINT_OPTIONS, Fingerprint, FingerprintOptions, compute_fingerprint
from .store import FingerprintStore, _state_matches

MEDIA_EXTENSIONS = (".mp4", ".m4v", ".mov", ".mkv", ".webm", ".avi", ".wmv", ".jpg", ".jpeg", ".png", ".gif", ".webp")
COMMIT_EVERY = 50

FileStates = dict[str, tuple[int, float]]  # path -> (size, mtime)
ProgressFn = Callable[[int, int], None]
ErrorFn = Callable[[str, Exception], None]


@dataclass(slots=True)
class UpdateStats:
    files: int = 0
    fingerprinted: int = 0
    errors: int = 0
    stale_removed: int = 0


def find_media(roots: Iterable[str], extensions: tuple[str, ...] = MEDIA_EXTENSIONS) -> FileStates:
    """Every media file under the given folders (recursively), with its size and mtime."""
    files: FileStates = {}
    for root in roots:
        for dirpath, _dirnames, filenames in os.walk(root):
            for name in filenames:
                if name.lower().endswith(extensions):
                    path = os.path.join(dirpath, name)
                    try:
                        st = os.stat(path)
                    except OSError:
                        continue
                    files[path] = (st.st_size, st.st_mtime)
    return files


def _fingerprint(path: str, options: FingerprintOptions) -> tuple[str, Fingerprint | None, Exception | None]:
    try:
        return path, compute_fingerprint(path, options), None
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        return path, None, e


def update_fingerprints(
    store: FingerprintStore,
    files: FileStates,
    options: FingerprintOptions = DEFAULT_FINGERPRINT_OPTIONS,
    *,
    workers: int | None = None,
    progress: ProgressFn | None = None,
    on_error: ErrorFn | None = None,
    prune: bool = True,
) -> UpdateStats:
    """Fingerprint new or changed files and (with prune) forget files no longer present.
    Commits as it goes, so an interrupted run resumes where it stopped."""
    known = store.file_states()
    stats = UpdateStats(files=len(files))
    if prune:
        stale = [p for p in known if p not in files]
        store.remove(stale)
        store.commit()
        stats.stale_removed = len(stale)
    todo = [p for p, (size, mtime) in files.items() if p not in known or not _state_matches(known[p], size, mtime)]
    if not todo:
        return stats
    workers = workers or max(1, (os.cpu_count() or 2) // 2)
    # Threads suffice: the work happens in ffmpeg/fpcalc subprocesses and the hashing is short.
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        results = pool.map(lambda p: _fingerprint(p, options), todo)
        for done, (path, fp, err) in enumerate(results, 1):
            if fp is not None:
                store.put(fp)
                stats.fingerprinted += 1
            else:
                stats.errors += 1
                if on_error:
                    on_error(path, err)
            if done % COMMIT_EVERY == 0 or done == len(todo):
                store.commit()
                if progress:
                    progress(done, len(todo))
    return stats
