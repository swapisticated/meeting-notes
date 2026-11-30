# Meeting notes on Linux: getting started

Takes about 2 minutes, once. You need the Groq key from Swapnil and a pair of headphones. Works on any distro with PipeWire or PulseAudio (almost all of them).

## 1. Install

Open a terminal, paste this and press Enter:

```sh
curl -fsSL https://raw.githubusercontent.com/swapisticated/meeting-notes/main/install.sh | sh
```

When asked, paste the **Groq key** and type **your name**.

## 2. Check it works

1. Connect your headphones.
2. Play any YouTube video.
3. Open a **new** terminal and run:

   ```sh
   meet check
   ```

4. Talk for a few seconds while it runs.

Both lines should say **OK**.

## Every meeting

1. Connect your headphones **before** you start. The recorder follows the default output at the moment it starts, so don't switch devices mid-call.
2. Run `meet` followed by a name for the meeting:

   ```sh
   meet design review
   ```

3. When the meeting ends, press **Ctrl + C** in the terminal.
4. Wait for **Done**. An hour-long meeting takes a few minutes.

Your notes are in `~/meetings/`, one folder per meeting, each with `notes.md` (summary, decisions, action items) and `transcript.md`. To open the folder:

```sh
xdg-open ~/meetings
```

## If something's wrong

| Problem | Fix |
| --- | --- |
| `them: NOTHING HEARD` | Nothing was playing, or the call plays through a different device than the default output. Check with `pactl get-default-sink`, and set the call app's speaker to Default. |
| `me: NOTHING HEARD` | Check the default input: `pactl get-default-source`. |
| `meet: command not found` | Open a new terminal, or add `~/.local/bin` to your PATH. |
| Notes failed after the meeting | The recording is saved. Run the `meet redo …` command it printed. |

To update later, run the install command again. Your key is kept.
