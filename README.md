# Meeting notes

Records a call on your laptop (your mic plus the call audio), transcribes it, and writes the minutes: summary, decisions, action items. Works on macOS, Windows and Linux. Free: transcription and notes run on Groq's free tier.

Only one person per meeting needs to run it. The call audio already includes everyone else.

## Getting started

Step-by-step guide for your computer:
- [Mac](guides/mac.md)
- [Windows](guides/windows.md)
- [Linux](guides/linux.md)

## Install

**macOS / Linux**

```sh
curl -fsSL https://raw.githubusercontent.com/swapisticated/meeting-notes/main/install.sh | sh
```

**Windows** (PowerShell)

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://raw.githubusercontent.com/swapisticated/meeting-notes/main/install.ps1 | iex"
```

The installer:
- sets up [uv](https://docs.astral.sh/uv/), which runs Python and the packages for you
- puts the app in `~/meeting-notes`
- adds a `meet` command
- asks for a Groq API key (create one free at https://console.groq.com/keys) and your name

Run the same command again later to update. Your key and name are kept.

### One-time setup per OS

**Windows:** Settings → Privacy & security → Microphone → turn on "Let desktop apps access your microphone".

**macOS:** macOS can't record call audio without a helper, so the installer adds BlackHole (free). Then, once:
1. Restart the Mac.
2. Open **Audio MIDI Setup**, click **+** at the bottom left → **Create Multi-Output Device**.
3. Tick your headphones first, then **BlackHole 2ch**.
4. Before meetings, pick that Multi-Output Device in **System Settings → Sound → Output**. Volume keys don't work on it, so set the volume on your headphones first.
5. The first recording asks whether Terminal may use the microphone: click **Allow**.

**Linux:** nothing.

## Use

Check that it hears both sides (headphones on, play any video, talk):

```sh
meet check
```

Both lines should say `OK`. Then, for a meeting:

```sh
meet weekly standup
```

Connect headphones **before** you start. Press **Ctrl+C** when the meeting ends; an hour-long meeting takes a few minutes to process.

Each meeting is saved in `~/meetings/<date>_<time>_<title>/`:
- `notes.md`: summary, minutes, decisions, action items, open questions
- `transcript.md`: timestamped lines, `me` (whoever recorded) and `them` (everyone else)
- `audio.wav`: the recording
- `me.pcm`, `them.pcm`: the raw tracks, kept so `redo` works

If something fails after recording, the audio is kept. Re-run with:

```sh
meet redo ~/meetings/<folder>
```

## Settings

`~/meeting-notes/meet.env`:

| Setting | |
| --- | --- |
| `GROQ_API_KEY` | required |
| `MEET_NAME` | your name, so the notes can name you instead of "me" |
| `MEET_DIR` | where meetings are saved (default `~/meetings`) |
| `MEET_LANG` | force a language, e.g. `hi` or `en` (default auto-detect) |
| `MEET_SILENCE` | loudness below which audio counts as silence (default `0.006`) |
| `MEET_SLACK_WEBHOOK` | Slack incoming webhook to post notes to (optional) |
| `MEET_LOOPBACK` | macOS only: loopback device name (default `BlackHole`) |

## If check fails

| Problem | Fix |
| --- | --- |
| `them: NOTHING HEARD` | Play something during the check. The call must play through your computer's **default** audio output, and headphones must be connected before you start. On Mac, the output must be the Multi-Output Device. |
| `me: NOTHING HEARD` | Check the default microphone in your sound settings, and microphone permission (Windows, Mac). |
| Both OK but speech is missed | Lower `MEET_SILENCE` in `meet.env` to below the "loud" number `check` prints. |
| Every line appears twice | Use headphones. On speakers, your mic re-records the call. |
| Wrong language in the transcript | Add `MEET_LANG=hi` or `MEET_LANG=en` to `meet.env`. |

## Limits (Groq free tier)

- About 8 hours of speech per day and 2 hours per hour, shared by everyone using the same key. Silence is cut out before sending, so only actual talking counts.
- Long meetings are summarised in parts to stay within the free 8,000 tokens a minute, so they take a few minutes. Meetings with more than about 2.5 hours of talking may fail at the final step.
- If the limits become a problem, Groq's paid plan costs about $0.11 per hour of audio. No code change needed.
