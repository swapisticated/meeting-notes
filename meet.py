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
import datetime
import io
import json
import os
import pathlib
import re
import sys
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
ROOT = pathlib.Path(os.environ.get("MEET_DIR", pathlib.Path.home() / "meetings"))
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


def sources():
    import soundcard as sc

    found = {"me": sc.default_microphone()}
    try:
        if sys.platform == "darwin":
            # macOS exposes no system-audio loopback; BlackHole appears as an input device.
            found["them"] = sc.get_microphone(os.environ.get("MEET_LOOPBACK", "BlackHole"))
        else:
            found["them"] = sc.get_microphone(str(sc.default_speaker().name), include_loopback=True)
    except Exception as e:
        print(f"No call-audio device found ({e}); recording your mic only.")
    for who, dev in found.items():
        print(f"  {who}: {dev.name}")
    return found


def lag(elapsed, written):
    """Frames of silence to insert when a device has fallen over 1s behind the clock."""
    behind = int(elapsed * RATE) - written
    return behind if behind > RATE else 0


def record(dev, path, stop):
    # Raw PCM, flushed every chunk: a crash or a stuck device still leaves a usable file.
    with open(path, "wb") as f, dev.recorder(samplerate=RATE, channels=1) as rec:
        t0, written = time.monotonic(), 0
        while not stop.is_set():
            data = rec.record(numframes=RATE // 2)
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


def capture(folder, seconds=None):
    stop = threading.Event()
    threads = [
        threading.Thread(target=record, args=(dev, folder / f"{who}.pcm", stop), daemon=True)
        for who, dev in sources().items()
    ]
    for t in threads:
        t.start()
    if seconds is None:
        print(f"Recording to {folder}. Ctrl+C to stop.")
    start = time.monotonic()
    try:
        while all(t.is_alive() for t in threads):
            time.sleep(1)
            elapsed = int(time.monotonic() - start)
            if seconds is not None and elapsed >= seconds:
                break
            print(f"\r{elapsed // 60:02d}:{elapsed % 60:02d}", end="", flush=True)
    except KeyboardInterrupt:
        pass
    stop.set()
    for t in threads:
        t.join(timeout=3)  # a silent loopback can block forever; its data is already on disk
    print()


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
        print(f"Transcribing {who}: {talk // 60}m{talk % 60:02d}s of speech...", flush=True)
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
        return ask(client, PROMPT, f"{head}<transcript>\n{transcript}\n</transcript>")
    # ponytail: one level of part-notes; past ~2.5h of talk the combined notes may
    # exceed the free tier's 8K tokens/min and the final call fails. Add a second
    # level of merging if meetings get that long.
    parts = []
    for i, piece in enumerate(pieces, 1):
        print(f"Notes for part {i}/{len(pieces)}...", flush=True)
        parts.append(f"<part {i}>\n{ask(client, PART_PROMPT, head + piece)}\n</part {i}>")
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
        print("Posted to Slack.")
    except Exception as e:
        print(f"Slack post failed ({e}); notes are saved locally.")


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
        except Exception as e:
            sys.exit(f"Transcription failed: {e}{redo}")
        out.write_text(transcript, encoding="utf-8")
    if not transcript:
        sys.exit(f"No speech found. Audio is in {folder}")
    print("Writing notes...", flush=True)
    title = folder.name.split("_", 2)[-1].replace("-", " ")
    try:
        notes = summarize(transcript, title)
    except Exception as e:
        sys.exit(f"Transcript saved, notes failed: {e}{redo}")
    (folder / "notes.md").write_text(notes, encoding="utf-8")
    print(f"Done: {folder / 'notes.md'}")
    post_slack(title, notes)


def check():
    folder = ROOT / "_check"
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("*.pcm"):
        old.unlink()
    print("Checking for 6 seconds. Talk, and play a video with sound at the same time.")
    capture(folder, seconds=6)
    tracks = load(folder)
    threshold = float(os.environ.get("MEET_SILENCE", "0.006"))
    ok = True
    for who in ("me", "them"):
        audio = tracks.get(who)
        level = loudness(audio) if audio is not None and len(audio) >= FRAME else np.zeros(1)
        heard = bool(speech_spans(audio, threshold)) if audio is not None else False
        ok &= heard
        print(f"  {who}: {'OK' if heard else 'NOTHING HEARD'}"
              f"  (quiet {np.median(level):.4f}, loud {np.percentile(level, 95):.4f}, threshold {threshold})")
    if not ok:
        print("See 'If check fails' in README.md.")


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

    assert split("a\nb\nc\n", size=4) == ["a\nb\n", "c\n"]
    assert slack_text("x", "## Decisions\n**Ship** Thursday") == "*Meeting notes: x*\n\n*Decisions*\n*Ship* Thursday"
    print("ok")


if __name__ == "__main__":
    args = sys.argv[1:]
    if args == ["test"]:
        test()
    elif args == ["check"]:
        check()
    elif args[:1] == ["redo"] and len(args) == 2:
        process(pathlib.Path(args[1]))
    else:
        slug = re.sub(r"[^\w-]+", "-", " ".join(args) or "meeting").strip("-")
        folder = ROOT / f"{datetime.datetime.now():%Y-%m-%d_%H%M}_{slug}"
        folder.mkdir(parents=True)
        capture(folder)
        process(folder)
