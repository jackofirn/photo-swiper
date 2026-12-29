"""Decisions, Undo and moves, kept in SQLite. Knows nothing about where the photos live: see sources/base.py.

A swipe only writes a row. A move is written down first ("pending"), then done, then marked done, so whatever
interrupts it, the next start can look at both ends and finish or cancel it.
"""
from __future__ import annotations

import json
import logging
import random
import sqlite3
import threading
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path

from .sources.base import Changed, Listed, Missing, Photo, Source, SourceError

SCHEMA = """
CREATE TABLE IF NOT EXISTS photos (
    id        INTEGER PRIMARY KEY,
    ref       TEXT NOT NULL,              -- the source's id for it (a folder: its path in the library)
    version   TEXT NOT NULL,              -- of the picture that is or was shown
    time      REAL NOT NULL,
    extra     TEXT NOT NULL DEFAULT '{}',
    shuffle   INTEGER NOT NULL,
    present   INTEGER NOT NULL DEFAULT 1, -- 0: not there at the last look
    decision  TEXT CHECK (decision IN ('keep', 'remove')),
    swiped    INTEGER UNIQUE,             -- 1, 2, 3...: the order Undo walks back
    trash_ref TEXT,                       -- where it is now, once moved
    moved_at  TEXT,
    pending   TEXT                        -- a move that was planned and not yet confirmed (JSON)
);
CREATE UNIQUE INDEX IF NOT EXISTS photos_ref ON photos (ref) WHERE trash_ref IS NULL;
CREATE INDEX IF NOT EXISTS photos_open ON photos (shuffle) WHERE decision IS NULL;
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""
ORDERS = {"shuffle": "shuffle, id", "newest": "time DESC, id", "oldest": "time, id", "name": "ref, id"}
OPEN = "decision IS NULL AND present AND trash_ref IS NULL"
QUEUED = "decision = 'remove' AND trash_ref IS NULL"


class Busy(Exception):
    """Another copy of the app has this library open."""


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


class Library:
    def __init__(self, source: Source, state: str | Path, order: str = "shuffle"):
        self.source, self.state, self.order = source, Path(state), ORDERS[order]
        self.scanning, self.scan_error, self._closing = False, "", False
        self._db = threading.RLock()        # one statement or transaction at a time
        self._act = threading.RLock()       # one swipe, undo, move or restore at a time
        self._scan = threading.Lock()
        try:
            if self.state.is_symlink():
                raise SourceError(f"{self.state} is a link; remove it first.")
            self.state.mkdir(parents=True, exist_ok=True)
            for name in ("lock", "state.db", "log.jsonl"):
                if (self.state / name).is_symlink():
                    raise SourceError(f"{self.state / name} is a link; remove it first.")
            # An open transaction on a file of its own is a lock that also disappears when the process dies.
            self._lock = sqlite3.connect(self.state / "lock", timeout=0, isolation_level=None, check_same_thread=False)
            try:
                self._lock.execute("BEGIN EXCLUSIVE")
            except sqlite3.OperationalError:
                self._lock.close()
                raise Busy("Photo Swiper is already open for this library. Close it first.") from None
            self.con = sqlite3.connect(self.state / "state.db", check_same_thread=False)
        except (OSError, sqlite3.OperationalError) as e:
            raise SourceError(f"Can't write to {self.state}: {e}") from e
        self.con.row_factory = sqlite3.Row
        self.con.execute("PRAGMA synchronous = FULL")
        self.con.executescript(SCHEMA)
        self._recover()

    def close(self) -> None:
        self._closing = True
        self._scan.acquire(timeout=3)       # let a running scan stop first
        with self._act, self._db:
            self.con.close()
            self._lock.close()

    # ---- small helpers ------------------------------------------------------------------
    def _all(self, sql: str, *args) -> list[sqlite3.Row]:
        with self._db:
            return self.con.execute(sql, args).fetchall()

    def _write(self, sql: str, *args) -> None:
        with self._db, self.con:
            self.con.execute(sql, args)

    def _row(self, id: int) -> sqlite3.Row:
        rows = self._all("SELECT * FROM photos WHERE id = ?", id)
        if not rows:
            raise Missing("That photo is not in this library.")
        return rows[0]

    @staticmethod
    def _photo(row) -> Photo:
        return Photo(row["id"], row["ref"], row["version"], row["time"], json.loads(row["extra"]), row["trash_ref"])

    def log(self, event: str, **about) -> None:
        """The log is for people to read; the database is what counts, so a full disk here stops nothing."""
        try:
            with open(self.state / "log.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps({"at": _now(), "event": event, **about}, ensure_ascii=False) + "\n")
        except OSError as e:
            logging.getLogger(__name__).warning("Could not write the log: %s", e)

    def meta(self, key: str, value: str | None = None) -> str:
        if value is not None:
            self._write("INSERT OR REPLACE INTO meta VALUES (?, ?)", key, value)
            return value
        rows = self._all("SELECT value FROM meta WHERE key = ?", key)
        return rows[0][0] if rows else ""

    # ---- finding photos -----------------------------------------------------------------
    def scan(self) -> None:
        """Read the library again. Decisions stay, unless the picture itself changed: then it is asked again."""
        with self._scan:
            if not self._closing:
                self._read_all()

    def _read_all(self) -> None:
        try:
            self.scanning, self.scan_error = True, ""
            before = {r["id"] for r in self._all("SELECT id FROM photos WHERE present AND trash_ref IS NULL")}
            seen, chunk = set(), []
            for item in self.source.scan():
                if self._closing:
                    return
                chunk.append(item)
                if len(chunk) == 500:
                    seen |= self._listed(chunk)
                    chunk = []
            seen |= self._listed(chunk)
            if self.source.complete():
                for id in before - seen:            # look again: it may have been moved or restored meanwhile
                    row = self._row(id)
                    if row["trash_ref"] is None and self.source.current(self._photo(row)) is None:
                        self._write("UPDATE photos SET present = 0 WHERE id = ?", id)
        except SourceError as e:
            self.scan_error = str(e)
        finally:
            self.scanning = False

    def _listed(self, items: Iterable[Listed]) -> set[int]:
        ids = set()
        with self._db, self.con:
            for i in items:
                ids.add(self.con.execute(
                    "INSERT INTO photos (ref, version, time, extra, shuffle) VALUES (?, ?, ?, ?, ?) "
                    "ON CONFLICT (ref) WHERE trash_ref IS NULL DO UPDATE SET present = 1, "
                    "decision = CASE WHEN version = excluded.version THEN decision END, "
                    "swiped = CASE WHEN version = excluded.version THEN swiped END, "
                    "version = excluded.version, time = excluded.time, extra = excluded.extra RETURNING id",
                    (i.ref, i.version, i.time, json.dumps(i.extra), random.getrandbits(53))).fetchone()[0])
        return ids

    def _refreshed(self, row) -> sqlite3.Row | None:
        """The row, brought up to date with the photo as it is now; None if it is gone."""
        now = self.source.current(self._photo(row))
        if now is None:
            self._write("UPDATE photos SET present = 0 WHERE id = ?", row["id"])
            return None
        if now != row["version"]:
            self._write("UPDATE photos SET version = ?, decision = NULL, swiped = NULL WHERE id = ?", now, row["id"])
            return self._row(row["id"])
        return row

    # ---- the deck -----------------------------------------------------------------------
    def card(self, row) -> dict:
        photo = self._photo(row)
        return {"id": row["id"], "v": row["version"], **self.source.details(photo)}

    def deck(self, have: Iterable[int] = (), n: int = 12) -> list[dict]:
        """The next photos to swipe, leaving out those the page already holds."""
        have, cards = set(have), []
        while len(cards) < n:
            marks = ",".join("?" * len(have))
            rows = self._all(f"SELECT * FROM photos WHERE {OPEN} AND id NOT IN ({marks}) "
                             f"ORDER BY {self.order} LIMIT ?", *have, n - len(cards))
            if not rows:
                break
            for row in rows:
                have.add(row["id"])
                fresh = self._refreshed(row)
                if fresh:
                    cards.append(self.card(fresh))
        return cards

    def swipe(self, id: int, version: str, decision: str) -> None:
        if decision not in ("keep", "remove"):
            raise ValueError("keep or remove")
        with self._act:
            row = self._settled(self._row(id))
            if row["trash_ref"]:
                raise SourceError("That photo has already been moved.")
            if row["pending"]:
                raise SourceError(f"That photo may already be in {self.source.trash_label}. Restore it first.")
            now = self._refreshed(row)
            if now is None:
                raise Missing("That photo is no longer in the library.")
            if now["version"] != version:
                raise Changed("That photo changed after it was shown, so nothing was decided. Look at it again.")
            if row["decision"] != decision:
                self._write("UPDATE photos SET decision = ?, swiped = "
                            "(SELECT COALESCE(MAX(swiped), 0) + 1 FROM photos) WHERE id = ?", decision, id)

    def undo(self) -> dict | None:
        """Take back the last swipe; a photo already in the trash is moved back first."""
        with self._act:
            rows = self._all("SELECT * FROM photos WHERE swiped IS NOT NULL ORDER BY swiped DESC LIMIT 1")
            if not rows:
                return None
            row, restored = self._settled(rows[0]), False
            if row["trash_ref"] or row["pending"]:
                try:
                    self._restore([row], then=None)
                except Missing:
                    self._write("UPDATE photos SET swiped = NULL WHERE id = ?", row["id"])   # don't get stuck on it
                    raise
                restored = True
            self._write("UPDATE photos SET decision = NULL, swiped = NULL WHERE id = ?", row["id"])
            fresh = self._refreshed(self._row(row["id"]))
            if fresh is None:
                raise Missing("That photo is no longer in the library. The swipe was taken back.")
            return {**self.card(fresh), "restored": restored}

    # ---- moving -------------------------------------------------------------------------
    def _plan(self, op: str, then: str | None = None):
        def plan(photo: Photo, end: str) -> None:
            start = photo.trash_ref if op == "restore" and photo.trash_ref else photo.ref
            version = photo.version if op == "trash" else self.source.current(photo) or ""
            self._write("UPDATE photos SET pending = ? WHERE id = ?",
                        json.dumps({"op": op, "start": start, "end": end, "version": version, "then": then}), photo.id)
        return plan

    def _finish(self, row, op: str, end: str, then: str | None, event: str | None = None) -> None:
        if op == "trash":
            self._write("UPDATE photos SET trash_ref = ?, moved_at = ?, pending = NULL WHERE id = ?",
                        end, _now(), row["id"])
            self.log(event or "moved to trash", photo=row["ref"], trash=end)
            return
        with self._db, self.con:
            # a leftover row for a file that used to be at that path gives way
            self.con.execute("DELETE FROM photos WHERE ref = ? AND trash_ref IS NULL AND id <> ?", (end, row["id"]))
            self.con.execute("UPDATE photos SET ref = ?, trash_ref = NULL, moved_at = NULL, pending = NULL, present = 1, "
                             "decision = ?, swiped = NULL WHERE id = ?", (end, then, row["id"]))
        self.log(event or "restored", photo=end, trash=row["trash_ref"])

    def _settled(self, row) -> sqlite3.Row:
        """The row after sorting out an interrupted move, if it has one."""
        if not row["pending"]:
            return row
        p = json.loads(row["pending"])
        outcome = self.source.settle(p["start"], p["end"], p["version"])
        if outcome == "done":
            self._finish(row, p["op"], p["end"], p["then"], f"finished an interrupted {p['op']}")
        elif outcome in ("undone", "gone"):
            self._write("UPDATE photos SET pending = NULL WHERE id = ?", row["id"])
            self.log(f"cancelled an interrupted {p['op']}", photo=row["ref"], outcome=outcome)
        return self._row(row["id"])

    def _recover(self) -> None:
        for row in self._all("SELECT * FROM photos WHERE pending IS NOT NULL"):
            try:
                self._settled(row)
            except SourceError as e:
                self.log("could not check an interrupted move", photo=row["ref"], reason=str(e))

    def _run(self, op: str, rows: list, then: str | None = None) -> None:
        photos = [self._photo(r) for r in rows]
        try:
            ends = getattr(self.source, op)(photos, self._plan(op, then))
        except SourceError:
            for row in rows:
                self._settled(self._row(row["id"]))
            raise
        for row, end in zip(rows, ends, strict=True):
            self._finish(row, op, end, then)

    def _restore(self, rows: list, then: str | None) -> None:
        self._run("restore", rows, then)

    def _batches(self, rows: list):
        for i in range(0, len(rows), self.source.batch):
            yield rows[i:i + self.source.batch]

    def move(self, confirmed: Iterable[tuple[int, str]]) -> dict:
        """Move exactly these photos to the trash: each must be queued and still the version that was reviewed."""
        moved, skipped, ready = 0, [], []
        with self._act:
            for id, version in dict(confirmed).items():
                rows = self._all("SELECT * FROM photos WHERE id = ?", id)
                row = self._settled(rows[0]) if rows else None
                if row is None or row["trash_ref"] or row["decision"] != "remove":
                    skipped.append({"id": id, "reason": "It is not in the queue any more."})
                elif row["version"] != version:
                    skipped.append({"id": id, "reason": "It changed after it was reviewed."})
                else:
                    ready.append(row)
            for part in self._batches(ready):
                try:
                    self._run("trash", part)
                    moved += len(part)
                except (Changed, Missing) as e:
                    for row in part:
                        self._refreshed(row)        # back to the deck, or out of it
                        skipped.append({"id": row["id"], "reason": str(e)})
                except SourceError as e:
                    skipped += [{"id": row["id"], "reason": str(e)} for row in part]
        return {"moved": moved, "skipped": skipped}

    def restore(self, ids: Iterable[int] | None = None) -> dict:
        """Move photos out of the trash again (all of them if ids is None). They then count as kept."""
        restored, skipped = 0, []
        with self._act:
            rows = self._all("SELECT * FROM photos WHERE trash_ref IS NOT NULL OR pending IS NOT NULL ORDER BY id")
            if ids is not None:
                wanted = set(ids)
                rows = [r for r in rows if r["id"] in wanted]
            rows = [r for r in map(self._settled, rows) if r["trash_ref"] or r["pending"]]
            for part in self._batches(rows):
                try:
                    self._restore(part, then="keep")
                    restored += len(part)
                except SourceError as e:
                    skipped += [{"id": r["id"], "ref": r["ref"], "reason": str(e)} for r in part]
        return {"restored": restored, "skipped": skipped}

    # ---- for the pages --------------------------------------------------------------------
    def queue(self) -> list[dict]:
        cards = []
        for row in self._all(f"SELECT * FROM photos WHERE {QUEUED} ORDER BY swiped DESC"):
            if row["pending"] or self._refreshed(row) is row:
                cards.append({**self.card(row), "uncertain": bool(row["pending"])})
        return cards

    def trashed(self) -> list[dict]:
        rows = self._all("SELECT * FROM photos WHERE trash_ref IS NOT NULL ORDER BY moved_at DESC, id DESC")
        return [{**self.card(r), "moved_at": r["moved_at"], "trash": r["trash_ref"],
                 "there": self.source.current(self._photo(r)) is not None} for r in rows]

    def image(self, id: int, version: str, edge: int) -> tuple[bytes, str]:
        row = self._row(id)
        if row["version"] != version:
            raise Changed("That photo changed. Load the page again.")
        return self.source.preview(self._photo(row), edge)

    def counts(self) -> dict:
        row = self._all(f"SELECT COALESCE(SUM({OPEN}), 0) AS open, COALESCE(SUM({QUEUED} AND present), 0) AS queued, "
                        "COALESCE(SUM(decision = 'keep' AND trash_ref IS NULL AND present), 0) AS kept, "
                        "COALESCE(SUM(trash_ref IS NOT NULL), 0) AS moved FROM photos")[0]
        return dict(row)

    def status(self) -> dict:
        return {"counts": self.counts(), "scanning": self.scanning, "error": self.scan_error,
                "skipped": getattr(self.source, "skipped", {})}
