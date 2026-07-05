from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd


STATE_KEY = "observation.state"
ACTION_KEY = "action"


@dataclass
class DatasetSummary:
    root: Path
    name: str
    episodes: int
    total_frames: int
    fps_target: float
    fps_actual_mean: float
    dropped_frames: int
    state_dim: int
    action_dim: int
    image_shapes: dict[str, tuple[int, int]]
    max_alignment_delay_ms: float
    action_definition: str
    joint_range_passed: bool
    gripper_range_passed: bool
    schema_passed: bool
    problems: list[str]


def load_info(root: Path) -> dict:
    info_path = root / "meta" / "info.json"
    if not info_path.exists():
        raise FileNotFoundError(f"Missing LeRobot metadata: {info_path}")
    return json.loads(info_path.read_text(encoding="utf-8"))


def load_frames(root: Path) -> pd.DataFrame:
    files = sorted((root / "data").glob("chunk-*/file-*.parquet"))
    if not files:
        raise FileNotFoundError(f"Missing parquet frame files under {root / 'data'}")
    return pd.concat((pd.read_parquet(path) for path in files), ignore_index=True)


def image_features(info: dict) -> dict[str, dict]:
    return {
        key: value
        for key, value in info.get("features", {}).items()
        if isinstance(value, dict) and value.get("dtype") == "video"
    }


def video_path_for_key(root: Path, key: str, chunk: int = 0, file_index: int = 0) -> Path:
    return root / "videos" / key / f"chunk-{chunk:03d}" / f"file-{file_index:03d}.mp4"


def _vector_dim(series: pd.Series) -> int:
    if series.empty:
        return 0
    first = series.iloc[0]
    try:
        return len(first)
    except TypeError:
        return 1


def _stack_vectors(series: pd.Series) -> np.ndarray:
    if series.empty:
        return np.empty((0, 0), dtype=np.float32)
    return np.asarray(series.tolist(), dtype=np.float32)


def _actual_fps_by_episode(df: pd.DataFrame) -> list[float]:
    values = []
    if "episode_index" not in df or "timestamp" not in df:
        return values
    for _, group in df.groupby("episode_index", sort=True):
        if len(group) < 2:
            continue
        duration = float(group["timestamp"].iloc[-1] - group["timestamp"].iloc[0])
        if duration > 0:
            values.append((len(group) - 1) / duration)
    return values


def _dropped_frames(df: pd.DataFrame, fps: float) -> int:
    if fps <= 0 or "timestamp" not in df or "episode_index" not in df:
        return 0
    expected_dt = 1.0 / fps
    dropped = 0
    for _, group in df.groupby("episode_index", sort=True):
        ts = group["timestamp"].to_numpy(dtype=float)
        if len(ts) < 2:
            continue
        gaps = np.diff(ts)
        dropped += int(np.maximum(0, np.round(gaps / expected_dt) - 1).sum())
    return dropped


def _max_alignment_delay_ms(df: pd.DataFrame, fps: float) -> float:
    if fps <= 0 or "timestamp" not in df or "frame_index" not in df:
        return float("nan")
    expected = df["frame_index"].to_numpy(dtype=float) / fps
    actual = df["timestamp"].to_numpy(dtype=float)
    if len(actual) == 0:
        return float("nan")
    return float(np.max(np.abs(actual - expected)) * 1000.0)


def _action_definition(df: pd.DataFrame) -> str:
    if STATE_KEY not in df or ACTION_KEY not in df or "episode_index" not in df:
        return "unknown"
    for _, group in df.groupby("episode_index", sort=True):
        if len(group) < 2:
            continue
        states = _stack_vectors(group[STATE_KEY])
        actions = _stack_vectors(group[ACTION_KEY])
        if states.shape != actions.shape or len(states) < 2:
            continue
        next_err = np.nanmean(np.abs(actions[:-1] - states[1:]))
        same_err = np.nanmean(np.abs(actions - states))
        return "next_qpos" if next_err <= same_err else "current_qpos"
    return "unknown"


