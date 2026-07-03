#!/usr/bin/env bash
set -euo pipefail

CAN_NAME="${1:-can0}"
BITRATE="${2:-1000000}"

if ! command -v ip >/dev/null 2>&1; then
  echo "Missing ip command. Install iproute2 first." >&2
  exit 1
fi

if ! ip link show "$CAN_NAME" >/dev/null 2>&1; then
  echo "CAN interface '$CAN_NAME' does not exist." >&2
  echo "Attach the USB-to-CAN adapter to WSL first, then run: ip link" >&2
  exit 2
fi

sudo ip link set "$CAN_NAME" down 2>/dev/null || true
sudo ip link set "$CAN_NAME" up type can bitrate "$BITRATE"
ip -details link show "$CAN_NAME"

echo "CAN ready: $CAN_NAME at $BITRATE bps"
