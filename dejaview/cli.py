"""dejaview command line: list duplicate groups in folders. Read-only: it never moves
or deletes media."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time

from . import __version__, media
from .fingerprint import FingerprintOptions
from .match import DEFAULT_MATCH_OPTIONS, MatchOptions, cluster
from .scan import find_media, update_fingerprints
from .store import FingerprintStore


def _default_db() -> str:
    cache = os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache")
    return os.path.join(cache, "dejaview", "fingerprints.db")


def _progress(label: str):
    start = time.time()

    def report(done: int, total: int) -> None:
        if not sys.stderr.isatty():
            return
        rate = done / max(time.time() - start, 0.001)
        eta = int((total - done) / rate) if rate else 0
        print(
            f"\r{label} {done}/{total} ({rate:.1f}/s, ETA {eta // 60}m{eta % 60:02d}s)   ",
            end="",
            file=sys.stderr,
            flush=True,
        )
        if done == total:
            print(file=sys.stderr)

    return report


def _describe(fp, root: str) -> str:
    rel = os.path.relpath(fp.path, root) if root else fp.path
    return f"{fp.width}x{fp.height} {fp.bitrate // 1000:>6}kb/s {fp.duration:6.1f}s {rel}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="dejaview",
        description="List duplicate videos/images in folders, even when re-encoded, resized, "
        "trimmed, lightly cropped or renamed. Never changes your media.",
    )
    parser.add_argument("folders", nargs="+", help="folders to scan (recursively)")
    parser.add_argument("--db", default=_default_db(), help="fingerprint database (default: %(default)s)")
    parser.add_argument(
        "--threshold",
        type=float,
        default=DEFAULT_MATCH_OPTIONS.threshold,
        help="max mean frame distance, bits of 64 (default: %(default)s)",
    )
    parser.add_argument("--workers", type=int, help="parallel fingerprint jobs (default: half the CPUs)")
    parser.add_argument("--hwaccel", default="auto", help="ffmpeg hwaccel: auto, none, or a name")
    parser.add_argument("--json", action="store_true", help="print groups as JSON")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    args = parser.parse_args(argv)

    missing = [t for t in ("ffmpeg", "ffprobe") if not media.have_tool(t)]
    if missing:
        parser.error(f"not found on PATH: {', '.join(missing)}")
    if not media.have_tool("fpcalc"):
        print("note: fpcalc (chromaprint) not found; audio matching is off", file=sys.stderr)

    os.makedirs(os.path.dirname(os.path.abspath(args.db)), exist_ok=True)
    roots = [os.path.abspath(f) for f in args.folders]
    with FingerprintStore(args.db) as store:
        stats = update_fingerprints(
            store,
            find_media(roots),
            FingerprintOptions(hwaccel=args.hwaccel),
            workers=args.workers,
            progress=_progress("Fingerprinting"),
            on_error=lambda path, err: print(f"\nerror: {path}: {err}", file=sys.stderr),
            prune=False,
        )
        in_scope = [fp for fp in store.all() if any(fp.path.startswith(r + os.sep) for r in roots)]
    groups = cluster(in_scope, MatchOptions(threshold=args.threshold), progress=_progress("Comparing"))

    root = os.path.commonpath(roots) if roots else ""
    if args.json:
        print(
            json.dumps(
                [
                    {
                        "keep": g.keep.path,
                        "duplicates": [
                            {"path": d.path, "distance": round(g.distances[d.path], 2)} for d in g.duplicates
                        ],
                    }
                    for g in groups
                ],
                indent=2,
            )
        )
    else:
        for g in groups:
            print(f"\nKEEP          {_describe(g.keep, root)}")
            for d in g.duplicates:
                print(f"  dup d={g.distances[d.path]:4.1f}  {_describe(d, root)}")
        print(
            f"\n{stats.files} files, {len(groups)} duplicate groups, "
            f"{sum(len(g.duplicates) for g in groups)} duplicates",
            file=sys.stderr,
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
