# Single Piper Recorder

> A reproducible Piper-to-LeRobot recording toolkit for drag teaching, dual-camera capture, live preview, dataset validation, episode visualization, and WSL2 SocketCAN bring-up.

<p align="center">
  <img src="docs/assets/single-piper-recorder-hero.png" alt="Single Piper Recorder hero image" width="100%">
</p>

<p align="center">
  <a href="docs/README.zh-CN.md">中文文档</a> |
  <a href="https://syl.moe5200.com/">Personal Website</a> |
  <a href="https://www.xiaohongshu.com/user/profile/684a5080000000001d00b030">Xiaohongshu</a>
</p>

<p align="center">
  <img alt="Python" src="https://img.shields.io/badge/Python-3.10-blue">
  <img alt="LeRobot" src="https://img.shields.io/badge/LeRobot-0.4.4-orange">
  <img alt="Platform" src="https://img.shields.io/badge/Platform-WSL2%20%7C%20Linux-lightgrey">
  <img alt="CAN" src="https://img.shields.io/badge/CAN-SocketCAN-green">
  <img alt="License" src="https://img.shields.io/badge/License-MIT-black">
</p>

## Overview

Single Piper Recorder is an open-source data collection pipeline for building LeRobot-compatible datasets with a Piper robot arm. It focuses on the practical details that usually block reproducible robot data collection:

- Piper joint-state reading through SocketCAN.
- Drag-teaching episode recording with `action_t = state_{t+1}` (`next_qpos`).
- Dual-camera capture from FFmpeg/OpenCV and Intel RealSense sources.
- Optional live preview window for two camera streams.
- Continuous episode collection: press Enter once, record, save, and move to the next episode.
- Dataset quality checks for FPS, dropped frames, state/action dimensions, image keys, timestamp alignment, joint ranges, gripper ranges, and LeRobot schema compatibility.
- Episode visualization for videos, joint curves, gripper curves, and action/state alignment.
- A dedicated WSL2 SocketCAN kernel toolkit for USB-CAN adapters under WSL.

The goal is simple: clone the repository, wire the same hardware class, run the checks, and collect a dataset that another lab can inspect and reuse.

## Contents

