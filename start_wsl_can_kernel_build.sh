#!/usr/bin/env bash
set -euo pipefail

export HOME=/home/33
LOGDIR="$HOME/piper_lerobot_drag/logs"
LOG="$LOGDIR/build_wsl_can_kernel.log"
PIDFILE="$LOGDIR/build_wsl_can_kernel.pid"

mkdir -p "$LOGDIR"
nohup bash "$HOME/piper_lerobot_drag/build_wsl_can_kernel.sh" > "$LOG" 2>&1 &
echo "$!" > "$PIDFILE"
echo "pid=$(cat "$PIDFILE")"
echo "log=$LOG"
