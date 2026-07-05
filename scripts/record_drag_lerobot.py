#!/usr/bin/env python3
"""
Piper drag-teaching data collection script.

Supports dual cameras:
  --camera-type / --camera        -> observation.images.front
  --camera2-type / --camera2      -> observation.images.top

Camera types:
  opencv      Standard UVC cameras (Dabai DC1, webcams)
  realsense   Intel RealSense D400 series (D455)

Auto-detects actual camera fps and uses it for the dataset, so video
duration always matches the recording time.
"""
import argparse
import math
import os
import select
import subprocess
import sys
import threading
import time
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
from lerobot.datasets.lerobot_dataset import LeRobotDataset
from piper_sdk import C_PiperInterface_V2, LogLevel


DEFAULT_PREVIEW_SCALE = 1.0
DEFAULT_PREVIEW_WINDOW_WIDTH = 1320
DEFAULT_PREVIEW_WINDOW_HEIGHT = 760


class RunTimer:
    def __init__(self, enabled: bool = False, clock=None):
        self.enabled = enabled
        self._clock = clock or time.monotonic
        self._start = self._clock()

    def elapsed(self) -> float:
        return self._clock() - self._start

    def format(self, message: str) -> str:
        if not self.enabled:
            return message
        return f"[T+{self.elapsed():.1f}s] {message}"

    def log(self, message: str) -> None:
        print(self.format(message))


# ---------------------------------------------------------------------------
# CAN / Piper helpers
# ---------------------------------------------------------------------------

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


# ---------------------------------------------------------------------------
# Camera abstraction
# ---------------------------------------------------------------------------

class CameraBase:
    def read(self) -> np.ndarray | None: ...
    def release(self): ...


class FFmpegCamera(CameraBase):
    """UVC camera via persistent ffmpeg process with rawvideo pipe.

    Uses a background thread + Queue for non-blocking async reads.
    """
    def __init__(self, index: int, width: int, height: int, label: str = ""):
        import threading, queue
        self.label = label or f"Camera {index}"
        self._index = index
        self._width = width
        self._height = height
        self._frame_bytes = width * height * 3
        self._queue: queue.Queue = queue.Queue(maxsize=4)
        self._running = False
        self._proc = None
        self._thread = None
        self._start()

    def _start(self):
        import threading, queue
        cmd = [
            "ffmpeg",
            "-hide_banner", "-loglevel", "error",
            "-f", "v4l2",
            "-input_format", "mjpeg",
            "-video_size", f"{self._width}x{self._height}",
            "-i", f"/dev/video{self._index}",
            "-f", "rawvideo",
            "-pix_fmt", "rgb24",
            "-",
        ]
        self._proc = subprocess.Popen(
            cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0,
        )
        self._running = True

        def _reader():
            import queue, os
            fd = self._proc.stdout.fileno()
            buf = b""
            while self._running and self._proc and self._proc.stdout:
                try:
                    # os.read may return partial data (non-blocking at kernel level)
                    chunk = os.read(fd, 65536)
                    if not chunk:
                        break
                    buf += chunk
                    # When we have a full frame, extract it
                    while len(buf) >= self._frame_bytes:
                        frame = np.frombuffer(
                            buf[:self._frame_bytes], dtype=np.uint8
                        ).reshape((self._height, self._width, 3))
                        buf = buf[self._frame_bytes:]
                        try:
                            self._queue.put_nowait(frame)
                        except queue.Full:
                            try:
                                self._queue.get_nowait()
                                self._queue.put_nowait(frame)
                            except queue.Empty:
                                pass
                except (OSError, ValueError):
                    break

        self._thread = threading.Thread(target=_reader, daemon=True)
        self._thread.start()

        # Wait for first frame (up to 10s)
        frame = None
        for _ in range(200):
            try:
                frame = self._queue.get(timeout=0.05)
                break
            except queue.Empty:
                continue
        if frame is None:
            self.release()
            raise RuntimeError(
                f"Camera index {self._index} opened via ffmpeg but returned no frame"
            )
        self._h, self._w = frame.shape[:2]
        print(f"  {self.label}: {self._w}x{self._h} OK (ffmpeg)")

    def read(self) -> np.ndarray | None:
        import queue
        try:
            return self._queue.get_nowait()
        except queue.Empty:
            return None

    def release(self):
        self._running = False
        if self._proc is not None:
            try:
                self._proc.kill()
                self._proc.wait(timeout=2)
            except Exception:
                pass
            self._proc = None


