# /// script
# requires-python = ">=3.10"
# dependencies = ["soundcard", "numpy", "openai", "PySide6-Essentials"]
# ///
"""Tray / menu-bar icon for meet: click to start, click to stop, get a notification when notes are ready.

    meet tray

Runs in the background (the terminal can be closed). Left-click starts and stops (on a Mac, click opens the menu). Right-click opens the menu.
White wave = ready, red = recording, amber = writing notes. Meetings are named from their notes.
"""
import datetime
import os
import shutil
import traceback
import signal
import subprocess
import sys
import threading
import time

LOG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tray.log")
if sys.stdout is None or not sys.stdout.isatty():  # started in the background or at login
    sys.stdout = sys.stderr = open(LOG, "a", buffering=1, encoding="utf-8")

import tempfile  # noqa: E402

from PySide6.QtCore import QLockFile, QObject, QRectF, Qt, QTimer, Signal  # noqa: E402
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap  # noqa: E402
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon  # noqa: E402

import meet  # noqa: E402

WAVE = (0.38, 0.72, 1.0, 0.72, 0.38)  # bar heights of the sound-wave mark


def icon(state):
    """The sound-wave mark: bare when ready, on a red tile when recording, amber while writing."""
    size = 128
    pix = QPixmap(size, size)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    tile = {"rec": "#f85149", "busy": "#e3a008"}.get(state)
    if tile:
        p.setBrush(QColor(tile))
        p.drawRoundedRect(QRectF(0, 0, size, size), 30, 30)
    p.setBrush(QColor("#ffffff"))
    bar, gap = 14, 8
    left = (size - (len(WAVE) * bar + (len(WAVE) - 1) * gap)) / 2
    for i, h in enumerate(WAVE):
        height = h * (size * (0.62 if tile else 0.86))
        p.drawRoundedRect(QRectF(left + i * (bar + gap), (size - height) / 2, bar, height), bar / 2, bar / 2)
    p.end()
    return QIcon(pix)


def default_app(mime):
    try:
        out = subprocess.run(["xdg-mime", "query", "default", mime], capture_output=True, text=True, timeout=5)
        return out.stdout.strip()
    except Exception:
        return ""


def open_path(path, folder=False):
    if sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    elif sys.platform == "win32":
        os.startfile(path)  # noqa: S606
    elif folder:
        # Prefer a real file manager: many Linux setups open folders in a terminal by default.
        fm = next((f for f in ("nautilus", "dolphin", "thunar", "nemo", "pcmanfm-qt", "pcmanfm", "caja")
                   if shutil.which(f)), None)
        subprocess.Popen([fm, str(path)] if fm else ["xdg-open", str(path)])
    else:
        # .md often has no app set on Linux; fall back to the app for plain text.
        app = default_app("text/markdown") or default_app("text/plain")
        if app and shutil.which("gtk-launch"):
            subprocess.Popen(["gtk-launch", app.removesuffix(".desktop"), str(path)])
        else:
            subprocess.Popen(["xdg-open", str(path)])


def latest_notes():
    notes = list(meet.ROOT.glob("*/notes.md"))
    return max(notes, key=lambda p: p.stat().st_mtime) if notes else None


