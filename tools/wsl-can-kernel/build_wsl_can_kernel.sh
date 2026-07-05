#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

KERNEL_REPO="${KERNEL_REPO:-https://github.com/microsoft/WSL2-Linux-Kernel.git}"
KERNEL_BRANCH="${KERNEL_BRANCH:-linux-msft-wsl-6.6.y}"
KERNEL_REF="${KERNEL_REF:-}"
KERNEL_SRC="${KERNEL_SRC:-$HOME/WSL2-Linux-Kernel}"
JOBS="${JOBS:-$(nproc)}"
INSTALL_DEPS="${INSTALL_DEPS:-1}"
OUT_NAME="${OUT_NAME:-bzImage-can}"

if [ -n "${OUT_DIR:-}" ]; then
  :
elif [ -d /mnt/c/Users ] && command -v cmd.exe >/dev/null 2>&1; then
  WIN_USER="$(cmd.exe /c "echo %USERNAME%" 2>/dev/null | tr -d '\r' || true)"
  OUT_DIR="/mnt/c/Users/${WIN_USER}/wsl-kernels"
else
  OUT_DIR="$PWD/out"
fi

OUT="$OUT_DIR/$OUT_NAME"
MANIFEST="$OUT_DIR/${OUT_NAME}.manifest.txt"

if [ -n "${PROXY_URL:-}" ]; then
  export http_proxy="$PROXY_URL"
  export https_proxy="$PROXY_URL"
  export HTTP_PROXY="$PROXY_URL"
  export HTTPS_PROXY="$PROXY_URL"
fi

mkdir -p "$OUT_DIR"

echo "== WSL CAN kernel build =="
echo "date=$(date -Iseconds)"
echo "user=$(whoami)"
echo "kernel_repo=$KERNEL_REPO"
echo "kernel_branch=$KERNEL_BRANCH"
echo "kernel_ref=${KERNEL_REF:-<branch-head>}"
echo "kernel_src=$KERNEL_SRC"
echo "out=$OUT"
echo "jobs=$JOBS"

if [ "$INSTALL_DEPS" != "0" ]; then
  echo "== Install build dependencies =="
  sudo apt-get update
  sudo apt-get install -y \
    git build-essential flex bison libssl-dev libelf-dev \
    bc dwarves cpio qemu-utils libncurses-dev rsync
else
  echo "== Skip apt dependency install because INSTALL_DEPS=0 =="
fi

echo "== Fetch WSL2 kernel source =="
if [ ! -d "$KERNEL_SRC/.git" ]; then
  git clone "$KERNEL_REPO" --depth=1 -b "$KERNEL_BRANCH" "$KERNEL_SRC"
else
  git -C "$KERNEL_SRC" fetch --depth=1 origin "$KERNEL_BRANCH"
  git -C "$KERNEL_SRC" checkout "$KERNEL_BRANCH"
  git -C "$KERNEL_SRC" reset --hard "origin/$KERNEL_BRANCH"
fi

cd "$KERNEL_SRC"
if [ -n "$KERNEL_REF" ]; then
  git fetch --depth=1 origin "$KERNEL_REF" || true
  git checkout "$KERNEL_REF"
fi

SOURCE_COMMIT="$(git rev-parse HEAD)"
echo "source_commit=$SOURCE_COMMIT"

echo "== Enable SocketCAN, USB-CAN and USB/IP options =="
for option in \
  USB USB_COMMON USBIP_CORE USBIP_VHCI_HCD \
  CAN CAN_RAW CAN_DEV CAN_GS_USB CAN_SLCAN
do
  ./scripts/config --file Microsoft/config-wsl --enable "$option"
done

make olddefconfig KCONFIG_CONFIG=Microsoft/config-wsl

echo "== Effective CAN/USBIP config =="
grep -E 'CONFIG_CAN=|CONFIG_CAN_RAW=|CONFIG_CAN_DEV=|CONFIG_CAN_GS_USB=|CONFIG_CAN_SLCAN=|CONFIG_USBIP_CORE=|CONFIG_USBIP_VHCI_HCD=' Microsoft/config-wsl

echo "== Build bzImage =="
make -j"$JOBS" KCONFIG_CONFIG=Microsoft/config-wsl

echo "== Copy kernel image =="
cp arch/x86/boot/bzImage "$OUT"
chmod 0644 "$OUT"

SHA256="$(sha256sum "$OUT" | awk '{print $1}')"
WINDOWS_KERNEL_PATH="$(wslpath -w "$OUT" 2>/dev/null || true)"

cat > "$MANIFEST" <<EOF
out=$OUT
windows_kernel_path=$WINDOWS_KERNEL_PATH
sha256=$SHA256
kernel_repo=$KERNEL_REPO
kernel_branch=$KERNEL_BRANCH
kernel_ref=${KERNEL_REF:-}
source_commit=$SOURCE_COMMIT
build_date=$(date -Iseconds)
EOF

cp Microsoft/config-wsl "$OUT_DIR/config-wsl-can"
cp "$SCRIPT_DIR/config-can.fragment" "$OUT_DIR/config-can.fragment"

ls -lh "$OUT"
echo "manifest=$MANIFEST"
echo
echo "Next:"
echo "  1. Copy the Windows path below into %USERPROFILE%\\.wslconfig"
echo "     kernel=$WINDOWS_KERNEL_PATH"
echo "  2. From Windows PowerShell: wsl --shutdown"
echo "  3. Relaunch Ubuntu and run: $SCRIPT_DIR/self_check_wsl_can.sh"

