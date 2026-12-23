# /// script
# requires-python = ">=3.10"
# dependencies = ["soundcard", "numpy", "openai", "rich", "questionary"]
# ///
"""Interactive setup for meet: which AI to use and its key, your name, Slack, where to save, and an audio check.

    meet setup        (the installer runs this for you)
"""
import getpass
import os
import pathlib
import sys

import questionary
from questionary import Choice, Style
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

import meet

console = Console(highlight=False)
STYLE = Style([
    ("qmark", "fg:#39c5cf bold"), ("question", "bold"), ("answer", "fg:#8ee0fd bold"),
    ("pointer", "fg:#39c5cf bold"), ("highlighted", "fg:#39c5cf bold"), ("selected", "fg:#8ee0fd"),
    ("instruction", "fg:#6e7681 italic"), ("text", ""),
])
ACCENT = "#39c5cf"
STEPS = 6 if sys.platform == "darwin" else 5
OPENAI = "https://api.openai.com/v1"
# What each service is asked to do by default. Checked against the service's own model list
# during setup, so a retired name is caught here and not in the middle of a meeting.
DEFAULTS = {meet.GROQ: meet.MODELS, OPENAI: {"SPEECH": "gpt-transcribe", "NOTES": "gpt-6.2-sol"}}
NAMES = {meet.GROQ: "Groq", OPENAI: "OpenAI"}
KEY_PAGES = {meet.GROQ: "console.groq.com/keys", OPENAI: "platform.openai.com/api-keys"}
JOBS = {"SPEECH": "the transcript", "NOTES": "the minutes"}


def ask(prompt):
    """Run a prompt; Ctrl+C anywhere cancels setup cleanly."""
    answer = prompt.unsafe_ask()
    return answer


def header(n, title):
    console.print(f"\n [bold {ACCENT}]{n}[/][dim]/{STEPS}[/]  [bold]{title}[/]")


def ok(text):
    console.print(f"    [green]✓[/] {text}")


def read_env():
    env = {}
    if meet.CONFIG.exists():
        for line in meet.CONFIG.read_text(encoding="utf-8-sig").splitlines():
            key, sep, value = line.partition("=")
            if sep and not line.lstrip().startswith("#"):
                env[key.strip()] = value.strip().strip('"')
    return env


def write_env(env):
    text = "".join(f"{k}={v}\n" for k, v in env.items() if v)
    meet.CONFIG.write_text(text, encoding="utf-8")
    try:
        meet.CONFIG.chmod(0o600)
    except OSError:
        pass


def models_of(url, key):
    """(ok, model ids or None, note): whether the key works on this service, and what it can run."""
    from openai import AuthenticationError, OpenAI

    try:
        return True, {m.id for m in OpenAI(base_url=url, api_key=key, max_retries=1).models.list()}, ""
    except AuthenticationError:
        return False, None, "That key isn't valid for this service."
    except Exception as e:  # offline, or a server without a model list: don't block setup on it
        return True, None, f"Couldn't check the key ({type(e).__name__}); saved anyway."


def service_of(env, job):
    """The (url, key, models) a job uses with these settings."""
    url = env.get(f"MEET_{job}_URL") or meet.GROQ
    key = env.get(f"MEET_{job}_KEY") or (env.get("GROQ_API_KEY", "") if url == meet.GROQ else "")
    return url, key, env.get(f"MEET_{job}_MODEL") or (meet.MODELS[job] if url == meet.GROQ else "")


def describe(env):
    return ", ".join(f"{what} by {NAMES.get(service_of(env, job)[0], service_of(env, job)[0])}" for job, what in JOBS.items())


def ask_key(url, saved):
    """A working key for this service, and the models it can run (None if that couldn't be listed)."""
    name = NAMES.get(url, url)
    if url in KEY_PAGES:
        console.print(f"    [dim]{name} key: get one at[/] {KEY_PAGES[url]} [dim]· or ask whoever set this up for your team[/]")
    if saved and ask(questionary.confirm(f"Keep your saved {name} key (…{saved[-4:]})?", default=True, style=STYLE, qmark="  ›")):
        return saved, models_of(url, saved)[1]
    while True:
        key = ask(questionary.password(f"Paste your {name} key", style=STYLE, qmark="  ›",
                                       validate=lambda v: bool(v.strip()) or "The key can't be empty")).strip()
        with console.status(f"    Checking the key with {name}…", spinner="dots", spinner_style=ACCENT):
            good, models, note = models_of(url, key)
        if good:
            ok(note or "Key works")
            return key, models
        console.print(f"    [red]✗[/] {note} Try again.")


