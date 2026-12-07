# dejaview

Find duplicate videos and images even when they have been **re-encoded, resized, trimmed, lightly cropped, watermarked or renamed**.

Byte hashes (MD5, SHA) only catch identical files. dejaview compares what the media *looks like* (and, for videos with sound, what it *sounds like*), so a 480p re-upload of a 1080p clip is still recognised as the same clip, and the better copy is kept.

> **Status:** this is the matching engine and a read-only command line tool. A [Stash](https://github.com/stashapp/stash) plugin built on it is in progress.

## How it works

For each file dejaview stores:

- **16 frame fingerprints**: frames sampled evenly between 5% and 95% of the clip, each shrunk to 32×32 grayscale and turned into a 64-bit perceptual hash (DCT pHash). Still images get one.
- **An audio fingerprint**, if [chromaprint](https://acoustid.org/chromaprint)'s `fpcalc` is installed and the clip has sound.
- Duration, resolution, bitrate.

Two files are duplicates when their durations are close (within 3%, at least 0.6 s) and their frame hashes differ by at most **8 bits out of 64** on average, allowing a frame of drift for trims. Frames that are almost a single colour (black, white, fades) are ignored. A difference of up to 12 bits still counts if the audio matches too, which catches crops and text overlays.

Typical distances on real clips:

| Pair | Distance |
|---|---|
| Same file / re-upload | 0–1 |
| Re-encoded or resized | 0–3 |
| Trimmed by a fraction of a second | ~6 |
| Cropped with a text overlay | ~11 (audio needed) |
| Unrelated clips | 28–32 |

Within a group of duplicates the **best copy** is: highest resolution (resolutions within 5% count as equal), then highest bitrate, then the one with audio, then the oldest file.

## Install

Needs Python 3.10+ and `ffmpeg`/`ffprobe` on the `PATH`. `fpcalc` (package `chromaprint`, `libchromaprint-tools` on Debian/Ubuntu) is optional.

```bash
pip install git+https://github.com/evolite/dejaview
```

## Command line

```bash
dejaview ~/Videos ~/Downloads/clips
```

```
KEEP          1920x1080   7638kb/s   60.1s clips/beach-sunset.mp4
  dup d= 0.0  1920x1080   6938kb/s   60.1s clips/beach-sunset (1).mp4
KEEP          1080x1920   4879kb/s   60.1s clips/city-timelapse.mp4
  dup d= 2.2  1080x1920   3897kb/s   60.1s downloads/timelapse_720p_reupload.mp4
```

The command **only lists** duplicates; it never moves or deletes anything. Fingerprints are cached (default `~/.cache/dejaview/fingerprints.db`), so later runs only process new or changed files. An interrupted run picks up where it stopped.

| Option | Default | |
|---|---|---|
| `--threshold` | `8` | Max average frame difference in bits (of 64). Lower is stricter |
| `--workers` | half the CPUs | Parallel fingerprint jobs |
| `--hwaccel` | `auto` | `auto` uses VAAPI when `/dev/dri/renderD128` exists, `none` disables it, or any ffmpeg `-hwaccel` name |
| `--db` | `~/.cache/dejaview/fingerprints.db` | Fingerprint cache |
| `--json` | | Print groups as JSON |

Speed is bound by video decoding: roughly one 30–60 s clip per second on a desktop CPU.

## Library

```python
from dejaview import FingerprintStore, cluster, find_media, update_fingerprints

with FingerprintStore("fingerprints.db") as store:
    update_fingerprints(store, find_media(["/media/clips"]))
    for group in cluster(store.all()):
        print("keep", group.keep.path)
        for dup in group.duplicates:
            print("  dup", dup.path, group.distances[dup.path])
```

Thresholds and the quality rule are set with `MatchOptions`; frame count and decoding with `FingerprintOptions`.

## Development

```bash
pip install -e '.[dev]'
pytest        # generates small test clips with ffmpeg
ruff check . && ruff format --check .
```

## License

MIT
