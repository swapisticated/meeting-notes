# /// script
# requires-python = ">=3.10"
# dependencies = ["soundcard", "numpy", "groq", "rich", "questionary"]
# ///
"""Interactive setup for meet: Groq key, name, Slack, where to save, and an audio check.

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
STEPS = 5 if sys.platform == "darwin" else 4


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


def key_works(key):
    from groq import AuthenticationError, Groq

    try:
        Groq(api_key=key, max_retries=1).models.list()
        return True, ""
    except AuthenticationError:
        return False, "Groq says this key isn't valid."
    except Exception as e:  # offline or Groq down: don't block setup on it
        return True, f"Couldn't reach Groq to check it ({type(e).__name__}); saved anyway."


def step_key(env):
    header(1, "Groq API key")
    console.print("    [dim]Free at[/] console.groq.com/keys [dim]· or ask whoever set this up for your team[/]")
    saved = env.get("GROQ_API_KEY", "")
    if saved and ask(questionary.confirm(f"Keep your saved key (…{saved[-4:]})?", default=True, style=STYLE, qmark="  ›")):
        return saved
    while True:
        key = ask(questionary.password("Paste your key", style=STYLE, qmark="  ›",
                                       validate=lambda v: bool(v.strip()) or "The key can't be empty")).strip()
        with console.status("    Checking the key with Groq…", spinner="dots", spinner_style=ACCENT):
            good, note = key_works(key)
        if good:
            ok("Key works" if not note else note)
            return key
        console.print(f"    [red]✗[/] {note} Try again.")


def step_name(env):
    header(2, "Your name")
    console.print("    [dim]So the notes say your name instead of \"me\"[/]")
    default = env.get("MEET_NAME") or getpass.getuser().capitalize()
    return ask(questionary.text("Name", default=default, style=STYLE, qmark="  ›")).strip()


def step_slack(env):
    header(3, "Slack")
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
    header(4, "Where to save meetings")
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


def step_mac():
    header(5, "Let your Mac hear the call")
    console.print(Panel(
        "[bold]1[/]  Restart the Mac if BlackHole was just installed\n"
        "[bold]2[/]  Open [bold]Audio MIDI Setup[/] → [bold]+[/] → [bold]Create Multi-Output Device[/]\n"
        "[bold]3[/]  Tick your headphones first, then [bold]BlackHole 2ch[/]\n"
        "[bold]4[/]  Before meetings: System Settings → Sound → Output → [bold]Multi-Output Device[/]",
        border_style="dim", padding=(0, 2), width=80,
    ))
    ask(questionary.confirm("Done (or will do it later)?", default=True, style=STYLE, qmark="  ›"))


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
    table.add_row("meet tray", "an icon: click to start, click to stop")
    table.add_row("meet standup", "or record from the terminal, Ctrl+C to stop")
    table.add_row("meet check", "test your audio again")
    table.add_row("meet setup", "change any of these settings")
    console.print()
    console.print(Panel(table, title="[bold green]✓ You're set[/]", title_align="left",
                        subtitle=f"[dim]notes go to {folder}[/]", subtitle_align="left",
                        border_style="green", padding=(1, 2), width=80))
    console.print()


def main():
    print(meet.banner("meeting notes · setup"))
    console.print(Panel(
        "Records your calls, transcribes them, and writes the minutes for you:\n"
        "summary, decisions, action items. Free. Setup takes about a minute.",
        border_style=ACCENT, padding=(0, 2), width=80,
    ))
    env = read_env()
    env["GROQ_API_KEY"] = step_key(env)
    env["MEET_NAME"] = step_name(env)
    env["MEET_SLACK_WEBHOOK"] = step_slack(env)
    env["MEET_DIR"] = step_folder(env)
    write_env(env)
    ok(f"Saved to {meet.CONFIG}")
    for key, value in env.items():
        os.environ[key] = value
    meet.ROOT = pathlib.Path(env["MEET_DIR"] or pathlib.Path.home() / "meetings")
    if sys.platform == "darwin":
        step_mac()
    audio_check()
    done(meet.ROOT)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--warm":
        sys.exit(0)  # the installer calls this just to download the packages
    try:
        main()
    except KeyboardInterrupt:
        console.print("\n    [dim]Setup cancelled. Run[/] meet setup [dim]any time.[/]\n")
        sys.exit(1)
