"""End-to-end tests on generated clips (skipped without ffmpeg)."""

import json
import os
import shutil

import pytest

from dejaview import FingerprintOptions, FingerprintStore, cluster, compute_fingerprint, update_fingerprints
from dejaview.cli import main
from dejaview.match import duplicate_distance
from dejaview.scan import find_media

SOFTWARE = FingerprintOptions(hwaccel="none")


@pytest.fixture(scope="module")
def fps(clips):
    return {name: compute_fingerprint(path, SOFTWARE) for name, path in clips.items()}


def test_metadata(fps):
    orig = fps["original"]
    assert (orig.width, orig.height) == (640, 360)
    assert 11.5 < orig.duration < 12.5
    assert orig.has_audio
    assert len(orig.frames) == 16
    assert sum(h is not None for h in orig.frames) >= 12


def test_still_image(fps):
    still = fps["still"]
    assert still.duration == 0
    assert len(still.frames) == 1
    assert still.thumb is not None


@pytest.mark.parametrize("variant", ["reencoded", "trimmed"])
def test_variants_match_original(fps, variant):
    dist = duplicate_distance(fps["original"], fps[variant])
    assert dist is not None, variant
    assert dist <= 8


@pytest.mark.parametrize("other", ["unrelated", "unrelated_same_length", "still"])
def test_unrelated_do_not_match(fps, other):
    assert duplicate_distance(fps["original"], fps[other]) is None


@pytest.mark.skipif(not shutil.which("fpcalc"), reason="fpcalc not installed")
def test_audio_fingerprint_present(fps):
    assert fps["original"].audio
    assert fps["unrelated"].audio is None  # no audio stream


def test_store_round_trip_and_resume(clips, tmp_path):
    db = str(tmp_path / "fp.db")
    files = find_media([os.path.dirname(clips["original"])])
    with FingerprintStore(db) as store:
        first = update_fingerprints(store, files, SOFTWARE, workers=2)
        assert first.fingerprinted == len(files) == 6
        again = update_fingerprints(store, files, SOFTWARE, workers=2)
        assert again.fingerprinted == 0
        stored = store.get(clips["original"])
        fresh = compute_fingerprint(clips["original"], SOFTWARE)
        assert stored.frames == fresh.frames
        assert stored.thumb == fresh.thumb
        groups = cluster(store.all())
    assert len(groups) == 1
    assert groups[0].keep.path == clips["original"]
    assert {d.path for d in groups[0].duplicates} == {clips["reencoded"], clips["trimmed"]}


def test_prune_forgets_missing_files(clips, tmp_path):
    with FingerprintStore(str(tmp_path / "fp.db")) as store:
        update_fingerprints(store, find_media([os.path.dirname(clips["original"])]), SOFTWARE)
        stats = update_fingerprints(store, {}, SOFTWARE)
        assert stats.stale_removed == 6
        assert store.all() == []


def test_cli_json(clips, tmp_path, capsys):
    folder = os.path.dirname(clips["original"])
    assert main([folder, "--db", str(tmp_path / "cli.db"), "--json", "--hwaccel", "none"]) == 0
    groups = json.loads(capsys.readouterr().out)
    assert len(groups) == 1
    assert groups[0]["keep"] == clips["original"]
    assert len(groups[0]["duplicates"]) == 2
