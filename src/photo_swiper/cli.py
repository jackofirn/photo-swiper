"""photo-swiper: start the app, or look at and undo what it did."""
from __future__ import annotations

import argparse
import json
import os
import secrets
import socket
import sys
import threading
import webbrowser
from pathlib import Path

from . import __version__
from .library import ORDERS, Busy, Library
from .sources.base import SourceError
from .sources.folder import STATE_DIR, FolderSource


def _lan_address() -> str:
    """This computer's address on its network. Connecting a UDP socket sends nothing."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))
            return s.getsockname()[0]
        except OSError:
            return "127.0.0.1"


def _run(library: Library, args, bridge=None) -> None:
    import uvicorn

    from .app import create_app

    host, key, url = "127.0.0.1", None, f"http://127.0.0.1:{args.port}/"
    if args.lan:
        host = "0.0.0.0"
        key = os.environ.get("PHOTO_SWIPER_KEY") or secrets.token_hex(8)
        if len(key) < 12 or not key.isalnum():
            raise SourceError("PHOTO_SWIPER_KEY must be at least 12 letters and digits.")
        phone = f"http://{_lan_address()}:{args.port}/?key={key}"
        url += f"?key={key}"
        import segno
        if sys.stdout.isatty():
            segno.make(phone).terminal(compact=True)
        print(f"On your phone, on the same Wi-Fi: {phone}\nAnyone with this link can use the app. The connection is "
              "not encrypted: use it on a network you trust.")
    print(f"On this computer: {url}\nPress Ctrl+C to stop.", flush=True)
    if not args.no_browser:
        threading.Timer(1, webbrowser.open, (url + ("google" if bridge and not key else ""),)).start()
    uvicorn.run(create_app(library, key=key, port=args.port, bridge=bridge), host=host, port=args.port,
                log_level="warning", timeout_graceful_shutdown=2)


def _folder(args) -> Library:
    source = FolderSource(args.folder, getattr(args, "max_megapixels", 100))
    return Library(source, source.root / STATE_DIR, getattr(args, "order", "name"))


def _existing(args) -> Library:
    if not (Path(args.folder).expanduser() / STATE_DIR / "state.db").exists():
        raise SourceError(f"Photo Swiper has not been used on {args.folder}")
    return _folder(args)


def serve(args) -> int:
    _run(_folder(args), args)
    return 0


def demo(args) -> int:
    from .demo import make_library

    folder = Path(args.folder)
    if not (folder / STATE_DIR).is_dir():
        if folder.exists() and (not folder.is_dir() or any(folder.iterdir())):
            raise SourceError(f"{folder} already exists and isn't a demo library. Name another folder.")
        print(f"Drawing {make_library(folder)} demo pictures in {folder.resolve()}")
    return serve(args)


def google(args) -> int:
    from .sources.google import Bridge, GoogleSource

    state = Path(args.state).expanduser()
    print("EXPERIMENTAL AND UNOFFICIAL: this uses undocumented Google Photos requests that can stop working at any "
          "time and may conflict with Google's terms. Read docs/GOOGLE_PHOTOS.md first.")
    bridge = Bridge(state / "pairing-key")
    _run(Library(GoogleSource(bridge, state / "account"), state, args.order), args, bridge)
    return 0


def status(args) -> int:
    library = _existing(args)
    library.scan()
    c = library.counts()
    print(f"{c['open']} to swipe, {c['kept']} kept, {c['queued']} waiting for review, {c['moved']} in the trash folder")
    library.close()
    return 0


def restore(args) -> int:
    library = _existing(args)
    try:
        photos = library.trashed()
        chosen = photos if args.all else [p for p in photos if p["trash"].split("/", 1)[1] in args.photo]
        unknown = set(args.photo) - {p["trash"].split("/", 1)[1] for p in photos}
        if not args.all and not args.photo:
            for p in photos:
                print(f"{p['moved_at'][:16]}  {p['trash'].split('/', 1)[1]}{'' if p['there'] else '  (file is gone)'}")
            print(f"{len(photos)} in the trash folder. Name the ones to move back, or use --all.")
            return 0
        result = library.restore([p["id"] for p in chosen])
        print(f"{result['restored']} moved back.")
        for s in result["skipped"]:
            print(f"Not moved back: {s['ref']}: {s['reason']}", file=sys.stderr)
        for name in sorted(unknown):
            print(f"Not in the trash folder: {name}", file=sys.stderr)
        return 1 if result["skipped"] or unknown else 0
    finally:
        library.close()


def log(args) -> int:
    path = Path(args.folder).expanduser() / STATE_DIR / "log.jsonl"
    if not path.exists():
        print("Nothing has been moved yet.")
        return 0
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            e = json.loads(line)
            print(e.pop("at"), e.pop("event"), *(f"{k}={v}" for k, v in e.items()), sep="  ")
        except (ValueError, KeyError, AttributeError):
            print(line)                     # a line cut short by a power cut
    return 0


def _port(text: str) -> int:
    n = int(text)
    if not 1 <= n <= 65535:
        raise ValueError
    return n


def main(argv: list[str] | None = None) -> int:
    top = argparse.ArgumentParser(prog="photo-swiper", description="Swipe through your photos: keep or remove.")
    top.add_argument("--version", action="version", version=__version__)
    commands = top.add_subparsers(dest="command", required=True)

    server = argparse.ArgumentParser(add_help=False)
    server.add_argument("--port", type=_port, default=8765, help="default: 8765")
    server.add_argument("--lan", action="store_true", help="let your phone connect over Wi-Fi, with a private link")
    server.add_argument("--order", choices=ORDERS, default="shuffle", help="which photos come first (default: shuffle)")
    server.add_argument("--no-browser", action="store_true", help="don't open the page")
    files = argparse.ArgumentParser(add_help=False)
    files.add_argument("--max-megapixels", type=int, default=100, metavar="N",
                       help="don't preview pictures that need more than this to decode (default: 100)")

    p = commands.add_parser("demo", parents=[server, files], help="try it on made-up pictures")
    p.add_argument("folder", nargs="?", default="photo-swiper-demo", help="where to draw them")
    p.set_defaults(run=demo)
    p = commands.add_parser("serve", parents=[server, files], help="open a folder of photos")
    p.add_argument("folder")
    p.set_defaults(run=serve)
    p = commands.add_parser("status", help="how far you are")
    p.add_argument("folder")
    p.set_defaults(run=status)
    p = commands.add_parser("restore", help="move photos back out of the trash folder")
    p.add_argument("folder")
    p.add_argument("photo", nargs="*", help="a path as this command lists it; none = list them")
    p.add_argument("--all", action="store_true", help="move everything back")
    p.set_defaults(run=restore)
    p = commands.add_parser("log", help="every move and restore so far")
    p.add_argument("folder")
    p.set_defaults(run=log)
    p = commands.add_parser("google-experimental", parents=[server],
                            help="unofficial: use Google Photos through your own browser")
    p.add_argument("--state", default="~/.photo-swiper-google", help="where to keep decisions and the pairing key")
    p.set_defaults(run=google)

    args = top.parse_args(argv)
    try:
        return args.run(args)
    except (SourceError, Busy) as e:
        print(f"photo-swiper: {e}", file=sys.stderr)
        return 1
