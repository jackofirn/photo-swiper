"""No picture is ever lost, overwritten, or touched outside the library."""
import errno
import json
import os
import subprocess
import sys

import pytest
from conftest import Opened, picture, tree

from photo_swiper.library import Busy
from photo_swiper.sources.base import Changed, Missing, SourceError
from photo_swiper.sources.folder import MARKER, STATE_DIR, TRASH_DIR, FolderSource

posix = pytest.mark.skipif(os.name != "posix", reason="needs POSIX links")


def test_swiping_moves_nothing_and_moving_keeps_every_byte(opened, root):
    before = tree(root)
    opened.remove("b.jpg", "c.png")
    assert tree(root) == before
    assert opened.move() == {"moved": 2, "skipped": []}
    after = tree(root)
    assert after[f"{TRASH_DIR}/b.jpg"] == before["b.jpg"]
    assert after[f"{TRASH_DIR}/trip/c.png"] == before["trip/c.png"]
    assert "b.jpg" not in after and len(after) == len(before)
    assert opened.lib.restore()["restored"] == 2
    assert tree(root) == before
    assert opened.lib.counts() == {"open": 2, "queued": 0, "kept": 2, "moved": 0}


def test_undo_walks_back_through_swipes_and_moves(opened, root):
    before = tree(root)
    opened.remove("a.jpg", "b.jpg")
    opened.move()
    c = opened.card("c.png")
    opened.lib.swipe(c["id"], c["v"], "keep")
    first, second, third = opened.lib.undo(), opened.lib.undo(), opened.lib.undo()
    assert (first["name"], first["restored"]) == ("c.png", False)
    assert (second["name"], second["restored"]) == ("b.jpg", True)
    assert third["restored"] and opened.lib.undo() is None
    assert tree(root) == before and opened.lib.counts()["open"] == 4


@pytest.mark.parametrize("ref", ["../x.jpg", "/etc/passwd", "a/../../x.jpg", "a//b", "./a.jpg", "", "a\0b"])
def test_paths_outside_the_library_are_refused(root, ref):
    source = FolderSource(root)
    for use in (source._path, source._stat, source._open):
        with pytest.raises(SourceError):
            use(ref)


def test_a_tampered_database_cannot_reach_outside(opened, root, tmp_path):
    victim = picture(tmp_path / "private.jpg")
    c = opened.card("b.jpg")
    opened.remove("b.jpg")
    opened.lib._write("UPDATE photos SET ref = '../private.jpg' WHERE id = ?", c["id"])
    with pytest.raises(SourceError):
        opened.lib.image(c["id"], c["v"], 400)
    result = opened.lib.move([(c["id"], c["v"])])
    assert result["moved"] == 0 and victim.exists()


@posix
def test_links_are_never_listed_or_followed(tmp_path, root):
    outside = tmp_path / "outside"
    picture(outside / "secret.jpg")
    (root / "link.jpg").symlink_to(outside / "secret.jpg")
    (root / "folder").symlink_to(outside)
    (root / "loop").symlink_to(root)
    o = Opened(root)
    assert o.lib.counts()["open"] == 4 and o.lib.source.skipped["links"] == 3
    o.lib.close()


@posix
def test_a_folder_swapped_for_a_link_after_the_swipe_is_left_alone(opened, root, tmp_path):
    outside = tmp_path / "outside"
    opened.remove("c.png")
    confirmed = [(c["id"], c["v"]) for c in opened.lib.queue()]
    (root / "trip").rename(outside)             # same file, same date, but now outside, through a link
    (root / "trip").symlink_to(outside)
    result = opened.lib.move(confirmed)
    assert result["moved"] == 0 and (outside / "c.png").exists() and not (root / TRASH_DIR / "trip").exists()


