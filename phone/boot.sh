#!/data/data/com.termux/files/usr/bin/sh
# Starts flickCast when the phone restarts. Copy it to ~/.termux/boot/ (see README).
termux-wake-lock
# Try again after a crash. "pkill -f flick.py" ends it for good.
until python "$HOME/flickCast/phone/flick.py" run >/dev/null 2>&1; do
    sleep 30
done
