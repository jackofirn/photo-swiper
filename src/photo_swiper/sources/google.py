"""EXPERIMENTAL and off by default: Google Photos, through your own signed-in browser.

Google's official APIs can't list a whole library or move photos to the trash. This source asks a userscript
(google-bridge.user.js), running in a Google Photos tab you opened and signed in to, to make the same requests that
page makes. Those requests are undocumented: they can stop working any day, and automating them may conflict with
Google's terms. See docs/GOOGLE_PHOTOS.md. The request layouts follow Google-Photos-Toolkit (MIT; see
THIRD_PARTY_NOTICES.md).

What keeps it narrow:
- The script knows four jobs: list, picture, trash, restore. It has none for deleting, or for emptying the trash.
- The app sends a trash job only for photos confirmed on the review page.
- The script needs a pairing key, and only talks to this app on 127.0.0.1.
- Your Google sign-in stays in the browser. This app never sees it.
"""
from __future__ import annotations

import hmac
import json
import os
import secrets
import threading
import time
from collections import deque
from collections.abc import Iterator, Sequence
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

from .base import Listed, Photo, Plan, Source, SourceError

SCRIPT = Path(__file__).with_name("google-bridge.user.js")
SCRIPT_VERSION = "1"
IN_TRASH = "google-photos-trash"
MAX_IMAGE = 15_000_000


class Bridge:
    """Hands jobs to the userscript and waits for its answers. Lives in memory: one server process only."""
    POLL = 20           # seconds a poll is held open while there is nothing to do
    ANSWER = 60         # seconds to wait for a job's answer

    def __init__(self, token_file: Path):
        self._cond = threading.Condition()
        self._queue: deque[dict] = deque()
        self._waiting: dict[str, dict] = {}
        self._done: dict[str, dict | bytes] = {}
        self._seen, self._account = float("-inf"), ""
        self.token = self._load(token_file)

    @staticmethod
    def _load(path: Path) -> str:
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with open(path, "x", opener=lambda p, flags: os.open(p, flags, 0o600)) as f:
                f.write(secrets.token_urlsafe(32))
        except FileExistsError:
            pass
        token = path.read_text().strip()
        if len(token) < 32:
            raise SourceError(f"The pairing key in {path} is damaged. Delete that file and start again.")
        return token

    def authorized(self, header: str | None) -> bool:
        return hmac.compare_digest((header or "").encode(), f"Bearer {self.token}".encode())

    def script(self, port: int) -> str:
        return (SCRIPT.read_text(encoding="utf-8").replace("__VERSION__", SCRIPT_VERSION)
                .replace("__APP__", json.dumps(f"http://127.0.0.1:{port}")).replace("__TOKEN__", json.dumps(self.token)))

    def state(self) -> dict:
        with self._cond:
            alive = time.monotonic() - self._seen < self.POLL + 15
            return {"connected": alive and bool(self._account), "signed_out": alive and not self._account,
                    "account": self._account if alive else ""}

    def poll(self, account: str) -> dict | None:
        """The userscript asks for work. Jobs only go to the account they were made for."""
        end = time.monotonic() + self.POLL
        with self._cond:
            self._seen, self._account = time.monotonic(), account
            while account:
                for job in self._queue:
                    if job["account"] == account:
                        self._queue.remove(job)
                        return job
                left = end - time.monotonic()
                if left <= 0:
                    break
                self._cond.wait(left)
        return None

    def finish(self, id: str, answer: dict | bytes) -> bool:
        with self._cond:
            if id not in self._waiting or id in self._done:
                return False
            self._done[id] = answer
            self._seen = time.monotonic()
            self._cond.notify_all()
            return True

    def ask(self, account: str, op: str, **data) -> dict | bytes:
        job = {"id": secrets.token_urlsafe(16), "op": op, "account": account, **data}
        with self._cond:
            self._waiting[job["id"]] = job
            self._queue.append(job)
            self._cond.notify_all()
            try:
                if not self._cond.wait_for(lambda: job["id"] in self._done, self.ANSWER):
                    raise SourceError("The Google Photos tab didn't answer. Reload it and try again.")
                answer = self._done.pop(job["id"])
            finally:
                self._waiting.pop(job["id"], None)
                if job in self._queue:
                    self._queue.remove(job)
        if isinstance(answer, dict) and answer.get("error"):
            raise SourceError(str(answer["error"])[:300])
        return answer


