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


## The meet icon

Setup puts a meet icon in your bar's **tray** and starts it every time you log in. No terminal needed.

**Click it** when the meeting starts, **click again** when it ends. Right-click for the menu. White wave = ready, red = recording, amber = writing notes. A notification tells you when the notes are ready, and the meeting gets named from what was said.

If you quit the icon, bring it back with `meet tray`. You can close the terminal afterwards.

It needs a bar that shows tray icons (Waybar, Quickshell, KDE and XFCE do; on GNOME install the "AppIndicator" extension). On Hyprland, add the `exec-once` line setup prints to `hyprland.conf` so it starts at login.

## If something's wrong

| Problem | Fix |
| --- | --- |
| `them: NOTHING HEARD` | Nothing was playing, or the call plays through a different device than the default output. Check with `pactl get-default-sink`, and set the call app's speaker to Default. |
| `me: NOTHING HEARD` | Check the default input: `pactl get-default-source`. |
| `meet: command not found` | Open a new terminal, or add `~/.local/bin` to your PATH. |
| Notes failed after the meeting | The recording is saved. Run the `meet redo …` command it printed. |

To update later, run the install command again. Your key is kept.
