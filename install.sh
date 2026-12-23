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


printf '\n %s%smeet%s %s· installing%s\n\n' "$C" "$B" "$R" "$D" "$R"

if command -v uv >/dev/null 2>&1; then
    ok "uv is installed"
else
    run "Installing uv ${D}(runs Python for you)${R}" sh -c 'curl -LsSf https://astral.sh/uv/install.sh | sh'
fi
export PATH="$BIN:$PATH"

mkdir -p "$DIR" "$BIN"
run "Downloading meet" sh -c "for f in meet.py tray.py setup.py; do curl -fsSL '$RAW/'\$f -o '$DIR/'\$f || exit 1; done; curl -fsSL '$RAW/assets/icon.png' -o '$DIR/icon.png' || true"

cat >"$BIN/meet" <<EOF
#!/bin/sh
exec uv run --quiet "$DIR/meet.py" "\$@"
EOF
chmod +x "$BIN/meet"
ok "Added the ${B}meet${R} command"

run "Getting packages ready ${D}(first time takes a minute)${R}" uv run --quiet "$DIR/meet.py" test
run "Getting setup ready" uv run --quiet "$DIR/setup.py" --warm

if [ "$(uname)" = "Darwin" ]; then
    if system_profiler SPAudioDataType 2>/dev/null | grep -q BlackHole; then
        ok "BlackHole is installed"
    elif command -v brew >/dev/null 2>&1; then
        printf ' %s·%s Installing BlackHole %s(lets the Mac hear call audio; may ask for your password)%s\n' "$C" "$R" "$D" "$R"
        brew install --cask blackhole-2ch
        ok "BlackHole installed"
    else
        printf ' %s!%s Install %sBlackHole 2ch%s from https://existential.audio/blackhole/\n' "$Y" "$R" "$B" "$R"
    fi
fi

case ":$USER_PATH:" in
    *":$BIN:"*) ;;
    *) printf ' %s!%s Add %s to your PATH to use %smeet%s\n' "$Y" "$R" "$BIN" "$B" "$R" ;;
esac

printf '\n'
rm -f "$LOG"
# Hand over to the interactive setup; it needs the keyboard, which curl | sh doesn't give stdin.
exec uv run --quiet "$DIR/setup.py" </dev/tty
