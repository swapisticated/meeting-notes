<div align="center">

# meeting-notes

**An AI note taker that lives on your laptop.**

Click record, have your meeting, click stop. Get the transcript and proper minutes:<br>
who said what, decisions, action items, open questions.<br>
No bot in the call. No subscription. No server.

<br>

![macOS](https://img.shields.io/badge/macOS-000000?style=for-the-badge&logo=apple&logoColor=white)
![Windows](https://img.shields.io/badge/Windows-0078D4?style=for-the-badge&logo=windows&logoColor=white)
![Linux](https://img.shields.io/badge/Linux-FCC624?style=for-the-badge&logo=linux&logoColor=black)
![Cost](https://img.shields.io/badge/free%20to%20run-22c55e?style=for-the-badge)

<br>

[Install](#install) &nbsp;·&nbsp; [Use](#use) &nbsp;·&nbsp; [Which AI](#which-ai-does-the-work) &nbsp;·&nbsp; [Settings](#settings) &nbsp;·&nbsp; [Troubleshooting](#troubleshooting) &nbsp;·&nbsp; [Uninstall](#uninstall) &nbsp;·&nbsp; [Limits](#privacy--limits)

</div>

<br>

<p align="center">
  <img src="assets/demo.svg" alt="meet recording a meeting, transcribing it and writing the notes" width="860">
</p>

<br>

## What you get

Every meeting gets its own folder, named from what was discussed:

```
~/meetings/2026-12-01_1100_onboarding-launch-sync/
├── notes.md          the minutes
├── transcript.md     what was said, timestamped, "me" vs "them"
└── audio.wav         the full recording
```

<details>
<summary><b>See an example <code>notes.md</code></b></summary>
<br>

```markdown
# Product and design: whether the new onboarding ships this week

**When:** 1 December 2026, about 14 minutes
**Who:** Product: Priya. Engineering: Arjun. Design: Meera recorded the call.

## Summary
The team met to decide whether the new onboarding can ship this week. The backend
is finished, but the email templates need two more days, so the launch moved from
Tuesday to Thursday. Android has not been tested yet and Arjun took that on.
Whether the referral banner goes into this release was raised and left open.

## Minutes
### Launch date (Priya)
- Backend work is done and merged.
- The email templates need two more days; Priya will not launch without them.
- Launch moved to Thursday.

### Android testing (Arjun)
- Nobody has run the new flow on Android yet.
- Arjun will test it and send a report.

## Decisions
- The new onboarding launches Thursday. The referral banner was not decided.

## Action items
- Priya: finish the email templates. Before Thursday.
- Arjun: test on Android and send the report. Wednesday evening.
- Owner not stated: decide whether the referral banner goes in this release. No deadline stated.

## Open questions
- Does the referral banner go in this release?

## Not clear in the audio
- The name of the email vendor Priya mentioned.
```

</details>

The notes only contain what was said. When the recording doesn't settle who said something, or a deadline was never stated, they say so instead of guessing.

<br>

## Install

One command. It installs everything, then walks you through a two-minute setup.

**macOS / Linux**

```sh
curl -fsSL https://raw.githubusercontent.com/swapisticated/meeting-notes/main/install.sh | sh
```

**Windows** <sub>PowerShell</sub>

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://raw.githubusercontent.com/swapisticated/meeting-notes/main/install.ps1 | iex"
```

Setup asks, in order:

1. **Which AI does the work**, and its key. Free with a [Groq key](https://console.groq.com/keys), or better transcripts and minutes with an OpenAI key. See [Which AI](#which-ai-does-the-work).
2. **Your name**, so the notes use it instead of "me".
3. **Names the notes should spell right**: your company, teammates, products.
4. **Slack** (optional) and **where to save** meetings.
5. **An audio test**: six seconds to confirm your mic and the call are both heard.

Before it finishes, setup checks the key, checks that the key can use the chosen models, and makes one real request for the transcript and one for the minutes. A wrong key or a retired model shows up here, not after your first meeting.

Afterwards **meet is an app**. It sits in the menu bar (Mac) or tray, starts when you log in, and opens from Spotlight or your app launcher like any other app.

Step-by-step guides: **[Mac](guides/mac.md)** &nbsp;·&nbsp; **[Windows](guides/windows.md)** &nbsp;·&nbsp; **[Linux](guides/linux.md)**

> [!NOTE]
> **Macs** need a free sound driver (BlackHole) and a one-time sound setup, because macOS doesn't let apps hear call audio on their own. The installer adds the driver and loads it without restarting the Mac. If your Mac won't load it until a restart, setup finishes everything else and leaves only that step: run `meet setup sound` after you next restart.

<br>

## Use

**Click the meet icon** to start, click again to stop. White wave = ready, red = recording, amber = writing the notes. A notification tells you when the notes are ready. If meet can't hear the call when you start, it tells you right then, not afterwards.

From a terminal:

```sh
meet weekly standup        # record until Ctrl+C, then write the notes
meet check                 # 6-second test: are your mic and the call audio both heard?
meet redo <folder>         # redo the transcript and notes of a saved recording
meet setup                 # change the AI, keys, name, Slack or folder
meet tray                  # bring the icon back if you quit it
meet uninstall             # remove the tool; your recorded meetings are kept
```

> [!TIP]
> Put headphones on **before** you start. On speakers, your mic hears the call too and every line shows up twice.

Only **one person per meeting** needs to run it. The call audio already has everyone else in it.

<br>

## Which AI does the work

Two jobs need an AI: turning the recording into a transcript, and writing the minutes from it. Each can run on a different service.

| | Free: Groq | Best: OpenAI |
| :-- | :-- | :-- |
| Cost | $0 | About $0.18 for a 25-minute call (measured, December 2026 prices) |
| Transcript | Written in English whatever was spoken. Names and mixed Hindi-English come out rougher | As spoken, including mixed languages. Names come out right far more often |
| Timestamps | Every line | One per minute |
| Minutes | Fine for a clear English call. Can mix up who said what and add tasks nobody took | Keeps to what was said, and says when something isn't clear |
| Limit | About 30 minutes of speech per hour per model (two models are used, then it waits) | None in normal use |

You can also mix: the free transcript with OpenAI writing the minutes costs about $0.03 a call and fixes most of what goes wrong in the notes. Setup offers all three, plus any other service that speaks the OpenAI API format.

```
  your mic ─┐
            ├─► cut the silence ─► speech AI ─► transcript.md ─► notes AI ─► notes.md
call audio ─┘
```

- **Two tracks:** your microphone ("me") and whatever your computer plays ("them"). That's how it tells you apart from everyone else.
- **Silence is cut** before uploading. Faster, cheaper, and the speech AI can't invent words in quiet parts.
- **Fast:** clips upload six at a time. A 25-minute call was transcribed and written up in about a minute.
- **Long calls finish:** every finished clip is saved, so a failure or a restart never redoes work. When a model is over its limit the next one is used, and it waits instead of failing when all are.
- **Never loses a meeting:** audio is written to disk as you talk. If anything fails afterwards, `meet redo` picks it up. Failures are written to `tray.log` next to the program.

<br>

## Settings

Run `meet setup` to change them, or edit `~/meeting-notes/meet.env`.

| Setting | What it does |
| :-- | :-- |
| `GROQ_API_KEY` | Your Groq key. Needed for any job left on Groq. |
| `MEET_NAME` | Your name, so the notes use it instead of "me". |
| `MEET_WORDS` | Names and terms the notes should spell right, e.g. `Asha, Ravi, Acme`. |
| `MEET_DIR` | Where meetings are saved. Default `~/meetings`. |
| `MEET_LANG` | Keep the transcript word for word in one spoken language, e.g. `hi`. Default on Groq: everything is written in English. |
| `MEET_SILENCE` | How quiet counts as silence. Default `0.006`. |
| `MEET_SLACK_WEBHOOK` | Post the notes to a Slack channel. |
| `MEET_LOOPBACK` | macOS only: name of the loopback device. Default `BlackHole`. |

### Another API for either job

Any service that speaks the OpenAI API format (OpenAI, OpenRouter, a local server) can take over either job with three lines. A job you leave out stays on Groq.

| Job | Settings |
| :-- | :-- |
| Audio to text | `MEET_SPEECH_URL`, `MEET_SPEECH_KEY`, `MEET_SPEECH_MODEL` |
| Writing the minutes | `MEET_NOTES_URL`, `MEET_NOTES_KEY`, `MEET_NOTES_MODEL` |

```
MEET_SPEECH_URL=https://api.openai.com/v1
MEET_SPEECH_KEY=sk-...
MEET_SPEECH_MODEL=gpt-transcribe

MEET_NOTES_URL=https://api.openai.com/v1
MEET_NOTES_KEY=sk-...
MEET_NOTES_MODEL=<a chat model from that service>
```

Two kinds of speech model work. A Whisper model (any model with `whisper` in its name) returns timed lines and writes every language in English. Any other speech model, such as OpenAI's `gpt-transcribe`, is sent one-minute clips and writes what was said in the language spoken. Several models separated by commas are tried in order when one is over its limit.

<br>

## Troubleshooting

<details>
<summary><b><code>them: NOTHING HEARD</code>, or "meet can't hear the call"</b></summary>
<br>

The call isn't playing through your computer's **default** output.
- Play something during `meet check`.
- Set the speaker in Meet or Zoom to **System default** / **Same as system**.
- Connect headphones *before* you start, and don't switch mid-call.
- **Mac:** Sound → Output must be the **Multi-Output Device**. If the sound step was skipped during setup, run `meet setup sound`.

</details>

<details>
<summary><b><code>me: NOTHING HEARD</code></b></summary>
<br>

- **Mac:** System Settings → Privacy & Security → Microphone → turn on **meet** (and Terminal, if you run `meet` from there).
- **Windows:** Settings → Privacy & security → Microphone → "Let desktop apps access your microphone".
- Check the default microphone in your sound settings.

</details>

<details>
<summary><b>The notes never arrived</b></summary>
<br>

The recording is safe. Open `tray.log` in `~/meeting-notes` to see what failed, then run `meet redo` on the meeting's folder. A recording under 15 seconds is treated as a stray click and discarded.

</details>

<details>
<summary><b>Names keep coming out wrong</b></summary>
<br>

List them in `MEET_WORDS` (or the "names" step of `meet setup`). If they are still wrong in the transcript itself, the free speech model is the cause: OpenAI's gets names right far more often.

</details>

<details>
<summary><b>Both OK, but some speech is missing</b></summary>
<br>

Your audio is quieter than the silence threshold. Lower `MEET_SILENCE` in `meet.env` to below the "loud" number `meet check` prints.

</details>

<details>
<summary><b>The icon isn't there after a restart</b></summary>
<br>

Open **meet** from Spotlight or your app launcher, or run `meet tray`. On Hyprland, login items don't run by themselves: `meet setup` offers to add the one line Hyprland needs.

</details>

<details>
<summary><b><code>meet: command not found</code></b></summary>
<br>

Open a new terminal window. On Linux, make sure `~/.local/bin` is on your PATH.

</details>

<br>

## Uninstall

```sh
meet uninstall
```

It lists what it will remove and asks before doing it: the program and its settings (including your saved keys), the `meet` command, the app, and the start-at-login entry. **Your meetings folder is never touched**: recordings, transcripts and notes stay where they are.

Left in place because other things may use them: `uv`, and on a Mac the BlackHole driver (`brew uninstall --cask blackhole-2ch` removes it) and the Multi-Output Device in Audio MIDI Setup.

<br>

## Privacy & limits

- **Audio stays on your laptop.** Only the speech clips go to the speech service you chose, and only the transcript goes to the notes service. Check that service's own data policy.
- **Everyone else is one voice.** The call audio is a single track, so the transcript says "them" for all other speakers. The minutes work out names from what is said, and say so when they can't.
- **It is a draft, not a record.** Machine transcripts mishear words. Read the minutes before you send them, and check anything that matters against the transcript.
- **Groq's free tier** allowed about 30 minutes of speech per hour per model when measured in December 2026. Longer calls still finish; they wait for the limit to reset.
- **Macs** need the BlackHole driver, and the sound output set to the Multi-Output Device before each meeting. The Mac app is not signed by Apple; it is created on your own machine by setup.
- **Prices and model names change.** The figures above are from December 2026. `meet setup` checks your key against the service's current model list.

<br>

<div align="center">
<sub>Run the install command again any time to update; your settings are kept.</sub>
</div>