def summarize_dataset(root: str | Path) -> DatasetSummary:
    root = Path(root).expanduser()
    info = load_info(root)
    df = load_frames(root)
    problems: list[str] = []
    features = info.get("features", {})

    episodes = int(info.get("total_episodes", df["episode_index"].nunique() if "episode_index" in df else 0))
    fps_target = float(info.get("fps", 0) or 0)
    actual_fps_values = _actual_fps_by_episode(df)
    fps_actual_mean = float(np.mean(actual_fps_values)) if actual_fps_values else 0.0

    state_dim = _vector_dim(df[STATE_KEY]) if STATE_KEY in df else 0
    action_dim = _vector_dim(df[ACTION_KEY]) if ACTION_KEY in df else 0
    if state_dim != 7:
        problems.append(f"State dim expected 7, got {state_dim}")
    if action_dim != 7:
        problems.append(f"Action dim expected 7, got {action_dim}")

    images = {}
    for key, feat in image_features(info).items():
        shape = feat.get("shape") or []
        if len(shape) >= 2:
            images[key] = (int(shape[1]), int(shape[0]))
        video_path = video_path_for_key(root, key)
        if not video_path.exists():
            problems.append(f"Missing video file for {key}: {video_path}")

    schema_passed = True
    for key in (STATE_KEY, ACTION_KEY, "timestamp", "frame_index", "episode_index", "index", "task_index"):
        if key not in features or key not in df.columns:
            schema_passed = False
            problems.append(f"Missing schema/data key: {key}")
    if not images:
        schema_passed = False
        problems.append("No video image features found")

    states = _stack_vectors(df[STATE_KEY]) if STATE_KEY in df else np.empty((0, 0), dtype=np.float32)
    finite_states = bool(states.size == 0 or np.isfinite(states).all())
    joint_range_passed = bool(finite_states and (states.shape[1] < 6 or np.all(np.abs(states[:, :6]) <= 2 * np.pi + 1e-3)))
    gripper_range_passed = bool(finite_states and (states.shape[1] < 7 or np.all((states[:, 6] >= -0.05) & (states[:, 6] <= 0.20))))

    return DatasetSummary(
        root=root,
        name=root.name,
        episodes=episodes,
        total_frames=int(len(df)),
        fps_target=fps_target,
        fps_actual_mean=fps_actual_mean,
        dropped_frames=_dropped_frames(df, fps_target),
        state_dim=state_dim,
        action_dim=action_dim,
        image_shapes=images,
        max_alignment_delay_ms=_max_alignment_delay_ms(df, fps_target),
        action_definition=_action_definition(df),
        joint_range_passed=joint_range_passed,
        gripper_range_passed=gripper_range_passed,
        schema_passed=schema_passed,
        problems=problems,
    )


def format_summary(summary: DatasetSummary) -> str:
    lines = [
        f"Dataset: {summary.name}",
        f"Episodes: {summary.episodes}",
        f"FPS target: {summary.fps_target:g}",
        f"FPS actual mean: {summary.fps_actual_mean:.2f}",
        f"Dropped frames: {summary.dropped_frames}",
        f"State dim: {summary.state_dim}",
        f"Action dim: {summary.action_dim}",
        "Image keys:",
    ]
    for key, (width, height) in summary.image_shapes.items():
        lines.append(f"  {key}: {width}x{height}")
    delay = "nan" if np.isnan(summary.max_alignment_delay_ms) else f"{summary.max_alignment_delay_ms:.0f} ms"
    lines.extend(
        [
            "Timestamp alignment:",
            f"  max camera-state delay: {delay}",
            f"Action definition: {summary.action_definition}",
            f"Joint range check: {'passed' if summary.joint_range_passed else 'failed'}",
            f"Gripper range check: {'passed' if summary.gripper_range_passed else 'failed'}",
            f"LeRobot schema check: {'passed' if summary.schema_passed else 'failed'}",
        ]
    )
    if summary.problems:
        lines.append("Problems:")
        lines.extend(f"  - {problem}" for problem in summary.problems)
    return "\n".join(lines)

