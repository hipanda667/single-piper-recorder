from __future__ import annotations

import argparse
import importlib.util
import os
import shutil
import subprocess
import sys


REQUIRED_MODULES = [
    "cv2",
    "numpy",
    "pandas",
    "pyarrow",
    "lerobot",
    "piper_sdk",
    "av",
    "PIL",
]

OPTIONAL_MODULES = [
    ("pyrealsense2", "RealSense camera backend"),
]

SYSTEM_COMMANDS = [
    ("ffmpeg", "FFmpeg camera backend and video probing"),
    ("ip", "CAN interface inspection"),
    ("v4l2-ctl", "USB camera enumeration"),
]


def _ok(label: str, detail: str = "") -> str:
    return f"[OK] {label}{': ' + detail if detail else ''}"


def _warn(label: str, detail: str = "") -> str:
    return f"[WARN] {label}{': ' + detail if detail else ''}"


def _fail(label: str, detail: str = "") -> str:
    return f"[FAIL] {label}{': ' + detail if detail else ''}"


def _module_available(name: str) -> bool:
    return importlib.util.find_spec(name) is not None


def _can_exists(can_name: str) -> bool:
    result = subprocess.run(
        ["ip", "link", "show", can_name],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    return result.returncode == 0


def _opencv_gui_detail() -> tuple[bool, str]:
    try:
        import cv2

        line = next(
            (line.strip() for line in cv2.getBuildInformation().splitlines() if "GUI:" in line),
            "GUI: unknown",
        )
        return "NONE" not in line.upper(), line
    except Exception as exc:
        return False, str(exc)


def run_self_check(can_name: str = "can0", require_preview: bool = False) -> tuple[int, list[str]]:
    lines: list[str] = []
    errors = 0

    lines.append(f"Python: {sys.version.split()[0]}")

    for module in REQUIRED_MODULES:
        if _module_available(module):
            lines.append(_ok(f"python module {module}"))
        else:
            errors += 1
            lines.append(_fail(f"python module {module}", "install requirements.txt"))

    for module, purpose in OPTIONAL_MODULES:
        if _module_available(module):
            lines.append(_ok(f"optional module {module}", purpose))
        else:
            lines.append(_warn(f"optional module {module}", purpose))

    for command, purpose in SYSTEM_COMMANDS:
        path = shutil.which(command)
        if path:
            lines.append(_ok(f"system command {command}", path))
        else:
            if command == "v4l2-ctl":
                lines.append(_warn(f"system command {command}", f"needed for {purpose}"))
            else:
                errors += 1
                lines.append(_fail(f"system command {command}", f"needed for {purpose}"))

    if shutil.which("ip"):
        if _can_exists(can_name):
            lines.append(_ok(f"CAN interface {can_name}"))
        else:
            lines.append(_warn(f"CAN interface {can_name}", "run scripts/start_can.sh or attach USB-CAN to WSL"))

    has_display = bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))
    if has_display:
        lines.append(_ok("graphical display", os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY", "")))
    else:
        msg = "preview window requires WSLg/X11; recording without --preview can still run"
        if require_preview:
            errors += 1
            lines.append(_fail("graphical display", msg))
        else:
            lines.append(_warn("graphical display", msg))

    gui_ok, gui_detail = _opencv_gui_detail()
    if gui_ok:
        lines.append(_ok("OpenCV GUI", gui_detail))
    else:
        if require_preview:
            errors += 1
            lines.append(_fail("OpenCV GUI", gui_detail))
        else:
            lines.append(_warn("OpenCV GUI", gui_detail))

    return errors, lines


def main() -> int:
    parser = argparse.ArgumentParser(description="Check Piper recorder runtime environment.")
    parser.add_argument("--can", default="can0")
    parser.add_argument("--require-preview", action="store_true")
    args = parser.parse_args()

    errors, lines = run_self_check(args.can, args.require_preview)
    print("\n".join(lines))
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())

