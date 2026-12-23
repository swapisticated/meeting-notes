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

has_blackhole() { system_profiler SPAudioDataType 2>/dev/null | grep -q BlackHole; }

if [ "$(uname)" = "Darwin" ]; then
    if has_blackhole; then
        ok "BlackHole is installed"
    else
        printf ' %s·%s Installing BlackHole %s(lets the Mac hear call audio; asks for your Mac password)%s\n' "$C" "$R" "$D" "$R"
        if command -v brew >/dev/null 2>&1; then
            brew install --cask blackhole-2ch </dev/tty || true
        else
            PKG="$(mktemp -d)/BlackHole2ch.pkg"
            if curl -fsSL "https://existential.audio/downloads/BlackHole2ch-0.7.1.pkg" -o "$PKG"; then
                sudo installer -pkg "$PKG" -target / </dev/tty || true
            fi
        fi
        # BlackHole's installer says to restart the Mac. Nobody restarts in the middle of an
        # install, and reloading the Mac's sound service loads the new driver just the same.
        # Sound cuts out for a second while it reloads.
        sudo killall -9 coreaudiod </dev/tty 2>/dev/null || true
        i=0
        while [ $i -lt 10 ] && ! has_blackhole; do sleep 1; i=$((i + 1)); done
        if has_blackhole; then
            ok "BlackHole installed ${D}(no restart needed)${R}"
        else
            # Setup notices this too: it finishes everything else and leaves only the sound step for later.
            printf ' %s!%s BlackHole is not showing yet. Setup will finish the rest now; the sound step waits for your next restart.\n' "$Y" "$R"
            printf '   %sIf it did not install: https://existential.audio/blackhole/%s\n' "$D" "$R"
        fi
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
