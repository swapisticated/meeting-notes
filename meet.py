# /// script
# requires-python = ">=3.10"
# dependencies = ["soundcard", "numpy", "groq"]
# ///
"""Meeting note taker: record a call, transcribe it, write minutes, post to Slack.

    meet check              6-second test that both sides of a call are heard
    meet weekly standup     record until Ctrl+C, then transcribe + write notes
    meet redo <folder>      re-run transcript + notes on a saved recording
    meet test               self-check, no audio or network

("meet" is installed by install.sh / install.ps1; without it: uv run meet.py ...)

Settings go in meet.env next to this file (see README.md):
    GROQ_API_KEY          required, free at console.groq.com/keys
    MEET_NAME             your name, so the notes can name "me"
    MEET_SLACK_WEBHOOK    optional, Slack incoming webhook to post notes to
    MEET_DIR              where meetings are saved (default ~/meetings)
    MEET_LANG             force a language, e.g. "hi" or "en" (default auto-detect)
    MEET_SILENCE          loudness below which audio counts as silence (default 0.006)
    MEET_LOOPBACK         macOS only: loopback device name (default BlackHole)
"""
import bisect
import collections
import datetime
import io
import json
import os
import pathlib
import re
import sys
import textwrap
import threading
import time
import urllib.request
import wave

import numpy as np

CONFIG = pathlib.Path(__file__).with_name("meet.env")
if CONFIG.exists():
    for line in CONFIG.read_text(encoding="utf-8-sig").splitlines():
        key, sep, value = line.partition("=")
        if sep and not line.lstrip().startswith("#"):
            os.environ.setdefault(key.strip(), value.strip().strip('"'))

RATE = 16000
FRAME = RATE // 10  # 100 ms
CHUNK = 8 * 60 * RATE  # 8 min of 16 kHz WAV is ~15 MB, under Groq's 25 MB free-tier file limit
PIECE = 12000  # transcript characters per summary request, sized for the 8K tokens/min free tier
ROOT = pathlib.Path(os.environ.get("MEET_DIR") or pathlib.Path.home() / "meetings")  # empty counts as unset
WHISPER = "whisper-large-v3"
LLM = "openai/gpt-oss-120b"

PROMPT = """You write minutes of a meeting.

The input is either the meeting transcript or notes already taken from consecutive parts of it. In the transcript, "me" is the person who recorded the call and "them" is everyone else on the call mixed together. It is machine-transcribed, so expect wrong words and mixed Hindi and English. Use names instead of the labels wherever the conversation makes clear who is speaking.

Write in English, in markdown, with these sections:

## Summary
Three to five sentences on what the meeting was about and where it landed.

## Minutes
The discussion in order, grouped by topic, with who said or argued what.

## Decisions
What was agreed.

## Action items
One line each: owner, task, deadline. Write "owner not stated" or "no deadline stated" instead of guessing.

## Open questions
What was raised and left unresolved.

Include only what was said in the meeting. Write "None" under a section that has nothing. Do not use tables."""

PART_PROMPT = """You take notes on one part of a longer meeting transcript. "me" is the person who recorded the call and "them" is everyone else. Use names wherever the conversation makes clear who is speaking.

Note, in English and under 500 words: the topics discussed and who said what, decisions, action items (owner, task, deadline as stated), and open questions. Include only what was said."""

# ---------------------------------------------------------------- terminal look

TTY = sys.stdout.isatty()
if TTY and os.name == "nt":
    os.system("")  # switches on ANSI colours in the Windows console
RED, GREEN, CYAN, DIM, BOLD, RESET = (
    ("\033[31m", "\033[32m", "\033[36m", "\033[2m", "\033[1m", "\033[0m") if TTY else ("",) * 6
)
CLEAR = "\033[K" if TTY else ""
BARS = " ▁▂▃▄▅▆▇█"
SPIN = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
LOGO = (
    "███╗   ███╗███████╗███████╗████████╗",
    "████╗ ████║██╔════╝██╔════╝╚══██╔══╝",
    "██╔████╔██║█████╗  █████╗     ██║   ",
    "██║╚██╔╝██║██╔══╝  ██╔══╝     ██║   ",
    "██║ ╚═╝ ██║███████╗███████╗   ██║   ",
    "╚═╝     ╚═╝╚══════╝╚══════╝   ╚═╝   ",
)
GRADIENT = ((57, 197, 207), (142, 224, 253), (110, 142, 251))  # teal → sky → blue