@posix
def test_a_trash_folder_that_is_a_link_is_refused(opened, root, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (root / TRASH_DIR).symlink_to(outside)
    opened.remove("b.jpg")
    assert opened.move()["moved"] == 0
    assert (root / "b.jpg").exists() and not list(outside.iterdir())


def test_name_clashes_never_overwrite(opened, root):
    old = picture(root / TRASH_DIR / "b.jpg", "black").read_bytes()
    first = (root / "b.jpg").read_bytes()
    opened.remove("b.jpg")
    opened.move()
    second = picture(root / "b.jpg", "yellow", when=1_700_000_500).read_bytes()
    opened.lib.scan()
    opened.remove("b.jpg")
    opened.move()
    files = tree(root)
    assert [files[f"{TRASH_DIR}/{n}"] for n in ("b.jpg", "b (2).jpg", "b (3).jpg")] == [old, first, second]
    # both came from b.jpg: neither restore replaces anything
    third = picture(root / "b.jpg", "pink", when=1_700_000_900).read_bytes()
    opened.lib.scan()
    assert opened.lib.restore()["restored"] == 2
    files = tree(root)
    assert {files["b.jpg"], files["b (2).jpg"], files["b (3).jpg"]} == {first, second, third}
    assert files["b.jpg"] == third


def test_a_name_taken_at_the_last_moment_is_not_overwritten(opened, root, monkeypatch):
    opened.remove("b.jpg")
    real, raced = os.path.lexists, []

    def lexists(path):                          # the look says "free", then another program creates the file
        answer = real(path)
        if not answer and not raced:
            raced.append(picture(root / TRASH_DIR / "b.jpg", "black").read_bytes())
        return answer
    monkeypatch.setattr(os.path, "lexists", lexists)
    assert opened.move()["moved"] == 1
    files = tree(root)
    assert files[f"{TRASH_DIR}/b.jpg"] == raced[0] and f"{TRASH_DIR}/b (2).jpg" in files


def test_a_picture_edited_after_the_swipe_goes_back_to_the_deck(opened, root):
    opened.remove("b.jpg")
    confirmed = [(c["id"], c["v"]) for c in opened.lib.queue()]
    edited = picture(root / "b.jpg", "purple", when=1_700_009_999).read_bytes()
    result = opened.lib.move(confirmed)
    assert result["moved"] == 0 and "changed" in result["skipped"][0]["reason"]
    assert (root / "b.jpg").read_bytes() == edited and opened.card("b.jpg")


def test_a_picture_edited_while_it_was_on_the_screen_is_not_decided(opened, root):
    c = opened.card("b.jpg")
    picture(root / "b.jpg", "purple", when=1_700_009_999)
    with pytest.raises(Changed):
        opened.lib.swipe(c["id"], c["v"], "remove")
    assert opened.lib.counts()["queued"] == 0


def test_a_picture_edited_between_the_check_and_the_move(opened, root, monkeypatch):
    opened.remove("b.jpg")
    real = FolderSource._make_parents
    monkeypatch.setattr(FolderSource, "_make_parents",
                        lambda self, ref: (real(self, ref), picture(root / "b.jpg", "purple", when=1_700_009_999)))
    assert opened.move()["moved"] == 0
    assert (root / "b.jpg").exists() and not (root / TRASH_DIR / "b.jpg").exists()      # no marker left behind


def test_pictures_deleted_by_someone_else(opened, root):
    opened.remove("a.jpg", "b.jpg")
    confirmed = [(c["id"], c["v"]) for c in opened.lib.queue()]
    (root / "b.jpg").unlink()
    result = opened.lib.move(confirmed)
    assert result["moved"] == 1 and "no longer" in result["skipped"][0]["reason"]
    # and one that is taken out of the trash by hand: Undo says so once, then goes on
    (root / TRASH_DIR / "a.jpg").unlink()
    with pytest.raises(Missing):
        opened.lib.undo()
    assert opened.lib.trashed()[0]["there"] is False


def test_only_confirmed_and_queued_photos_move(opened, root):
    opened.remove("b.jpg", "c.png")
    b = next(c for c in opened.lib.queue() if c["name"] == "b.jpg")
    keep = opened.card("a.jpg")
    result = opened.lib.move([(b["id"], b["v"]), (keep["id"], keep["v"]), (9999, "x")])
    assert result["moved"] == 1 and len(result["skipped"]) == 2
    assert (root / "trip/c.png").exists() and (root / "a.jpg").exists()


def test_a_failed_move_changes_nothing(opened, root, monkeypatch):
    before = tree(root)
    opened.remove("b.jpg")

    def refuse(*_):
        raise OSError(errno.EXDEV, "Invalid cross-device link")
    monkeypatch.setattr(os, "replace", refuse)
    result = opened.move()
    assert result["moved"] == 0 and "another drive" in result["skipped"][0]["reason"]
    assert tree(root) == before and opened.lib.counts()["queued"] == 1


CRASH = """
import os, sys
from photo_swiper.library import Library
from photo_swiper.sources.folder import FolderSource
from photo_swiper.sources import folder
root, op, stage = sys.argv[1:]
lib = Library(FolderSource(root), root + "/.photo-swiper", "name")
real_open, real_replace = os.open, os.replace
def die(*a, **k): os._exit(9)
def opened(path, flags, *a, **k):
    if flags & os.O_EXCL and stage == "planned": die()
    fd = real_open(path, flags, *a, **k)
    if flags & os.O_EXCL and stage == "claimed": die()
    return fd
def replace(a, b):
    if stage == "marked": die()
    real_replace(a, b)
    if stage == "moved": die()
os.open, os.replace = opened, replace
if op == "trash": lib.move([(c["id"], c["v"]) for c in lib.queue()])
else: lib.restore()
"""


@pytest.mark.parametrize("op", ["trash", "restore"])
@pytest.mark.parametrize("stage", ["planned", "claimed", "marked", "moved"])
def test_the_program_dying_halfway_through_a_move(root, op, stage):
    before = sorted(tree(root).values())
    o = Opened(root)
    o.remove("b.jpg")
    if op == "restore":
        o.move()
    o.lib.close()
    died = subprocess.run([sys.executable, "-c", CRASH, str(root), op, stage], timeout=60)
    assert died.returncode == 9
    o = Opened(root)                            # the next start sorts it out
    try:
        files = tree(root)
        assert sorted(files.values()) == before and MARKER not in files.values()
        moved = (stage == "moved") == (op == "trash")
        assert (f"{TRASH_DIR}/b.jpg" in files) == moved
        assert o.lib.counts()["moved"] == moved
        assert not o.lib._all("SELECT 1 FROM photos WHERE pending IS NOT NULL")
        o.lib.restore()
        assert (root / "b.jpg").exists()
    finally:
        o.lib.close()


def test_the_database_failing_after_the_move_is_recovered(opened, root, monkeypatch):
    opened.remove("b.jpg")
    with monkeypatch.context() as m:
        m.setattr(opened.lib, "_finish", lambda *a: (_ for _ in ()).throw(RuntimeError("disk full")))
        with pytest.raises(RuntimeError):
            opened.move()
    assert not (root / "b.jpg").exists() and opened.lib.counts()["moved"] == 0
    opened.lib._recover()
    assert opened.lib.counts()["moved"] == 1 and opened.lib.undo()["restored"]


@posix      # Windows won't rename a folder with an open file in it
def test_an_unplugged_drive_forgets_nothing(opened, root, tmp_path):
    opened.remove("b.jpg")
    root.rename(tmp_path / "away")
    opened.lib.scan()
    with pytest.raises(SourceError, match="drive"):
        opened.lib.deck()
    (tmp_path / "away").rename(root)
    opened.lib.scan()
    assert opened.lib.counts() == {"open": 3, "queued": 1, "kept": 0, "moved": 0}


def test_two_copies_cannot_open_one_library(opened, root):
    with pytest.raises(Busy):
        Opened(root)


def test_folders_that_must_not_be_opened(tmp_path):
    for bad in ("My.photoslibrary/originals", f"pics/{TRASH_DIR}"):
        (tmp_path / bad).mkdir(parents=True)
        with pytest.raises(SourceError):
            FolderSource(tmp_path / bad)
    with pytest.raises(SourceError):
        FolderSource(tmp_path.anchor)
    with pytest.raises(SourceError):
        FolderSource(tmp_path / "nowhere")


def test_app_hidden_and_trash_folders_are_not_scanned(root):
    for skip in ("My.photoslibrary/x.jpg", ".hidden/x.jpg", f"trip/{TRASH_DIR}/x.jpg", "cat.lrdata/x.jpg"):
        picture(root / skip)
    (root / "film.mov").write_bytes(b"x")
    o = Opened(root)
    assert o.lib.counts()["open"] == 4 and o.lib.source.skipped["other"] == 1
    o.lib.close()


def test_every_move_is_logged(opened, root):
    opened.remove("b.jpg")
    opened.move()
    opened.lib.undo()
    lines = [json.loads(x) for x in (root / STATE_DIR / "log.jsonl").read_text().splitlines()]
    assert [x["event"] for x in lines] == ["moved to trash", "restored"]
    assert lines[0]["photo"] == "b.jpg" and lines[0]["trash"] == f"{TRASH_DIR}/b.jpg"
