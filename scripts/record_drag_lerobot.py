#!/usr/bin/env python3
import argparse
import math
import subprocess
import sys
import time
from pathlib import Path

import cv2
import numpy as np
from lerobot.datasets.lerobot_dataset import LeRobotDataset
from piper_sdk import C_PiperInterface_V2, LogLevel


def require_can(can_name: str) -> None:
    result = subprocess.run(
        ["ip", "link", "show", can_name],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    if result.returncode != 0:
        raise SystemExit(
            f"CAN interface {can_name!r} does not exist. "
            "Attach the USB-to-CAN device to WSL and run scripts/start_can.sh first."
        )


def build_piper(can_name: str):
    require_can(can_name)
    piper = C_PiperInterface_V2(
        can_name=can_name,
        judge_flag=False,
        can_auto_init=True,
        dh_is_offset=1,
        start_sdk_joint_limit=False,
        start_sdk_gripper_limit=False,
        logger_level=LogLevel.WARNING,
    )
    piper.ConnectPort()
    time.sleep(0.3)
    return piper


def read_state(piper) -> np.ndarray:
    joint_msg = piper.GetArmJointMsgs().joint_state
    gripper_msg = piper.GetArmGripperMsgs().gripper_state

    joints_deg = [
        joint_msg.joint_1 * 1e-3,
        joint_msg.joint_2 * 1e-3,
        joint_msg.joint_3 * 1e-3,
        joint_msg.joint_4 * 1e-3,
        joint_msg.joint_5 * 1e-3,
        joint_msg.joint_6 * 1e-3,
    ]
    joints_rad = [math.radians(x) for x in joints_deg]
    gripper_m = gripper_msg.grippers_angle * 1e-6
    return np.asarray(joints_rad + [gripper_m], dtype=np.float32)


def open_camera(index: int, width: int, height: int, fps: int):
    cap = cv2.VideoCapture(index)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
    cap.set(cv2.CAP_PROP_FPS, fps)

    if not cap.isOpened():
        raise RuntimeError(f"Failed to open camera index {index}")

    ok, frame = cap.read()
    if not ok:
        cap.release()
        raise RuntimeError(f"Camera index {index} opened but returned no frame")

    return cap


def create_dataset(repo_id: str, root: Path, fps: int, width: int, height: int):
    return LeRobotDataset.create(
        repo_id=repo_id,
        root=root,
        fps=fps,
        robot_type="piper",
        use_videos=True,
        features={
            "observation.state": {
                "dtype": "float32",
                "shape": (7,),
                "names": [
                    "joint_1_rad",
                    "joint_2_rad",
                    "joint_3_rad",
                    "joint_4_rad",
                    "joint_5_rad",
                    "joint_6_rad",
                    "gripper_m",
                ],
            },
            "action": {
                "dtype": "float32",
                "shape": (7,),
                "names": [
                    "joint_1_rad",
                    "joint_2_rad",
                    "joint_3_rad",
                    "joint_4_rad",
                    "joint_5_rad",
                    "joint_6_rad",
                    "gripper_m",
                ],
            },
            "observation.images.front": {
                "dtype": "video",
                "shape": (height, width, 3),
                "names": ["height", "width", "channel"],
            },
        },
    )


def record_episode(piper, cap, seconds: float, fps: int) -> list[dict]:
    dt = 1.0 / fps
    frames: list[dict] = []
    start = time.monotonic()
    next_t = start

    while True:
        now = time.monotonic()
        if now - start >= seconds:
            break
        if now < next_t:
            time.sleep(next_t - now)

        state = read_state(piper)
        ok, bgr = cap.read()
        if not ok:
            print("Warning: camera frame dropped", file=sys.stderr)
            next_t += dt
            continue

        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        frames.append(
            {
                "observation.state": state,
                "observation.images.front": rgb,
            }
        )
        next_t += dt

    for i in range(len(frames) - 1):
        frames[i]["action"] = frames[i + 1]["observation.state"]
    if frames:
        frames[-1]["action"] = frames[-1]["observation.state"]

    return frames


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--can", default="can0")
    parser.add_argument("--camera", type=int, default=0)
    parser.add_argument("--repo-id", default="local/piper_drag_push_cube")
    parser.add_argument("--root", default="/home/33/piper_lerobot_drag/data/piper_drag_push_cube")
    parser.add_argument("--task", default="push the cube to the target")
    parser.add_argument("--num-episodes", type=int, default=3)
    parser.add_argument("--episode-seconds", type=float, default=10.0)
    parser.add_argument("--fps", type=int, default=30)
    parser.add_argument("--width", type=int, default=640)
    parser.add_argument("--height", type=int, default=480)
    args = parser.parse_args()

    root = Path(args.root).expanduser()
    root.parent.mkdir(parents=True, exist_ok=True)

    piper = build_piper(args.can)
    cap = open_camera(args.camera, args.width, args.height, args.fps)
    dataset = create_dataset(args.repo_id, root, args.fps, args.width, args.height)

    print("Recording Piper drag-teaching episodes.")
    print("For each episode: set scene, enter Piper teach mode, then press Enter here.")

    try:
        for episode_idx in range(args.num_episodes):
            input(f"Episode {episode_idx}: press Enter to start {args.episode_seconds:.1f}s recording...")
            frames = record_episode(piper, cap, args.episode_seconds, args.fps)
            if len(frames) < max(5, args.fps // 2):
                print(f"Episode {episode_idx} skipped, too few frames: {len(frames)}")
                continue

            for frame in frames:
                frame["task"] = args.task
                dataset.add_frame(frame)

            dataset.save_episode()
            print(f"Saved episode {episode_idx}: {len(frames)} frames")
            input("Exit Piper teach mode and reset the scene, then press Enter...")
    finally:
        cap.release()
        try:
            piper.DisconnectPort()
        except Exception:
            pass
        dataset.finalize()

    print(f"Dataset saved to: {root}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
