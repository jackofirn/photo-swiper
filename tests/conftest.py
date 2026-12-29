import os
from pathlib import Path

import pytest
from PIL import Image

from photo_swiper.library import Library
from photo_swiper.sources.folder import STATE_DIR, FolderSource


def picture(path: Path, color="red", size=(60, 40), when=1_700_000_000, **save) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, color).save(path, **save)
    os.utime(path, (when, when))
    return path


def tree(root: Path) -> dict[str, bytes]:
    """Every picture and other file under root, without the app's own notes."""
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob("*"))
            if p.is_file() and not p.is_symlink() and STATE_DIR not in p.parts}


class Opened:
    """A library, and shortcuts that do what the pages do."""
    def __init__(self, root):
        self.root = root
        self.lib = Library(FolderSource(root), Path(root) / STATE_DIR, order="name")
        self.lib.scan()

    def card(self, name):
        return next(c for c in self.lib.deck(n=100) if c["name"] == name)

    def remove(self, *names):
        for name in names:
            c = self.card(name)
            self.lib.swipe(c["id"], c["v"], "remove")

    def move(self):
        return self.lib.move([(c["id"], c["v"]) for c in self.lib.queue()])


@pytest.fixture
def root(tmp_path):
    folder = tmp_path / "pics"
    for name, color in (("a.jpg", "red"), ("b.jpg", "green"), ("trip/a.jpg", "blue"), ("trip/c.png", "white")):
        picture(folder / name, color)
    return folder


@pytest.fixture
def opened(root):
    o = Opened(root)
    yield o
    o.lib.close()