def ask_model(job, default, available):
    """The model for a job: the default when the service has it, otherwise the user's pick."""
    wanted = [m.strip() for m in default.split(",") if m.strip()]
    if wanted and (available is None or all(m in available for m in wanted)):
        return default
    if wanted:
        console.print(f"    [yellow]![/] This key can't use [bold]{default}[/] for {JOBS[job]}.")
    return ask(questionary.text(f"Model for {JOBS[job]}", style=STYLE, qmark="  ›",
                                validate=lambda v: (available is None or v.strip() in available) or "This key has no model by that name")).strip()


def step_ai(env):
    """Choose who writes the transcript and the minutes; returns the settings for both."""
    header(1, "Which AI does the work")
    console.print("    [dim]Two jobs: turning the recording into a transcript, and writing the minutes from it.[/]")
    has = any(service_of(env, job)[1] for job in JOBS)
    plan = ask(questionary.select(
        "Pick one",
        choices=([Choice(f"Keep what I have  ({describe(env)})", "keep")] if has else []) + [
            Choice("Free: Groq does both. Fine for English; names and mixed Hindi-English come out rougher", "free"),
            Choice("Best: OpenAI does both. Names right, proper minutes; about $0.20 for a 30-minute call", "best"),
            Choice("In between: free transcript (Groq), minutes by OpenAI; about $0.03 a call", "mix"),
            Choice("Another service that speaks the OpenAI API (OpenRouter, a local server…)", "other"),
        ], default="keep" if has else "free", style=STYLE, qmark="  ›", pointer="❯",
        instruction="(↑↓ to move, Enter to pick)",
    ))
    if plan == "keep":
        return {k: env.get(k, "") for k in AI_KEYS}
    urls = {"free": (meet.GROQ, meet.GROQ), "best": (OPENAI, OPENAI), "mix": (meet.GROQ, OPENAI)}.get(plan)
    if not urls:
        url = ask(questionary.text("Its API address", default="https://", style=STYLE, qmark="  ›",
                                   validate=lambda v: v.strip().startswith("http") or "It should start with http")).strip().rstrip("/")
        urls = (url, url)
    new, keys = dict.fromkeys(AI_KEYS, ""), {}
    for job, url in zip(JOBS, urls):
        if url not in keys:
            # A key saved earlier for this service is offered again, also when neither job uses it now.
            saved = env.get("GROQ_API_KEY", "") if url == meet.GROQ else next(
                (env.get(f"MEET_{j}_KEY", "") for j in JOBS if env.get(f"MEET_{j}_URL") == url), "")
            keys[url] = ask_key(url, saved)
        key, available = keys[url]
        model = ask_model(job, DEFAULTS.get(url, {}).get(job, ""), available)
        if url == meet.GROQ:
            new["GROQ_API_KEY"] = key
            if model != meet.MODELS[job]:
                new[f"MEET_{job}_MODEL"] = model
        else:
            new.update({f"MEET_{job}_URL": url, f"MEET_{job}_KEY": key, f"MEET_{job}_MODEL": model})
    return new


AI_KEYS = ["GROQ_API_KEY"] + [f"MEET_{job}_{part}" for job in JOBS for part in ("URL", "KEY", "MODEL")]


def use(env):
    """Make these settings the live ones for this run (the tray and the checks read os.environ)."""
    for key, value in env.items():
        if value:
            os.environ[key] = value
        else:
            os.environ.pop(key, None)  # an empty value must not reach the tray as "save here"


def trial():
    """One real request per job, so a wrong key or model shows up now and not after a meeting."""
    import io

    import numpy as np

    def speech():
        client, models = meet.service("SPEECH")
        buf = io.BytesIO()
        meet.write_wav(buf, np.zeros(meet.RATE, np.float32))  # one second of silence: costs nothing to speak of
        meet.hear(client, models, buf.getvalue())

    failed = ""
    for label, call in (("The transcript", speech), ("The minutes", lambda: meet.ask("Reply with the word ok.", "ping"))):
        try:
            with console.status(f"    Trying {label.lower()} for real…", spinner="dots", spinner_style=ACCENT):
                call()
            ok(f"{label}: works")
        except Exception as e:
            failed = failed or f"{e}"
            console.print(f"    [red]✗[/] {label}: {str(e)[:200]}")
    return not failed


def step_name(env):
    header(2, "Your name")
    console.print("    [dim]So the notes say your name instead of \"me\"[/]")
    default = env.get("MEET_NAME") or getpass.getuser().capitalize()
    return ask(questionary.text("Name", default=default, style=STYLE, qmark="  ›")).strip()


