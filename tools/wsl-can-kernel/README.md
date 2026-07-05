# WSL CAN Kernel Support

这个目录是 Single Piper Recorder 的独立 WSL CAN 内核适配模块。它用于在 WSL2 中启用 SocketCAN、常见 USB-CAN 驱动和 USB/IP 支持，让 Piper SDK 可以通过 Linux `can0` 接口通信。

后续与 WSL CAN 内核相关的脚本和文档都放在本目录：

```text
tools/wsl-can-kernel/
├── README.md
├── build_wsl_can_kernel.sh          # 构建自定义 WSL2 内核
├── build_wsl_can_kernel_async.sh    # 后台构建，输出日志和 pid
├── self_check_wsl_can.sh            # 配置成功自检
├── config-can.fragment              # CAN/USBIP 配置清单
├── wslconfig.example                # Windows %USERPROFILE%\.wslconfig 模板
└── attach_usb_can.example.ps1       # Windows usbipd attach 示例
```

## 为什么需要自定义 WSL 内核

Piper 机械臂通过 CAN 总线通信。在 Linux 中，CAN 设备通常暴露为 SocketCAN 网络接口，例如 `can0`。用户态程序通过标准 socket 读写 CAN frame，`piper_sdk` 也是走这个路径。

WSL2 默认内核不一定启用完整 SocketCAN 和 USB-CAN 驱动，所以 USB-CAN 设备即使通过 `usbipd` attach 到 WSL，也可能无法出现 `can0`。本目录的构建脚本从 Microsoft WSL2 kernel 源码构建一个启用 CAN 的 `bzImage`，再通过 Windows `.wslconfig` 指定给 WSL2 使用。

核心配置：

```text
CONFIG_CAN=y
CONFIG_CAN_RAW=y
CONFIG_CAN_DEV=y
CONFIG_CAN_GS_USB=y
CONFIG_CAN_SLCAN=y
CONFIG_USBIP_CORE=y
CONFIG_USBIP_VHCI_HCD=y
```

含义：

- `CONFIG_CAN=y`：启用 Linux SocketCAN 核心。
- `CONFIG_CAN_RAW=y`：启用 raw CAN socket，Piper 通信需要。
- `CONFIG_CAN_DEV=y`：启用 CAN network device 支持。
- `CONFIG_CAN_GS_USB=y`：支持 candleLight/gs_usb 类 USB-CAN 适配器。
- `CONFIG_CAN_SLCAN=y`：支持 slcan 串口协议 CAN 适配器。
- `CONFIG_USBIP_CORE=y` 和 `CONFIG_USBIP_VHCI_HCD=y`：支持 Windows 通过 usbipd 把 USB 设备转发到 WSL2。

## 前置条件

Windows 侧：

- WSL2 已安装。
- 已安装 Ubuntu-22.04 或其他 WSL2 Ubuntu 发行版。
- 已安装 usbipd-win，用于把 USB-CAN attach 到 WSL。
- PowerShell 可以执行 `wsl --shutdown` 和 `usbipd list`。

WSL 侧：

```bash
sudo apt update
sudo apt install -y \
  git build-essential flex bison libssl-dev libelf-dev \
  bc dwarves cpio qemu-utils libncurses-dev rsync \
  iproute2 can-utils
```

构建脚本默认会安装这些依赖。如果你已经装好，可以设置：

```bash
INSTALL_DEPS=0
```

## 构建内核

在 WSL 中，从项目根目录运行：

```bash
cd ~/piper_lerobot_drag
bash tools/wsl-can-kernel/build_wsl_can_kernel.sh
```

常用可配置变量：

```bash
KERNEL_BRANCH=linux-msft-wsl-6.6.y
KERNEL_SRC="$HOME/WSL2-Linux-Kernel"
OUT_DIR="/mnt/c/Users/<WindowsUser>/wsl-kernels"
OUT_NAME="bzImage-can"
JOBS="$(nproc)"
PROXY_URL="http://127.0.0.1:7897"
```

示例：

```bash
OUT_DIR="/mnt/c/Users/$USER/wsl-kernels" \
PROXY_URL="http://127.0.0.1:7897" \
bash tools/wsl-can-kernel/build_wsl_can_kernel.sh
```

如果不需要代理，不要设置 `PROXY_URL`。

后台构建：

```bash
bash tools/wsl-can-kernel/build_wsl_can_kernel_async.sh
tail -f logs/wsl-can-kernel-build.log
```

构建完成后会生成：

```text
<OUT_DIR>/bzImage-can
<OUT_DIR>/bzImage-can.manifest.txt
<OUT_DIR>/config-wsl-can
<OUT_DIR>/config-can.fragment
```

`manifest` 中会记录：

