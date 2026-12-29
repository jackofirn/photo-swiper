"""A folder of pictures on this computer.

Removed pictures are renamed into `photo-swiper-trash/` inside the library, under the same subfolders. A rename
within one drive is a single step for the file system: a picture is never half copied, and nothing is deleted.
"""
from __future__ import annotations

import errno
import os
import stat
from collections.abc import Iterator, Sequence
from datetime import datetime
from pathlib import Path, PurePosixPath

from .. import images
from .base import Changed, Listed, Missing, Photo, Plan, Source, SourceError

STATE_DIR = ".photo-swiper"
TRASH_DIR = "photo-swiper-trash"
# Folders that belong to another app: taking files out of them would damage its catalogue.
APP_FOLDERS = (".photoslibrary", ".photolibrary", ".aplibrary", ".migratedphotolibrary", ".lrdata", ".lrlibrary",
               ".cocatalog")
SKIP_FOLDERS = {TRASH_DIR, "@eadir", "$recycle.bin", "system volume information"}
MARKER = b"photo-swiper: a picture is being moved here\n"


def _is_link(st: os.stat_result) -> bool:
    # On Windows a junction isn't a symlink but still leads elsewhere; both have the "name surrogate" bit.
    return stat.S_ISLNK(st.st_mode) or bool(getattr(st, "st_reparse_tag", 0) & 0x20000000)


def _app_folder(name: str) -> bool:
    return name.lower().endswith(APP_FOLDERS)


def _version(st: os.stat_result) -> str:
    return f"{st.st_size:x}-{st.st_mtime_ns:x}"