def gradient(line, width):
    """Colour each character along the logo's teal-to-blue gradient (24-bit colour)."""
    if not TTY:
        return line
    out = ""
    for i, ch in enumerate(line):
        x = i / max(width - 1, 1) * (len(GRADIENT) - 1)
        a, b = GRADIENT[int(x)], GRADIENT[min(int(x) + 1, len(GRADIENT) - 1)]
        r, g, bl = (round(a[k] + (b[k] - a[k]) * (x - int(x))) for k in range(3))
        out += f"\033[38;2;{r};{g};{bl}m{ch}"
    return out + RESET


def banner(tagline="meeting notes · free AI note taker"):
    width = max(map(len, LOGO))
    return "\n" + "\n".join(f"   {gradient(row, width)}" for row in LOGO) + f"\n   {DIM}{tagline}{RESET}\n"


SHOW_BANNER = True  # the setup wizard prints its own
LEVELS = {}  # who -> recent loudness, filled by the recorder threads for the live meter


def bar(rms):
    """One meter character: -60 dB is empty, -10 dB is full."""
    db = 20 * np.log10(max(rms, 1e-9))
    return BARS[int(np.clip((db + 60) / 50 * (len(BARS) - 1), 0, len(BARS) - 1))]


class Step:
    """A spinner on one line while work runs, then a tick or a cross."""

    def __init__(self):
        self.text, self.stop, self.thread = None, threading.Event(), None

    def __call__(self, text=None, ok=True):
        if self.text is not None:
            self.stop.set()
            if self.thread:
                self.thread.join()
            mark = f"{GREEN}✓{RESET}" if ok else f"{RED}✗{RESET}"
            print(f"\r {mark} {self.text}{CLEAR}", flush=True)
        self.text = text
        if text is None:
            return
        if not TTY:
            print(f" · {text}", flush=True)
            self.text, self.thread = None, None  # plain logs: no spinner, no tick line
            return
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self.spin, daemon=True)
        self.thread.start()

    def spin(self):
        i = 0
        while not self.stop.wait(0.08):
            print(f"\r {CYAN}{SPIN[i % len(SPIN)]}{RESET} {self.text}{CLEAR}", end="", flush=True)
            i += 1


step = Step()


def sources():
    import soundcard as sc

    found = {"me": sc.default_microphone()}
    try:
        if sys.platform == "darwin":
            # macOS exposes no system-audio loopback; BlackHole appears as an input device.
            found["them"] = sc.get_microphone(os.environ.get("MEET_LOOPBACK", "BlackHole"))
        else:
            found["them"] = loopback_of(sc, sc.default_speaker())
    except Exception as e:
        print(f" {RED}!{RESET} No call-audio device found ({e}); recording your mic only.")
    for who, dev in found.items():
        print(f"   {DIM}{who:<5}{RESET}{dev.name}")
    print()
    return found


def loopback_of(sc, speaker):
    """The capture device for what `speaker` plays.

    Looked up among loopback devices only: Bluetooth headsets in a call also expose a
    microphone with the speaker's exact name, and a lookup by name picks that mic.
    """
    loops = [m for m in sc.all_microphones(include_loopback=True) if m.isloopback]
    for match in (lambda m: m.id in (speaker.id, f"{speaker.id}.monitor"), lambda m: speaker.name in m.name):
        found = [m for m in loops if match(m)]
        if found:
            return found[0]
    raise RuntimeError(f"no loopback device for {speaker.name}")


def lag(elapsed, written):
    """Frames of silence to insert when a device has fallen over 1s behind the clock."""
    behind = int(elapsed * RATE) - written
    return behind if behind > RATE else 0