- 输出路径
- Windows kernel path
- SHA256
- WSL2 kernel source branch/ref/commit
- 构建时间

## 配置 Windows `.wslconfig`

构建脚本会打印 Windows 路径，例如：

```text
kernel=C:\Users\Alice\wsl-kernels\bzImage-can
```

把它写入 Windows：

```text
%USERPROFILE%\.wslconfig
```

示例：

```ini
[wsl2]
kernel=C:\\Users\\Alice\\wsl-kernels\\bzImage-can
```

本目录提供模板：

```text
tools/wsl-can-kernel/wslconfig.example
```

修改 `.wslconfig` 后必须在 Windows PowerShell 运行：

```powershell
wsl --shutdown
```

然后重新打开 Ubuntu。

## 确认 WSL 已经加载自定义内核

在 WSL 中运行：

```bash
uname -a
```

如果是本地构建内核，版本通常会带 `+`，例如：

```text
6.6.123.2-microsoft-standard-WSL2+
```

检查 CAN 配置：

```bash
zcat /proc/config.gz | grep -E 'CONFIG_CAN=|CONFIG_CAN_RAW=|CONFIG_CAN_DEV=|CONFIG_CAN_GS_USB=|CONFIG_CAN_SLCAN='
```

期望看到：

```text
CONFIG_CAN=y
CONFIG_CAN_RAW=y
CONFIG_CAN_DEV=y
CONFIG_CAN_GS_USB=y
CONFIG_CAN_SLCAN=y
```

## Attach USB-CAN 到 WSL

在管理员 Windows PowerShell 中：

```powershell
usbipd list
```

找到 USB-CAN 适配器的 `BUSID`，例如 `1-4`。

第一次绑定：

```powershell
usbipd bind --busid 1-4
```

每次插拔或重启后 attach：

```powershell
usbipd attach --wsl Ubuntu-22.04 --busid 1-4
```

本目录提供示例：

```text
tools/wsl-can-kernel/attach_usb_can.example.ps1
```

回到 WSL 检查：

```bash
lsusb
ip link
```

如果驱动匹配，应出现 `can0` 或类似 CAN 网络接口。

## 启动 CAN

从项目根目录运行：

```bash
bash scripts/start_can.sh can0 1000000
```

确认：

```bash
ip -details link show can0
```

然后再测试 Piper：

```bash
python scripts/test_read_piper.py --can can0 --seconds 10
```

## 一键自检

运行：

```bash
bash tools/wsl-can-kernel/self_check_wsl_can.sh
```

指定接口：

```bash
bash tools/wsl-can-kernel/self_check_wsl_can.sh can0
```

默认情况下，`can0` 不存在只会警告，因为没有插 USB-CAN 或还没 attach 时这是正常状态。若希望 CI/现场部署时强制要求 `can0` 已存在：

```bash
STRICT_CAN=1 bash tools/wsl-can-kernel/self_check_wsl_can.sh can0
```

自检会检查：

- 当前 WSL 内核版本。
- `/proc/config.gz` 是否存在。
- `CONFIG_CAN_RAW=y` 等必要内核配置。
- Windows `.wslconfig` 是否存在且包含 `kernel=`。
- `usbipd.exe` 是否可用。
- `ip` 命令是否可用。
- `ip -details link show can0` 是否成功。

成功时会输出：

```text
RESULT: WSL CAN kernel checks passed
```

## 故障排除

### `.wslconfig` 改了但内核没变

确认：

```powershell
wsl --shutdown
```

然后重新打开 Ubuntu。只关闭终端窗口不一定会重启 WSL VM。

### `/proc/config.gz` 不存在

说明当前内核没有暴露 config，或没有加载预期 kernel。先检查 `.wslconfig` 路径是否正确。

### `usbipd` 找不到设备

确认 Windows 已安装 usbipd-win，并使用管理员 PowerShell：

```powershell
usbipd list
```

### WSL 中没有 `can0`

逐步检查：

```bash
zcat /proc/config.gz | grep CONFIG_CAN_GS_USB
lsusb
ip link
```

如果 `lsusb` 看不到 USB-CAN，说明设备没有成功 attach 到 WSL。如果 `lsusb` 能看到但 `ip link` 没有 CAN 接口，可能是适配器驱动不是 `gs_usb`/`slcan`，需要确认硬件型号并启用对应内核驱动。

### `RTNETLINK answers: Operation not permitted`

启动 CAN 需要 root 权限：

```bash
sudo ip link set can0 up type can bitrate 1000000
```

### 不要提交内核二进制

`bzImage-can` 是构建产物，不建议提交到 Git。开源仓库应提交本目录的脚本、配置片段和文档，让用户在自己的机器上复现构建。

