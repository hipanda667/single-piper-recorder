#!/usr/bin/env bash
set -euo pipefail

CAN_NAME="${1:-can0}"
STRICT_CAN="${STRICT_CAN:-0}"
REQUIRED_OPTIONS=(
  CONFIG_CAN=y
  CONFIG_CAN_RAW=y
  CONFIG_CAN_DEV=y
  CONFIG_CAN_GS_USB=y
  CONFIG_CAN_SLCAN=y
  CONFIG_USBIP_CORE=y
  CONFIG_USBIP_VHCI_HCD=y
)

errors=0

ok() { echo "[OK] $*"; }
warn() { echo "[WARN] $*"; }
fail() { echo "[FAIL] $*"; errors=$((errors + 1)); }

echo "== WSL CAN kernel self-check =="
echo "kernel=$(uname -a)"
echo "can_interface=$CAN_NAME"

if [ -r /proc/config.gz ]; then
  CONFIG_TEXT="$(zcat /proc/config.gz)"
  ok "/proc/config.gz is available"
else
  fail "/proc/config.gz is not available; cannot verify running kernel config"
  CONFIG_TEXT=""
fi

if [ -n "$CONFIG_TEXT" ]; then
  for option in "${REQUIRED_OPTIONS[@]}"; do
    if grep -qx "$option" <<<"$CONFIG_TEXT"; then
      ok "$option"
    else
      fail "missing $option in running kernel"
    fi
  done
fi

if command -v powershell.exe >/dev/null 2>&1; then
  WSL_CONFIG="$(powershell.exe -NoProfile -Command '[IO.Path]::Combine($env:USERPROFILE, ".wslconfig")' 2>/dev/null | tr -d '\r')"
  if [ -n "$WSL_CONFIG" ]; then
    WSL_CONFIG_WSL="$(wslpath -u "$WSL_CONFIG" 2>/dev/null || true)"
    if [ -n "$WSL_CONFIG_WSL" ] && [ -f "$WSL_CONFIG_WSL" ]; then
      ok "found Windows .wslconfig: $WSL_CONFIG"
      if grep -qi '^[[:space:]]*kernel[[:space:]]*=' "$WSL_CONFIG_WSL"; then
        ok ".wslconfig contains kernel="
      else
        warn ".wslconfig exists but does not contain kernel="
      fi
    else
      warn "Windows .wslconfig not found at $WSL_CONFIG"
    fi
  fi
else
  warn "powershell.exe not found in PATH; skipping .wslconfig check"
fi

if command -v usbipd.exe >/dev/null 2>&1; then
  ok "usbipd.exe is available"
  echo "usbipd list:"
  usbipd.exe list 2>/dev/null | sed 's/\r$//' | head -20 || true
else
  warn "usbipd.exe not found; install usbipd-win on Windows for USB-CAN attach"
fi

if command -v ip >/dev/null 2>&1; then
  ok "ip command is available"
  if ip link show "$CAN_NAME" >/dev/null 2>&1; then
    ok "CAN interface exists: $CAN_NAME"
    ip -details link show "$CAN_NAME"
  else
    msg="CAN interface $CAN_NAME does not exist; attach USB-CAN to WSL, then re-check"
    if [ "$STRICT_CAN" = "1" ]; then
      fail "$msg"
    else
      warn "$msg"
    fi
  fi
else
  fail "ip command not found; install iproute2"
fi

if [ "$errors" -eq 0 ]; then
  echo "RESULT: WSL CAN kernel checks passed"
else
  echo "RESULT: $errors required check(s) failed"
fi

exit "$errors"