class OpenCVCamera(CameraBase):
    """Standard UVC camera via OpenCV V4L2 (works with many USB cameras)."""
    def __init__(self, index: int, width: int, height: int, label: str = ""):
        self.label = label or f"OpenCV camera {index}"
        self.cap = cv2.VideoCapture(index, cv2.CAP_V4L2)
        if not self.cap.isOpened():
            raise RuntimeError(f"Failed to open camera index {index}")
        codec = cv2.VideoWriter_fourcc("M", "J", "P", "G")
        self.cap.set(cv2.CAP_PROP_FOURCC, codec)
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
        ok, frame = self.cap.read()
        if not ok:
            self.cap.release()
            raise RuntimeError(f"Camera index {index} opened but returned no frame")
        self._h, self._w = frame.shape[:2]
        print(f"  {self.label}: {self._w}x{self._h} OK (OpenCV)")

    def read(self) -> np.ndarray | None:
        ok, bgr = self.cap.read()
        if not ok:
            return None
        return cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)

    def release(self):
        self.cap.release()


class RealSenseCamera(CameraBase):
    def __init__(self, width: int, height: int, label: str = ""):
        import pyrealsense2 as rs
        self.label = label or "RealSense D455"
        self._pipeline = rs.pipeline()
        config = rs.config()
        config.enable_stream(rs.stream.color, width, height, rs.format.bgr8, 30)
        self._profile = self._pipeline.start(config)

    def read(self) -> np.ndarray | None:
        try:
            frames = self._pipeline.wait_for_frames(timeout_ms=5000)
            color = frames.get_color_frame()
            if color is None:
                return None
            return cv2.cvtColor(np.asanyarray(color.get_data()), cv2.COLOR_BGR2RGB)
        except Exception:
            return None

    def release(self):
        try:
            self._pipeline.stop()
        except Exception:
            pass


def build_camera(camera_type: str, index: int, width: int, height: int, label: str = "") -> CameraBase:
    if camera_type == "realsense":
        return RealSenseCamera(width, height, label)
    elif camera_type == "ffmpeg":
        return FFmpegCamera(index, width, height, label)
    return OpenCVCamera(index, width, height, label)


def measure_fps(camera: CameraBase, duration: float = 1.5, label: str = "") -> float:
    """Measure actual camera fps by capturing for `duration` seconds."""
    frames = 0
    start = time.monotonic()
    while time.monotonic() - start < duration:
        rgb = camera.read()
        if rgb is not None:
            frames += 1
    elapsed = time.monotonic() - start
    fps = frames / elapsed
    print(f"  {label}: measured {fps:.1f} fps ({frames} frames in {elapsed:.1f}s)")
    return fps


# ---------------------------------------------------------------------------
# Preview UI
# ---------------------------------------------------------------------------

IMAGE_LABELS = {
    "observation.images.front": "正面摄像头 Front",
    "observation.images.top": "顶部摄像头 Top",
}

STATE_LABELS = {
    "waiting": "等待开始",
    "starting": "开始采集",
    "recording": "正在采集",
    "saving": "正在保存",
    "saved": "已保存",
    "skipped": "已跳过",
}


