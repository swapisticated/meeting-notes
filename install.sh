#!/bin/sh
# Installs the meeting note taker on macOS or Linux:
#   curl -fsSL https://raw.githubusercontent.com/swapisticated/meeting-notes/main/install.sh | sh
set -eu

REPO="swapisticated/meeting-notes"
RAW="https://raw.githubusercontent.com/$REPO/main"
DIR="$HOME/meeting-notes"
BIN="$HOME/.local/bin"
USER_PATH="$PATH"
LOG="$(mktemp)"

if [ -t 1 ]; then
    B=$(printf '\033[1m') D=$(printf '\033[2m') C=$(printf '\033[36m') G=$(printf '\033[32m')
    Y=$(printf '\033[33m') E=$(printf '\033[31m') R=$(printf '\033[0m') K=$(printf '\033[K')
else
    B='' D='' C='' G='' Y='' E='' R='' K=''
fi

ok() { printf ' %s✓%s %s\n' "$G" "$R" "$1"; }

frame() {
    case $1 in
        0) f='⠋' ;; 1) f='⠙' ;; 2) f='⠹' ;; 3) f='⠸' ;; 4) f='⠼' ;;
        5) f='⠴' ;; 6) f='⠦' ;; 7) f='⠧' ;; 8) f='⠇' ;; *) f='⠏' ;;
    esac
}

# run "label" command...: a spinner while it runs, then a tick (or the log on failure)
run() {
    label=$1
    shift
    "$@" >"$LOG" 2>&1 &
    pid=$!
    i=0
    while kill -0 "$pid" 2>/dev/null; do
        if [ -t 1 ]; then
            frame $((i % 10))
            printf '\r %s%s%s %s%s' "$C" "$f" "$R" "$label" "$K"
        fi
        i=$((i + 1))
        sleep 0.08
    done
    if wait "$pid"; then
        printf '\r'
        ok "$label$K"
    else
        printf '\r %s✗%s %s%s\n\n' "$E" "$R" "$label" "$K"
        cat "$LOG"
        exit 1
    fi
}

ask() {
    printf '\n %s?%s %s%s%s %s%s%s\n   %s›%s ' "$Y" "$R" "$B" "$1" "$R" "$D" "$2" "$R" "$C" "$R"
}

printf '%s%s\n' "$C" "$B"
printf '   ┌┬┐┌─┐┌─┐┌┬┐\n'
printf '   │││├┤ ├┤  │ %s%s   meeting notes%s%s%s\n' "$R" "$D" "$R" "$C" "$B"
printf '   ┴ ┴└─┘└─┘ ┴ %s%s   installer%s\n\n' "$R" "$D" "$R"

if command -v uv >/dev/null 2>&1; then
    ok "uv is installed"
else
    run "Installing uv ${D}(runs Python for you)${R}" sh -c 'curl -LsSf https://astral.sh/uv/install.sh | sh'
fi
export PATH="$BIN:$PATH"

mkdir -p "$DIR" "$BIN"
run "Downloading meet" sh -c "curl -fsSL '$RAW/meet.py' -o '$DIR/meet.py' && curl -fsSL '$RAW/tray.py' -o '$DIR/tray.py'"

if [ -f "$DIR/meet.env" ]; then
    ok "Keeping your saved key"
else
    # Read from the terminal, not stdin: stdin is this script when piped from curl.
    ask "Groq API key" "ask Swapnil, or get one free at console.groq.com/keys"
    stty -echo </dev/tty 2>/dev/null || true
    read -r key </dev/tty
    stty echo </dev/tty 2>/dev/null || true
    printf '%s••••%s%s\n' "$D" "$(printf '%s' "$key" | tail -c 4)" "$R"
    ask "Your name" "so the notes can say your name instead of \"me\""
    read -r name </dev/tty
    printf '\n'
    umask 077
    printf 'GROQ_API_KEY=%s\nMEET_NAME=%s\n' "$key" "$name" >"$DIR/meet.env"
    ok "Saved your key"
fi

cat >"$BIN/meet" <<EOF
#!/bin/sh
exec uv run --quiet "$DIR/meet.py" "\$@"
EOF
chmod +x "$BIN/meet"
ok "Added the ${B}meet${R} command"

run "Getting packages ready ${D}(first time takes a minute)${R}" uv run --quiet "$DIR/meet.py" test

MAC_SETUP=0
if [ "$(uname)" = "Darwin" ]; then
    if system_profiler SPAudioDataType 2>/dev/null | grep -q BlackHole; then
        ok "BlackHole is installed"
    elif command -v brew >/dev/null 2>&1; then
        printf ' %s·%s Installing BlackHole %s(lets the Mac hear call audio; may ask for your password)%s\n' "$C" "$R" "$D" "$R"
        brew install --cask blackhole-2ch
        ok "BlackHole installed"
        MAC_SETUP=1
    else
        printf ' %s!%s Install %sBlackHole 2ch%s from https://existential.audio/blackhole/\n' "$Y" "$R" "$B" "$R"
        MAC_SETUP=1
    fi
fi

case ":$USER_PATH:" in
    *":$BIN:"*) ;;
    *) printf ' %s!%s Add %s to your PATH to use %smeet%s\n' "$Y" "$R" "$BIN" "$B" "$R" ;;
esac

printf '\n'
printf '   %s╭──────────────────────────────────────────────────╮%s\n' "$D" "$R"
printf '   %s│%s  %sAll set.%s                                        %s│%s\n' "$D" "$R" "$G$B" "$R" "$D" "$R"
printf '   %s│%s                                                  %s│%s\n' "$D" "$R" "$D" "$R"
printf '   %s│%s  %s1%s  open a new terminal                          %s│%s\n' "$D" "$R" "$C" "$R" "$D" "$R"
printf '   %s│%s  %s2%s  headphones on, play any video                %s│%s\n' "$D" "$R" "$C" "$R" "$D" "$R"
printf '   %s│%s  %s3%s  %smeet check%s                                   %s│%s\n' "$D" "$R" "$C" "$R" "$B" "$R" "$D" "$R"
printf '   %s│%s                                                  %s│%s\n' "$D" "$R" "$D" "$R"
printf '   %s│%s  %sin a meeting%s   %smeet standup%s                     %s│%s\n' "$D" "$R" "$D" "$R" "$B" "$R" "$D" "$R"
printf '   %s│%s  %sor the icon%s    %smeet tray%s                        %s│%s\n' "$D" "$R" "$D" "$R" "$B" "$R" "$D" "$R"
printf '   %s│%s  %snotes go to%s    ~/meetings/                      %s│%s\n' "$D" "$R" "$D" "$R" "$D" "$R"
printf '   %s╰──────────────────────────────────────────────────╯%s\n' "$D" "$R"

if [ "$MAC_SETUP" = 1 ] || [ "$(uname)" = "Darwin" ]; then
    cat <<EOF

   ${Y}Mac only, once:${R} send call audio to BlackHole
   ${D}1${R}  Restart the Mac if BlackHole was just installed
   ${D}2${R}  Open ${B}Audio MIDI Setup${R} → ${B}+${R} → ${B}Create Multi-Output Device${R}
   ${D}3${R}  Tick your headphones first, then ${B}BlackHole 2ch${R}
   ${D}4${R}  Before meetings: System Settings → Sound → Output → ${B}Multi-Output Device${R}
   ${D}Full guide: https://github.com/$REPO/blob/main/guides/mac.md${R}
EOF
fi
printf '\n'
rm -f "$LOG"
