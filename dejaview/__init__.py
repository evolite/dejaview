"""dejaview: find duplicate videos and images even after re-encoding, resizing,
trimming, light cropping or renaming."""

from .fingerprint import (
    DEFAULT_FINGERPRINT_OPTIONS,
    FP_VERSION,
    Fingerprint,
    FingerprintOptions,
    compute_fingerprint,
)
from .match import (
    DEFAULT_MATCH_OPTIONS,
    Cluster,
    MatchOptions,
    best_first,
    cluster,
    compare_quality,
    duplicate_distance,
    duration_tolerance,
    find_matches,
)
from .phash import hamming, phash_image, phash_pixels
from .scan import UpdateStats, find_media, update_fingerprints
from .store import FingerprintStore

__version__ = "0.1.0"

__all__ = [
    "DEFAULT_FINGERPRINT_OPTIONS",
    "DEFAULT_MATCH_OPTIONS",
    "FP_VERSION",
    "Cluster",
    "Fingerprint",
    "FingerprintOptions",
    "FingerprintStore",
    "MatchOptions",
    "UpdateStats",
    "__version__",
    "best_first",
    "cluster",
    "compare_quality",
    "compute_fingerprint",
    "duplicate_distance",
    "duration_tolerance",
    "find_matches",
    "find_media",
    "hamming",
    "phash_image",
    "phash_pixels",
    "update_fingerprints",
]
