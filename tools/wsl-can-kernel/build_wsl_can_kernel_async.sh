#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LOG_DIR="${LOG_DIR:-$PWD/logs}"
LOG_FILE="${LOG_FILE:-$LOG_DIR/wsl-can-kernel-build.log}"
PID_FILE="${PID_FILE:-$LOG_DIR/wsl-can-kernel-build.pid}"

mkdir -p "$LOG_DIR"

nohup bash "$SCRIPT_DIR/build_wsl_can_kernel.sh" > "$LOG_FILE" 2>&1 &
echo "$!" > "$PID_FILE"

echo "pid=$(cat "$PID_FILE")"
echo "log=$LOG_FILE"
echo "tail -f \"$LOG_FILE\""