- [Hardware Baseline](#hardware-baseline)
- [Installation](#installation)
- [WSL2 SocketCAN Support](#wsl2-socketcan-support)
- [Quick Checks](#quick-checks)
- [Record Data](#record-data)
- [Validate a Dataset](#validate-a-dataset)
- [Visualize an Episode](#visualize-an-episode)
- [Repository Layout](#repository-layout)
- [Dataset Schema](#dataset-schema)
- [Troubleshooting](#troubleshooting)
- [Development](#development)
- [License](#license)

## Hardware Baseline

This repository has been developed around the following setup:

| Component | Recommended setup |
| --- | --- |
| Host | WSL2 + Ubuntu 22.04 or native Linux |
| Python | 3.10 |
| Robot | Piper arm |
| CAN | `can0`, 1 Mbps bitrate, SocketCAN interface |
| Front camera | USB camera such as Dabai DC1, usually exposed as `/dev/video7` |
| Top camera | Intel RealSense D455 |
| Dataset format | LeRobot dataset |

USB camera indices can change after reconnecting devices. Always confirm them before a recording session:

```bash
v4l2-ctl --list-devices
```

## Installation

Clone the project:

```bash
git clone https://github.com/hipanda667/single-piper-recorder.git
cd single-piper-recorder
```

Install system packages:

```bash
sudo apt update
sudo apt install -y \
  python3.10 python3.10-venv python3-pip \
  ffmpeg v4l-utils can-utils iproute2 \
  libgl1 libglib2.0-0
```

Create a Python environment:

```bash
python3.10 -m venv .venv
. .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e .
```

For RealSense support:

```bash
python -m pip install -e ".[realsense]"
```

If OpenCV GUI preview is not available in your environment, install the preview dependency override:

```bash
python -m pip install -r requirements-preview.txt
```

## WSL2 SocketCAN Support

WSL2 kernels do not always ship with the CAN and USB-CAN options required by SocketCAN. This repository includes a dedicated bring-up toolkit:

```bash
cd tools/wsl-can-kernel
```

It provides:

- `build_wsl_can_kernel.sh`: builds a WSL2 kernel with CAN, CAN raw sockets, gs_usb, and usbip support.
- `build_wsl_can_kernel_async.sh`: runs the kernel build in the background and writes logs.
- `wslconfig.example`: Windows `%USERPROFILE%\.wslconfig` template.
- `attach_usb_can.example.ps1`: example `usbipd` attach workflow for Windows.
- `self_check_wsl_can.sh`: verifies that the configured WSL environment can see and use `can0`.

Run the self-check after kernel configuration and USB-CAN attach:

```bash
bash tools/wsl-can-kernel/self_check_wsl_can.sh
```

## Quick Checks

Check the Python package and environment:

```bash
piper-self-check
```

Check CAN:

```bash
ip link show can0
candump can0
```

Check the Piper state reader:

```bash
python scripts/test_read_piper.py --can can0
```

Check cameras:

```bash
python scripts/test_camera.py --camera-type ffmpeg --camera 7 --width 640 --height 480
python scripts/test_camera.py --camera-type realsense --camera 0 --width 640 --height 480
```

## Record Data

Recommended command for continuous dual-camera drag-teaching collection:

```bash
cd ~/piper_lerobot_drag
. .venv/bin/activate

RUN_ID="$(date +%Y%m%d_%H%M%S)_$RANDOM"
REPO_ID="local/piper_drag_${RUN_ID}"
ROOT="$HOME/piper_lerobot_drag/data/piper_drag_${RUN_ID}"

python scripts/record_drag_lerobot.py \
  --can can0 \
  --camera-type ffmpeg --camera 7 \
  --camera2-type realsense \
  --repo-id "$REPO_ID" \
  --root "$ROOT" \
  --task "piper drag teaching" \
  --num-episodes 10 \
  --episode-seconds 10 \
  --width 640 --height 480 \
  --preview \
  --time-log
```

After editable installation, the same recorder is also available as a console command:

```bash
piper-drag-record \
  --can can0 \
  --camera-type ffmpeg --camera 7 \
  --camera2-type realsense \
  --repo-id "$REPO_ID" \
  --root "$ROOT" \
  --task "piper drag teaching" \
  --num-episodes 10 \
  --episode-seconds 10 \
  --width 640 --height 480 \
  --preview \
  --time-log
```

Useful recording flags:

| Flag | Purpose |
| --- | --- |
| `--preview` | Open a live preview window for camera streams. |
| `--time-log` | Print elapsed seconds through the recording and saving flow. |
| `--start-countdown 5` | Auto-start after 5 seconds if no key event is received. Omit it to wait indefinitely. |
| `--save-dir <path>` | Save generated datasets under a chosen parent directory. |
| `--num-episodes N` | Collect multiple episodes in one run. |
| `--episode-seconds S` | Set the target duration for each episode. |

During collection, the terminal and preview window show the current state: waiting, recording, saving, saved, and next episode. With preview enabled, the camera window stays open across episodes.

## Validate a Dataset

Robot datasets are hard to trust if users only know that the script finished. Validate the output immediately:

```bash
python -m single_piper_recorder.validate_dataset ./data/demo_task
```

or through the installed command:

```bash
piper-validate-dataset ./data/demo_task
```

Example output:

```text
Dataset: demo_task
Episodes: 10
FPS target: 20
FPS actual mean: 19.83
Dropped frames: 3
State dim: 7
Action dim: 7
Image keys:
  observation.images.front: 640x480
  observation.images.top: 640x480
Timestamp alignment:
  max camera-state delay: 23 ms
Action definition: next_qpos
Joint range check: passed
Gripper range check: passed
LeRobot schema check: passed
```

## Visualize an Episode

Open an interactive episode viewer:

```bash
python -m single_piper_recorder.visualize_episode ./data/demo_task --episode 0
```

Export a static figure without opening a GUI window:

```bash
piper-visualize-episode ./data/demo_task --episode 0 --output episode_000.png --no-show
```

The visualization includes:

- sampled camera frames,
- joint position curves,
- gripper curve,
- action/state alignment plot.

## Repository Layout

```text
single-piper-recorder/
|-- single_piper_recorder/
|   |-- dataset_tools.py
|   |-- self_check.py
|   |-- validate_dataset.py
|   `-- visualize_episode.py
|-- scripts/
|   |-- record_drag_lerobot.py
|   |-- start_can.sh
|   |-- test_camera.py
|   |-- test_lerobot_dummy.py
|   `-- test_read_piper.py
|-- tools/
|   `-- wsl-can-kernel/
|-- tests/
|-- docs/
|   |-- README.zh-CN.md
|   `-- assets/
|-- requirements.txt
|-- requirements-preview.txt
|-- pyproject.toml
|-- LICENSE
`-- README.md
```

`data/`, `logs/`, `.venv/`, and generated build artifacts are intentionally ignored by Git.

## Dataset Schema

The recorder writes a LeRobot dataset with:

| Key | Meaning |
| --- | --- |
| `observation.state` | Piper joint state plus gripper position, shape `[7]`. |
| `action` | `next_qpos`, shape `[7]`. |
| `observation.images.front` | Front RGB camera frame. |
| `observation.images.top` | Optional top RGB camera frame. |
| `timestamp` | LeRobot frame timestamp. |
| `episode_index` | Episode id. |
| `frame_index` | Frame id within an episode. |

Action definition:

```text
action_t = state_{t+1}
action_last = state_last
```

This makes the dataset compatible with next-state imitation learning pipelines.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| `can0` is missing | Run the WSL CAN self-check and confirm USB-CAN attach through `usbipd`. |
| `candump can0` is silent | Check bitrate, wiring, adapter driver, and Piper power state. |
| Camera opens but FPS is unstable | Lower resolution, close other camera clients, or switch camera backend. |
| Preview window does not react to Enter | Keep terminal focus and press Enter or type `s`; with preview focus, press Enter, Space, or `s`. |
| Dataset root already exists | Use a fresh `RUN_ID`, a new `--root`, or `--save-dir`. |
| Video encoding logs are too verbose | The recorder suppresses encoder parameter spam by default; update FFmpeg/OpenCV if backend behavior differs. |

## Development

Run tests:

```bash
python -m unittest discover -s tests
```

Compile Python entry points:

```bash
python -m py_compile \
  scripts/record_drag_lerobot.py \
  single_piper_recorder/*.py \
  scripts/*.py
```

## Acknowledgements

This project is built around the LeRobot dataset ecosystem, Piper robot arm workflows, SocketCAN, and the WSL2 kernel tooling needed to make CAN communication practical on Windows-hosted robot workstations.

## License

This project is released under the MIT License. See [LICENSE](LICENSE).
