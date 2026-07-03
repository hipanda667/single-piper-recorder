#!/usr/bin/env python3
import argparse
import math
import subprocess
import sys
import time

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
            "Attach the USB-to-CAN device to WSL and start CAN first."
        )


def read_state(piper, gripper_unit: str) -> list[float]:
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

    gripper_mm = gripper_msg.grippers_angle * 1e-3
    gripper_value = gripper_mm / 1000.0 if gripper_unit == "m" else gripper_mm
    return joints_rad + [gripper_value]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--can", default="can0")
    parser.add_argument("--hz", type=float, default=20.0)
    parser.add_argument("--seconds", type=float, default=30.0)
    parser.add_argument("--gripper-unit", choices=["mm", "m"], default="m")
    args = parser.parse_args()

    require_can(args.can)

    piper = C_PiperInterface_V2(
        can_name=args.can,
        judge_flag=False,
        can_auto_init=True,
        dh_is_offset=1,
        start_sdk_joint_limit=False,
        start_sdk_gripper_limit=False,
        logger_level=LogLevel.WARNING,
    )
    piper.ConnectPort()
    time.sleep(0.3)

    dt = 1.0 / args.hz
    end = time.monotonic() + args.seconds
    print("Reading Piper state as [j1..j6 radians, gripper]. Move the arm gently.")
    print("Press Ctrl+C to stop.")

    try:
        while time.monotonic() < end:
            state = read_state(piper, args.gripper_unit)
            print(" ".join(f"{x: .6f}" for x in state))
            time.sleep(dt)
    except KeyboardInterrupt:
        pass
    finally:
        try:
            piper.DisconnectPort()
        except Exception:
            pass

    return 0


if __name__ == "__main__":
    sys.exit(main())
