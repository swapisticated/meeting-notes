<div align="center">

# meeting-notes

**A free AI note taker that lives on your laptop.**

Hit record, talk, hit Ctrl+C. Get the transcript, minutes, decisions and action items.<br>
No bot in the call. No subscription. No server.

<br>

![macOS](https://img.shields.io/badge/macOS-000000?style=for-the-badge&logo=apple&logoColor=white)
![Windows](https://img.shields.io/badge/Windows-0078D4?style=for-the-badge&logo=windows&logoColor=white)
![Linux](https://img.shields.io/badge/Linux-FCC624?style=for-the-badge&logo=linux&logoColor=black)
![Cost](https://img.shields.io/badge/cost-%240-22c55e?style=for-the-badge)
![Groq](https://img.shields.io/badge/powered%20by-Groq-F55036?style=for-the-badge)

<br>

[Install](#install) &nbsp;·&nbsp; [Use](#use) &nbsp;·&nbsp; [How it works](#how-it-works) &nbsp;·&nbsp; [Troubleshooting](#troubleshooting)

</div>

<br>

<p align="center">
  <img src="assets/demo.svg" alt="meet recording a meeting, transcribing it and writing the notes" width="860">
</p>

<br>

## What you get

Every meeting gets its own folder:

```
~/meetings/2026-12-01_1100_design-review/
├── notes.md          summary · minutes · decisions · action items · open questions
├── transcript.md     every line, timestamped, "me" vs "them"
└── audio.wav         the full recording
```

<details>
<summary><b>See an example <code>notes.md</code></b></summary>
<br>

```markdown
## Summary
Quick sync on whether the new onboarding ships this week. Backend is done;
the email templates need two more days, so launch moved to Thursday. Whether
the referral banner goes in this release is still undecided.

## Decisions
- New onboarding launches Thursday.

## Action items
- Priya: finish the email templates. Deadline: before Thursday.
- Arjun: test on Android and send the report. Deadline: Wednesday evening.
- Owner not stated: decide whether the referral banner goes in this release.

## Open questions
- Does the referral banner go in this release?
```

</details>

<br>

## Install

One command. It installs everything, then walks you through a short setup: which AI does the work (free with a [Groq key](https://console.groq.com/keys), or better transcripts and minutes with an OpenAI key), your name, names the notes should spell right, Slack (optional), where to save, and an audio check. Setup tries the AI for real before it finishes, so a wrong key or model shows up there and not after a meeting.

Afterwards meet is an app: it sits in the menu bar or tray, starts when you log in, and you can open it from Spotlight (Mac) or your app launcher (Linux) like any other.

**macOS / Linux**

```sh
curl -fsSL https://raw.githubusercontent.com/swapisticated/meeting-notes/main/install.sh | sh
```

**Windows** <sub>PowerShell</sub>

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://raw.githubusercontent.com/swapisticated/meeting-notes/main/install.ps1 | iex"
```

Then follow the 5-minute guide for your computer:

<div align="center">

**[Mac guide](guides/mac.md)** &nbsp;&nbsp;·&nbsp;&nbsp; **[Windows guide](guides/windows.md)** &nbsp;&nbsp;·&nbsp;&nbsp; **[Linux guide](guides/linux.md)**

</div>

> [!NOTE]
> Macs need a one-time sound setup (free BlackHole driver), because macOS doesn't let apps hear call audio on their own. The installer and the Mac guide walk you through it.

<br>

## Use

```sh
meet check                 # 6-second test: are your mic and the call audio both heard?
meet weekly standup        # record until Ctrl+C, then write the notes
meet redo <folder>         # retry the transcript and notes on a saved recording
meet tray                  # bring back the tray icon if you quit it
meet setup                 # change your key, name, Slack or folder
```

**Prefer clicking?** Setup puts a meet icon in your Mac menu bar, Windows tray or Linux bar, and starts it at login. Click it to start, click again to stop. No terminal needed. White wave = ready, red = recording, amber = writing notes. You get a notification when the notes are ready, and the meeting is named from what was said.

> [!TIP]
> Put headphones on **before** you start. On speakers, your mic hears the call too and every line shows up twice.

Only **one person per meeting** needs to run it. The call audio already has everyone else in it.

<br>

## How it works

```
  your mic ─┐
            ├─► cut the silence ─► Groq Whisper ─► transcript.md ─► Groq gpt-oss-120b ─► notes.md
call audio ─┘                      (speech → text)                  (writes the minutes)
```

- **Records two tracks:** your microphone ("me") and whatever your computer is playing ("them"). That's how it tells you apart from everyone else without guessing.
- **Cuts the silence** before uploading. Faster, uses less of the free quota, and stops Whisper inventing words in quiet parts.
- **Handles Hinglish.** Whatever language is spoken, the transcript is written in English, so mixed Hindi-English calls stay readable.
- **Long calls finish.** Every transcribed clip is saved as it goes, two Whisper models share the free hourly limit, and it waits instead of failing when both run out.
- **Never loses a meeting.** Audio is written to disk every half second. If anything fails after recording, `meet redo` picks it up.

<br>

## Settings

Run `meet setup` to change them interactively, or edit `~/meeting-notes/meet.env`.

| Setting | What it does |
| :-- | :-- |
| `GROQ_API_KEY` | **Required.** Your Groq key. |
| `MEET_NAME` | Your name, so the notes use it instead of "me". |
| `MEET_DIR` | Where meetings are saved. Default `~/meetings`. |
| `MEET_LANG` | Keep the transcript word for word in one spoken language, e.g. `hi`. Default: everything is written in English. |
| `MEET_WORDS` | Names and terms the notes should spell right, e.g. `Asha, Ravi, Acme`. Optional. |
| `MEET_SILENCE` | How quiet counts as silence. Default `0.006`. |
| `MEET_SLACK_WEBHOOK` | Post the notes to a Slack channel. Optional. |
| `MEET_LOOPBACK` | macOS only: name of the loopback device. Default `BlackHole`. |

### Use another API

Groq's free tier does both jobs by default. Any service that speaks the OpenAI API format (OpenAI, OpenRouter, a local server) can take over either job: add its three lines to `meet.env`. A job you leave out stays on Groq.

| Job | Settings |
|---|---|
| Audio to text | `MEET_SPEECH_URL`, `MEET_SPEECH_KEY`, `MEET_SPEECH_MODEL` |
| Writing the notes | `MEET_NOTES_URL`, `MEET_NOTES_KEY`, `MEET_NOTES_MODEL` |

Example: keep the free transcript, write the notes with OpenAI.

```
MEET_NOTES_URL=https://api.openai.com/v1
MEET_NOTES_KEY=sk-...
MEET_NOTES_MODEL=<a chat model from that service>
```

And the transcript too:

```
MEET_SPEECH_URL=https://api.openai.com/v1
MEET_SPEECH_KEY=sk-...
MEET_SPEECH_MODEL=gpt-transcribe
```

For audio, two kinds of model work. A Whisper model (any model with `whisper` in its name) returns timed lines and writes every language in English. Any other speech model, such as OpenAI's `gpt-transcribe`, is sent one-minute clips and writes what was said in the language spoken, with a timestamp per minute. Several models separated by commas are tried in order when one is over its limit. Clips are uploaded six at a time.

<br>

## Troubleshooting

<details>
<summary><b><code>them: NOTHING HEARD</code></b></summary>
<br>

The call isn't playing through your computer's **default** output.
- Play something during `meet check`.
- Set the speaker in Meet or Zoom to **System default** / **Same as system**.
- Connect headphones *before* you start, and don't switch mid-call.
- **Mac:** Sound → Output must be the **Multi-Output Device**.

</details>

<details>
<summary><b><code>me: NOTHING HEARD</code></b></summary>
<br>

- **Mac:** System Settings → Privacy & Security → Microphone → turn on Terminal.
- **Windows:** Settings → Privacy & security → Microphone → "Let desktop apps access your microphone".
- Check the default microphone in your sound settings.

</details>

<details>
<summary><b>Both OK, but some speech is missing</b></summary>
<br>

Your audio is quieter than the silence threshold. Lower `MEET_SILENCE` in `meet.env` to below the "loud" number `meet check` prints.

</details>

<details>
<summary><b>Wrong language in the transcript</b></summary>
<br>

By default every language is written in English. To keep the original words instead, add `MEET_LANG=hi` (or another language code) to `meet.env`. For names that keep coming out wrong, list them in `MEET_WORDS`.

</details>

<details>
<summary><b><code>meet: command not found</code></b></summary>
<br>

Open a new terminal window. On Linux, make sure `~/.local/bin` is on your PATH.

</details>

<br>

## Privacy & limits

- **Audio stays on your laptop.** Only the speech clips go to Groq for transcription, and only the transcript goes to Groq for the notes. Groq says it doesn't train on API data or keep it by default.
- **Free tier:** about 8 hours of speech a day, shared by everyone on the same key. Silence doesn't count.
- **Long meetings** are summarised in parts to fit the free limits, so they take a few minutes. Past about 2.5 hours of talking, the last step may fail.
- **Need more?** Groq's paid plan is about $0.11 per hour of audio. No code change.

<br>

<div align="center">
<sub>Run the install command again any time to update; your key is kept.</sub>
</div>