@lru_cache(maxsize=8)
def _load_ui_font(size: int):
    from PIL import ImageFont

    candidates = [
        "/mnt/c/Windows/Fonts/msyh.ttc",
        "/mnt/c/Windows/Fonts/simhei.ttf",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    for path in candidates:
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                continue
    return ImageFont.load_default()


def format_status_lines(
    state: str,
    episode_idx: int,
    num_episodes: int,
    frame_count: int,
    elapsed_s: float,
    target_s: float,
    fps: float,
    drop_count: int,
    root: Path | str | None = None,
) -> list[str]:
    """Build concise Chinese status lines for terminal and preview overlay."""
    state_text = STATE_LABELS.get(state, state)
    lines = [
        f"状态：{state_text} | 第 {episode_idx + 1}/{num_episodes} 条",
        f"进度：{elapsed_s:.1f}/{target_s:.1f}s | {frame_count} 帧 | {fps:.1f} fps | 丢帧 {drop_count}",
    ]
    if state == "waiting":
        lines.append("操作：整理场景并切到拖拽示教模式，按 Enter 开始；按 q/ESC 退出预览")
    elif state == "starting":
        lines.append("操作：已收到开始信号，正在进入采集循环")
    elif state == "recording":
        lines.append("操作：正在录制，请持续拖拽示教；按 Ctrl+C 可中断")
    elif state == "saving":
        lines.append("操作：正在编码并保存视频，请等待完成")
    elif state == "saved":
        lines.append("操作：本条已保存，复位场景后按下一次 Enter 进入下一条")
    elif state == "skipped":
        lines.append("操作：帧数太少未保存，检查摄像头后按下一次 Enter 重试下一条")
    if root is not None:
        lines.append(f"数据目录：{Path(root).expanduser()}")
    return lines


def _resize_rgb(rgb: np.ndarray, scale: float) -> np.ndarray:
    if scale <= 0:
        raise ValueError("--preview-scale must be positive")
    if scale == 1.0:
        return rgb.copy()
    height, width = rgb.shape[:2]
    target = (max(1, int(width * scale)), max(1, int(height * scale)))
    return cv2.resize(rgb, target, interpolation=cv2.INTER_AREA)


def compose_preview_frame(
    images: dict[str, np.ndarray],
    status_lines: list[str],
    scale: float = 0.75,
    expected_keys: list[str] | None = None,
) -> np.ndarray:
    """Compose RGB camera frames and Chinese status text into a BGR preview image."""
    from PIL import Image, ImageDraw

    panel_gap = 8
    title_h = 34
    status_h = max(84, 28 * len(status_lines) + 18)
    title_font = _load_ui_font(18)
    status_font = _load_ui_font(17)

    panels = []
    keys = expected_keys if expected_keys is not None else list(images.keys())
    fallback_shape = next((img.shape for img in images.values() if img is not None), (480, 640, 3))
    fallback_h, fallback_w = fallback_shape[:2]
    for key in keys:
        rgb = images.get(key)
        if rgb is None:
            resized = np.zeros((fallback_h, fallback_w, 3), dtype=np.uint8)
            image = Image.fromarray(_resize_rgb(resized, scale), "RGB")
        else:
            resized = _resize_rgb(rgb, scale)
            image = Image.fromarray(resized, "RGB")
        panel = Image.new("RGB", (image.width, image.height + title_h), (18, 21, 26))
        draw = ImageDraw.Draw(panel)
        draw.rectangle((0, 0, image.width, title_h), fill=(32, 38, 46))
        draw.text((10, 7), IMAGE_LABELS.get(key, key), fill=(236, 240, 244), font=title_font)
        panel.paste(image, (0, title_h))
        if rgb is None:
            draw.rectangle((0, title_h, image.width, image.height + title_h), outline=(92, 100, 112), width=2)
            draw.text((18, title_h + 18), "等待摄像头画面...", fill=(210, 216, 224), font=status_font)
        panels.append(panel)

    if not panels:
        panels.append(Image.new("RGB", (480, 300), (12, 14, 18)))

    content_w = sum(panel.width for panel in panels) + panel_gap * (len(panels) - 1)
    content_h = max(panel.height for panel in panels)
    total_h = content_h + status_h
    canvas = Image.new("RGB", (content_w, total_h), (12, 14, 18))

    x = 0
    for panel in panels:
        y = content_h - panel.height
        canvas.paste(panel, (x, y))
        x += panel.width + panel_gap

    draw = ImageDraw.Draw(canvas)
    draw.rectangle((0, content_h, content_w, total_h), fill=(245, 247, 250))
    for idx, line in enumerate(status_lines):
        draw.text((14, content_h + 12 + idx * 26), line, fill=(20, 27, 34), font=status_font)

    return cv2.cvtColor(np.asarray(canvas), cv2.COLOR_RGB2BGR)


class PreviewWindow:
    def __init__(self, enabled: bool, window_name: str, scale: float):
        self.enabled = enabled
        self.window_name = window_name
        self.scale = scale
        self._last_images: dict[str, np.ndarray] = {}
        self._expected_keys: list[str] | None = None
        if self.enabled:
            if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
                raise SystemExit(
                    "实时预览需要 WSLg/X11 图形显示，但当前没有 DISPLAY/WAYLAND_DISPLAY。"
                    "请在支持图形窗口的 WSL 终端中运行，或去掉 --preview 使用纯终端采集。"
                )
            if "QT_QPA_FONTDIR" not in os.environ:
                for font_dir in (
                    "/usr/share/fonts/truetype/dejavu",
                    "/mnt/c/Windows/Fonts",
                ):
                    if Path(font_dir).exists():
                        os.environ["QT_QPA_FONTDIR"] = font_dir
                        break
            try:
                cv2.namedWindow(self.window_name, cv2.WINDOW_NORMAL)
                cv2.resizeWindow(
                    self.window_name,
                    DEFAULT_PREVIEW_WINDOW_WIDTH,
                    DEFAULT_PREVIEW_WINDOW_HEIGHT,
                )
            except cv2.error as exc:
                raise SystemExit(
                    "OpenCV 图形窗口不可用，无法开启实时预览。"
                    "请安装带 GUI/highgui 支持的 OpenCV，或去掉 --preview 使用纯终端采集。"
                ) from exc

    def set_expected_keys(self, keys: list[str]) -> None:
        self._expected_keys = list(keys)

    def show(
        self,
        images: dict[str, np.ndarray],
        status_lines: list[str],
        expected_keys: list[str] | None = None,
    ) -> int:
        if not self.enabled:
            return -1
        if expected_keys is not None:
            self.set_expected_keys(expected_keys)
        for key, image in images.items():
            if image is not None:
                self._last_images[key] = image
        frame = compose_preview_frame(
            self._last_images,
            status_lines,
            self.scale,
            expected_keys=self._expected_keys,
        )
        cv2.imshow(self.window_name, frame)
        return cv2.waitKeyEx(1)

    def close(self):
        if self.enabled:
            cv2.destroyWindow(self.window_name)


START_KEY_CODES = {
    10,       # Line feed
    13,       # Return
    32,       # Space
    ord("s"),
    ord("S"),
    1048586,  # Qt keypad Enter in OpenCV highgui
    1048589,  # Qt Return in OpenCV highgui
}


def is_start_key(key: int) -> bool:
    if key < 0:
        return False
    return any(
        candidate in START_KEY_CODES
        for candidate in (key, key & 0xFFFF, key & 0xFF)
    )


def is_quit_key(key: int) -> bool:
    if key < 0:
        return False
    return any(
        candidate in {27, ord("q"), ord("Q")}
        for candidate in (key, key & 0xFFFF, key & 0xFF)
    )


class ConsoleCommandSignal:
    def __init__(self, reader=None, enabled: bool | None = None):
        self._reader = reader or sys.stdin.readline
        self._enabled = (reader is not None or sys.stdin.isatty()) if enabled is None else enabled
        self._event = threading.Event()
        self._started = False

    def start(self):
        if not self._enabled:
            return
        if self._started:
            return
        self._started = True
        thread = threading.Thread(target=self._read_once, daemon=True)
        thread.start()

    def _read_once(self):
        try:
            command = self._reader()
        except Exception:
            return
        if command == "" or command.strip().lower() in {"", "s", "start"}:
            self._event.set()

    def is_set(self) -> bool:
        return self._event.is_set()

    def wait(self, timeout: float | None = None) -> bool:
        return self._event.wait(timeout)


class ConsoleCommandMonitor:
    def __init__(self, reader=None, enabled: bool | None = None):
        self._reader = reader or sys.stdin.readline
        self._enabled = (reader is not None or sys.stdin.isatty()) if enabled is None else enabled
        self._condition = threading.Condition()
        self._count = 0
        self._started = False
        self._start_count = 0

    def start(self):
        if not self._enabled:
            return
        with self._condition:
            if self._started:
                return
            self._started = True
            self._start_count += 1
        thread = threading.Thread(target=self._read_loop, daemon=True)
        thread.start()

    def _read_loop(self):
        while True:
            try:
                command = self._reader()
            except Exception:
                return
            if command == "":
                return
            if command.strip().lower() in {"", "s", "start"}:
                with self._condition:
                    self._count += 1
                    self._condition.notify_all()

    def mark(self) -> int:
        with self._condition:
            return self._count

    def has_command_after(self, mark: int) -> bool:
        with self._condition:
            return self._count > mark

    def wait_after(self, mark: int, timeout: float | None = None) -> bool:
        deadline = None if timeout is None else time.monotonic() + timeout
        with self._condition:
            while self._count <= mark:
                if deadline is None:
                    self._condition.wait()
                    continue
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return False
                self._condition.wait(remaining)
            return True


class ConsoleCommandPoller:
    def __init__(self, reader=None, stream=None, select_fn=None, enabled: bool | None = None):
        self._stream = stream or sys.stdin
        self._reader = reader or self._stream.readline
        self._select = select_fn or select.select
        self._enabled = (
            hasattr(self._stream, "fileno") and self._stream.isatty()
            if enabled is None
            else enabled
        )

    def poll(self) -> bool:
        if not self._enabled:
            return False
        try:
            ready, _, _ = self._select([self._stream], [], [], 0)
        except (OSError, ValueError):
            return False
        if not ready:
            return False
        try:
            command = self._reader()
        except Exception:
            return False
        return command != "" and command.strip().lower() in {"", "s", "start"}


class CountdownStartSignal:
    def __init__(self, seconds: float | None):
        self.seconds = seconds
        self._event = threading.Event()
        self._started_at = time.monotonic()

    def is_set(self) -> bool:
        if self.seconds is None or self.seconds <= 0:
            return False
        if time.monotonic() - self._started_at >= self.seconds:
            self._event.set()
        return self._event.is_set()

    def wait(self, timeout: float | None = None) -> bool:
        deadline = None if timeout is None else time.monotonic() + timeout
        while not self.is_set():
            if deadline is not None and time.monotonic() >= deadline:
                return False
            time.sleep(0.005)
        return True


def _read_preview_images(
    cameras: list[CameraBase],
    camera_keys: list[str],
) -> dict[str, np.ndarray]:
    return read_preview_images_until_complete(cameras, camera_keys, timeout_s=0.0)


def read_preview_images_until_complete(
    cameras: list[CameraBase],
    camera_keys: list[str],
    timeout_s: float = 0.25,
    poll_s: float = 0.005,
) -> dict[str, np.ndarray]:
    images = {}
    deadline = time.monotonic() + max(0.0, timeout_s)
    while True:
        for cam, key in zip(cameras, camera_keys):
            if key in images:
                continue
            rgb = cam.read()
            if rgb is not None:
                images[key] = rgb
        if len(images) == len(camera_keys) or time.monotonic() >= deadline:
            break
        time.sleep(poll_s)
    return images


def refresh_preview_state(
    preview: PreviewWindow | None,
    fallback_images: dict[str, np.ndarray],
    state: str,
    episode_idx: int,
    num_episodes: int,
    frame_count: int,
    elapsed_s: float,
    target_s: float,
    fps: float,
    drop_count: int,
    root: Path | str | None,
    cameras: list[CameraBase] | None = None,
    camera_keys: list[str] | None = None,
    wait_for_all_cameras: bool = False,
) -> int:
    if preview is None or not preview.enabled:
        return -1
    images = dict(fallback_images)
    if cameras is not None and camera_keys is not None:
        live_images = read_preview_images_until_complete(
            cameras,
            camera_keys,
            timeout_s=0.25 if wait_for_all_cameras else 0.0,
        )
        images.update(live_images)
    return preview.show(
        images,
        format_status_lines(
            state,
            episode_idx,
            num_episodes,
            frame_count,
            elapsed_s,
            target_s,
            fps,
            drop_count,
            root,
        ),
        expected_keys=camera_keys,
    )


def wait_for_episode_start(
    preview: PreviewWindow,
    cameras: list[CameraBase],
    camera_keys: list[str],
    episode_idx: int,
    num_episodes: int,
    seconds: float,
    dataset_fps: int,
    root: Path,
    start_countdown: float | None = None,
    timer: RunTimer | None = None,
    console_monitor: ConsoleCommandMonitor | None = None,
) -> None:
    timer = timer or RunTimer(False)
    prompt = (
        f"\n[等待开始] 第 {episode_idx + 1}/{num_episodes} 条："
        "整理场景、切到拖拽示教模式，然后按 Enter 开始录制..."
    )
    if not preview.enabled:
        input(prompt)
        return

    timer.log(prompt)
    timer.log("提示：焦点在终端时按 Enter 或输入 s；焦点在预览窗口时按 Enter/Return、空格或 s。")
    if start_countdown is not None and start_countdown > 0:
        timer.log(f"提示：如果按键没有响应，将在 {start_countdown:.1f}s 后自动开始。")
    console_poller = ConsoleCommandPoller()
    countdown_signal = CountdownStartSignal(start_countdown)
    while True:
        elapsed_wait = time.monotonic() - countdown_signal._started_at
        countdown_left = (
            max(0.0, start_countdown - elapsed_wait)
            if start_countdown is not None and start_countdown > 0
            else None
        )
        status = format_status_lines(
            "waiting", episode_idx, num_episodes, 0, 0.0, seconds, dataset_fps, 0, root
        )
        if countdown_left is not None:
            status.append(f"自动开始倒计时：{countdown_left:.1f}s")
        key = preview.show(
            read_preview_images_until_complete(cameras, camera_keys, timeout_s=0.03),
            status,
            expected_keys=camera_keys,
        )
        if (
            is_start_key(key)
            or console_poller.poll()
            or countdown_signal.is_set()
        ):
            timer.log("收到开始信号，开始录制。")
            refresh_preview_state(
                preview,
                {},
                "starting",
                episode_idx,
                num_episodes,
                0,
                0.0,
                seconds,
                dataset_fps,
                0,
                root,
                cameras,
                camera_keys,
                wait_for_all_cameras=True,
            )
            return
        if is_quit_key(key):
            raise KeyboardInterrupt("Preview window requested stop")
        time.sleep(0.03)


# ---------------------------------------------------------------------------
# Dataset
# ---------------------------------------------------------------------------

def _make_image_feat(height: int, width: int):
    return {
        "dtype": "video",
        "shape": (height, width, 3),
        "names": ["height", "width", "channel"],
    }


def choose_available_dataset_target(repo_id: str, root):
    if not root.exists():
        return repo_id, root

    base_name = root.name
    for idx in range(1, 1000):
        suffix = f"_{idx:02d}"
        candidate_root = root.with_name(f"{base_name}{suffix}")
        if not candidate_root.exists():
            return f"{repo_id}{suffix}", candidate_root
    raise RuntimeError(f"Could not find an available dataset directory near {root}")


def resolve_dataset_root(repo_id: str, root_arg: str, save_dir_arg: str | None = None) -> Path:
    if save_dir_arg:
        dataset_name = repo_id.rstrip("/").rsplit("/", 1)[-1] or Path(root_arg).expanduser().name
        return Path(save_dir_arg).expanduser() / dataset_name
    return Path(root_arg).expanduser()


def create_dataset(
    repo_id: str,
    root: Path,
    fps: int,
    width: int,
    height: int,
    dual: bool,
    vcodec: str = "h264",
):
    features = {
        "observation.state": {
            "dtype": "float32",
            "shape": (7,),
            "names": [
                "joint_1_rad", "joint_2_rad", "joint_3_rad",
                "joint_4_rad", "joint_5_rad", "joint_6_rad", "gripper_m",
            ],
        },
        "action": {
            "dtype": "float32",
            "shape": (7,),
            "names": [
                "joint_1_rad", "joint_2_rad", "joint_3_rad",
                "joint_4_rad", "joint_5_rad", "joint_6_rad", "gripper_m",
            ],
        },
        "observation.images.front": _make_image_feat(height, width),
    }
    if dual:
        features["observation.images.top"] = _make_image_feat(height, width)

    return LeRobotDataset.create(
        repo_id=repo_id,
        root=root,
        fps=fps,
        robot_type="piper",
        use_videos=True,
        features=features,
        vcodec=vcodec,
    )


def save_episode_with_progress(
    dataset,
    episode_idx: int,
    preview: PreviewWindow | None,
    preview_images: dict[str, np.ndarray],
    root: Path,
    frame_count: int,
    fps: float,
    vcodec: str,
    num_episodes: int = 1,
    heartbeat_s: float = 2.0,
    timer: RunTimer | None = None,
    cameras: list[CameraBase] | None = None,
    camera_keys: list[str] | None = None,
) -> None:
    result: dict[str, BaseException | None] = {"error": None}
    timer = timer or RunTimer(False)

    def _save():
        old_av_level = None
        progress_was_disabled = None
        try:
            try:
                import av

                old_av_level = av.logging.get_level()
                av.logging.set_level(av.logging.ERROR)
                av.logging.set_libav_level(av.logging.ERROR)
            except Exception:
                pass
            try:
                import datasets

                progress_was_disabled = datasets.are_progress_bars_disabled()
                datasets.disable_progress_bar()
            except Exception:
                pass
            dataset.save_episode(parallel_encoding=False)
        except BaseException as exc:
            result["error"] = exc
        finally:
            if progress_was_disabled is False:
                try:
                    import datasets

                    datasets.enable_progress_bar()
                except Exception:
                    pass
            if old_av_level is not None:
                try:
                    import av

                    av.logging.set_level(old_av_level)
                    av.logging.set_libav_level(old_av_level)
                except Exception:
                    pass

    timer.log(f"保存第 {episode_idx + 1}/{num_episodes} 条...")
    worker = threading.Thread(target=_save, daemon=True)
    worker.start()
    started = time.monotonic()
    last_report = started

    while worker.is_alive():
        now = time.monotonic()
        if now - last_report >= heartbeat_s:
            elapsed = now - started
            timer.log(f"保存中 {elapsed:.1f}s")
            last_report = now
        if preview is not None and preview.enabled:
            elapsed = now - started
            refresh_preview_state(
                preview,
                preview_images,
                "saving",
                episode_idx,
                num_episodes,
                frame_count,
                elapsed,
                0.0,
                fps,
                0,
                root,
                cameras,
                camera_keys,
            )
        time.sleep(0.05)

    worker.join()
    if result["error"] is not None:
        raise result["error"]


# ---------------------------------------------------------------------------
# Episode recording
# ---------------------------------------------------------------------------

def record_episode(
    piper,
    cameras: list[CameraBase],
    camera_keys: list[str],
    seconds: float,
    preview: PreviewWindow | None = None,
    episode_idx: int = 0,
    num_episodes: int = 1,
    root: Path | None = None,
    timer: RunTimer | None = None,
) -> tuple[list[dict], float]:
    """Record at camera's natural rate (no forced dt). Returns all frames."""
    frames: list[dict] = []
    start = time.monotonic()
    drop_count = 0

    while True:
        now = time.monotonic()
        if now - start >= seconds:
            break

        state = read_state(piper)

        images = {}
        ok = True
        for cam, key in zip(cameras, camera_keys):
            rgb = cam.read()
            if rgb is None:
                ok = False
                break
            images[key] = rgb

        if not ok:
            drop_count += 1
            if drop_count <= 5:
                print("Warning: camera frame dropped", file=sys.stderr)
            time.sleep(0.001)
            continue

        frame = {"observation.state": state}
        frame.update(images)
        frames.append(frame)

        if preview is not None and preview.enabled:
            elapsed = now - start
            fps = len(frames) / max(elapsed, 1e-6)
            status = format_status_lines(
                "recording",
                episode_idx,
                num_episodes,
                len(frames),
                elapsed,
                seconds,
                fps,
                drop_count,
                root,
            )
            key = preview.show(images, status, expected_keys=camera_keys)
            if is_quit_key(key):
                raise KeyboardInterrupt("Preview window requested stop")

    if drop_count > 5:
        print(f"Warning: {drop_count} frames dropped total", file=sys.stderr)

    # action = next frame's state (lag=1), last frame uses its own state
    for i in range(len(frames) - 1):
        frames[i]["action"] = frames[i + 1]["observation.state"]
    if frames:
        frames[-1]["action"] = frames[-1]["observation.state"]

    actual_fps = len(frames) / seconds
    (timer or RunTimer(False)).log(
        f"Captured {len(frames)} frames in {seconds:.1f}s = {actual_fps:.1f} actual fps"
    )
    return frames, actual_fps


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> int:
    parser = argparse.ArgumentParser(
        description="Piper drag-teaching data collection (LeRobot format)"
    )

    # Piper / CAN
    parser.add_argument("--can", default="can0", help="CAN interface name")

    # Camera 1 (front)
    parser.add_argument(
        "--camera-type", default="opencv", choices=["opencv", "realsense", "ffmpeg"],
        help="Camera 1 backend (front)",
    )
    parser.add_argument(
        "--camera", type=int, default=0,
        help="Camera 1 index (only for opencv)",
    )

    # Camera 2 (top, optional)
    parser.add_argument(
        "--camera2-type", default=None, choices=["opencv", "realsense", "ffmpeg", ""],
        help="Camera 2 backend (top). Omit to use single camera.",
    )
    parser.add_argument(
        "--camera2", type=int, default=0,
        help="Camera 2 index (only for opencv)",
    )

    # Dataset
    parser.add_argument("--repo-id", default="local/piper_drag_push_cube")
    parser.add_argument(
        "--root",
        default="/home/33/piper_lerobot_drag/data/piper_drag_push_cube",
    )
    parser.add_argument(
        "--save-dir",
        default=None,
        help="保存数据集的父目录；指定后实际目录为 save-dir/repo-id 最后一段",
    )
    parser.add_argument("--task", default="push the cube to the target")

    # Recording
    parser.add_argument("--num-episodes", type=int, default=3)
    parser.add_argument("--episode-seconds", type=float, default=10.0)
    parser.add_argument("--width", type=int, default=640)
    parser.add_argument("--height", type=int, default=480)
    parser.add_argument(
        "--vcodec",
        default="h264",
        choices=["h264", "hevc", "libsvtav1", "auto"],
        help="视频编码器；h264 保存最快，libsvtav1 体积小但很慢",
    )
    parser.add_argument("--preview", action="store_true", help="开启实时双摄预览窗口")
    parser.add_argument("--preview-scale", type=float, default=DEFAULT_PREVIEW_SCALE, help="预览画面缩放比例")
    parser.add_argument("--preview-window-name", default="Piper 拖拽示教采集预览")
    parser.add_argument(
        "--start-countdown",
        type=float,
        default=None,
        help="预览等待阶段按键不可靠时，N 秒后自动开始录制",
    )
    parser.add_argument("--time-log", action="store_true", help="在日志中打印全流程相对秒数")
    args = parser.parse_args()
    timer = RunTimer(args.time_log)

    dual = bool(args.camera2_type)
    root = resolve_dataset_root(args.repo_id, args.root, args.save_dir)
    root.parent.mkdir(parents=True, exist_ok=True)
    repo_id, root = choose_available_dataset_target(args.repo_id, root)
    if repo_id != args.repo_id:
        print("Dataset root already exists; using a new target instead.")
        print(f"  repo-id: {repo_id}")
        print(f"  root: {root}")
    preview = PreviewWindow(args.preview, args.preview_window_name, args.preview_scale)
    console_monitor = ConsoleCommandMonitor()

    # ----- Piper -----
    timer.log("Connecting to Piper arm...")
    piper = build_piper(args.can)

    # ----- Cameras -----
    cameras: list[CameraBase] = []
    camera_keys: list[str] = []

    timer.log(f"Opening camera front: type={args.camera_type}, index={args.camera})...")
    cam1 = build_camera(args.camera_type, args.camera, args.width, args.height, "Camera front")
    cameras.append(cam1)
    camera_keys.append("observation.images.front")

    if dual:
        timer.log(f"Opening camera top: type={args.camera2_type}, index={args.camera2})...")
        cam2 = build_camera(args.camera2_type, args.camera2, args.width, args.height, "Camera top")
        cameras.append(cam2)
        camera_keys.append("observation.images.top")

    preview.set_expected_keys(camera_keys)

    # ----- Measure actual fps -----
    timer.log("Measuring camera fps (1.5s warmup)...")
    fps_values = [measure_fps(cam, label=cam.label) for cam in cameras]
    actual_fps = max(1, int(round(min(fps_values))))  # LeRobot stores fps as int
    timer.log(f"Using dataset fps = {actual_fps} (rounded min across cameras)")

    # ----- Dataset -----
    timer.log("Creating LeRobot dataset...")
    dataset = create_dataset(repo_id, root, actual_fps, args.width, args.height, dual, args.vcodec)

    timer.log(f"Recording {args.num_episodes} episodes ({args.episode_seconds}s each).")
    timer.log("Continuous mode: reset the scene first, then press Enter once to record the next episode.")

    try:
        for episode_idx in range(args.num_episodes):
            wait_for_episode_start(
                preview,
                cameras,
                camera_keys,
                episode_idx,
                args.num_episodes,
                args.episode_seconds,
                actual_fps,
                root,
                args.start_countdown,
                timer,
                console_monitor,
            )
            frames, ep_fps = record_episode(
                piper,
                cameras,
                camera_keys,
                args.episode_seconds,
                preview,
                episode_idx,
                args.num_episodes,
                root,
                timer,
            )
            if len(frames) < max(5, int(actual_fps * 0.3)):
                print(f"Episode {episode_idx} skipped, too few frames: {len(frames)}")
                if preview.enabled:
                    refresh_preview_state(
                        preview,
                        {},
                        "skipped",
                        episode_idx,
                        args.num_episodes,
                        len(frames),
                        args.episode_seconds,
                        args.episode_seconds,
                        ep_fps,
                        0,
                        root,
                        cameras,
                        camera_keys,
                        wait_for_all_cameras=True,
                    )
                continue

            for frame in frames:
                frame["task"] = args.task
                dataset.add_frame(frame)

            preview_images = {
                key: frames[-1][key]
                for key in camera_keys
                if frames and key in frames[-1]
            }
            save_episode_with_progress(
                dataset=dataset,
                episode_idx=episode_idx,
                preview=preview,
                preview_images=preview_images,
                root=root,
                frame_count=len(frames),
                fps=ep_fps,
                vcodec=args.vcodec,
                num_episodes=args.num_episodes,
                timer=timer,
                cameras=cameras,
                camera_keys=camera_keys,
            )
            timer.log(f"Saved episode {episode_idx}: {len(frames)} frames @ {ep_fps:.1f} fps")
            if preview.enabled:
                refresh_preview_state(
                    preview,
                    preview_images,
                    "saved",
                    episode_idx,
                    args.num_episodes,
                    len(frames),
                    args.episode_seconds,
                    args.episode_seconds,
                    ep_fps,
                    0,
                    root,
                    cameras,
                    camera_keys,
                    wait_for_all_cameras=True,
                )
    finally:
        for cam in cameras:
            cam.release()
        try:
            piper.DisconnectPort()
        except Exception:
            pass
        preview.close()
        dataset.finalize()

    print(f"\nDataset saved to: {root}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