def _sync_dir(path: Path) -> None:
    if os.name != "posix":
        return
    try:
        fd = os.open(path, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass                        # some network drives don't support it
    finally:
        os.close(fd)


def _human(n: int) -> str:
    return f"{n / 1e6:.1f} MB" if n >= 1e6 else f"{max(1, round(n / 1e3))} KB"


class FolderSource(Source):
    trash_label = f"the {TRASH_DIR} folder"

    def __init__(self, root: str | os.PathLike, max_megapixels: int = 100):
        try:
            self.root = Path(root).expanduser().resolve(strict=True)
        except OSError:
            raise SourceError(f"There is no folder at {root}") from None
        if not self.root.is_dir():
            raise SourceError(f"{self.root} is not a folder.")
        if self.root == Path(self.root.anchor):
            raise SourceError("Choose a folder of photos, not a whole drive.")
        if any(_app_folder(p) for p in self.root.parts):
            raise SourceError("That folder belongs to a photo app, and moving files out of it would damage its "
                              "library. Export the pictures to an ordinary folder first.")
        if TRASH_DIR in (p.lower() for p in self.root.parts):
            raise SourceError("That is a trash folder. Choose the photo library above it.")
        self.label = self.root.name
        self.max_pixels = max_megapixels * 1_000_000
        self.skipped: dict[str, int] = {}
        self._complete = True

    # ---- paths ----------------------------------------------------------------------
    def _path(self, ref: str) -> Path:
        """A ref -> its path, refusing anything that is not plainly inside the library: "..", an absolute path,
        or a way through a link. Refs come from our own scan, but they are checked on every use."""
        parts = ref.split("/")
        if any(p in ("", ".", "..") or "\0" in p or (os.name == "nt" and ("\\" in p or ":" in p)) for p in parts):
            raise SourceError("That path is not inside the library.")
        path = self.root
        for part in parts[:-1]:
            path = path / part
            try:
                st = os.lstat(path)
            except (FileNotFoundError, NotADirectoryError):
                break                                       # the rest can't exist either
            if _is_link(st):
                raise SourceError("That path goes through a link, so it is left alone.")
        return self.root.joinpath(*parts)

    def _stat(self, ref: str) -> os.stat_result | None:
        path = self._path(ref)
        try:
            st = os.lstat(path)
        except (FileNotFoundError, NotADirectoryError):
            if not self.root.is_dir():                      # an unplugged drive is not a deleted picture
                raise SourceError("The photo folder can't be reached. Is its drive connected?") from None
            return None
        except OSError as e:
            raise SourceError(f"The photo folder can't be read: {e.strerror}") from e
        return st if stat.S_ISREG(st.st_mode) and not _is_link(st) else None

    def _open(self, ref: str, version: str | None = None):
        """Open the picture itself (never a link's target), checking the open file is the expected version."""
        try:
            fd = os.open(self._path(ref), os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
                         | getattr(os, "O_NONBLOCK", 0))
        except FileNotFoundError:
            raise Missing("This picture is no longer in the folder.") from None
        except OSError as e:
            raise SourceError(f"This picture can't be opened: {e.strerror}") from e
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or (version and _version(st) != version):
            os.close(fd)
            raise Changed("This picture changed since it was listed.")
        return os.fdopen(fd, "rb")

    # ---- reading ----------------------------------------------------------------------
    def scan(self) -> Iterator[Listed]:
        self._complete, skipped = True, {"links": 0, "other": 0, "names": 0}
        todo = [(self.root, "")]
        while todo:
            folder, prefix = todo.pop()
            try:
                with os.scandir(folder) as entries:
                    found = sorted(entries, key=lambda e: e.name)
            except OSError:
                self._complete = False
                continue
            for entry in found:
                name = entry.name
                if name.startswith("."):
                    continue
                try:
                    st = os.lstat(entry.path)
                    (prefix + name).encode("utf-8")
                except UnicodeEncodeError:
                    skipped["names"] += 1
                    continue
                except OSError:
                    self._complete = False
                    continue
                if _is_link(st):
                    skipped["links"] += 1
                elif stat.S_ISDIR(st.st_mode):
                    if name.lower() not in SKIP_FOLDERS and not _app_folder(name):
                        todo.append((Path(entry.path), f"{prefix}{name}/"))
                elif stat.S_ISREG(st.st_mode):
                    suffix = os.path.splitext(name)[1].lower()
                    if suffix in images.SUFFIXES:
                        yield Listed(prefix + name, _version(st), st.st_mtime)
                    elif suffix in images.OTHER:
                        skipped["other"] += 1
        self.skipped = skipped

    def complete(self) -> bool:
        return self._complete

    def current(self, photo: Photo) -> str | None:
        st = self._stat(photo.trash_ref or photo.ref)
        return _version(st) if st else None

    def details(self, photo: Photo) -> dict:
        where = PurePosixPath(photo.ref)
        found: dict = {}
        bytes_ = 0
        try:
            with self._open(photo.trash_ref or photo.ref) as f:
                bytes_ = os.fstat(f.fileno()).st_size
                found = images.facts(f)
        except SourceError:
            pass
        day = found.get("taken") or datetime.fromtimestamp(photo.time)
        info = [_human(bytes_)] if bytes_ else []
        if "size" in found:
            info.insert(0, "{} × {}".format(*found["size"]))
        return {"name": where.name, "folder": "" if where.parent == PurePosixPath(".") else str(where.parent),
                "date": f"{day:%b} {day.day}, {day.year}", "info": " · ".join(info)}

    def preview(self, photo: Photo, edge: int) -> tuple[bytes, str]:
        with self._open(photo.trash_ref or photo.ref, None if photo.trash_ref else photo.version) as f:
            try:
                return images.preview(f, edge, self.max_pixels), "image/jpeg"
            except images.CannotPreview as e:
                raise SourceError(str(e)) from e

    # ---- moving -----------------------------------------------------------------------
    def _make_parents(self, ref: str) -> None:
        path = self.root
        for part in ref.split("/")[:-1]:
            path = path / part
            try:
                path.mkdir()
            except FileExistsError:
                pass
            st = os.lstat(path)
            if _is_link(st) or not stat.S_ISDIR(st.st_mode):
                raise SourceError(f"{path.name} is in the way: it should be an ordinary folder.")

    @staticmethod
    def _names(ref: str) -> Iterator[str]:
        yield ref
        stem, dot = os.path.splitext(ref)
        for n in range(2, 10_000):
            yield f"{stem} ({n}){dot}"

    def _move(self, photo: Photo, start: str, wanted: str, version: str, plan: Plan) -> str:
        """Rename `start` to `wanted`, or "wanted (2)" and so on: an existing file is never replaced.

        A plain rename silently overwrites on Linux and macOS, so the name is claimed first by creating a small
        marker file that must not exist yet, and the picture is then renamed over that marker."""
        source = self._path(start)
        self._make_parents(wanted)
        for end in self._names(wanted):
            target = self._path(end)
            if os.path.lexists(target):
                continue
            plan(photo, end)
            try:
                fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            except FileExistsError:                         # someone took the name this very moment
                continue
            with os.fdopen(fd, "wb") as f:
                f.write(MARKER)
            break
        else:
            raise SourceError("There is no free name left for this picture.")
        st = self._stat(start)                              # a last look, right before the move
        if st is None or _version(st) != version:
            raise Changed("This picture changed just now, so it was left alone.")
        os.replace(source, target)
        _sync_dir(target.parent)
        _sync_dir(source.parent)
        return end

    def _checked_move(self, photo: Photo, start: str, wanted: str, version: str, plan: Plan) -> str:
        try:
            return self._move(photo, start, wanted, version, plan)
        except OSError as e:
            if e.errno == errno.EXDEV:
                raise SourceError("This picture is on another drive than the library folder. Open that folder as "
                                  "its own library instead.") from e
            raise SourceError(f"This picture could not be moved: {e.strerror or e}") from e

    def trash(self, photos: Sequence[Photo], plan: Plan) -> list[str]:
        [photo] = photos
        st = self._stat(photo.ref)
        if st is None:
            raise Missing("This picture is no longer in the folder.")
        if _version(st) != photo.version:
            raise Changed("This picture changed since you swiped it, so it was left alone.")
        return [self._checked_move(photo, photo.ref, f"{TRASH_DIR}/{photo.ref}", photo.version, plan)]

    def restore(self, photos: Sequence[Photo], plan: Plan) -> list[str]:
        [photo] = photos
        st = self._stat(photo.trash_ref) if photo.trash_ref else None
        if st is None:
            raise Missing("This picture is no longer in the trash folder.")
        return [self._checked_move(photo, photo.trash_ref, photo.ref, _version(st), plan)]

    def settle(self, start: str, end: str, version: str) -> str:
        at_end = self._stat(end)
        if at_end and at_end.st_size <= len(MARKER):
            path = self._path(end)
            if MARKER.startswith(path.read_bytes()):        # ours, whole or cut short: the picture never arrived
                path.unlink()
                at_end = None
        at_start = self._stat(start)
        if at_end and (at_start is None or _version(at_end) == version):
            return "done"
        return "undone" if at_start else "gone"
