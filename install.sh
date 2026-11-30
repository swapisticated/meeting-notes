#!/bin/sh
# Installs the meeting note taker on macOS or Linux:
#   curl -fsSL https://raw.githubusercontent.com/swapisticated/meeting-notes/main/install.sh | sh
set -eu

REPO="swapisticated/meeting-notes"
RAW="https://raw.githubusercontent.com/$REPO/main"
DIR="$HOME/meeting-notes"
BIN="$HOME/.local/bin"

echo "Installing meeting notes into $DIR"
USER_PATH="$PATH"

if ! command -v uv >/dev/null 2>&1; then
    echo "Installing uv (runs Python and its packages for you)..."
    curl -LsSf https://astral.sh/uv/install.sh | sh
fi
export PATH="$BIN:$PATH"

mkdir -p "$DIR" "$BIN"
curl -fsSL "$RAW/meet.py" -o "$DIR/meet.py"

if [ ! -f "$DIR/meet.env" ]; then
    # Read from the terminal, not stdin: stdin is this script when piped from curl.
    printf "Groq API key (ask Swapnil, or create one free at https://console.groq.com/keys): "
    read -r key </dev/tty
    printf "Your name (so the notes can name you): "
    read -r name </dev/tty
    umask 077
    printf 'GROQ_API_KEY=%s\nMEET_NAME=%s\n' "$key" "$name" >"$DIR/meet.env"
fi

cat >"$BIN/meet" <<EOF
#!/bin/sh
exec uv run --quiet "$DIR/meet.py" "\$@"
EOF
chmod +x "$BIN/meet"

echo "Downloading packages (first time only)..."
uv run --quiet "$DIR/meet.py" test >/dev/null

if [ "$(uname)" = "Darwin" ]; then
    if system_profiler SPAudioDataType 2>/dev/null | grep -q BlackHole; then
        echo "BlackHole is installed."
    elif command -v brew >/dev/null 2>&1; then
        echo "Installing BlackHole (lets the Mac record call audio; asks for your password)..."
        brew install --cask blackhole-2ch
        NEED_BLACKHOLE_SETUP=1
    else
        echo "Install BlackHole 2ch from https://existential.audio/blackhole/ to record call audio."
        NEED_BLACKHOLE_SETUP=1
    fi
    cat <<'EOF'

Mac only, once: route call audio to BlackHole
  1. Restart the Mac if BlackHole was just installed.
  2. Open "Audio MIDI Setup", click + at the bottom left, "Create Multi-Output Device".
  3. Tick your headphones first, then "BlackHole 2ch".
  4. Before meetings, pick that Multi-Output Device in System Settings > Sound > Output.
     (Volume keys don't work on it; set the volume on your headphones first.)
EOF
fi

case ":$USER_PATH:" in
    *":$BIN:"*) ;;
    *) echo "Note: add $BIN to your PATH, or open a new terminal, to use the 'meet' command." ;;
esac

cat <<EOF

Done. Open a new terminal, put headphones on, play a video, and run:
  meet check            test that your mic and the call audio are both heard
Then for a meeting:
  meet standup          records until Ctrl+C, then writes notes
Meetings are saved in ~/meetings/
EOF
