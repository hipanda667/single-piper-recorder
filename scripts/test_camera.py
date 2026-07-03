#!/usr/bin/env python3
"""Test camera - supports OpenCV (UVC) and RealSense backends."""
import argparse
import time
from pathlib import Path
import cv2
import numpy as np


def test_opencv(index, width, height, fps, seconds, out):
    cap = cv2.VideoCapture(index, cv2.CAP_V4L2)
    if not cap.isOpened():
        raise SystemExit(f"Failed to open camera index {index}")
    codec = cv2.VideoWriter_fourcc("M", "J", "P", "G")
    cap.set(cv2.CAP_PROP_FOURCC, codec)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
    cap.set(cv2.CAP_PROP_FPS, fps)
    count = 0
    last_frame = None
    start = time.monotonic()
    while time.monotonic() - start < seconds:
        ok, frame = cap.read()
        if not ok:
            continue
        last_frame = frame
        count += 1
    cap.release()
    elapsed = max(time.monotonic() - start, 1e-6)
    if last_frame is None:
        raise SystemExit("No camera frames captured.")
    cv2.imwrite(str(out), last_frame)
    print(f"OpenCV camera {index}: {count} frames in {elapsed:.2f}s, {count/elapsed:.1f} fps")
    print(f"Saved: {out}")


def test_realsense(width, height, fps, seconds, out):
    import pyrealsense2 as rs
    pipeline = rs.pipeline()
    config = rs.config()
    config.enable_stream(rs.stream.color, width, height, rs.format.bgr8, fps)
    pipeline.start(config)
    for _ in range(10):
        pipeline.wait_for_frames(timeout_ms=5000)
    count = 0
    last_frame = None
    start = time.monotonic()
    while time.monotonic() - start < seconds:
        frames = pipeline.wait_for_frames(timeout_ms=5000)
        color = frames.get_color_frame()
        if color is None:
            continue
        last_frame = np.asanyarray(color.get_data())
        count += 1
    pipeline.stop()
    elapsed = max(time.monotonic() - start, 1e-6)
    if last_frame is None:
        raise SystemExit("No camera frames captured.")
    cv2.imwrite(str(out), last_frame)
    print(f"RealSense D455: {count} frames in {elapsed:.2f}s, {count/elapsed:.1f} fps")
    print(f"Saved: {out}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--camera-type", default="opencv", choices=["opencv", "realsense"])
    parser.add_argument("--camera", type=int, default=0)
    parser.add_argument("--width", type=int, default=640)
    parser.add_argument("--height", type=int, default=480)
    parser.add_argument("--fps", type=int, default=30)
    parser.add_argument("--seconds", type=float, default=5.0)
    parser.add_argument("--out", default="../data/camera_test.jpg")
    args = parser.parse_args()

    out = Path(args.out).expanduser().resolve()
    out.parent.mkdir(parents=True, exist_ok=True)

    if args.camera_type == "realsense":
        test_realsense(args.width, args.height, args.fps, args.seconds, out)
    else:
        test_opencv(args.camera, args.width, args.height, args.fps, args.seconds, out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