def _entry(raw) -> Listed | None:
    """One entry of Google's list; None if it doesn't look the way it is known to."""
    try:
        key, thumb, taken, dedup, offset, flags = raw[0], raw[1][0], raw[2], raw[3], raw[4], raw[7]
        if not (isinstance(key, str) and isinstance(thumb, str) and isinstance(dedup, str) and type(taken) is int):
            return None
        shared = any(isinstance(f, list) and 27 in f for f in flags or [])     # a partner's photo, not yours to remove
        video = isinstance(raw[-1], dict) and "76647426" in raw[-1]
        return Listed(key, dedup, taken / 1000, {"thumb": thumb.split("=")[0], "shared": shared, "video": video,
                                                 "offset": offset if type(offset) is int else 0})
    except (LookupError, TypeError):
        return None


class GoogleSource(Source):
    label = "Google Photos (experimental)"
    trash_label = "Google Photos' trash"
    batch = 100

    def __init__(self, bridge: Bridge, account_file: Path):
        self.bridge, self._file = bridge, account_file
        self.skipped = {"shared": 0}

    def _account(self) -> str:
        """The connected account, which must be the one the saved decisions belong to."""
        state = self.bridge.state()
        if not state["connected"]:
            raise SourceError("Sign in to Google Photos in the connected tab." if state["signed_out"] else
                              "No Google Photos tab is connected. Open it in the browser with the bridge script.")
        if not self._file.exists():
            self._file.write_text(state["account"], encoding="utf-8")
        if self._file.read_text(encoding="utf-8") != state["account"]:
            raise SourceError("The tab is signed in to a different Google account than your saved swipes belong to.")
        return state["account"]

    def _ask(self, op: str, **data):
        return self.bridge.ask(self._account(), op, **data)

    def scan(self) -> Iterator[Listed]:
        cursor, seen, shared = None, set(), 0
        while True:
            answer = self._ask("list", cursor=cursor)
            data = answer.get("result") if isinstance(answer, dict) else None
            if not isinstance(data, list) or not data or not isinstance(data[0], (list, type(None))):
                raise SourceError("Google Photos changed how it lists photos, so this source can't read them.")
            raw = data[0] or []
            items = [i for i in map(_entry, raw) if i]
            if len(items) != len(raw):              # never guess which photo an odd entry is
                raise SourceError("Google Photos changed how it lists photos, so this source can't read them.")
            for item in items:
                if item.extra["shared"]:
                    shared += 1
                else:
                    yield item
            self.skipped = {"shared": shared}
            cursor = data[1] if len(data) > 1 and isinstance(data[1], str) and data[1] else None
            if cursor is None:
                return
            if cursor in seen:
                raise SourceError("Google Photos repeated a page of its list. Reload its tab and scan again.")
            seen.add(cursor)

    def current(self, photo: Photo) -> str | None:
        return photo.version            # not checked one by one: Google's ids don't move to other photos

    def details(self, photo: Photo) -> dict:
        day = datetime(1970, 1, 1) + timedelta(seconds=photo.time, milliseconds=photo.extra.get("offset", 0))
        kind = "Video" if photo.extra.get("video") else "Photo"
        return {"name": kind, "folder": "", "date": f"{day:%b} {day.day}, {day.year}",
                "info": "Video, still picture shown" if kind == "Video" else ""}

    def preview(self, photo: Photo, edge: int) -> tuple[bytes, str]:
        url = f"{photo.extra['thumb']}=w{edge}-h{edge}-k-no"
        host = urlsplit(url)
        if host.scheme != "https" or not (host.hostname or "").endswith(".googleusercontent.com"):
            raise SourceError("That isn't one of Google's picture addresses.")
        body = self._ask("picture", url=url)
        if not isinstance(body, bytes):
            raise SourceError("Google didn't send that picture.")
        for start, kind in ((b"\xff\xd8\xff", "image/jpeg"), (b"\x89PNG", "image/png"), (b"GIF8", "image/gif"),
                            (b"RIFF", "image/webp")):
            if body.startswith(start):
                return body, kind
        raise SourceError("Google sent something that isn't a picture.")

    def _send(self, op: str, photos: Sequence[Photo], plan: Plan, end: str) -> None:
        self._account()                 # fail before anything is written down as "maybe moved"
        for photo in photos:
            plan(photo, end)
        try:
            self._ask(op, keys=[p.version for p in photos])
        except SourceError as e:
            raise SourceError(f"{e} Google may still have done it: check its trash.") from e

    def trash(self, photos: Sequence[Photo], plan: Plan) -> list[str]:
        self._send("trash", photos, plan, IN_TRASH)
        return [IN_TRASH] * len(photos)

    def restore(self, photos: Sequence[Photo], plan: Plan) -> list[str]:
        self._send("restore", photos, plan, "library")
        return [p.ref for p in photos]

    def settle(self, start: str, end: str, version: str) -> str:
        return "unknown"                # only Google knows; the photo is shown as uncertain, and Undo restores it