def record(who, dev, path, stop):
    # Raw PCM, flushed every chunk: a crash or a stuck device still leaves a usable file.
    levels = LEVELS.setdefault(who, collections.deque([0.0] * 14, maxlen=14))
    with open(path, "wb") as f, dev.recorder(samplerate=RATE, channels=1) as rec:
        t0, written = time.monotonic(), 0
        while not stop.is_set():
            data = rec.record(numframes=RATE // 5)
            levels.append(float(np.sqrt(np.mean(data[:, 0] ** 2))) if len(data) else 0.0)
            if stop.is_set():
                break
            # ponytail: loopback devices deliver nothing while the call is silent
            # (always on Windows), so pad to wall-clock time to keep both tracks on
            # one timeline. Accurate to ~1s; timestamp each chunk if that matters.
            gap = lag(time.monotonic() - t0, written + len(data))
            f.write(b"\0\0" * gap)
            f.write((np.clip(data[:, 0], -1, 1) * 32767).astype("<i2").tobytes())
            f.flush()
            written += gap + len(data)


def meter(elapsed, tick):
    dot = f"{RED}●{RESET}" if tick % 6 < 3 else " "
    waves = "   ".join(
        f"{DIM}{who}{RESET} {GREEN}{''.join(bar(v) for v in levels)}{RESET}" for who, levels in LEVELS.items()
    )
    return f"\r {dot} {BOLD}REC{RESET} {elapsed // 60:02d}:{elapsed % 60:02d}   {waves}{CLEAR}"


def capture(folder, seconds=None, halt=None):
    """Record until Ctrl+C, `seconds` pass, or the `halt` event is set (the tray's Stop)."""
    if SHOW_BANNER:
        print(banner())
    stop = threading.Event()
    LEVELS.clear()
    threads = [
        threading.Thread(target=record, args=(who, dev, folder / f"{who}.pcm", stop), daemon=True)
        for who, dev in sources().items()
    ]
    for t in threads:
        t.start()
    if seconds is None:
        print(f"   {DIM}saving to {folder}{RESET}")
        print(f"   {DIM}press{RESET} Ctrl+C {DIM}when the meeting ends{RESET}\n")
    start, tick = time.monotonic(), 0
    try:
        while all(t.is_alive() for t in threads):
            time.sleep(0.15)
            tick += 1
            elapsed = int(time.monotonic() - start)
            if (seconds is not None and elapsed >= seconds) or (halt is not None and halt.is_set()):
                break
            if TTY:
                print(meter(elapsed, tick), end="", flush=True)
    except KeyboardInterrupt:
        pass
    stop.set()
    for t in threads:
        t.join(timeout=3)  # a silent loopback can block forever; its data is already on disk
    elapsed = int(time.monotonic() - start)
    print(f"\r {GREEN}■{RESET} {BOLD}Stopped{RESET} after {elapsed // 60}m{elapsed % 60:02d}s{CLEAR}\n")


def load(folder):
    # ponytail: whole tracks in RAM (~230 MB per track-hour); stream in chunks for 3h+ calls.
    return {
        p.stem: np.fromfile(p, dtype="<i2").astype(np.float32) / 32768
        for p in sorted(folder.glob("*.pcm"))
        if p.stat().st_size
    }


def write_wav(target, audio):
    with wave.open(target if isinstance(target, io.BytesIO) else str(target), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes((np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes())


def save_wav(folder, tracks):
    n = max(len(a) for a in tracks.values())
    write_wav(folder / "audio.wav", sum(np.pad(a, (0, n - len(a))) for a in tracks.values()))


def loudness(audio):
    n = len(audio) // FRAME
    return np.sqrt((audio[: n * FRAME].reshape(n, FRAME) ** 2).mean(axis=1))


def speech_spans(audio, threshold):
    """Sample ranges with sound, padded 300 ms and merged across gaps under 1s."""
    spans = []
    for f in np.flatnonzero(loudness(audio) > threshold):
        s, e = max(0, (int(f) - 3) * FRAME), min(len(audio), (int(f) + 4) * FRAME)
        if spans and s <= spans[-1][1] + RATE:
            spans[-1][1] = max(spans[-1][1], e)
        else:
            spans.append([s, e])
    return spans


def clips(audio, spans, limit=CHUNK):
    """Pack speech into upload-sized clips, keeping a map back to meeting time.

    Silence is cut so it neither uses the free tier's audio quota nor makes Whisper
    invent text. Yields (clip, offsets) with offsets = [(clip_sec, meeting_sec), ...].
    """
    gap = np.zeros(RATE // 2, np.float32)
    pieces = [(a, min(a + limit - len(gap), e)) for s, e in spans for a in range(s, e, limit - len(gap))]
    batches, size = [[]], 0
    for s, e in pieces:
        if batches[-1] and size + (e - s) + len(gap) > limit:
            batches.append([])
            size = 0
        batches[-1].append((s, e))
        size += e - s + len(gap)
    for batch in filter(None, batches):
        offsets, pos = [], 0
        for s, e in batch:
            offsets.append((pos / RATE, s / RATE))
            pos += e - s + len(gap)
        yield np.concatenate([np.concatenate([audio[s:e], gap]) for s, e in batch]), offsets


def meeting_time(t, offsets):
    i = max(bisect.bisect_right([c for c, _ in offsets], t) - 1, 0)
    return offsets[i][1] + (t - offsets[i][0])


def groq():
    from groq import Groq

    if not os.environ.get("GROQ_API_KEY"):
        raise RuntimeError(f"GROQ_API_KEY missing: add it to {CONFIG}")
    # Retries wait out the free tier's per-minute limits using Groq's retry-after header.
    return Groq(max_retries=8)


def transcribe(tracks):
    client, lines = groq(), []
    threshold = float(os.environ.get("MEET_SILENCE", "0.006"))
    for who, audio in tracks.items():
        spans = speech_spans(audio, threshold)
        talk = sum(e - s for s, e in spans) // RATE
        step(f"Transcribing {BOLD}{who}{RESET} {DIM}· {talk // 60}m{talk % 60:02d}s of speech{RESET}")
        for clip, offsets in clips(audio, spans):
            buf = io.BytesIO()
            # Quiet laptop mics transcribe badly (tested: words lost at -34 dB); raise to full scale.
            write_wav(buf, clip * (0.9 / max(float(np.abs(clip).max()), 1e-4)))
            extra = {"language": os.environ["MEET_LANG"]} if os.environ.get("MEET_LANG") else {}
            result = client.audio.transcriptions.create(
                file=("clip.wav", buf.getvalue()),
                model=WHISPER,
                response_format="verbose_json",
                temperature=0,
                **extra,
            )
            for seg in getattr(result, "segments", None) or []:
                if seg.get("no_speech_prob", 0) > 0.6:
                    continue  # Whisper's own "probably not speech" score: invented lines from noise
                lines.append((meeting_time(seg["start"], offsets), who, seg["text"].strip()))
    return lines


def fmt(lines):
    return "\n".join(
        f"[{int(t) // 60:02d}:{int(t) % 60:02d}] {who}: {text}" for t, who, text in sorted(lines) if text
    )


def split(transcript, size=PIECE):
    pieces, cur = [], ""
    for line in transcript.splitlines(keepends=True):
        if cur and len(cur) + len(line) > size:
            pieces.append(cur)
            cur = ""
        cur += line
    return pieces + [cur] if cur else pieces


def ask(client, system, user):
    choice = client.chat.completions.create(
        model=LLM,
        messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
        reasoning_effort="medium",  # "low" invented empty action items in testing
        include_reasoning=False,
        max_completion_tokens=4000,  # with a 12K-char piece, stays under the free 8K tokens/min
    ).choices[0]
    if choice.finish_reason != "stop" or not choice.message.content:
        raise RuntimeError(f"notes incomplete (finish_reason={choice.finish_reason})")
    return choice.message.content


def summarize(transcript, title):
    client = groq()
    who = f' The recorder ("me") is {os.environ["MEET_NAME"]}.' if os.environ.get("MEET_NAME") else ""
    head = f"Meeting: {title}.{who}\n\n"
    pieces = split(transcript)
    if len(pieces) == 1:
        step("Writing notes")
        return ask(client, PROMPT, f"{head}<transcript>\n{transcript}\n</transcript>")
    # ponytail: one level of part-notes; past ~2.5h of talk the combined notes may
    # exceed the free tier's 8K tokens/min and the final call fails. Add a second
    # level of merging if meetings get that long.
    parts = []
    for i, piece in enumerate(pieces, 1):
        step(f"Writing notes {DIM}· part {i} of {len(pieces)}{RESET}")
        parts.append(f"<part {i}>\n{ask(client, PART_PROMPT, head + piece)}\n</part {i}>")
    step("Writing notes · putting it together")
    return ask(client, PROMPT, head + "\n\n".join(parts))


def slack_text(title, notes):
    text = re.sub(r"\*\*(.+?)\*\*", r"*\1*", notes)
    text = re.sub(r"^#+\s*(.+)$", r"*\1*", text, flags=re.M)
    return f"*Meeting notes: {title}*\n\n{text}"


def post_slack(title, notes):
    url = os.environ.get("MEET_SLACK_WEBHOOK")
    if not url:
        return
    body = json.dumps({"text": slack_text(title, notes)}).encode()
    try:
        urllib.request.urlopen(urllib.request.Request(url, body, {"Content-Type": "application/json"}), timeout=30)
        print(f" {GREEN}✓{RESET} Posted to Slack")
    except Exception as e:
        print(f" {RED}✗{RESET} Slack post failed ({e}); notes are saved locally.")


def summary_of(notes):
    m = re.search(r"^#+\s*Summary\s*\n(.*?)(?=^#|\Z)", notes, flags=re.S | re.M)
    return m.group(1).strip() if m else ""


def finish(folder, notes):
    print(f"\n {GREEN}{BOLD}Notes ready{RESET}  {DIM}→{RESET}  {folder / 'notes.md'}\n")
    for line in textwrap.wrap(summary_of(notes), 76):
        print(f"   {DIM}│{RESET} {line}")
    print()


def process(folder):
    tracks = load(folder)
    if not tracks:
        sys.exit(f"No audio in {folder}")
    save_wav(folder, tracks)
    redo = f'\nAudio is saved. Retry with: meet redo "{folder}"'
    out = folder / "transcript.md"
    if out.exists() and out.read_text(encoding="utf-8").strip():
        transcript = out.read_text(encoding="utf-8")  # delete transcript.md to transcribe again
    else:
        try:
            transcript = fmt(transcribe(tracks))
        except (Exception, KeyboardInterrupt) as e:
            step(ok=False)
            sys.exit(f"Transcription failed: {e}{redo}")
        step()
        out.write_text(transcript, encoding="utf-8")
    if not transcript:
        sys.exit(f"No speech found. Audio is in {folder}")
    title = folder.name.split("_", 2)[-1].replace("-", " ")
    try:
        notes = summarize(transcript, title)
    except (Exception, KeyboardInterrupt) as e:
        step(ok=False)
        sys.exit(f"Transcript saved, notes failed: {e}{redo}")
    step()
    (folder / "notes.md").write_text(notes, encoding="utf-8")
    finish(folder, notes)
    post_slack(title, notes)
    return notes


def tray_command():
    """The command that runs the tray icon, as used for launching it and for starting it at login."""
    import shutil

    return [shutil.which("uv") or "uv", "run", "--quiet", str(pathlib.Path(__file__).with_name("tray.py"))]


def launch_tray():
    """Start the tray icon detached from this terminal, so closing the terminal doesn't close it."""
    import subprocess

    quiet = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if os.name == "nt":
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW
        subprocess.Popen(tray_command(), creationflags=flags, **quiet)
    else:
        subprocess.Popen(tray_command(), start_new_session=True, **quiet)


def title_for(notes):
    """A short meeting title written from the notes, e.g. "Onboarding launch sync"."""
    title = ask(groq(), "Write a title of 2 to 6 words for this meeting, in English. Reply with the title only.",
                summary_of(notes) or notes[:3000])
    return title.strip().strip('"').strip()


def slug(text):
    return re.sub(r"[^\w-]+", "-", text.lower()).strip("-")[:60] or "meeting"


def check():
    folder = ROOT / "_check"
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("*.pcm"):
        old.unlink()
    print(f"\n   Checking for 6 seconds. {BOLD}Talk{RESET}, and {BOLD}play a video{RESET} with sound at the same time.")
    capture(folder, seconds=6)
    tracks = load(folder)
    threshold = float(os.environ.get("MEET_SILENCE", "0.006"))
    ok = True
    for who in ("me", "them"):
        audio = tracks.get(who)
        level = loudness(audio) if audio is not None and len(audio) >= FRAME else np.zeros(1)
        heard = bool(speech_spans(audio, threshold)) if audio is not None else False
        ok &= heard
        mark = f"{GREEN}✓ OK{RESET}" if heard else f"{RED}✗ NOTHING HEARD{RESET}"
        print(f"   {who:<5}{mark}   {DIM}quiet {np.median(level):.4f} · loud {np.percentile(level, 95):.4f}"
              f" · threshold {threshold}{RESET}")
    print()
    if not ok:
        print("   See Troubleshooting: https://github.com/swapisticated/meeting-notes#troubleshooting\n")


def test():
    assert lag(10, 10 * RATE) == 0  # on time
    assert lag(10, int(9.5 * RATE)) == 0  # jitter under 1s is left alone
    assert lag(10, 4 * RATE) == 6 * RATE  # 6s of silence missing

    out = fmt([(65.2, "them", "hi"), (3.0, "me", "hello"), (70, "me", "")])
    assert out == "[00:03] me: hello\n[01:05] them: hi", out

    # 10s silence, 2s tone, 0.5s silence, 2s tone, 60s silence, 3s tone
    tone = 0.1 * np.ones(2 * RATE, np.float32)
    z = lambda s: np.zeros(int(s * RATE), np.float32)  # noqa: E731
    audio = np.concatenate([z(10), tone, z(0.5), tone, z(60), 0.1 * np.ones(3 * RATE, np.float32)])
    spans = speech_spans(audio, 0.006)
    assert len(spans) == 2, spans  # the 0.5s gap is merged, the 60s gap is not
    assert abs(spans[1][0] / RATE - 74.2) < 0.15, spans  # second span starts 300 ms before the tone

    packed = list(clips(audio, spans))
    assert len(packed) == 1
    clip, offsets = packed[0]
    assert len(clip) < 12 * RATE  # 64s of silence cut down to padding
    assert abs(meeting_time(offsets[1][0] + 1.0, offsets) - (spans[1][0] / RATE + 1.0)) < 1e-6

    long = [[0, 20 * 60 * RATE]]  # one 20-minute span splits into 3 uploads under the limit
    sizes = [len(c) for c, _ in clips(np.zeros(20 * 60 * RATE, np.float32), long)]
    assert len(sizes) == 3 and max(sizes) <= CHUNK, sizes

    assert bar(0) == " " and bar(1.0) == "█" and bar(0.01) in BARS[1:-1]  # silence, full, -40 dB
    assert summary_of("## Summary\nShip it.\n\n## Decisions\nNone") == "Ship it."
    assert split("a\nb\nc\n", size=4) == ["a\nb\n", "c\n"]

    # A Bluetooth headset in a call exposes a mic with the speaker's exact name: never pick it.
    dev = lambda name, id, loop: type("Dev", (), {"name": name, "id": id, "isloopback": loop})()  # noqa: E731
    fake = type("SC", (), {"all_microphones": staticmethod(lambda include_loopback: [
        dev("Buds", "bluez_input.60", False), dev("Monitor of Speaker", "spk.monitor", True),
        dev("Monitor of Buds", "bluez_output.60.1.monitor", True)])})
    assert loopback_of(fake, dev("Buds", "bluez_output.60.1", False)).name == "Monitor of Buds"
    assert slack_text("x", "## Decisions\n**Ship** Thursday") == "*Meeting notes: x*\n\n*Decisions*\n*Ship* Thursday"
    print("ok")


if __name__ == "__main__":
    args = sys.argv[1:]
    if args == ["tray"]:
        launch_tray()
        print(f" {GREEN}✓{RESET} meet is in your tray / menu bar. You can close this terminal.")
    elif args == ["setup"]:
        # Setup and the tray have their own packages, so a failed install there never breaks recording.
        import subprocess

        sys.exit(subprocess.call(["uv", "run", "--quiet", str(pathlib.Path(__file__).with_name("setup.py"))]))
    elif args == ["test"]:
        test()
    elif args == ["check"]:
        check()
    elif args[:1] == ["redo"] and len(args) == 2:
        process(pathlib.Path(args[1]))
    else:
        folder = ROOT / f"{datetime.datetime.now():%Y-%m-%d_%H%M}_{slug(' '.join(args))}"
        folder.mkdir(parents=True)
        capture(folder)
        process(folder)