def step_words(env):
    header(3, "Names the notes should spell right")
    console.print("    [dim]Your company, teammates, products. Separate with commas. Leave empty to skip.[/]")
    return ask(questionary.text("Names", default=env.get("MEET_WORDS", ""), style=STYLE, qmark="  ›")).strip()


def step_slack(env):
    header(4, "Slack")
    saved = env.get("MEET_SLACK_WEBHOOK", "")
    choice = ask(questionary.select(
        "Post the notes to a Slack channel too?",
        choices=[
            Choice("No, just save them on this computer", "no"),
            Choice("Yes, I have a Slack webhook URL", "yes"),
        ] + ([Choice("Keep my current webhook", "keep")] if saved else []),
        default="keep" if saved else "no", style=STYLE, qmark="  ›", pointer="❯",
        instruction="(↑↓ to move, Enter to pick)",
    ))
    if choice == "keep":
        return saved
    if choice == "no":
        return ""
    console.print("    [dim]api.slack.com/apps → Create New App → Incoming Webhooks → Add New Webhook[/]")
    return ask(questionary.text(
        "Webhook URL", style=STYLE, qmark="  ›",
        validate=lambda v: v.strip().startswith("https://hooks.slack.com/") or "It should start with https://hooks.slack.com/",
    )).strip()


def step_folder(env):
    header(5, "Where to save meetings")
    default = pathlib.Path.home() / "meetings"
    current = env.get("MEET_DIR", "")
    choices = [Choice(f"{default}  (recommended)", str(default))]
    if current and current != str(default):
        choices.append(Choice(f"{current}  (current)", current))
    choices.append(Choice("Somewhere else…", "other"))
    choice = ask(questionary.select("Folder", choices=choices, default=current or str(default), style=STYLE,
                                    qmark="  ›", pointer="❯", instruction="(↑↓ to move, Enter to pick)"))
    if choice == "other":
        choice = ask(questionary.path("Folder path", only_directories=True, style=STYLE, qmark="  ›")).strip()
    folder = pathlib.Path(os.path.expanduser(choice))
    folder.mkdir(parents=True, exist_ok=True)
    return "" if folder == default else str(folder)


def mac_hears_calls():
    """Whether BlackHole, the driver that lets a Mac record call audio, is loaded."""
    import soundcard as sc

    name = os.environ.get("MEET_LOOPBACK", "BlackHole").lower()
    try:
        return any(name in m.name.lower() for m in sc.all_microphones(include_loopback=True))
    except Exception:
        return False


def step_mac():
    """The one-time Mac sound setup. Returns False when it has to wait for a restart."""
    import subprocess

    header(6, "Let your Mac hear the call")
    if not mac_hears_calls():
        # Never ask for a restart in the middle of setup: finish everything else, leave this for later.
        console.print(Panel(
            "BlackHole, the free driver that lets a Mac record call audio, isn't loaded yet.\n"
            "It will be after the next time you restart your Mac. No need to do that now:\n"
            "everything else is being set up, and your settings are saved.\n\n"
            "After your next restart, run [bold]meet setup sound[/] to finish this last step.\n"
            "[dim]Until then meet records your own microphone only.[/]",
            border_style="yellow", padding=(0, 2), width=80,
        ))
        return False
    try:
        subprocess.Popen(["open", "-a", "Audio MIDI Setup"])  # opened for them: one step fewer to get wrong
    except Exception:
        pass
    console.print(Panel(
        "[bold]Audio MIDI Setup[/] just opened. In it:\n"
        "[bold]1[/]  Click [bold]+[/] at the bottom left → [bold]Create Multi-Output Device[/]\n"
        "[bold]2[/]  Tick your [bold]headphones[/] first, then [bold]BlackHole 2ch[/]\n"
        "[bold]3[/]  Open System Settings → Sound → Output and pick [bold]Multi-Output Device[/]\n\n"
        "[dim]Step 3 is also what you do before each meeting, so the call is recorded.[/]",
        border_style="dim", padding=(0, 2), width=80,
    ))
    return ask(questionary.confirm("Done? (No skips the sound test for now)", default=True, style=STYLE, qmark="  ›"))


ICON = pathlib.Path(__file__).with_name("icon.png")


