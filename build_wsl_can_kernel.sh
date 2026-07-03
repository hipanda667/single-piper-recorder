#!/usr/bin/env bash
set -euo pipefail

export HOME=/home/33
KDIR="$HOME/WSL2-Linux-Kernel"
LOGDIR="$HOME/piper_lerobot_drag/logs"
WINUSER="${WINUSER:-wfc}"
OUTDIR="/mnt/c/Users/$WINUSER/wsl-kernels"
OUT="$OUTDIR/bzImage-can"
WSL_GATEWAY="${WSL_GATEWAY:-172.24.80.1}"
PROXY_URL="http://${WSL_GATEWAY}:7897"

export http_proxy="$PROXY_URL"
export https_proxy="$PROXY_URL"
export HTTP_PROXY="$PROXY_URL"
export HTTPS_PROXY="$PROXY_URL"

mkdir -p "$LOGDIR" "$OUTDIR"

echo "== Environment =="
date
whoami
uname -a
df -h / "$HOME" /mnt/c
echo "proxy=$PROXY_URL"

echo "== Install build dependencies =="
echo 1 | sudo -S apt-get update
echo 1 | sudo -S apt-get install -y \
  git build-essential flex bison libssl-dev libelf-dev \
  bc dwarves cpio qemu-utils libncurses-dev

echo "== Fetch WSL2 kernel source =="
if [ ! -d "$KDIR/.git" ]; then
  git clone https://github.com/microsoft/WSL2-Linux-Kernel.git \
    --depth=1 -b linux-msft-wsl-6.6.y "$KDIR"
else
  git -C "$KDIR" status --short
  git -C "$KDIR" fetch --depth=1 origin linux-msft-wsl-6.6.y
fi

cd "$KDIR"

echo "== Enable CAN options in Microsoft/config-wsl =="
./scripts/config --file Microsoft/config-wsl --enable USB
./scripts/config --file Microsoft/config-wsl --enable USB_COMMON
./scripts/config --file Microsoft/config-wsl --enable USBIP_CORE
./scripts/config --file Microsoft/config-wsl --enable USBIP_VHCI_HCD
./scripts/config --file Microsoft/config-wsl --enable CAN
./scripts/config --file Microsoft/config-wsl --enable CAN_RAW
./scripts/config --file Microsoft/config-wsl --enable CAN_DEV
./scripts/config --file Microsoft/config-wsl --enable CAN_GS_USB
./scripts/config --file Microsoft/config-wsl --enable CAN_SLCAN

make olddefconfig KCONFIG_CONFIG=Microsoft/config-wsl

echo "== Effective CAN config =="
grep -E 'CONFIG_CAN=|CONFIG_CAN_RAW=|CONFIG_CAN_DEV=|CONFIG_CAN_GS_USB=|CONFIG_CAN_SLCAN=' Microsoft/config-wsl
grep -E 'CONFIG_USB=|CONFIG_USB_COMMON=|CONFIG_USBIP_CORE=|CONFIG_USBIP_VHCI_HCD=' Microsoft/config-wsl

echo "== Build bzImage =="
make -j"$(nproc)" KCONFIG_CONFIG=Microsoft/config-wsl

echo "== Copy kernel =="
cp arch/x86/boot/bzImage "$OUT"
ls -lh "$OUT"

echo "DONE: $OUT"
