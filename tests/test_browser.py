"""The pages in a real Chromium, and the real userscript on a FAKE Google Photos page.

Needs the `browser` extra and `playwright install chromium`; skipped otherwise. The browser can't look up any
address except 127.0.0.1, so nothing here can reach Google."""
import base64
import json
import os
import socket
import threading
import time
import urllib.error
import urllib.request
from io import BytesIO
from urllib.parse import parse_qs, urlsplit

import pytest

pytest.importorskip("playwright")
import uvicorn
from conftest import picture, tree
from PIL import Image
from playwright.sync_api import Error, expect, sync_playwright

from photo_swiper.app import create_app
from photo_swiper.demo import make_library
from photo_swiper.library import Library
from photo_swiper.sources.folder import TRASH_DIR, FolderSource
from photo_swiper.sources.google import Bridge, GoogleSource


@pytest.fixture(scope="module")
def chromium():
    with sync_playwright() as p:
        try:
            browser = p.chromium.launch(args=["--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"])
        except Error as e:
            if "Executable doesn't exist" not in str(e):
                raise
            pytest.skip("run `playwright install chromium` first")
        yield browser
        browser.close()


@pytest.fixture
def serve():
    running = []

    def start(library, **more):
        port = int(os.environ.get("PHOTO_SWIPER_TEST_PORT", 0))
        if not port:
            with socket.socket() as s:
                s.bind(("127.0.0.1", 0))
                port = s.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(create_app(library, port=port, **more), port=port, log_level="warning",
                                               timeout_graceful_shutdown=1))
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        running.append((server, thread))
        while not server.started:
            assert thread.is_alive()
            time.sleep(0.02)
        return f"http://127.0.0.1:{port}"
    yield start
    for server, thread in running:
        server.should_exit = True
        thread.join(10)


def phone(browser, url):
    page = browser.new_context(viewport={"width": 390, "height": 760}, has_touch=True).new_page()
    page.problems = []
    page.on("pageerror", lambda e: page.problems.append(str(e)))
    page.on("console", lambda m: page.problems.append(m.text) if m.type == "error" else None)
    page.goto(url)
    return page


def drag(page, dx):
    box = page.locator("#deck").bounding_box()
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + dx, y, steps=5)
    page.mouse.up()


def shoot(page, name):
    if os.environ.get("PHOTO_SWIPER_SHOTS"):
        page.wait_for_timeout(500)
        page.screenshot(path=f"{os.environ['PHOTO_SWIPER_SHOTS']}/{name}.png")


def test_card_in_motion_does_not_widen_the_page(chromium, serve, root):
    library = Library(FolderSource(root), root / ".photo-swiper")
    page = phone(chromium, serve(library))
    card = page.locator(".card").last
    expect(card).to_be_visible()
    # Hold a frame of the outgoing animation to avoid timing-dependent assertions.
    card.evaluate("""el => {
        el.style.transition = 'none';
        el.style.transform = 'translateX(110vw) rotate(15deg)';
    }""")
    for width in (320, 390, 768):
        page.set_viewport_size({"width": width, "height": 760})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.close()


def test_swipe_review_move_and_restore(chromium, serve, tmp_path):
    root = tmp_path / "Demo photos"
    make_library(root)
    before = tree(root)
    library = Library(FolderSource(root), root / ".photo-swiper", "name")
    page = phone(chromium, serve(library))
    top = page.locator(".card:not(.fly)").last
    expect(top).to_contain_text("DEMO_0004.jpg")
    drag(page, 40)                                      # too short to count
    expect(top).to_contain_text("DEMO_0004.jpg")
    if os.environ.get("PHOTO_SWIPER_SHOTS"):
        page.mouse.move(200, 300)
        page.mouse.down()
        page.mouse.move(95, 300, steps=5)
        shoot(page, "screenshot")
        page.mouse.move(200, 300)
        page.mouse.up()
    drag(page, -200)
    expect(top).to_contain_text("DEMO_0005.jpg")
    page.keyboard.press("ArrowRight")
    page.locator("#remove").click()
    expect(page.locator("[data-count=queued]")).to_have_text("2")
    page.locator("#undo").click()
    expect(top).to_contain_text("DEMO_0006.jpg")
    expect(page.locator("[data-count=queued]")).to_have_text("1")
    page.locator("#remove").click()
    page.keyboard.press("ArrowLeft")
    expect(page.locator("[data-count=queued]")).to_have_text("3")
    assert tree(root) == before
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    shoot(page, "swipe")

    page.get_by_role("link", name="Review").click()
    expect(page.locator("#grid button")).to_have_count(3)
    page.locator("#grid button").first.click()          # keep that one after all
    expect(page.locator("#grid button")).to_have_count(2)
    page.locator("#move").click()
    shoot(page, "review")
    page.locator("#no").click()
    assert tree(root) == before
    page.locator("#move").click()
    page.locator("#yes").click()
    expect(page.locator("#say")).to_contain_text("2 photos moved")
    assert sum(name.startswith(TRASH_DIR) for name in tree(root)) == 2

    page.get_by_role("link", name="Removed").click()
    expect(page.locator("#grid button")).to_have_count(2)
    page.locator("#restore-all").click()
    expect(page.locator("#say")).to_contain_text("2 photos moved back")
    assert tree(root) == before
    assert not page.problems


