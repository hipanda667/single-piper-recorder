#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
echo "Deprecated wrapper: use tools/wsl-can-kernel/build_wsl_can_kernel_async.sh"
exec bash "$ROOT_DIR/tools/wsl-can-kernel/build_wsl_can_kernel_async.sh" "$@"

