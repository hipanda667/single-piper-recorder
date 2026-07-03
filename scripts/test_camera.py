#!/usr/bin/env python3
import argparse
import time
from pathlib import Path

import cv2


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--camera", type=int, default=0)
    parser.add_argument("--width", type=int, default=640)
    parser.add_argument("--height", type=int, default=480)
    parser.add_argument("--fps", type=int, default=30)
    parser.add_argument("--seconds", type=float, default=5.0)
    parser.add_argument("--out", default="../data/camera_test.jpg")
    args = parser.parse_args()

    cap = cv2.VideoCapture(args.camera)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, args.width)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, args.height)
    cap.set(cv2.CAP_PROP_FPS, args.fps)

    if not cap.isOpened():
        raise SystemExit(f"Failed to open camera index {args.camera}")

    out = Path(args.out).expanduser().resolve()
    out.parent.mkdir(parents=True, exist_ok=True)

    count = 0
    last_frame = None
    start = time.monotonic()
    while time.monotonic() - start < args.seconds:
        ok, frame = cap.read()
        if not ok:
            print("camera frame dropped")
            continue
        last_frame = frame
        count += 1

    cap.release()
    elapsed = max(time.monotonic() - start, 1e-6)

    if last_frame is None:
        raise SystemExit("No camera frames captured.")

    cv2.imwrite(str(out), last_frame)
    print(f"Captured {count} frames in {elapsed:.2f}s, measured fps={count / elapsed:.2f}")
    print(f"Saved sample frame: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