def test_swiping_the_whole_library_quickly(chromium, serve, root):
    library = Library(FolderSource(root), root / ".photo-swiper")
    page = phone(chromium, serve(library))
    for _ in range(4):
        page.locator("#keep:enabled").click()
    expect(page.locator("#deck")).to_contain_text("That's every photo")
    page.keyboard.press("z")
    expect(page.locator(".card:not(.fly)")).to_have_count(1)
    assert library.counts()["kept"] == 3 and not page.problems
    page.locator("#keep").click()
    expect(page.locator("#deck")).to_contain_text("That's every photo")
    picture(root / "new.jpg")
    page.locator("#scan").click()
    expect(page.locator(".card:not(.fly)")).to_contain_text("new.jpg")


def test_a_damaged_picture_says_so(chromium, serve, root):
    for p in root.rglob("*.*"):
        p.unlink()
    (root / "broken.jpg").write_bytes(b"\xff\xd8\xff nothing")
    page = phone(chromium, serve(Library(FolderSource(root), root / ".photo-swiper")))
    expect(page.locator(".card")).to_contain_text("can't be read as a picture")


def test_the_real_userscript_on_a_fake_page(chromium, serve, tmp_path):
    bridge = Bridge(tmp_path / "pairing-key")
    bridge.POLL = 1
    library = Library(GoogleSource(bridge, tmp_path / "account"), tmp_path, "oldest")
    url = serve(library, bridge=bridge)
    jpeg = BytesIO()
    Image.new("RGB", (300, 400), "teal").save(jpeg, "JPEG")
    calls, elsewhere = [], []

    def fake(route):                                    # stands in for photos.google.com
        at = urlsplit(route.request.url)
        if at.hostname == "127.0.0.1":
            return route.continue_()
        if at.hostname == "lh3.googleusercontent.com":
            return route.fulfill(body=jpeg.getvalue(), content_type="image/jpeg",
                                 headers={"Access-Control-Allow-Origin": "https://photos.google.com",
                                          "Access-Control-Allow-Credentials": "true"})
        if at.hostname != "photos.google.com":
            elsewhere.append(route.request.url)
            return route.abort()
        if not at.path.endswith("batchexecute"):
            return route.fulfill(content_type="text/html", body="<h1>Fake Google Photos</h1><script>WIZ_global_data="
                                 '{SNlM0e:"form-token",oPEP7c:"owner@example.com",cfb2h:"build"}</script>')
        [[[rpc, payload, *_]]] = json.loads(parse_qs(route.request.post_data)["f.req"][0])
        calls.append((rpc, json.loads(payload)))
        answer = [[[f"key{n}", [f"https://lh3.googleusercontent.com/p{n}"], 1_700_000_000_000 + n, f"dedup{n}", 0, 0, 0, []]
                   for n in range(2)], None] if rpc == "lcxiM" else []
        line = json.dumps([["wrb.fr", rpc, json.dumps(answer), None, None, None, "generic"]])
        route.fulfill(content_type="application/json", body=f")]}}'\n\n{len(line)}\n{line}\n")

    def manager(d):                                     # stands in for Tampermonkey's request function
        assert urlsplit(d["url"]).hostname == "127.0.0.1"
        r = urllib.request.Request(d["url"], base64.b64decode(d["body"]), d["headers"], method=d["method"])
        try:
            with urllib.request.urlopen(r, timeout=30) as got:
                return {"status": got.status, "responseText": got.read().decode()}
        except urllib.error.HTTPError as e:
            return {"status": e.code, "responseText": ""}

    context = chromium.new_context()
    context.route("**/*", fake)
    tab = context.new_page()
    tab.route("https://photos.google.com/relay", lambda route: route.fulfill(json=manager(route.request.post_data_json)))
    tab.goto("https://photos.google.com/")
    tab.evaluate("""() => { window.unsafeWindow = window; window.GM_xmlhttpRequest = async (o) => {
        const bytes = new Uint8Array(await new Response(o.data).arrayBuffer());
        let text = ""; for (const b of bytes) text += String.fromCharCode(b);
        try {
          const r = await fetch("/relay", {method: "POST", headers: {"Content-Type": "application/json"},
            body: JSON.stringify({url: o.url, method: o.method, headers: o.headers, body: btoa(text)})});
          o.onload(await r.json());
        } catch (e) { o.onerror(e); } }; }""")
    tab.add_script_tag(content=bridge.script(int(url.rsplit(":", 1)[1])))
    expect(tab.locator("#photo-swiper-bridge")).to_contain_text("connected")
    page = phone(chromium, url)
    deadline = time.monotonic() + 30
    while page.locator(".card img").count() < 2 or not page.evaluate(
            "[...document.querySelectorAll('.card img')].every(i => i.naturalWidth === 300)"):
        assert time.monotonic() < deadline, library.status()
        tab.wait_for_timeout(100)
    page.locator("#remove").click()
    expect(page.locator("[data-count=queued]")).to_have_text("1")
    assert {c[0] for c in calls} == {"lcxiM"}           # a swipe asks Google for nothing
    page.get_by_role("link", name="Review").click()
    page.locator("#move").click()
    page.locator("#yes").click()
    expect(page.locator("#say")).to_contain_text("1 photo moved", timeout=15000)
    page.get_by_role("link", name="Swipe").click()
    page.locator("#undo").click()
    expect(page.locator("#say")).to_contain_text("Moved back", timeout=15000)
    assert calls[1:] == [("XwAOJf", [None, 1, ["dedup0"], 3]), ("XwAOJf", [None, 3, ["dedup0"], 2])]
    assert not elsewhere
    context.close()
