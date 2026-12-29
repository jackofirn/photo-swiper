# Google Photos (experimental, unofficial)

**Decide first.** Google's official APIs can't list your whole library or move photos to the trash. This source works
around that by making the same undocumented requests the Google Photos page makes, from your own signed-in tab.

- It can stop working at any moment, when Google changes the page.
- Automating the page may conflict with Google's terms, and Google could limit your account. Read the terms and
  decide for yourself. This project is not connected to Google.
- This version has been tested only against a fake page. It has **not** been tried with a real account or a real
  userscript manager. If you try it, begin with one photo you don't need, and check Google Photos afterwards.

An alternative without any of this: export your photos with Google Takeout, and swipe through the exported folder.

## What it can and can't do

- The userscript knows four jobs: list photos, fetch a preview, move to the trash, move back. It has no job for
  deleting permanently or emptying the trash.
- Swiping sends nothing to Google. Only photos you confirm on the Review page are moved, to Google Photos' own trash,
  **which Google empties by itself after a while**.
- The script needs a private pairing key and talks only to `127.0.0.1`, so the app and that browser must be on the
  same computer.
- Your Google password and cookies stay in the browser. The app receives the list of photos, the previews, and an
  account identifier, which it uses to refuse a different account.
- Photos a partner shares with you are not shown.
- Removing a photo removes it from Google Photos on all your devices.

## Setup

1. Run `photo-swiper google-experimental`. Your swipes and the pairing key are kept in `~/.photo-swiper-google`
   (change it with `--state FOLDER`). Add `--lan` to swipe on your phone.
2. Follow the steps on the **Connect** page: install a userscript manager (such as Tampermonkey) in a Chromium
   browser, install the bridge script from the page, then open and reload Google Photos.
3. A badge in that tab says "connected". Leave the tab open, and go to **Swipe**.

If you change `--port`, install the script again: the port is written in it.

## When the answer is unclear

If the tab closes during a move, Google may or may not have done it. Such photos stay on the Review page as "May
already be in the trash". Tap one to restore it, or move them again; the app never repeats a move by itself.

## Disconnecting

Remove the script from the userscript manager, stop the app, and delete `~/.photo-swiper-google/pairing-key`.
