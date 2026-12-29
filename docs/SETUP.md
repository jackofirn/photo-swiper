# Setup, step by step

> **The easy way is the start file:** see [Install](../README.md#install) in the README. This page covers
> manual installation in a terminal and troubleshooting. If you used the start file, skip the parts that install it.

## 1. Install

1. Install Python 3.11 or newer from https://www.python.org/downloads/. On Windows, tick **Add python.exe to PATH**.
2. Choose **Code → Download ZIP** on GitHub and extract the archive.
3. Open a terminal in that folder. On Windows: open the folder in Explorer, type `powershell` in the address bar and
   press Enter.
4. Make a private Python environment and turn it on:

   | Windows (PowerShell) | macOS, Linux |
   |---|---|
   | `python -m venv .venv` | `python3 -m venv .venv` |
   | `.venv\Scripts\Activate.ps1` | `source .venv/bin/activate` |

5. Install the app: `pip install .` (or `pip install ".[heic]"` if you have iPhone HEIC photos).

Next time, only turn the environment on again (the second command in step 4).

## 2. Try the demo

1. Run `photo-swiper demo`. A page opens with made-up pictures.
2. Swipe a few left, open **Review**, and move them. Look in `photo-swiper-demo/photo-swiper-trash`.
3. Open **Removed** and move them back.
4. Press Ctrl+C in the terminal to stop. You can delete the `photo-swiper-demo` folder.

## 3. Your own photos

1. Make sure you have a backup, as before any big tidy-up.
2. Run `photo-swiper serve "/path/to/Photos"` (Windows: `photo-swiper serve "C:\Users\you\Pictures"`).
   Start with a small folder.
3. You can stop at any time. Your swipes are saved in the library and are there next time.

## 4. On your phone

1. Connect the phone to the same Wi-Fi as the computer.
2. Stop the app, and start it again with `--lan`: `photo-swiper serve "/path/to/Photos" --lan`.
3. If Windows or macOS asks whether to allow incoming connections, allow them for **private** networks only.
4. Scan the QR code, or type the link shown under it. Your phone remembers it until the app is restarted.
   To keep one link, set `PHOTO_SWIPER_KEY` to 12 or more letters and digits before starting.
5. Keep the computer awake while you swipe.

## Troubleshooting

- **`photo-swiper` is not found**: turn the environment on again (step 1.4), or use `python -m photo_swiper` instead.
- **PowerShell won't run `Activate.ps1`**: use the Command Prompt and run `.venv\Scripts\activate.bat`.
- **The phone can't open the page**: check that both are on the same Wi-Fi, and that it is not a guest network, which
  often keeps devices apart. Check the firewall. Turn off a VPN on either one. Inside WSL, the address shown belongs
  to WSL and other devices can't reach it: run the app in Windows itself.
- **"Open the full link shown in the terminal"**: the app was restarted, so the link changed. Scan the new code.
- **"address already in use"**: another program has the port. Add `--port 8766`.
- **"already open for this library"**: another window is running the app on that folder. Stop it there.
- **My iPhone photos are missing**: install HEIC support with `pip install ".[heic]"`, then start again.
- **"could not be moved"**: another program may have the file open (common on Windows), or the folder is read-only.
- **A synced folder (OneDrive, iCloud Drive, Dropbox)**: moves are synced like any other change. Pictures that are
  only in the cloud are downloaded when they are shown.

## Getting everything back without the app

The trash folder has the same subfolders as the library: `photo-swiper-trash/2024/a.jpg` came from `2024/a.jpg`. You
can move the files back by hand. To remove the app's notes from a library, delete its `.photo-swiper` folder; the
app then forgets every swipe and can't restore for you any more, so empty or restore the trash first.
