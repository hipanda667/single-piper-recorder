# Single Piper Recorder

Piper 拖拽示教数据采集项目，输出标准 LeRobot dataset。目标是让别人 clone 项目后，按文档配置硬件和环境，即可复现采集、验证和可视化流程。

## 功能

- Piper 状态读取：6 个关节弧度 + 夹爪位置，统一为 7 维 state。
- Action 定义：`next_qpos`，即 `action_t = state_{t+1}`，最后一帧使用自身 state。
- LeRobot 数据集写入：`observation.state`、`action`、`observation.images.front`、可选 `observation.images.top`。
- 摄像头后端：OpenCV V4L2、FFmpeg rawvideo、Intel RealSense。
- 双摄实时预览：显示正面/顶部画面、中文状态、帧数、FPS、保存目录。
- 连续采集：每条 episode 前按一次 Enter，录完自动保存并进入下一条。
- 数据集自检：检查 FPS、丢帧、维度、视频 key、时间戳对齐、关节范围、LeRobot schema。
- Episode 可视化：视频抽帧、joint 曲线、gripper 曲线、action/state 对齐图。

## 项目结构

```text
piper_lerobot_drag/
├── single_piper_recorder/
│   ├── dataset_tools.py          # 数据集读取、统计、自检核心逻辑
│   ├── validate_dataset.py       # python -m single_piper_recorder.validate_dataset
│   ├── visualize_episode.py      # python -m single_piper_recorder.visualize_episode
│   └── self_check.py             # 环境自检
├── scripts/
│   ├── record_drag_lerobot.py    # 主采集脚本
│   ├── start_can.sh              # CAN 启动脚本
│   ├── test_camera.py            # 摄像头测试
│   ├── test_read_piper.py        # Piper 状态读取测试
│   └── test_lerobot_dummy.py     # LeRobot 写入测试
├── tools/
│   └── wsl-can-kernel/           # WSL2 SocketCAN 内核构建、配置、自检
├── tests/                        # 自动化测试
├── requirements.txt              # 核心 Python 依赖
├── requirements-preview.txt      # 预览窗口 OpenCV GUI 依赖覆盖
├── pyproject.toml                # 可编辑安装和命令行入口
├── LICENSE
└── README.md
```

`data/`、`logs/`、`.venv/` 已在 `.gitignore` 中忽略。开源仓库不要提交采集数据和本机虚拟环境。

## 硬件基线

当前项目验证过的组合：

- 系统：WSL2 + Ubuntu 22.04
- Python：3.10
- 机械臂：Piper
- CAN：`can0`，bitrate `1000000`；WSL2 如无 CAN 支持，先配置 `tools/wsl-can-kernel/`
- 正面相机：Dabai DC1，常见为 `/dev/video7`，推荐 `--camera-type ffmpeg --camera 7`
- 顶部相机：Intel RealSense D455，推荐 `--camera2-type realsense`

USB 重连后 `/dev/videoN` 可能变化，正式采集前以 `v4l2-ctl --list-devices` 为准。

## WSL CAN 内核适配

WSL2 默认内核不一定启用 SocketCAN 和 USB-CAN 驱动。若 `ip link` 看不到 `can0`，或 USB-CAN attach 到 WSL 后没有 CAN 网络接口，先进入独立工具目录：

```bash
cd tools/wsl-can-kernel
```

完整流程见：

```text
tools/wsl-can-kernel/README.md
```

该目录提供：

- `build_wsl_can_kernel.sh`：构建启用 `CONFIG_CAN_RAW=y`、`CONFIG_CAN_GS_USB=y`、`CONFIG_USBIP_VHCI_HCD=y` 的 WSL2 内核。
- `build_wsl_can_kernel_async.sh`：后台构建并写日志。
- `wslconfig.example`：Windows `%USERPROFILE%\.wslconfig` 模板。
- `attach_usb_can.example.ps1`：Windows `usbipd` attach 示例。
- `self_check_wsl_can.sh`：配置成功自检脚本。

## 从零安装

### 1. 克隆项目

```bash
git clone <your-repo-url> piper_lerobot_drag
cd piper_lerobot_drag
```

### 2. 安装系统依赖

```bash
sudo apt update
sudo apt install -y \
  python3.10 python3.10-venv python3-pip \
  ffmpeg v4l-utils can-utils iproute2 \
  libgl1 libglib2.0-0
```

RealSense 用户还需要安装 Intel RealSense runtime/udev 规则，并在 Python 环境中安装 `pyrealsense2`。如果不用 RealSense，可以跳过。

### 3. 创建 Python 环境

```bash
python3.10 -m venv .venv
. .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e .
```

如果要使用 `--preview` 弹出 OpenCV 窗口，确保当前环境使用 GUI 版 OpenCV：

```bash
python -m pip uninstall -y opencv-python-headless
python -m pip install --force-reinstall -r requirements-preview.txt
```

RealSense 可选依赖：

```bash
python -m pip install -e ".[realsense]"
```

### 4. 环境自检

```bash
piper-self-check --can can0 --require-preview
```

如果只做无预览采集，可以去掉 `--require-preview`。

## 硬件验证

### CAN

```bash
bash scripts/start_can.sh can0 1000000
ip -details link show can0
python scripts/test_read_piper.py --can can0 --seconds 10
```

### 摄像头

列出摄像头：