def install_app():
    """Make meet an app you can find and open like any other, without a terminal.

    macOS: ~/Applications/meet.app. Linux: an entry in the app launcher. Returns where it went, or "".
    """
    import shlex
    import subprocess

    cmd = meet.tray_command()
    if sys.platform == "darwin":
        app = meet.MAC_APP
        (app / "Contents/MacOS").mkdir(parents=True, exist_ok=True)
        (app / "Contents/Resources").mkdir(parents=True, exist_ok=True)
        icon = ""
        if ICON.exists():
            try:  # sips ships with macOS and turns the PNG into the icon format apps need
                subprocess.run(["sips", "-s", "format", "icns", str(ICON), "--out", str(app / "Contents/Resources/meet.icns")],
                               check=True, capture_output=True, timeout=30)
                icon = "<key>CFBundleIconFile</key><string>meet</string>"
            except Exception:
                pass  # the app still works, with the plain icon
        # LSUIElement: a menu-bar app, no Dock icon. The microphone line is what macOS shows when it
        # asks for permission; as an app, that prompt says "meet" and the answer is remembered for it.
        (app / "Contents/Info.plist").write_text(
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
            '<plist version="1.0"><dict>'
            "<key>CFBundleName</key><string>meet</string>"
            "<key>CFBundleDisplayName</key><string>meet</string>"
            "<key>CFBundleIdentifier</key><string>com.meet.tray</string>"
            "<key>CFBundleExecutable</key><string>meet</string>"
            "<key>CFBundlePackageType</key><string>APPL</string>"
            "<key>CFBundleShortVersionString</key><string>1.0</string>"
            f"{icon}"
            "<key>LSUIElement</key><true/>"
            "<key>NSMicrophoneUsageDescription</key><string>meet records your side of the call to write the meeting notes.</string>"
            "</dict></plist>\n", encoding="utf-8")
        # Apps opened from Finder or at login don't get the terminal's PATH, so uv is called by its full path.
        launcher = app / "Contents/MacOS/meet"
        launcher.write_text(
            "#!/bin/sh\n"
            'export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"\n'
            f"exec {' '.join(shlex.quote(a) for a in cmd)}\n", encoding="utf-8")
        launcher.chmod(0o755)
        return str(app)
    if os.name == "nt":
        return ""  # Windows: the tray icon and the Startup entry are the app; `meet tray` brings it back
    entry = pathlib.Path(os.environ.get("XDG_DATA_HOME", pathlib.Path.home() / ".local/share")) / "applications/meet.desktop"
    entry.parent.mkdir(parents=True, exist_ok=True)
    exec_line = " ".join(f'"{a}"' for a in cmd)
    icon = f"Icon={ICON}\n" if ICON.exists() else ""
    entry.write_text("[Desktop Entry]\nType=Application\nName=meet\nGenericName=Meeting notes\n"
                     "Comment=Record a call and get the minutes\n"
                     f"Exec={exec_line}\n{icon}Terminal=false\nCategories=Office;\n"
                     "Keywords=meeting;notes;minutes;record;transcript;\n", encoding="utf-8")
    return str(entry)


def start_at_login(enable):
    """Register (or remove) the tray icon as a login item. Returns a note to show, or ""."""
    cmd = meet.tray_command()
    if sys.platform == "darwin" and meet.MAC_APP.exists():
        cmd = ["/usr/bin/open", "-a", str(meet.MAC_APP)]  # as the app, so the microphone permission is the app's
    if sys.platform == "darwin":
        path = pathlib.Path.home() / "Library/LaunchAgents/com.meet.tray.plist"
        if not enable:
            path.unlink(missing_ok=True)
            return ""
        args = "".join(f"<string>{a}</string>" for a in cmd)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
            '<plist version="1.0"><dict><key>Label</key><string>com.meet.tray</string>'
            f"<key>ProgramArguments</key><array>{args}</array>"
            "<key>RunAtLoad</key><true/></dict></plist>\n", encoding="utf-8")
        return ""
    if os.name == "nt":
        path = pathlib.Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs/Startup/meet-tray.vbs"
        if not enable:
            path.unlink(missing_ok=True)
            return ""
        quoted = " ".join(f'""{a}""' for a in cmd)
        path.write_text(f'CreateObject("Wscript.Shell").Run "{quoted}", 0, False\n', encoding="utf-8")
        return ""
    path = pathlib.Path(os.environ.get("XDG_CONFIG_HOME", pathlib.Path.home() / ".config")) / "autostart/meet-tray.desktop"
    if not enable:
        path.unlink(missing_ok=True)
        return ""
    path.parent.mkdir(parents=True, exist_ok=True)
    exec_line = " ".join(f'"{a}"' for a in cmd)
    path.write_text(f"[Desktop Entry]\nType=Application\nName=meet\nComment=Meeting notes tray icon\n"
                    f"Exec={exec_line}\nX-GNOME-Autostart-enabled=true\n", encoding="utf-8")
    if "hyprland" in os.environ.get("XDG_CURRENT_DESKTOP", "").lower():
        # Hyprland doesn't run login items by itself (found the hard way: the icon never came back after a restart).
        conf = pathlib.Path(os.environ.get("XDG_CONFIG_HOME", pathlib.Path.home() / ".config")) / "hypr"
        line = f"exec-once = {exec_line}"
        if any("tray.py" in f.read_text(errors="ignore") for f in conf.rglob("*.conf")):
            return ""
        main = conf / "hyprland.conf"
        if main.exists() and ask(questionary.confirm("Hyprland needs one line in hyprland.conf for this. Add it?",
                                                     default=True, style=STYLE, qmark="  ›")):
            with main.open("a", encoding="utf-8") as f:
                f.write(f"\n# meet: meeting notes tray icon\n{line}\n")
            return ""
        return f"Hyprland doesn't run login items by itself. Add this line to hyprland.conf:\n      {line}"
    return ""


