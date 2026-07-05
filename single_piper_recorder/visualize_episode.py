from __future__ import annotations

import argparse
from pathlib import Path

import cv2
import numpy as np

from .dataset_tools import ACTION_KEY, STATE_KEY, image_features, load_frames, load_info, video_path_for_key


def _stack(series) -> np.ndarray:
    return np.asarray(series.tolist(), dtype=np.float32)


def _text(image: np.ndarray, text: str, xy: tuple[int, int], scale: float = 0.55):
    cv2.putText(image, text, xy, cv2.FONT_HERSHEY_SIMPLEX, scale, (35, 42, 50), 2, cv2.LINE_AA)


def _sample_video_strip(path: Path, samples: int = 5, target_h: int = 150) -> np.ndarray | None:
    if not path.exists():
        return None
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        return None
    frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    if frame_count <= 0:
        cap.release()
        return None
    frames = []
    for idx in np.linspace(0, max(0, frame_count - 1), samples).astype(int):
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(idx))
        ok, bgr = cap.read()
        if ok:
            scale = target_h / bgr.shape[0]
            target_w = max(1, int(bgr.shape[1] * scale))
            frames.append(cv2.resize(bgr, (target_w, target_h), interpolation=cv2.INTER_AREA))
    cap.release()
    if not frames:
        return None
    return np.concatenate(frames, axis=1)


def _blank_panel(width: int, height: int, title: str) -> np.ndarray:
    panel = np.full((height, width, 3), 245, dtype=np.uint8)
    _text(panel, title, (18, 28), 0.65)
    return panel


def _plot_panel(
    x: np.ndarray,
    ys: list[np.ndarray],
    labels: list[str],
    title: str,
    width: int = 1200,
    height: int = 240,
) -> np.ndarray:
    panel = _blank_panel(width, height, title)
    if len(x) == 0 or not ys:
        _text(panel, "no data", (width // 2 - 40, height // 2), 0.7)
        return panel

    left, right, top, bottom = 70, width - 20, 48, height - 38
    cv2.rectangle(panel, (left, top), (right, bottom), (210, 216, 224), 1)
    x_min, x_max = float(np.min(x)), float(np.max(x))
    if x_max <= x_min:
        x_max = x_min + 1.0
    y_values = np.concatenate([np.asarray(y, dtype=float) for y in ys if len(y)])
    y_min, y_max = float(np.min(y_values)), float(np.max(y_values))
    if y_max <= y_min:
        y_max = y_min + 1.0
    pad = (y_max - y_min) * 0.08
    y_min -= pad
    y_max += pad

    colors = [(30, 90, 210), (20, 150, 90), (200, 90, 40), (150, 80, 180), (80, 130, 160), (120, 120, 40)]
    for idx, y in enumerate(ys):
        y = np.asarray(y, dtype=float)
        n = min(len(x), len(y))
        if n < 2:
            continue
        px = left + ((x[:n] - x_min) / (x_max - x_min) * (right - left)).astype(int)
        py = bottom - ((y[:n] - y_min) / (y_max - y_min) * (bottom - top)).astype(int)
        pts = np.stack([px, py], axis=1).astype(np.int32)
        cv2.polylines(panel, [pts], False, colors[idx % len(colors)], 2, cv2.LINE_AA)
        _text(panel, labels[idx], (left + 10 + (idx % 3) * 180, height - 10 - (idx // 3) * 20), 0.45)
    _text(panel, f"{x_min:.2f}s", (left, height - 12), 0.4)
    _text(panel, f"{x_max:.2f}s", (right - 60, height - 12), 0.4)
    return panel


def visualize(dataset: str | Path, episode: int = 0, output: str | Path | None = None, show: bool = True) -> Path | None:
    root = Path(dataset).expanduser()
    info = load_info(root)
    df = load_frames(root)
    episode_df = df[df["episode_index"] == episode].copy()
    if episode_df.empty:
        raise ValueError(f"Episode {episode} not found in {root}")

    t = episode_df["timestamp"].to_numpy(dtype=float)
    states = _stack(episode_df[STATE_KEY])
    actions = _stack(episode_df[ACTION_KEY])
    width = 1200

    strips = []
    for key in image_features(info):
        strip = _sample_video_strip(video_path_for_key(root, key))
        if strip is None:
            strip = _blank_panel(width // 2, 150, f"{key}: no readable video")
        else:
            label_bar = np.full((28, strip.shape[1], 3), 245, dtype=np.uint8)
            _text(label_bar, key, (10, 20), 0.5)
            strip = np.vstack([label_bar, strip])
        strips.append(strip)
    if strips:
        image_panel = np.concatenate(
            [cv2.resize(strip, (width, max(1, int(strip.shape[0] * width / strip.shape[1])))) for strip in strips],
            axis=0,
        )
    else:
        image_panel = _blank_panel(width, 180, "No image video keys")

    joint_ys = [states[:, idx] for idx in range(min(6, states.shape[1]))]
    joint_labels = [f"joint_{idx + 1}" for idx in range(len(joint_ys))]
    joint_panel = _plot_panel(t, joint_ys, joint_labels, "Joint curves", width=width)

    gripper_ys, gripper_labels = [], []
    if states.shape[1] >= 7:
        gripper_ys.append(states[:, 6])
        gripper_labels.append("state gripper")
    if actions.shape[1] >= 7:
        gripper_ys.append(actions[:, 6])
        gripper_labels.append("action gripper")
    gripper_panel = _plot_panel(t, gripper_ys, gripper_labels, "Gripper curve", width=width, height=200)

    align_ys, align_labels, align_t = [], [], t
    if len(states) > 1 and states.shape == actions.shape:
        align_t = t[:-1]
        align_ys.append(np.mean(np.abs(actions[:-1] - states[1:]), axis=1))
        align_labels.append("|action_t - state_t+1|")
        align_ys.append(np.mean(np.abs(actions - states), axis=1))
        align_labels.append("|action_t - state_t|")
    align_panel = _plot_panel(align_t, align_ys, align_labels, "Action/state alignment", width=width, height=220)

    title = _blank_panel(width, 52, f"{root.name} | episode {episode}")
    canvas = np.vstack([title, image_panel, joint_panel, gripper_panel, align_panel])

    output_path = Path(output).expanduser() if output else None
    if output_path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(output_path), canvas)
    if show:
        cv2.imshow("Piper episode visualization", canvas)
        cv2.waitKey(0)
        cv2.destroyWindow("Piper episode visualization")
    return output_path


def main() -> int:
    parser = argparse.ArgumentParser(description="Visualize one Piper LeRobot episode.")
    parser.add_argument("dataset", help="Dataset root, e.g. ./data/demo_task")
    parser.add_argument("--episode", type=int, default=0)
    parser.add_argument("--output", default=None, help="Optional PNG output path")
    parser.add_argument("--no-show", action="store_true", help="Save only; do not open window")
    args = parser.parse_args()

    output = visualize(args.dataset, args.episode, args.output, show=not args.no_show)
    if output:
        print(f"Saved visualization to: {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