```bash
v4l2-ctl --list-devices
```

测试 RealSense：

```bash
python scripts/test_camera.py --camera-type realsense --seconds 3 --out data/test_realsense.jpg
```

测试 Dabai DC1 / UVC 相机：

```bash
ffmpeg -hide_banner -loglevel error \
  -f v4l2 -input_format mjpeg -video_size 640x480 \
  -i /dev/video7 -frames:v 1 -f null -
```

## 正式采集

推荐命令：双摄 + 实时预览 + H.264 视频 + 时间日志。

```bash
cd ~/piper_lerobot_drag
. .venv/bin/activate

RUN_ID="$(date +%Y%m%d_%H%M%S)_$RANDOM"
REPO_ID="local/piper_drag_${RUN_ID}"
SAVE_DIR="$HOME/piper_lerobot_drag/data"

piper-drag-record \
  --can can0 \
  --camera-type ffmpeg --camera 7 \
  --camera2-type realsense \
  --repo-id "$REPO_ID" \
  --save-dir "$SAVE_DIR" \
  --task "piper drag teaching" \
  --num-episodes 10 \
  --episode-seconds 10 \
  --width 640 --height 480 \
  --preview \
  --vcodec h264 \
  --time-log
```

保存位置：

```text
$SAVE_DIR/piper_drag_${RUN_ID}
```

采集流程：

1. 脚本连接 Piper、打开摄像头并测量实际 FPS。
2. 预览窗口显示双摄画面和中文状态。
3. 每条 episode 前整理场景，切到拖拽示教模式。
4. 焦点在终端时按 Enter 或输入 `s`；焦点在预览窗口时按 Enter、空格或 `s`。
5. 录制结束后自动保存视频和 parquet，并进入下一条等待。
6. 预览窗口按 `q` 或 `ESC` 可退出。

无预览采集时去掉 `--preview` 即可。

## 数据集验证

采集完成后先跑：

```bash
piper-validate-dataset "$SAVE_DIR/piper_drag_${RUN_ID}"
```

等价命令：

```bash
python -m single_piper_recorder.validate_dataset "$SAVE_DIR/piper_drag_${RUN_ID}"
```

示例输出：

```text
Dataset: piper_drag_20260703_174015_2388
Episodes: 7
FPS target: 26
FPS actual mean: 26.00
Dropped frames: 0
State dim: 7
Action dim: 7
Image keys:
  observation.images.front: 640x480
  observation.images.top: 640x480
Timestamp alignment:
  max camera-state delay: 0 ms
Action definition: next_qpos
Joint range check: passed
Gripper range check: passed
LeRobot schema check: passed
```

如果 schema、维度或范围检查失败，命令会返回非零退出码，适合放到 CI 或采集后自动检查脚本中。

## Episode 可视化

打开窗口：

```bash
piper-visualize-episode "$SAVE_DIR/piper_drag_${RUN_ID}" --episode 0
```

无图形环境只保存 PNG：

```bash
piper-visualize-episode "$SAVE_DIR/piper_drag_${RUN_ID}" \
  --episode 0 \
  --output /tmp/piper_episode0.png \
  --no-show
```

可视化内容：

- 图像视频抽帧
- joint 曲线
- gripper 曲线
- `action_t` 与 `state_{t+1}` 对齐误差
- `action_t` 与 `state_t` 对比误差

## 常见问题

### `--preview` 无法打开窗口

检查：

```bash
piper-self-check --require-preview
```

常见原因：

- WSL 没有 WSLg/X11 图形显示。
- 当前环境装的是 `opencv-python-headless`。
- Qt 字体目录不可用。脚本会自动尝试 `/usr/share/fonts/truetype/dejavu` 和 Windows 字体目录。

### 终端 Enter 没反应

当前版本在等待阶段会在主循环中非阻塞轮询 stdin。建议：

- 确保重新启动的是最新进程。
- 终端焦点下按 Enter 或输入 `s` 后回车。
- 如果焦点在预览窗口，按 Enter、空格或 `s`。

### 只显示一个摄像头

预览窗口会固定显示双摄面板；某一路暂时没有帧时会显示占位。若长期占位：

```bash
v4l2-ctl --list-devices
python scripts/test_camera.py --camera-type realsense --seconds 3
ffmpeg -hide_banner -loglevel error \
  -f v4l2 -input_format mjpeg -video_size 640x480 \
  -i /dev/video7 -frames:v 1 -f null -
```

### Dabai DC1 OpenCV 超时

优先使用 FFmpeg 后端：

```bash
--camera-type ffmpeg --camera 7
```

### RealSense device busy

通常是 ROS2、realsense-viewer 或旧进程占用。停止相关进程后重新运行采集脚本。

### 数据目录已存在

脚本会自动追加 `_01`、`_02` 等后缀，避免覆盖已有数据。

## 开发验证

```bash
. .venv/bin/activate
python -m unittest discover -s tests
python -m py_compile scripts/record_drag_lerobot.py single_piper_recorder/*.py
piper-self-check --can can0
```

真实样本验证示例：

```bash
python -m single_piper_recorder.validate_dataset data/piper_drag_20260703_174015_2388
python -m single_piper_recorder.visualize_episode data/piper_drag_20260703_174015_2388 \
  --episode 0 \
  --output /tmp/piper_episode0.png \
  --no-show
```
