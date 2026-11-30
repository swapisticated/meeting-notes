# /// script
# requires-python = ">=3.10"
# dependencies = [
#   "soundcard", "numpy", "groq", "pystray", "pillow",
#   "PyGObject; sys_platform == 'linux'",
# ]
# ///
"""Tray / menu-bar icon for meet: click Start, click Stop, get a notification when notes are ready.

    meet tray

Grey ring = idle, red dot = recording, amber dot = writing notes.
Meetings are named automatically from their notes.
"""
import datetime
import os
import subprocess
import sys
import threading
import time

if sys.stdout is None:  # started without a console (e.g. at login on Windows)
    sys.stdout = sys.stderr = open(os.devnull, "w")

import pystray  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

import meet  # noqa: E402


def dot(color, ring=False):
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    if ring:
        draw.ellipse((10, 10, 54, 54), outline=color, width=6)
    else:
        draw.ellipse((8, 8, 56, 56), fill=color)
    return img


ICONS = {"idle": dot("#9aa4b2", ring=True), "rec": dot("#f85149"), "busy": dot("#d29922")}


def notify(icon, title, message):
    try:
        if sys.platform == "darwin":
            script = f'display notification {message!r} with title {title!r}'.replace("'", '"')
            subprocess.run(["osascript", "-e", script], check=False)
        elif sys.platform.startswith("linux"):
            subprocess.run(["notify-send", "-a", "meet", title, message], check=False)
        else:
            icon.notify(message, title)
    except Exception:
        pass  # a missing notifier never stops the recording


def open_path(path):
    if sys.platform == "darwin":
        subprocess.run(["open", str(path)], check=False)
    elif sys.platform.startswith("linux"):
        subprocess.run(["xdg-open", str(path)], check=False)
    else:
        os.startfile(path)  # noqa: S606


class Tray:
    def __init__(self):
        self.state, self.started, self.halt = "idle", 0.0, threading.Event()
        self.last = None  # folder of the last finished meeting
        self.icon = pystray.Icon("meet", ICONS["idle"], "meet", menu=pystray.Menu(
            pystray.MenuItem(lambda _: self.status(), None, enabled=False),
            pystray.MenuItem(lambda _: "Stop notes" if self.state == "rec" else "Start notes",
                             self.toggle, default=True, enabled=lambda _: self.state != "busy"),
            pystray.MenuItem("Open last notes", lambda: open_path(self.last / "notes.md"),
                             enabled=lambda _: self.last is not None),
            pystray.MenuItem("Open meetings folder", lambda: open_path(meet.ROOT)),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Quit", self.quit, enabled=lambda _: self.state == "idle"),
        ))

    def status(self):
        if self.state == "rec":
            s = int(time.monotonic() - self.started)
            return f"● Recording  {s // 60:02d}:{s % 60:02d}"
        return "Writing notes…" if self.state == "busy" else "Ready"

    def set(self, state):
        self.state = state
        self.icon.icon = ICONS[state]
        self.icon.title = f"meet: {self.status()}"
        self.icon.update_menu()

    def toggle(self):
        if self.state == "idle":
            self.halt = threading.Event()
            self.started = time.monotonic()
            threading.Thread(target=self.run, daemon=True).start()
            self.set("rec")
            notify(self.icon, "meet", "Recording. Click the icon and choose Stop notes when the meeting ends.")
        elif self.state == "rec":
            self.halt.set()

    def run(self):
        folder = meet.ROOT / f"{datetime.datetime.now():%Y-%m-%d_%H%M}_meeting"
        folder.mkdir(parents=True, exist_ok=True)
        threading.Thread(target=self.tick, daemon=True).start()
        try:
            meet.capture(folder, halt=self.halt)
            self.set("busy")
            notes = meet.process(folder)
            try:
                title = meet.title_for(notes)
                named = folder.with_name(f"{folder.name.rsplit('_', 1)[0]}_{meet.slug(title)}")
                folder = folder.rename(named) if not named.exists() else folder
            except Exception:
                title = "Meeting"  # notes are saved; only the nicer name failed
            self.last = folder
            notify(self.icon, f"Notes ready: {title}", meet.summary_of(notes)[:200] or str(folder))
        except SystemExit as e:  # meet.process exits with a message when something fails
            notify(self.icon, "meet: notes failed", f"{e.code}"[:200])
        except Exception as e:
            notify(self.icon, "meet: something went wrong", f"{e}"[:200])
        finally:
            self.set("idle")

    def tick(self):
        while self.state != "idle" or not self.halt.is_set():
            if self.state == "rec":
                self.icon.title = f"meet: {self.status()}"
                self.icon.update_menu()
            time.sleep(1)
            if self.state == "idle" and self.halt.is_set():
                break

    def quit(self):
        self.icon.stop()


if __name__ == "__main__":
    print("meet is in your tray / menu bar. Keep this window open (or minimised) while you use it.")
    Tray().icon.run()
