import re
import time
from io import BytesIO

import pytest
from conftest import Opened
from fastapi.testclient import TestClient
from PIL import Image

from photo_swiper import cli
from photo_swiper.app import create_app
from photo_swiper.demo import SHOTS, make_library
from photo_swiper.sources.folder import TRASH_DIR


@pytest.fixture
def client(opened):
    return TestClient(create_app(opened.lib), base_url="http://127.0.0.1")


def test_the_whole_way_through(client, root):
    for path in ("/", "/review", "/removed"):
        page = client.get(path)
        assert page.status_code == 200 and "script-src 'self'" in page.headers["content-security-policy"]
    assert client.get("/google").status_code == client.get("/bridge/photo-swiper.user.js").status_code == 404
    a, b, *_ = client.get("/api/deck").json()["photos"]
    assert b["id"] in [p["id"] for p in client.get(f"/api/deck?have={a['id']}").json()["photos"]]
    image = client.get(f"/photo/{a['id']}", params={"v": a["v"]})
    assert image.headers["content-type"] == "image/jpeg" and Image.open(BytesIO(image.content)).size == (60, 40)
    assert client.get(f"/photo/{a['id']}?v=old").status_code == 409
    assert client.post("/api/swipe", json={"id": a["id"], "v": a["v"], "decision": "remove"}).json()["counts"]["queued"] == 1
    queued = [{"id": p["id"], "v": p["v"]} for p in client.get("/api/queue").json()["photos"]]
    assert client.post("/api/move", json={"photos": queued}).status_code == 422         # not confirmed
    assert client.post("/api/move", json={"photos": queued, "confirmed": True}).json()["moved"] == 1
    assert (root / TRASH_DIR / "a.jpg").exists()
    assert client.get("/api/removed").json()["photos"][0]["there"]
    assert client.post("/api/restore", json={"ids": [a["id"]]}).json()["restored"] == 1
    assert (root / "a.jpg").exists()


def test_other_websites_are_refused(client, opened):
    assert client.get("/api/deck", headers={"Host": "evil.example"}).status_code == 403
    assert client.post("/api/undo", json={}, headers={"Origin": "http://evil.example"}).status_code == 403
    assert client.post("/api/undo", content="{}", headers={"Content-Type": "text/plain"}).status_code == 415
    assert client.post("/api/undo", json={}, headers={"Origin": "http://127.0.0.1"}).status_code == 200


def test_the_phone_link_needs_its_key(opened):
    client = TestClient(create_app(opened.lib, key="k" * 16), base_url="http://10.0.0.5:8765")
    for path in ("/", "/api/deck", "/photo/1?v=x", "/static/app.js", "/?key=wrong", "/api/deck?key=" + "k" * 16):
        assert client.get(path).status_code == 401, path
    assert client.post("/api/undo", json={}).status_code == 401
    assert client.get("/?key=" + "k" * 16).status_code == 200
    assert "key=" not in str(client.get("/").url) and client.get("/api/deck").status_code == 200


def test_demo_and_commands(tmp_path, capsys):
    root = tmp_path / "demo"
    assert make_library(root) == len(SHOTS)
    o = Opened(root)
    o.remove("DEMO_0002.jpg", "DEMO_0004.jpg")
    o.move()
    o.lib.close()
    where = str(root)
    assert cli.main(["status", where]) == 0 and "2 in the trash folder" in capsys.readouterr().out
    assert cli.main(["restore", where]) == 0 and "2024/Coast/DEMO_0004.jpg" in capsys.readouterr().out
    assert cli.main(["restore", where, "2024/Coast/DEMO_0004.jpg"]) == 0
    assert (root / "2024/Coast/DEMO_0004.jpg").exists()
    assert cli.main(["restore", where, "../nothing.jpg"]) == 1
    assert cli.main(["restore", where, "--all"]) == 0 and not list((root / TRASH_DIR).rglob("*.jpg"))
    capsys.readouterr()
    assert cli.main(["log", where]) == 0 and len(re.findall("restored", capsys.readouterr().out)) == 2
    assert cli.main(["status", str(tmp_path)]) == 1 and not (tmp_path / ".photo-swiper").exists()
    (tmp_path / "mine").mkdir()
    (tmp_path / "mine/file.txt").write_text("x")
    assert cli.main(["demo", str(tmp_path / "mine")]) == 1


def test_the_library_is_read_when_the_app_starts(root):
    from photo_swiper.library import Library
    from photo_swiper.sources.folder import FolderSource
    lib = Library(FolderSource(root), root / ".photo-swiper")
    with TestClient(create_app(lib), base_url="http://127.0.0.1") as client:
        end = time.monotonic() + 10
        while len(client.get("/api/deck").json()["photos"]) < 4:
            assert time.monotonic() < end
