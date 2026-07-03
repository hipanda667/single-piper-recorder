#!/usr/bin/env python3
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
        if not ok: continue
        last_frame = frame; count += 1
    cap.release()
    elapsed = max(time.monotonic() - start, 1e-6)
    if last_frame is None: raise SystemExit("No camera frames captured.")
    cv2.imwrite(str(out), last_frame)
    print(f"OpenCV camera {index}: {count} frames, {count/elapsed:.1f} fps, saved {out}")

def test_realsense(width, height, fps, seconds, out):
    import pyrealsense2 as rs
    p = rs.pipeline(); cfg = rs.config()
    cfg.enable_stream(rs.stream.color, width, height, rs.format.bgr8, fps)
    p.start(cfg)
    for _ in range(10): p.wait_for_frames(timeout_ms=5000)
    count = 0; last = None; start = time.monotonic()
    while time.monotonic() - start < seconds:
        frames = p.wait_for_frames(timeout_ms=5000)
        color = frames.get_color_frame()
        if color is None: continue
        last = np.asanyarray(color.get_data()); count += 1
    p.stop()
    elapsed = max(time.monotonic() - start, 1e-6)
    if last is None: raise SystemExit("No frames")
    cv2.imwrite(str(out), last)
    print(f"RealSense D455: {count} frames, {count/elapsed:.1f} fps, saved {out}")

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--camera-type", default="opencv", choices=["opencv","realsense"])
    p.add_argument("--camera", type=int, default=0)
    p.add_argument("--width", type=int, default=640)
    p.add_argument("--height", type=int, default=480)
    p.add_argument("--fps", type=int, default=30)
    p.add_argument("--seconds", type=float, default=5.0)
    p.add_argument("--out", default="../data/camera_test.jpg")
    args = p.parse_args()
    out = Path(args.out).expanduser().resolve(); out.parent.mkdir(parents=True, exist_ok=True)
    if args.camera_type == "realsense":
        test_realsense(args.width, args.height, args.fps, args.seconds, out)
    else:
        test_opencv(args.camera, args.width, args.height, args.fps, args.seconds, out)
    return 0

if __name__ == "__main__": raise SystemExit(main())
