# Meeting notes on a Mac: getting started

Takes about 10 minutes, once. You need an API key (a free Groq key, or an OpenAI key for better notes; ask whoever set this up for your team) and a pair of headphones.

## 1. Install

1. Press **Cmd + Space**, type **Terminal**, press Enter.
2. Paste this and press Enter:

   ```sh
   curl -fsSL https://raw.githubusercontent.com/swapisticated/meeting-notes/main/install.sh | sh
   ```

3. When asked, pick **which AI does the work**, paste its **key**, and type **your name**. Setup then tries the AI once to make sure the key works.
4. It installs **BlackHole**, a free tool that lets the Mac record call audio. If it asks for your Mac password, type it (nothing shows while you type) and press Enter.
   If it says to download BlackHole instead, open https://existential.audio/blackhole/, install **BlackHole 2ch**, then continue.
5. **Restart the Mac.**

## 2. Set up sound (once)

macOS doesn't let apps hear call audio on their own. This sends the sound to your headphones and to BlackHole at the same time.

1. Press **Cmd + Space**, type **Audio MIDI Setup**, press Enter.
2. Click **+** at the bottom left, then **Create Multi-Output Device**.
3. In the list on the right, tick your **headphones** first, then **BlackHole 2ch**.
4. Close the window.

## 3. Check it works

1. Connect your headphones.
2. Open **System Settings → Sound → Output** and choose **Multi-Output Device**.
3. Play any YouTube video.
4. Open a **new** Terminal window and run:

   ```sh
   meet check
   ```

5. Talk for a few seconds while it runs. If macOS asks whether Terminal can use the microphone, click **Allow**, then run `meet check` again.

Both lines should say **OK**. If not, see "If something's wrong" below.

## Every meeting

1. Connect headphones and set **Sound → Output** to **Multi-Output Device**.
   Volume keys don't work on it, so set the volume on your headphones first.
2. In Meet or Zoom, set the speaker to **System default** / **Same as system**.
3. In Terminal, run `meet` followed by a name for the meeting:

   ```sh
   meet design review
   ```

4. When the meeting ends, click the Terminal window and press **Ctrl + C** (Control, not Cmd).
5. Wait for **Done**. An hour-long meeting takes a few minutes.
6. After the meeting, set **Sound → Output** back to your headphones.

Your notes are in the **meetings** folder in your home folder. To open it:

```sh
open ~/meetings
```

Each meeting has its own folder with `notes.md` (summary, decisions, action items) and `transcript.md`.


## The meet icon

Setup makes **meet** an app in the Applications folder of your home folder, puts its icon in the **menu bar** at the top of the screen, and starts it every time you log in. No terminal needed.

The first time, macOS asks whether **meet** can use the microphone. Click **Allow**.

**Click it → Start notes** when the meeting starts, **Stop notes** when it ends. White wave = ready, red = recording, amber = writing notes. A notification tells you when the notes are ready, and the meeting gets named from what was said.

If you quit the icon, open **meet** again: press **Cmd + Space**, type **meet**, press Enter. (`meet tray` in Terminal does the same.)

## If something's wrong

| Problem | Fix |
| --- | --- |
| `them: NOTHING HEARD` | Output isn't the Multi-Output Device, or nothing was playing. In Meet or Zoom, set the speaker to System default. |
| `me: NOTHING HEARD` | System Settings → Privacy & Security → Microphone → turn on **meet** (and **Terminal**, if you run `meet` from there). |
| `meet: command not found` | Close Terminal and open a new window. |
| No sound in headphones | In Audio MIDI Setup, make sure your headphones are ticked in the Multi-Output Device. |
| Notes failed after the meeting | The recording is saved. Run the `meet redo …` command it printed. |

To update later, run the install command from step 1 again. Your key is kept.
