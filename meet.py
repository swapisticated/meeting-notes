# /// script
# requires-python = ">=3.10"
# dependencies = ["soundcard", "numpy", "openai"]
# ///
"""Meeting note taker: record a call, transcribe it, write minutes, post to Slack.

    meet check              6-second test that both sides of a call are heard
    meet weekly standup     record until Ctrl+C, then transcribe + write notes
    meet redo <folder>      re-run transcript + notes on a saved recording
    meet test               self-check, no audio or network

    meet setup              choose the AI, keys, name, folder (meet setup sound: Mac sound step only)
    meet tray               the tray / menu-bar icon
    meet uninstall          remove the tool (your recorded meetings are kept)

("meet" is installed by install.sh / install.ps1; without it: uv run meet.py ...)

Settings go in meet.env next to this file (see README.md):
    GROQ_API_KEY          required, free at console.groq.com/keys
    MEET_NAME             your name, so the notes can name "me"
    MEET_SLACK_WEBHOOK    optional, Slack incoming webhook to post notes to
    MEET_DIR              where meetings are saved (default ~/meetings)
    MEET_LANG             keep the transcript in a spoken language, e.g. "hi" (default: written in English)
    MEET_WORDS            names and terms the notes should spell right, e.g. "Asha, Ravi, Acme"
    MEET_SILENCE          loudness below which audio counts as silence (default 0.006)
    MEET_LOOPBACK         macOS only: loopback device name (default BlackHole)

Any other API that speaks the OpenAI format (OpenAI, OpenRouter, a local server...) can do either job:
    MEET_SPEECH_URL / MEET_SPEECH_KEY / MEET_SPEECH_MODEL    audio to text
    MEET_NOTES_URL  / MEET_NOTES_KEY  / MEET_NOTES_MODEL     the minutes
Leave a job's three settings out and it runs on Groq's free tier with GROQ_API_KEY.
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
CHUNK = 4 * 60 * RATE  # 4 min per upload: tested on a real call, 8-min clips lost a third of the words
PIECE = 12000  # transcript characters per summary request, sized for the 8K tokens/min free tier
ROOT = pathlib.Path(os.environ.get("MEET_DIR") or pathlib.Path.home() / "meetings")  # empty counts as unset
GROQ = "https://api.groq.com/openai/v1"
# Groq's defaults. The two Whisper models each have their own free hourly audio limit.
MODELS = {"SPEECH": "whisper-large-v3,whisper-large-v3-turbo", "NOTES": "openai/gpt-oss-120b"}

PROMPT = """You write the minutes of a meeting for people who were not on the call and will act on them.

The input is either the meeting transcript or notes already taken from consecutive parts of it. In the transcript, "me" is the person who recorded the call and "them" is everyone else on the call mixed together, so one "them" line can hold two speakers. It is machine-transcribed: expect wrong words, misheard names and Hindi rendered in English. Work out who is speaking from what is said (who introduces which company, who is addressed by name, who asks and who answers), and correct a misheard name when the conversation makes the right one clear.

Write in plain English, in markdown, in exactly this shape:

# <the two sides or the subject>: <what the meeting was about>

**When:** <date>, <length>
**Who:** <the people who spoke, grouped by company or side when that is clear; say so if the recorder did not speak>

## Summary
One paragraph of five to eight sentences: why the meeting happened, what each side said that matters, and where it landed. Say plainly what was not agreed or not signed.

## Minutes
One "### <topic> (<who led it>)" heading per topic, in the order discussed. Under each, short bullets of what was said: the facts, numbers, names, places and conditions as stated, and each side's position. Enough that a reader does not need the transcript.

## Decisions
Only what was actually agreed. When something was wanted but its scope, price or date was left open, say that in the same bullet.

## Action items
One bullet each: "<owner>: <task>. <deadline>." Write "No deadline stated" or "owner not stated" instead of guessing. Put an offer nobody took up last, marked as an offer.

