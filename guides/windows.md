# Meeting notes on Windows: getting started

Takes about 5 minutes, once. You need an API key (a free Groq key, or an OpenAI key for better notes; ask whoever set this up for your team) and a pair of headphones.

## 1. Install

1. Click **Start**, type **PowerShell**, and open **Windows PowerShell**.
2. Paste this and press Enter:

   ```powershell
   powershell -ExecutionPolicy ByPass -c "irm https://raw.githubusercontent.com/swapisticated/meeting-notes/main/install.ps1 | iex"
   ```

3. When asked, pick **which AI does the work**, paste its **key**, and type **your name**. Setup then tries the AI once to make sure the key works.

## 2. Allow the microphone (once)

**Settings → Privacy & security → Microphone**, then turn on **Let desktop apps access your microphone**.

## 3. Check it works

1. Connect your headphones.
2. Play any YouTube video.
3. Open a **new** PowerShell window and run:

   ```powershell
   meet check
   ```

4. Talk for a few seconds while it runs.

Both lines should say **OK**. If not, see "If something's wrong" below.

## Every meeting

1. Connect your headphones **before** you start.
2. In Meet or Zoom, set the speaker to **Same as system** / **Default**.
   This matters with Bluetooth headphones: Windows often shows them twice ("Headphones" and "Headset"), and the call must play through the one Windows uses by default.
3. In PowerShell, run `meet` followed by a name for the meeting:

   ```powershell
   meet design review
   ```

4. When the meeting ends, click the PowerShell window and press **Ctrl + C**.
5. Wait for **Done**. An hour-long meeting takes a few minutes.

Your notes are in the **meetings** folder in your user folder. To open it:

```powershell
explorer $HOME\meetings
```

Each meeting has its own folder with `notes.md` (summary, decisions, action items) and `transcript.md`. Open them with Notepad.


## The meet icon

Setup puts a meet icon in the **tray** next to the clock (click the ^ arrow if it's hidden) and starts it every time you log in. No terminal needed.

**Click it** when the meeting starts, **click again** when it ends. Right-click for the menu. White wave = ready, red = recording, amber = writing notes. A notification tells you when the notes are ready, and the meeting gets named from what was said.

If you quit the icon, bring it back with `meet tray`. You can close the terminal afterwards.

## If something's wrong

| Problem | Fix |
| --- | --- |
| `them: NOTHING HEARD` | Nothing was playing, or the call plays through a different device than the Windows default. Right-click the speaker icon in the taskbar → **Sound settings** → choose your headphones as output, and set Meet/Zoom to Default. |
| `me: NOTHING HEARD` | Turn on microphone access (step 2), and check the default microphone in Sound settings. |
| `meet` is not recognized | Close PowerShell and open a new window. |
| Every line appears twice | Use headphones. On speakers, your mic re-records the call. |
| Notes failed after the meeting | The recording is saved. Run the `meet redo …` command it printed. |

To update later, run the install command from step 1 again. Your key is kept.
