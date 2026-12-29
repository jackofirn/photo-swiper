"""What the app needs from a place that holds photos.

The deck, the review page, Undo and the database know nothing about files or web services: they only call a
Source. To add one, subclass it and pass an instance to `Library`.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field


class SourceError(Exception):
    """The source could not do what was asked. The message is shown to the person using the app."""


class Changed(SourceError):
    """The photo is no longer the one that was swiped."""


class Missing(SourceError):
    """The photo is not there any more."""


@dataclass(frozen=True)
class Listed:
    """One photo found by scan()."""
    ref: str                    # the source's own id: a path inside the library, for a folder
    version: str                # changes whenever the picture does
    time: float = 0             # seconds since 1970, for sorting
    extra: dict = field(default_factory=dict)       # anything the source wants handed back later


@dataclass(frozen=True)
class Photo:
    """One photo as the database knows it."""
    id: int
    ref: str
    version: str
    time: float
    extra: dict
    trash_ref: str | None       # where it is in the trash, once moved


# Called with (photo, destination) BEFORE anything is touched, so a crash halfway can be sorted out later.
Plan = Callable[[Photo, str], None]


class Source(ABC):
    label = "photos"            # what the page calls the library
    trash_label = "trash"       # what the page calls the place removed photos go to
    batch = 1                   # how many photos one trash()/restore() call takes

    @abstractmethod
    def scan(self) -> Iterator[Listed]:
        """Every photo in the library."""

    @abstractmethod
    def current(self, photo: Photo) -> str | None:
        """The photo's version right now, or None if it is gone."""

    @abstractmethod
    def details(self, photo: Photo) -> dict:
        """What the card says: name, folder, date, info."""

    @abstractmethod
    def preview(self, photo: Photo, edge: int) -> tuple[bytes, str]:
        """(bytes, content type) of a picture at most `edge` pixels long, the right way up."""

    @abstractmethod
    def trash(self, photos: Sequence[Photo], plan: Plan) -> list[str]:
        """Move the photos to the trash, never deleting. Returns where each one went."""

    @abstractmethod
    def restore(self, photos: Sequence[Photo], plan: Plan) -> list[str]:
        """Move the photos back, never overwriting. Returns the ref each one has now."""

    @abstractmethod
    def settle(self, start: str, end: str, version: str) -> str:
        """A move from `start` to `end` was planned and then interrupted. Look, tidy up, and answer
        "done", "undone" (still at the start), "gone" (at neither) or "unknown" (no way to tell)."""

    def complete(self) -> bool:
        """False if the last scan could not see everything, so unseen photos are not taken for missing."""
        return True
