# Photo Swiper

Clean up a folder of photos from your phone, one swipe at a time: right to keep, left to remove. Nothing is ever
deleted. Photos you remove are first queued, then, when you confirm, moved to a trash folder you can restore from.

It is a small web app that runs on your own computer. Your photos stay there: no account, no upload, no cloud.

<img src="docs/screenshot.png" width="300" alt="A demo picture being dragged to the left, with a red REMOVE stamp">

## Install

No programming needed. Works on Windows, Mac and Linux.

1. **Install Python** 3.11 or newer from [python.org/downloads](https://www.python.org/downloads/). On Windows, tick
   **Add python.exe to PATH** on the installer's first screen. On Ubuntu or Debian, run
   `sudo apt install python3 python3-venv` instead.
2. **Download this project:** [get the ZIP](https://github.com/jackofirn/photo-swiper/archive/refs/heads/main.zip), or press the green **Code** button at the top of this page, then **Download ZIP**.
3. **Extract the ZIP.** On Windows, right-click it and choose **Extract All**; starting it from inside the ZIP doesn't work.
4. **Start it** from the extracted folder:

   | | |
   |---|---|
   | Windows | double-click `start.bat` |
   | Mac | double-click `start.command` |
   | Linux | open a terminal in the folder and run `./start.command` |

The first start sets everything up inside the project folder, which can take a minute and needs the internet. Then it asks what you want:

```text
  1. Try it on made-up pictures
  2. Swipe through a folder of my photos
```

Type a number and press Enter. Your browser opens by itself. Keep the black window open while you use the page.

<details>
<summary><b>It doesn't start?</b></summary>

- **Windows shows a security warning.** Check where the download came from and review the startup scripts before running them. If you are unsure, cancel.
- **"Python is not installed yet"** on Windows, though it is: run Python's installer again, choose **Modify**, and turn on
  **Add Python to environment variables**.
- **macOS blocks the launcher.** Check the source of the download and review the scripts. If you trust the code, open Terminal in the extracted folder and run `python3 start.py`.
- **"Permission denied"** on Mac or Linux: run `python3 start.py` in the folder instead.
- **No page opens:** the black window shows the address, like `http://127.0.0.1:8765/`. Type it into your browser.
- **The setup stopped halfway:** check your internet connection and start it again. For a fresh install, rename the project’s hidden `.venv` folder to `.venv-backup` and restart.

</details>

### First steps

1. Choose **1** first and swipe through 18 made-up pictures: left removes, right keeps. The arrow keys work too.
2. For your own, choose **2** and drag a folder of photos into the black window, then press Enter.
3. **Review** shows what you removed. Nothing leaves its folder until you confirm there, and then it goes to a trash folder you
   can restore from.

To swipe on your phone, start it from a terminal with `--lan` (below).

### Stop, update, remove

- **Stop:** close the black window. **Start again:** the same way as the first time.
- **Your data:** what you decided is in a folder called `.photo-swiper` inside your photo folder, next to its trash.
- **Update:** download the ZIP again and use the new folder instead of the old one.
- **Remove:** delete the project folder.

## With a terminal

The same without the start file, for people who are used to it. Open a terminal in the project folder.

You need [Python](https://www.python.org/downloads/) 3.11 or newer. Download this repository, open a terminal in its
folder, and run:

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install .
photo-swiper demo
```

(If macOS or Linux says there is no `python`, use `python3` in the first line.) This draws 18 made-up pictures in
`photo-swiper-demo/` and opens the app at http://127.0.0.1:8765. Then use your own photos, on your phone:

```bash
photo-swiper serve "/path/to/Photos" --lan
```

Scan the QR code in the terminal with your phone, on the same Wi-Fi. Step by step, with HEIC, Windows firewall and
troubleshooting: [docs/SETUP.md](docs/SETUP.md). Swiping is not a backup: have one before you tidy your only copy.

## Using it

- **Swipe**, or tap the buttons, or press the left and right arrow keys. `Z` or the middle button is Undo, as many
  times as you like. If the photo was already in the trash, Undo moves it back.
- **Review** shows what is queued. Tap a photo to keep it after all, or move them all to the trash.
- **Removed** shows the trash. Tap a photo to move it back.

To free the disk space, delete the `photo-swiper-trash` folder yourself. The app never does.

| Command | What it does |
|---|---|
| `photo-swiper demo [FOLDER]` | Draw a demo library and open it |
| `photo-swiper serve FOLDER` | Open a folder of photos |
| `photo-swiper status FOLDER` | How many are left, kept, queued and removed |
| `photo-swiper restore FOLDER [PHOTO ...] [--all]` | List the trash, or move photos back |
| `photo-swiper log FOLDER` | Every move and restore so far |

Close the app before using `status` or `restore`; a lock stops two copies from working on one library.

| Option for `demo` and `serve` | Default | Meaning |
|---|---|---|
| `--lan` | off | Let other devices on your network connect, using a private link |
| `--port N` | `8765` | Port of the web page |
| `--order shuffle\|newest\|oldest\|name` | `shuffle` | Which photos come first |
| `--max-megapixels N` | `100` | Don't preview pictures needing more memory than this (see below) |
| `--no-browser` | off | Don't open the page |
| `PHOTO_SWIPER_KEY` (environment) | new each start | A fixed key for the `--lan` link: 12 or more letters and digits |

## Which files it shows

| Format | |
|---|---|
| JPEG, PNG, WebP, BMP, TIFF | yes |
| GIF and other animations | first frame only |
| AVIF | yes, if your Pillow package was built with it (the usual ones are) |
| HEIC / HEIF (iPhone) | after `pip install ".[heic]"` |
| Videos, RAW, PSD, JPEG XL, SVG | not shown; they stay where they are, and the page counts them |

Photos are turned the right way up using their orientation tag. A JPEG is decoded at reduced size, so even 200
megapixels are fine; other formats over the limit show a message instead of the picture, and you can still decide.

## How your photos are protected

- A swipe only writes to a small database, `.photo-swiper/` in your library. Moving needs a second step, and moves
  only the photos that were on the review page.
- A move is a rename on the same drive, into the same subfolders under `photo-swiper-trash/`. It never overwrites:
  the name is claimed first, and a taken name becomes `photo (2).jpg`. The same goes for restoring.
- Each move is written down before it starts. If the program or computer stops halfway, the next start checks both
  places and finishes or cancels it.
- A photo that changed since you saw it is not moved. It comes back to the deck.
- Links (also Windows junctions) are never followed, so nothing outside the folder you chose is shown or moved.
  Hidden folders and other apps' libraries (such as `Photos Library.photoslibrary`) are skipped.
- By default only your own computer can connect. With `--lan`, every request needs the key in the link.

## Limits

- `--lan` uses plain HTTP: someone on the same network could listen in. Use it at home, not on public Wi-Fi, and
  don't forward the port to the internet.
- Only the picture itself moves. A Live Photo's `.MOV`, a RAW twin or an `.xmp` sidecar stays behind.
- A change that keeps both the file size and the modified time goes unnoticed.
- Subfolders on another drive can be viewed, but not removed from: open them as their own library.
- It was tested on Linux. The Windows and macOS code paths have not been run by hand yet; the CI workflow is set up
  to test them. No physical phone was used: the phone layout was checked in Chromium at phone size.

## Experimental: Google Photos

There is a second source, separate and off by default, that works on Google Photos through a userscript in your own
signed-in browser. It is **unofficial**, relies on undocumented requests that can break any day, and **may conflict
with Google's terms**. It has only been tested against a fake page, never with a real account in this version. Read
[docs/GOOGLE_PHOTOS.md](docs/GOOGLE_PHOTOS.md) before deciding.

## How it works

```
src/photo_swiper/
  sources/base.py     what a photo source must do: scan, preview, trash, restore, settle
  sources/folder.py   the local folder, and all the file-safety code
  sources/google.py   the experimental Google Photos source, with its userscript
  library.py          swipes, Undo, the queue and interrupted moves (SQLite)
  app.py              FastAPI pages and JSON API, and who may connect
  images.py           previews (Pillow)
  static/, templates/ the pages: plain JavaScript, no build step
```

To add another source, subclass `Source` and pass it to `Library`; the deck, review and Undo work unchanged.

## Tests

```bash
pip install ".[test]"
python -m pytest
```

They include killing the program at each step of a move, name clashes, links, edited and deleted files, all eight
photo orientations, and very large images. For the browser tests, also run `pip install ".[browser]"` and
`python -m playwright install chromium`; without them those tests are skipped.

## License

MIT, see [LICENSE](LICENSE). Credits: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