class Tray(QObject):
    changed = Signal()
    message = Signal(str, str)

    def __init__(self, app):
        super().__init__()
        self.app, self.state, self.started, self.halt = app, "idle", 0.0, threading.Event()
        self.icons = {s: icon(s) for s in ("idle", "rec", "busy")}
        self.tray = QSystemTrayIcon(self.icons["idle"])

        menu = QMenu()
        self.status_item = menu.addAction("Ready")
        self.status_item.setEnabled(False)
        self.toggle_item = menu.addAction("Start notes", self.toggle)
        menu.addSeparator()
        self.last_item = menu.addAction("Open last notes", lambda: open_path(latest_notes()))
        menu.addAction("Open meetings folder", lambda: open_path(meet.ROOT, folder=True))
        menu.addSeparator()
        self.quit_item = menu.addAction("Quit", app.quit)
        self.menu = menu  # keep a reference: Qt drops menus that Python garbage-collects
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self.clicked)

        self.changed.connect(self.refresh)
        self.message.connect(self.notify)
        self.clock = QTimer(self, interval=1000, timeout=self.refresh)
        self.clock.start()
        meet.ROOT.mkdir(parents=True, exist_ok=True)
        self.refresh()
        self.tray.show()

    def clicked(self, reason):
        # macOS opens the menu on click by itself; elsewhere a left-click starts or stops.
        if reason == QSystemTrayIcon.ActivationReason.Trigger and sys.platform != "darwin":
            self.toggle()

    def status(self):
        if self.state == "rec":
            s = int(time.monotonic() - self.started)
            return f"Recording  {s // 60:02d}:{s % 60:02d}"
        return "Writing notes…" if self.state == "busy" else "Ready"

    def refresh(self):
        self.tray.setIcon(self.icons[self.state])
        self.tray.setToolTip(f"meet · {self.status()}")
        self.status_item.setText(self.status())
        self.toggle_item.setText("Stop notes" if self.state == "rec" else "Start notes")
        self.toggle_item.setEnabled(self.state != "busy")
        self.last_item.setEnabled(latest_notes() is not None)
        self.quit_item.setEnabled(self.state == "idle")

    def notify(self, title, text):
        try:
            if sys.platform.startswith("linux") and shutil.which("notify-send"):
                subprocess.Popen(["notify-send", "-a", "meet", title, text])
            elif sys.platform == "darwin":
                # Passed as arguments: built into the script text, any quote or apostrophe in the
                # summary ("it's") broke the script and the notification never showed.
                subprocess.Popen(["osascript", "-e", "on run argv", "-e",
                                  "display notification (item 2 of argv) with title (item 1 of argv)",
                                  "-e", "end run", title, text])
            else:
                self.tray.showMessage(title, text)
        except Exception:
            pass  # a missing notifier never stops the recording

    def deaf(self):
        """Said at the start of a recording that will only have the user's own microphone on it."""
        fix = "Run `meet setup sound` to finish the Mac sound setup." if sys.platform == "darwin" else "Run `meet check` to see why."
        print("Call audio is not being recorded: no call-audio device.")
        self.message.emit("meet · can't hear the call", f"Only your microphone is being recorded. {fix}")

    def set(self, state):
        self.state = state
        self.changed.emit()  # widgets are only touched on the UI thread

    def toggle(self):
        if self.state == "idle":
            self.halt = threading.Event()
            self.started = time.monotonic()
            self.set("rec")
            threading.Thread(target=self.run, daemon=True).start()
            self.message.emit("meet · recording", "Click the icon again when the meeting ends.")
        elif self.state == "rec":
            self.halt.set()

    def run(self):
        folder = meet.ROOT / f"{datetime.datetime.now():%Y-%m-%d_%H%M}_meeting"
        folder.mkdir(parents=True, exist_ok=True)
        try:
            meet.capture(folder, halt=self.halt, deaf=self.deaf)
            if time.monotonic() - self.started < 15:  # a stray click, not a meeting
                shutil.rmtree(folder)
                print("Under 15 seconds: recording discarded.")
                self.message.emit("meet · nothing saved", "That was under 15 seconds, so it was discarded.")
                return
            self.set("busy")
            _, title, notes = meet.process(folder)
            self.message.emit(f"Notes ready · {title}", meet.summary_of(notes)[:200] or "Open them from the icon.")
        # Every failure goes to tray.log as well: a notification is gone once it fades.
        except SystemExit as e:  # meet.process exits with a message when something fails
            print(f"\n FAILED: {e.code}")
            self.message.emit("meet · notes failed", f"{e.code}"[:200])
        except Exception as e:
            traceback.print_exc()
            self.message.emit("meet · something went wrong", f"{e}"[:200])
        finally:
            self.set("idle")


if __name__ == "__main__":
    signal.signal(signal.SIGINT, signal.SIG_DFL)  # let Ctrl+C close it; Qt's loop would swallow it
    lock = QLockFile(os.path.join(tempfile.gettempdir(), "meet-tray.lock"))
    if not lock.tryLock(200):
        print("meet tray is already running.")
        sys.exit(0)
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    if not QSystemTrayIcon.isSystemTrayAvailable():
        sys.exit("No tray found. On GNOME, install the AppIndicator extension; or use plain `meet`.")
    tray = Tray(app)
    print(f"{datetime.datetime.now():%Y-%m-%d %H:%M} tray started")
    sys.exit(app.exec())
