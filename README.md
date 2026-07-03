# Piper Drag-Teaching Data Collection Pipeline

LeRobot 格式的 Piper 机械臂拖拽示教数据采集流水线。

## 系统架构

  Piper 机械臂 (拖拽示教模式) 
    ←CAN→ USB-CAN 适配器 ←USB→ WSL (Ubuntu 22.04)
                                   piper_lerobot_drag/
                                   ├─ scripts/
                                   ├─ data/
                                   ├─ .venv/
                                   └─ logs/
  USB 摄像头 (RGB, 640x480) 
    ←USB→

## 环境要求

- WSL2 + Ubuntu 22.04
- CAN 内核模块支持（USB-CAN 适配器）
- USB 摄像头
- Python 3.10+

## 快速开始

### 1. 激活环境

cd ~/piper_lerobot_drag
. .venv/bin/activate

### 2. 启动 CAN 总线

bash scripts/start_can.sh can0 1000000
验证: candump can0

### 3. 测试各组件

测试 CAN 通信 / 读取 Piper 状态:
python scripts/test_read_piper.py --can can0 --seconds 10

测试摄像头:
python scripts/test_camera.py --camera 0 --seconds 3

### 4. 采集数据

RUN_ID=20260703_155903
REPO_ID="local/piper_drag_"
ROOT="/home/33/piper_lerobot_drag/data/piper_drag_"

python scripts/record_drag_lerobot.py   --can can0   --camera 0   --repo-id ""   --root ""   --task "your task description"   --num-episodes 3   --episode-seconds 10   --fps 30   --width 640   --height 480

### 5. 检查已采集数据

python scripts/check_dataset.py   --repo-id local/piper_drag_YYYYMMDD_HHMMSS   --root data/piper_drag_YYYYMMDD_HHMMSS

## 脚本说明

| 脚本 | 说明 |
|---|---|
| scripts/start_can.sh | 启动 CAN 接口（需要 sudo 权限） |
| scripts/test_read_piper.py | 通过 CAN 读取 Piper 关节状态（6 关节弧度 + 夹爪位置） |
| scripts/test_camera.py | 测试摄像头采集，保存一帧样例图片 |
| scripts/test_lerobot_dummy.py | 生成模拟 LeRobot 数据集（离线测试用） |
| scripts/record_drag_lerobot.py | 核心：拖拽示教数据采集主脚本 |
| scripts/check_dataset.py | 读取并打印 LeRobot 数据集元信息 |
| build_wsl_can_kernel.sh | 给 WSL 内核编译 CAN 支持模块 |
| start_wsl_can_kernel_build.sh | 后台启动 CAN 内核编译 |

## 数据格式

每条记录 frame 包含:

| 字段 | 类型 | 说明 |
|---|---|---|
| observation.state | float32[7] | 6 关节弧度 + 夹爪位置 (m) |
| action | float32[7] | 下一帧的 state（末端帧 = 自身 state） |
| observation.images.front | uint8[H,W,3] | RGB 图像 |
| task | str | 任务描述 |

## 注意事项

1. 示教模式：每段 episode 前需要手动将 Piper 切换到拖拽示教模式，按 Enter 开始录制
2. CAN 内核：如果 WSL 不支持 CAN，先运行 bash start_wsl_can_kernel_build.sh 编译
3. 摄像头索引：WSL 中摄像头索引可能和 Windows 不同，先用 test_camera.py 确认
4. 帧对齐：action 设计为下一帧的 state（lag=1），方便做行为克隆训练