def step_tray():
    console.print()
    try:
        where = install_app()
    except Exception as e:  # the app entry is a convenience; recording works without it
        where = ""
        console.print(f"    [yellow]![/] Couldn't add meet to your apps ({e}). Use [bold]meet tray[/] instead.")
    if where:
        ok("meet is in your apps now [dim](" + ("Spotlight or Launchpad" if sys.platform == "darwin" else "your app launcher") + ")[/]")
    on = ask(questionary.confirm("Start the meet icon automatically when you log in?", default=True,
                                 style=STYLE, qmark="  ›"))
    note = start_at_login(on)
    if on:
        ok("meet will start at login")
        if note:
            console.print(f"    [yellow]![/] {note}")
    meet.launch_tray()
    ok("The meet icon is in your tray / menu bar now [dim](click it to start a meeting)[/]")


def audio_check():
    console.print()
    if not ask(questionary.confirm("Test your audio now? Headphones on, play a video, and talk for 6 seconds",
                                   default=True, style=STYLE, qmark="  ›")):
        return
    meet.SHOW_BANNER = False
    meet.check()


def done(folder):
    table = Table.grid(padding=(0, 3))
    table.add_column(style=f"bold {ACCENT}")
    table.add_column(style="dim")
    table.add_row("tray icon", "click to start, click again to stop")
    table.add_row("meet app", "open it from your apps if you quit the icon (or run: meet tray)")
    table.add_row("meet standup", "or record from the terminal, Ctrl+C to stop")
    table.add_row("meet check", "test your audio again")
    table.add_row("meet setup", "change any of these settings")
    if sys.platform == "darwin" and not mac_hears_calls():
        table.add_row("meet setup sound", "[yellow]finish the sound step after your next restart[/]")
    console.print()
    console.print(Panel(table, title="[bold green]✓ You're set[/]", title_align="left",
                        subtitle=f"[dim]notes go to {folder}[/]", subtitle_align="left",
                        border_style="green", padding=(1, 2), width=80))
    console.print()


def main():
    print(meet.banner("meeting notes · setup"))
    console.print(Panel(
        "Records your calls, transcribes them, and writes the minutes for you:\n"
        "summary, decisions, action items. Free to run, or better with a paid AI.\n"
        "Setup takes about two minutes.",
        border_style=ACCENT, padding=(0, 2), width=80,
    ))
    env = read_env()
    while True:
        env.update(step_ai(env))
        use(env)
        if trial() or not ask(questionary.confirm("Choose again?", default=True, style=STYLE, qmark="  ›")):
            break
    env["MEET_NAME"] = step_name(env)
    env["MEET_WORDS"] = step_words(env)
    env["MEET_SLACK_WEBHOOK"] = step_slack(env)
    env["MEET_DIR"] = step_folder(env)
    write_env(env)
    ok(f"Saved to {meet.CONFIG}")
    use(env)
    meet.ROOT = pathlib.Path(env["MEET_DIR"] or pathlib.Path.home() / "meetings")
    if sys.platform != "darwin" or step_mac():
        audio_check()
    step_tray()
    done(meet.ROOT)


def sound():
    """`meet setup sound`: only the Mac sound step and the audio test, for after a restart."""
    if sys.platform != "darwin" or step_mac():
        audio_check()


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--warm":
        sys.exit(0)  # the installer calls this just to download the packages
    try:
        sound() if sys.argv[1:] == ["sound"] else main()
    except KeyboardInterrupt:
        console.print("\n    [dim]Setup cancelled. Run[/] meet setup [dim]any time.[/]\n")
        sys.exit(1)
