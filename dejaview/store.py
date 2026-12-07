"""SQLite storage for fingerprints."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable
from types import TracebackType

from .fingerprint import FP_VERSION, Fingerprint

SCHEMA = """
CREATE TABLE IF NOT EXISTS fingerprints (
    path        TEXT PRIMARY KEY,
    size        INTEGER,
    mtime       REAL,
    duration    REAL,
    width       INTEGER,
    height      INTEGER,
    bitrate     INTEGER,
    has_audio   INTEGER,
    thumb_phash TEXT,
    video_phash TEXT,
    audio_fp    TEXT,
    version     INTEGER
);
CREATE INDEX IF NOT EXISTS idx_fingerprints_duration ON fingerprints(duration);
"""

_COLUMNS = "path, size, mtime, duration, width, height, bitrate, has_audio, thumb_phash, video_phash, audio_fp"


def _encode_hash(value: int | None) -> str | None:
    return None if value is None else f"{value:016x}"


def _decode_hash(text: str | None) -> int | None:
    return None if not text or text == "-" else int(text, 16)


def to_row(fp: Fingerprint) -> tuple:
    return (
        fp.path,
        fp.size,
        fp.mtime,
        fp.duration,
        fp.width,
        fp.height,
        fp.bitrate,
        int(fp.has_audio),
        _encode_hash(fp.thumb),
        ",".join(_encode_hash(h) or "-" for h in fp.frames),
        ",".join(str(v) for v in fp.audio) if fp.audio else None,
        FP_VERSION,
    )


def from_row(row: tuple) -> Fingerprint:
    path, size, mtime, duration, width, height, bitrate, has_audio, thumb, video, audio = row[:11]
    return Fingerprint(
        path=path,
        size=size or 0,
        mtime=mtime or 0.0,
        duration=duration or 0.0,
        width=width or 0,
        height=height or 0,
        bitrate=bitrate or 0,
        has_audio=bool(has_audio),
        thumb=_decode_hash(thumb),
        frames=[_decode_hash(h) for h in video.split(",")] if video else [],
        audio=[int(v) for v in audio.split(",")] if audio else None,
    )


class FingerprintStore:
    """Fingerprints keyed by path. Pass a file path, or an open connection to share
    a database with other tables (the store then never closes it)."""

    def __init__(self, db: str | sqlite3.Connection):
        if isinstance(db, sqlite3.Connection):
            self.conn, self._owned = db, False
        else:
            self.conn, self._owned = sqlite3.connect(db), True
            self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    def __enter__(self) -> FingerprintStore:
        return self

    def __exit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None
    ) -> None:
        self.close()

    def close(self) -> None:
        if self._owned:
            self.conn.commit()
            self.conn.close()

    def commit(self) -> None:
        self.conn.commit()

    def put(self, fp: Fingerprint) -> None:
        self.conn.execute(
            f"INSERT OR REPLACE INTO fingerprints ({_COLUMNS}, version) VALUES ({', '.join('?' * 12)})",
            to_row(fp),
        )

    def get(self, path: str) -> Fingerprint | None:
        row = self.conn.execute(f"SELECT {_COLUMNS} FROM fingerprints WHERE path = ?", (path,)).fetchone()
        return from_row(row) if row else None

    def remove(self, paths: Iterable[str]) -> None:
        self.conn.executemany("DELETE FROM fingerprints WHERE path = ?", [(p,) for p in paths])

    def all(self) -> list[Fingerprint]:
        return [from_row(r) for r in self.conn.execute(f"SELECT {_COLUMNS} FROM fingerprints")]

    def in_duration_range(self, low: float, high: float) -> list[Fingerprint]:
        rows = self.conn.execute(f"SELECT {_COLUMNS} FROM fingerprints WHERE duration BETWEEN ? AND ?", (low, high))
        return [from_row(r) for r in rows]

    def file_states(self) -> dict[str, tuple[int, float, int]]:
        """path -> (size, mtime, version) for every stored fingerprint."""
        rows = self.conn.execute("SELECT path, size, mtime, version FROM fingerprints")
        return {p: (s or 0, m or 0.0, v or 0) for p, s, m, v in rows}

    def is_current(self, path: str, size: int, mtime: float) -> bool:
        row = self.conn.execute("SELECT size, mtime, version FROM fingerprints WHERE path = ?", (path,)).fetchone()
        return row is not None and _state_matches(row, size, mtime)


def _state_matches(state: tuple, size: int, mtime: float) -> bool:
    stored_size, stored_mtime, version = state
    return stored_size == size and abs((stored_mtime or 0) - mtime) <= 1 and (version or 0) >= FP_VERSION