## Open questions
Only what the discussion itself raised and left unresolved.

## Not clear in the audio
Names, numbers or claims you could not make out or could not attribute. Write "Nothing" if there are none.

Rules: include only what was said in the meeting. When you cannot tell who said something, write "someone" or name the side, never a guessed person. An example, a hypothetical or a joke is not a decision or an action item; list an action item only when someone took it on or was asked to do it. Do not give tasks to someone who did not speak. Write "None" under a section that has nothing. No tables, no quotation of whole lines, no bold except the labels shown."""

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


def capture(folder, seconds=None, halt=None, deaf=None):
    """Record until Ctrl+C, `seconds` pass, or the `halt` event is set (the tray's Stop).

    `deaf` is called at the start when the call's audio can't be recorded, so the tray can say so
    while there is still a meeting to save; in a terminal the warning line is already on screen.
    """
    if SHOW_BANNER:
        print(banner())
    stop = threading.Event()
    LEVELS.clear()
    found = sources()
    if deaf and "them" not in found:
        deaf()
    threads = [
        threading.Thread(target=record, args=(who, dev, folder / f"{who}.pcm", stop), daemon=True)
        for who, dev in found.items()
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


def service(job):
    """The API that does one job, "SPEECH" (audio to text) or "NOTES" (the minutes): (client, models).

    Groq, OpenAI, OpenRouter and most local servers speak the same OpenAI format, so one client
    covers them all and switching is three lines in meet.env.
    """
    from openai import OpenAI

    url = os.environ.get(f"MEET_{job}_URL") or GROQ
    key = os.environ.get(f"MEET_{job}_KEY") or (os.environ.get("GROQ_API_KEY") if url == GROQ else None)
    model = os.environ.get(f"MEET_{job}_MODEL") or (MODELS[job] if url == GROQ else None)
    for value, name in ((key, "GROQ_API_KEY" if url == GROQ else f"MEET_{job}_KEY"), (model, f"MEET_{job}_MODEL")):
        if not value:
            raise RuntimeError(f"{name} missing: add it to {CONFIG}")
    # Retries wait out per-minute limits using the retry-after header.
    return OpenAI(base_url=url, api_key=key, max_retries=8), [m.strip() for m in model.split(",") if m.strip()]


def hear(client, models, wav):
    """Whisper's result for one clip, on whichever model has free quota left.

    Speech in any language is written in English (Whisper's translate task): tested on
    Hindi-English calls, per-clip language detection gave unreadable text. MEET_LANG
    keeps one language word for word instead.
    """
    from openai import RateLimitError

    audio = client.with_options(max_retries=1).audio  # limits are handled here, not by blind retries
    kw = {"file": ("clip.wav", wav), "response_format": "verbose_json", "temperature": 0}
    lang = os.environ.get("MEET_LANG")
    if not timed(models):
        # Plain-text speech models: no timed segments, no translate task. They write mixed
        # Hindi-English as spoken, which the notes model reads fine.
        kw["response_format"] = "json"
        routes = [(audio.transcriptions.create, {"model": m, **({"language": lang} if lang else {})}) for m in models]
    elif lang:
        routes = [(audio.transcriptions.create, {"model": m, "language": lang}) for m in models]
    else:
        # ponytail: the first model listed must be one that can translate (on Groq only the large
        # one can), so a clip that lands on a later model while the first is over its limit
        # stays in its spoken language.
        routes = [(audio.translations.create, {"model": models[0]})]
        routes += [(audio.transcriptions.create, {"model": m}) for m in models[1:]]
    while True:
        waits = []
        for call, extra in routes:
            try:
                return call(**kw, **extra)
            except RateLimitError as e:
                waits.append(float(e.response.headers.get("retry-after") or 60))
        # Groq's free tier caps each model's audio per hour; a long call passes both. Wait, don't fail.
        print(f"\n   {DIM}The speech API's limit is used up, waiting {int(min(waits)) // 60 + 1} min{RESET}", flush=True)
        time.sleep(min(waits) + 1)


def timed(models):
    """Whether the speech model is a Whisper: those return timed segments and can translate.

    ponytail: told by the model's name; newer speech models (OpenAI's gpt-transcribe family)
    return plain text only. Make it a setting if a model breaks the pattern.
    """
    return "whisper" in models[0].lower()


def spoken(segments):
    """The (start, text) of segments that are speech, without Whisper's invented lines."""
    out = []
    for seg in segments or []:
        seg = seg if isinstance(seg, dict) else seg.model_dump()
        text = seg["text"].strip()
        # Whisper's own rule for invented text: "probably not speech" AND low confidence. The first
        # score alone threw away two thirds of a real call (tested). Also text repeating in a loop.
        silent = seg.get("no_speech_prob", 0) > 0.6 and seg.get("avg_logprob", 0) < -1.0
        if silent or seg.get("compression_ratio", 0) > 2.4:
            continue
        if not text or (out and out[-1][1] == text):
            continue  # noise comes back as one line repeated ("0.00" twenty times)
        out.append((seg["start"], text))
    return out


def transcribe(tracks, folder):
    from concurrent.futures import ThreadPoolExecutor

    client, models = service("SPEECH")
    threshold = float(os.environ.get("MEET_SILENCE", "0.006"))
    # Each finished clip is saved, so a failure or a restart never pays for the same audio twice.
    part = folder / "transcript.part.json"
    done = json.loads(part.read_text(encoding="utf-8")) if part.exists() else {}
    # A model without timed segments gets one-minute clips: the clip's start is then the timestamp.
    limit = CHUNK if timed(models) else 60 * RATE
    jobs, talk = [], 0
    for who, audio in tracks.items():
        spans = speech_spans(audio, threshold)
        if not spans:
            continue
        talk += sum(e - s for s, e in spans) // RATE
        # Quiet laptop mics transcribe badly (tested: words lost at -34 dB), so raise the track.
        # One gain for the whole track: raising each clip to full scale turned quiet noise into "speech".
        loud = float(np.percentile(np.abs(np.concatenate([audio[s:e] for s, e in spans])), 99.9))
        gain = 0.9 / max(loud, 1e-4)
        for i, (clip, offsets) in enumerate(clips(audio, spans, limit)):
            jobs.append((f"{who}:{limit}:{i}", who, clip * gain, offsets))
    step(f"Transcribing {DIM}· {talk // 60}m{talk % 60:02d}s of speech{RESET}")
    saving = threading.Lock()

    def run(job):
        key, _, clip, offsets = job
        buf = io.BytesIO()
        write_wav(buf, clip)
        result = hear(client, models, buf.getvalue())
        if timed(models):
            heard = spoken(getattr(result, "segments", None))
        else:
            heard = [(0, result.text.strip())] if result.text.strip() else []
        with saving:
            done[key] = [(meeting_time(t, offsets), text) for t, text in heard]
            part.write_text(json.dumps(done), encoding="utf-8")

    # Clips go up six at a time: one by one, a 25-minute call took 13 minutes on a slow speech API (measured).
    with ThreadPoolExecutor(6) as pool:
        list(pool.map(run, [j for j in jobs if j[0] not in done]))  # list() raises the first failure
    return [(t, who, text) for key, who, _, _ in jobs for t, text in done[key]]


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


def ask(system, user):
    client, models = service("NOTES")
    # Options only Groq's default model takes. "low" effort invented empty action items in testing.
    extra = {"reasoning_effort": "medium", "extra_body": {"include_reasoning": False}} if "gpt-oss" in models[0] else {}
    choice = client.chat.completions.create(
        model=models[0],
        messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
        max_completion_tokens=4000 if "gpt-oss" in models[0] else 12000,  # 4000 keeps a 12K-char piece under Groq's free 8K tokens/min
        **extra,
    ).choices[0]
    if choice.finish_reason != "stop" or not choice.message.content:
        raise RuntimeError(f"notes incomplete (finish_reason={choice.finish_reason})")
    return choice.message.content


def summarize(transcript, title, day=""):
    who = f' The recorder ("me") is {os.environ["MEET_NAME"]}.' if os.environ.get("MEET_NAME") else ""
    words = os.environ.get("MEET_WORDS")
    if words:
        # Spelling help only: a looser wording made the notes mention listed names nobody had said (tested).
        who += (f" Spelling list: {words}. Use it only to correct a word in the transcript that sounds like one"
                " of these. Never add a name or term from this list that the transcript does not contain.")
    # Without the date, "the 24th" in the call became a guessed month in the notes; with a loose
    # wording the notes made up a deadline for every action item (both seen in testing).
    held = (f" It was held on {day}: give that date in full on the When line. Beyond that, use it only"
            " to give the month and year of a date someone said."
            " Never work out a deadline from it: an action item has a deadline only if someone said one,"
            ' otherwise write "no deadline stated".') if re.fullmatch(r"\d{4}-\d\d-\d\d", day) else ""
    last = re.findall(r"^\[(\d+):\d\d\]", transcript, flags=re.M)
    length = f" It ran about {int(last[-1]) + 1} minutes." if last else ""
    head = f"Meeting: {title}.{held}{length}{who}\n\n"
    # Groq's free tier allows 8K tokens a minute, so long calls are noted in parts there. Any other
    # service gets the whole transcript in one request: notes from notes lose who said what (tested).
    free_tier = (os.environ.get("MEET_NOTES_URL") or GROQ) == GROQ
    pieces = split(transcript) if free_tier else [transcript]
    if len(pieces) == 1:
        step("Writing notes")
        return ask(PROMPT, f"{head}<transcript>\n{transcript}\n</transcript>")
    # ponytail: one level of part-notes; past ~2.5h of talk the combined notes may
    # exceed the free tier's 8K tokens/min and the final call fails. Add a second
    # level of merging if meetings get that long.
    parts = []
    for i, piece in enumerate(pieces, 1):
        step(f"Writing notes {DIM}· part {i} of {len(pieces)}{RESET}")
        parts.append(f"<part {i}>\n{ask(PART_PROMPT, head + piece)}\n</part {i}>")
    step("Writing notes · putting it together")
    return ask(PROMPT, head + "\n\n".join(parts))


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
            transcript = fmt(transcribe(tracks, folder))
        except (Exception, KeyboardInterrupt) as e:
            step(ok=False)
            sys.exit(f"Transcription failed: {e}{redo}")
        step()
        out.write_text(transcript, encoding="utf-8")
        (folder / "transcript.part.json").unlink(missing_ok=True)
    if len(transcript.split()) < 40:  # a few stray words make invented minutes
        sys.exit(f"Too little speech for notes. Audio and transcript are in {folder}")
    title = folder.name.split("_", 2)[-1].replace("-", " ")
    try:
        notes = summarize(transcript, title, folder.name[:10])
    except (Exception, KeyboardInterrupt) as e:
        step(ok=False)
        sys.exit(f"Transcript saved, notes failed: {e}{redo}")
    step()
    (folder / "notes.md").write_text(notes, encoding="utf-8")
    if title == "meeting":  # started without a name (the tray, or plain `meet`): name it from the notes
        try:
            title = title_for(notes)
            named = folder.with_name(f"{folder.name.rsplit('_', 1)[0]}_{slug(title)}")
            if not named.exists():
                folder = folder.rename(named)
        except Exception:
            pass  # notes are saved; only the nicer name failed
    finish(folder, notes)
    post_slack(title, notes)
    return folder, title, notes


MAC_APP = pathlib.Path.home() / "Applications/meet.app"  # made by setup on a Mac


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
    elif sys.platform == "darwin" and MAC_APP.exists():
        # Opened as the app: no Dock icon, and macOS asks for the microphone in meet's own name.
        subprocess.Popen(["/usr/bin/open", "-a", str(MAC_APP)], **quiet)
    else:
        subprocess.Popen(tray_command(), start_new_session=True, **quiet)


def uninstall(yes=False):
    """Remove the tool from this computer. Recorded meetings are never touched.

    Only files meet itself created are deleted, each by name: the program folder is not wiped,
    so a meetings folder (or anything else) kept inside it survives.
    """
    import shutil
    import subprocess
    import tempfile

    here = pathlib.Path(__file__).resolve().parent
    if (here / ".git").exists():
        sys.exit("This is a source checkout, not an installed copy. Nothing removed.")
    home = pathlib.Path.home()
    config = pathlib.Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config")
    data = pathlib.Path(os.environ.get("XDG_DATA_HOME") or home / ".local/share")
    tray = str(here / "tray.py")
    command = home / ".local/bin" / ("meet.cmd" if os.name == "nt" else "meet")
    files = [here / n for n in ("meet.py", "tray.py", "setup.py", "icon.png", "meet.env", "tray.log")]
    files.append(pathlib.Path(tempfile.gettempdir()) / "meet-tray.lock")
    if command.exists() and str(here) in command.read_text(errors="ignore"):
        files.append(command)  # only the launcher that points at this copy
    if sys.platform == "darwin":
        files.append(home / "Library/LaunchAgents/com.meet.tray.plist")
    elif os.name == "nt":
        files.append(pathlib.Path(os.environ.get("APPDATA", home)) / "Microsoft/Windows/Start Menu/Programs/Startup/meet-tray.vbs")
    else:
        files += [config / "autostart/meet-tray.desktop", data / "applications/meet.desktop"]
    folders = [here / "__pycache__"]
    plist = MAC_APP / "Contents/Info.plist"
    if sys.platform == "darwin" and plist.exists() and "com.meet.tray" in plist.read_text(errors="ignore"):
        folders.append(MAC_APP)
    # Hyprland starts the icon from a line in its own config; find the files that have it.
    hypr = [f for f in (config / "hypr").rglob("*.conf") if tray in f.read_text(errors="ignore")] if (config / "hypr").is_dir() else []
    files, folders = [f for f in files if f.exists()], [f for f in folders if f.exists()]

    print(f"\n   This removes {BOLD}meet{RESET} from this computer:")
    for f in files + folders:
        print(f"   {DIM}-{RESET} {f}")
    for f in hypr:
        print(f"   {DIM}-{RESET} the meet line in {f}")
    print(f"\n   {GREEN}Kept:{RESET} your meetings in {ROOT}\n")
    if not yes and input("   Remove meet? [y/N] ").strip().lower() not in ("y", "yes"):
        sys.exit("   Nothing removed.")

    if os.name != "nt":  # stop the icon; on Windows quit it from its menu
        subprocess.run(["pkill", "-f", tray], capture_output=True)
    for f in hypr:
        lines = f.read_text(errors="ignore").splitlines(keepends=True)
        kept = [ln for i, ln in enumerate(lines) if tray not in ln
                and not (ln.startswith("# meet:") and i + 1 < len(lines) and tray in lines[i + 1])]
        f.write_text("".join(kept), encoding="utf-8")
    for f in folders:
        shutil.rmtree(f, ignore_errors=True)
    for f in files:
        f.unlink(missing_ok=True)
    left = sorted(x.name for x in here.iterdir()) if here.exists() else []
    if not left:
        here.rmdir()
    print(f" {GREEN}✓{RESET} meet is removed. Your meetings are still in {ROOT}")
    if left:
        print(f"   {DIM}{here} was left in place: it still holds {', '.join(left)}{RESET}")
    if sys.platform == "darwin":
        print(f"   {DIM}BlackHole was left installed (other apps may use it). To remove it: brew uninstall --cask blackhole-2ch{RESET}")


def title_for(notes):
    """A short meeting title written from the notes, e.g. "Onboarding launch sync"."""
    title = ask("Write a title of 2 to 6 words for this meeting, in English. Reply with the title only.",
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

    long = [[0, 20 * 60 * RATE]]  # one 20-minute span splits into uploads under the limit
    sizes = [len(c) for c, _ in clips(np.zeros(20 * 60 * RATE, np.float32), long)]
    assert len(sizes) == 6 and max(sizes) <= CHUNK, sizes

    assert bar(0) == " " and bar(1.0) == "█" and bar(0.01) in BARS[1:-1]  # silence, full, -40 dB
    assert summary_of("## Summary\nShip it.\n\n## Decisions\nNone") == "Ship it."
    assert split("a\nb\nc\n", size=4) == ["a\nb\n", "c\n"]

    # A Bluetooth headset in a call exposes a mic with the speaker's exact name: never pick it.
    dev = lambda name, id, loop: type("Dev", (), {"name": name, "id": id, "isloopback": loop})()  # noqa: E731
    fake = type("SC", (), {"all_microphones": staticmethod(lambda include_loopback: [
        dev("Buds", "bluez_input.60", False), dev("Monitor of Speaker", "spk.monitor", True),
        dev("Monitor of Buds", "bluez_output.60.1.monitor", True)])})
    assert loopback_of(fake, dev("Buds", "bluez_output.60.1", False)).name == "Monitor of Buds"
    env = {k: os.environ.pop(k, None) for k in list(os.environ) if k.startswith(("MEET_SPEECH_", "MEET_NOTES_", "GROQ_API"))}
    try:
        os.environ["GROQ_API_KEY"] = "g"
        client, models = service("SPEECH")
        assert str(client.base_url).startswith(GROQ) and models == MODELS["SPEECH"].split(","), models
        os.environ.update(MEET_NOTES_URL="https://api.openai.com/v1", MEET_NOTES_KEY="k", MEET_NOTES_MODEL="m1, m2")
        client, models = service("NOTES")
        assert "openai.com" in str(client.base_url) and client.api_key == "k" and models == ["m1", "m2"]
        del os.environ["MEET_NOTES_MODEL"]  # another API never silently gets Groq's model name
        try:
            service("NOTES")
            raise AssertionError("expected a missing-model error")
        except RuntimeError as e:
            assert "MEET_NOTES_MODEL" in str(e)
    finally:
        for k in [k for k in os.environ if k.startswith(("MEET_SPEECH_", "MEET_NOTES_", "GROQ_API"))]:
            del os.environ[k]
        os.environ.update({k: v for k, v in env.items() if v is not None})
    assert timed(["whisper-large-v3"]) and timed(["whisper-1"]) and not timed(["gpt-transcribe"])
    seg = lambda text, **kw: {"start": 0, "text": text, **kw}  # noqa: E731
    heard = spoken([seg(" hi "), seg("0.00"), seg("0.00"), seg("noise", no_speech_prob=0.9, avg_logprob=-1.5), seg("real", no_speech_prob=0.9, avg_logprob=-0.4),
                    seg("la la", compression_ratio=3)])
    assert [t for _, t in heard] == ["hi", "0.00", "real"], heard  # padded, repeated, non-speech and looping lines
    assert slack_text("x", "## Decisions\n**Ship** Thursday") == "*Meeting notes: x*\n\n*Decisions*\n*Ship* Thursday"
    print("ok")


if __name__ == "__main__":
    args = sys.argv[1:]
    if args == ["tray"]:
        launch_tray()
        print(f" {GREEN}✓{RESET} meet is in your tray / menu bar. You can close this terminal.")
    elif args[:1] == ["setup"]:
        # Setup and the tray have their own packages, so a failed install there never breaks recording.
        import subprocess

        sys.exit(subprocess.call(["uv", "run", "--quiet", str(pathlib.Path(__file__).with_name("setup.py")), *args[1:]]))
    elif args in (["uninstall"], ["uninstall", "--yes"]):
        uninstall(yes="--yes" in args)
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
