"""The experimental source, against a pretend userscript. Nothing here contacts Google."""
import threading
import time

import pytest
from fastapi.testclient import TestClient

from photo_swiper.app import create_app
from photo_swiper.library import Library
from photo_swiper.sources.base import SourceError
from photo_swiper.sources.google import SCRIPT, Bridge, GoogleSource

ME = "owner@example.com"


def entry(n, *, shared=False):
    return [f"key{n}", [f"https://lh3.googleusercontent.com/p{n}=w10", 1, 1], 1_700_000_000_000 + n, f"dedup{n}", 0, 0, 0,
            [[27]] if shared else [], {}]


class Tab(threading.Thread):
    """Answers jobs the way the userscript would."""
    def __init__(self, bridge, account=ME):
        super().__init__(daemon=True)
        self.bridge, self.account, self.jobs, self.trash, self.fail, self.on = bridge, account, [], set(), "", True
        bridge.POLL = 0.2
        self.start()
        while not bridge.state()["account"]:
            time.sleep(0.01)

    def run(self):
        while self.on:
            job = self.bridge.poll(self.account)
            if job:
                self.jobs.append(job)
                self.bridge.finish(job["id"], self.answer(job))

    def answer(self, job):
        if self.fail:
            return {"error": self.fail}
        if job["op"] == "list":
            return {"result": [[entry(1), entry(2, shared=True)], "more"] if not job["cursor"] else [[entry(3)], None]}
        if job["op"] == "picture":
            return b"\xff\xd8\xff picture"
        getattr(self.trash, "update" if job["op"] == "trash" else "difference_update")(job["keys"])
        return {"result": []}


@pytest.fixture
def google(tmp_path):
    bridge = Bridge(tmp_path / "pairing-key")
    lib = Library(GoogleSource(bridge, tmp_path / "account"), tmp_path, "oldest")
    tab = Tab(bridge)
    yield lib, tab, bridge
    tab.on = False
    tab.join()
    lib.close()


def test_only_confirmed_photos_reach_the_trash_and_undo_restores(google):
    lib, tab, _ = google
    lib.scan()
    first, last = lib.deck()
    assert lib.source.skipped == {"shared": 1}
    assert lib.image(first["id"], first["v"], 400) == (b"\xff\xd8\xff picture", "image/jpeg")
    for c in (first, last):
        lib.swipe(c["id"], c["v"], "remove")
    assert not tab.trash
    assert lib.move([(last["id"], last["v"])])["moved"] == 1
    assert tab.trash == {"dedup3"}
    assert lib.undo()["restored"] and not tab.trash
    assert {j["op"] for j in tab.jobs} == {"list", "picture", "trash", "restore"}


def test_an_unclear_answer_is_kept_as_unclear(google):
    lib, tab, _ = google
    lib.scan()
    c = lib.deck()[0]
    lib.swipe(c["id"], c["v"], "remove")
    tab.fail = "network"
    result = lib.move([(c["id"], c["v"])])
    assert result["moved"] == 0 and "check its trash" in result["skipped"][0]["reason"]
    assert lib.queue()[0]["uncertain"]
    with pytest.raises(SourceError):            # not simply forgotten as "keep"
        lib.swipe(c["id"], c["v"], "keep")
    tab.fail = ""
    assert lib.undo()["restored"] and tab.jobs[-1]["op"] == "restore"


def test_a_changed_list_stops_instead_of_guessing(google):
    lib, tab, _ = google
    tab.answer = lambda job: {"result": [[["odd"]], None]}
    lib.scan()
    assert "changed how it lists" in lib.scan_error and lib.counts()["open"] == 0


def test_another_account_gets_nothing(google):
    lib, tab, _ = google
    lib.scan()
    tab.account = "someone-else@example.com"
    while lib.source.bridge.state()["account"] == ME:
        time.sleep(0.01)
    done = len(tab.jobs)
    lib.scan()
    assert "different Google account" in lib.scan_error and len(tab.jobs) == done


def test_no_tab_marks_nothing(tmp_path):
    lib = Library(GoogleSource(Bridge(tmp_path / "pairing-key"), tmp_path / "account"), tmp_path)
    lib.scan()
    assert "No Google Photos tab" in lib.scan_error
    lib.close()


def test_the_bridge_needs_its_key_and_this_computer(google):
    lib, _, bridge = google
    app = create_app(lib, key="k" * 16, bridge=bridge, port=18119)
    here = TestClient(app, base_url="http://127.0.0.1:18119", client=("127.0.0.1", 5))
    phone = TestClient(app, base_url="http://10.0.0.5:18119", client=("10.0.0.9", 5))
    right = {"Authorization": f"Bearer {bridge.token}"}
    assert here.post("/bridge/poll", json={"account": ""}).status_code == 401
    assert here.post("/bridge/poll", json={"account": ""}, headers=right).json() == {"job": None}
    assert phone.post("/bridge/poll", json={"account": ""}, headers=right).status_code == 404
    assert phone.get("/bridge/photo-swiper.user.js").status_code == 404
    assert here.get("/bridge/photo-swiper.user.js").status_code == 401
    here.get("/?key=" + "k" * 16)
    script = here.get("/bridge/photo-swiper.user.js")
    assert bridge.token in script.text and '"http://127.0.0.1:18119"' in script.text and "__" not in script.text.split("WIZ")[0]
    assert here.get("/bridge/photo-swiper.user.js", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    assert here.post("/bridge/done/none", json={}, headers=right).json() == {"ok": False}


def test_the_script_can_only_build_trash_and_restore():
    code = SCRIPT.read_text(encoding="utf-8")
    assert code.count('"XwAOJf"') == 2
    assert '[null, 1, keys(job), 3]' in code and '[null, 3, keys(job), 2]' in code
