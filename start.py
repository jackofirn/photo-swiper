"""Start Photo Swiper: python start.py

The first start installs it into a folder called .venv beside this file, and nowhere else.
On Windows double-click start.bat; on a Mac double-click start.command.
"""
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

NAME = "Photo Swiper"
COMMAND = "photo-swiper"
INSTALL = "."
PYTHON = (3, 11)
PORT = 8765
DATA = ".photo-swiper-demo"          # a folder in your home folder, where {data} below points
CHOICES = [
    ("Try it on made-up pictures", ["demo", "{data}", "--no-browser", "--port", "{port}"]),
    ("Swipe through a folder of my photos", ["serve", "{ask:Which folder? You can drag it into this window: }", "--no-browser", "--port", "{port}"]),
]

HERE = Path(__file__).resolve().parent
VENV = HERE / ".venv"
WINDOWS = os.name == "nt"


def stop(message):
    print("\n" + message)
    sys.exit(1)


def check_python():
    if sys.version_info < PYTHON:
        stop("%s needs Python %d.%d or newer, and this is Python %d.%d.\n"
             "Get the newest one from https://www.python.org/downloads/ and start this again."
             % ((NAME,) + PYTHON + tuple(sys.version_info[:2])))


def install():
    """Install the project into its own .venv folder. Only the first start, or a changed pyproject.toml, does any work."""
    bin_folder = VENV / ("Scripts" if WINDOWS else "bin")
    python = bin_folder / ("python.exe" if WINDOWS else "python")
    program = bin_folder / (COMMAND + (".exe" if WINDOWS else ""))
    stamp = VENV / "installed.txt"
    want = "%s\n%s\n%s" % (HERE, INSTALL, (HERE / "pyproject.toml").read_text(encoding="utf-8"))
    if program.exists() and stamp.exists() and stamp.read_text(encoding="utf-8") == want:
        return [str(program)]
    print("Setting up %s. This happens once and can take a minute..." % NAME, flush=True)
    if VENV.is_symlink() or (VENV.exists() and not (VENV / "pyvenv.cfg").is_file()):
        stop("There is already a .venv here that this launcher cannot use. Move it aside and try again.")
    made = subprocess.run([sys.executable, "-m", "venv", str(VENV)])
    if made.returncode:
        stop("Python couldn't make a private folder for the project.\n"
             "On Ubuntu or Debian, run this and start again:  sudo apt install python3-venv")
    done = subprocess.run([str(python), "-m", "pip", "install", "--quiet", "--disable-pip-version-check", "-e", INSTALL],
                          cwd=str(HERE))
    if done.returncode:
        stop("The installation didn't finish. Check your internet connection and start this again.")
    stamp.write_text(want, encoding="utf-8")
    print("Done.\n")
    return [str(program)]


def choose(argument):
    if argument:
        if argument.isdigit() and 1 <= int(argument) <= len(CHOICES):
            return CHOICES[int(argument) - 1]
        stop("Use a number from 1 to %d, or nothing to see the menu." % len(CHOICES))
    if len(CHOICES) == 1:
        return CHOICES[0]
    print(NAME + "\n")
    for number, (label, *_) in enumerate(CHOICES, 1):
        print("  %d. %s" % (number, label))
    while True:
        try:
            answer = input("\nType a number and press Enter (just Enter = 1): ").strip() or "1"
        except EOFError:
            answer = "1"
        if answer.isdigit() and 1 <= int(answer) <= len(CHOICES):
            print()
            return CHOICES[int(answer) - 1]


def first_things_first(choice):
    """Watching needs the settings file that the choice above it makes."""
    if len(choice) > 2 and not (Path.home() / DATA / choice[2]).exists():
        before = CHOICES[CHOICES.index(choice) - 1]
        print("Nothing is set up yet, so this opens first: %s\n"
              "When you are done there, close this window and start again with number %d.\n"
              % (before[0], CHOICES.index(choice) + 1))
        return before
    return choice


def free_port():
    for port in range(PORT, PORT + 50):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) == 0:
                continue                       # another program answers there
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    stop("No free port was found. Close some programs and try again.")


def wait_for(url, process, seconds=60):
    end = time.time() + seconds
    while time.time() < end and process.poll() is None:
        try:
            with urllib.request.urlopen(url, timeout=10) as answer:
                return answer.status == 200
        except OSError:
            time.sleep(0.3)
    return False


def run(program, choice, checking=False):
    port = free_port()
    data = Path.home() / DATA
    command = list(program)
    for word in choice[1]:
        if word.startswith("{ask:"):
            word = input(word[5:-1]).strip().strip("'\"")
            if not WINDOWS:
                word = word.replace("\\ ", " ")               # a folder dragged into a Mac terminal
        else:
            word = word.replace("{port}", str(port)).replace("{data}", str(data))
        command.append(word)
    if not any("{port}" in a for a in choice[1]):
        code = subprocess.call(command, cwd=str(HERE))
        if WINDOWS and not code:
            input("\nPress Enter to close this window.")
        return code
    url = "http://127.0.0.1:%d/" % port
    process = subprocess.Popen(command, cwd=str(HERE))
    try:
        if checking:
            ok = wait_for(url, process)
            print("The page opened." if ok else "The page did NOT open.")
            return 0 if ok else 1

        def show():
            if wait_for(url, process):
                print("\n  Open in your browser:  %s\n  To stop: close this window, or press Ctrl+C.\n" % url, flush=True)
                webbrowser.open(url)
        threading.Thread(target=show, daemon=True).start()
        return process.wait()
    except KeyboardInterrupt:
        return 0
    finally:
        process.terminate()
        try:
            process.wait(5)
        except subprocess.TimeoutExpired:
            process.kill()


def main():
    argument = sys.argv[1] if len(sys.argv) > 1 else ""
    if argument == "--version-ok":             # start.command asks this to pick a Python
        return 0 if sys.version_info >= PYTHON else 1
    check_python()
    if argument in ("-h", "--help"):
        print(__doc__)
        for number, (label, *_) in enumerate(CHOICES, 1):
            print("  python start.py %d    %s" % (number, label))
        return 0
    program = install() if INSTALL else [sys.executable]
    if argument == "--check":                  # used by the automatic tests on GitHub
        return run(program, CHOICES[0], checking=True)
    return run(program, first_things_first(choose(argument)))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(0)
