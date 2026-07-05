import json
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd
import cv2

from single_piper_recorder.dataset_tools import format_summary, summarize_dataset
from single_piper_recorder.visualize_episode import visualize


def make_demo_dataset(root: Path):
    (root / "meta").mkdir(parents=True)
    (root / "data" / "chunk-000").mkdir(parents=True)
    (root / "videos" / "observation.images.front" / "chunk-000").mkdir(parents=True)
    (root / "videos" / "observation.images.top" / "chunk-000").mkdir(parents=True)

    info = {
        "total_episodes": 1,
        "total_frames": 4,
        "fps": 20,
        "features": {
            "observation.state": {"dtype": "float32", "shape": [7]},
            "action": {"dtype": "float32", "shape": [7]},
            "observation.images.front": {"dtype": "video", "shape": [480, 640, 3]},
            "observation.images.top": {"dtype": "video", "shape": [480, 640, 3]},
            "timestamp": {"dtype": "float32", "shape": [1]},
            "frame_index": {"dtype": "int64", "shape": [1]},
            "episode_index": {"dtype": "int64", "shape": [1]},
            "index": {"dtype": "int64", "shape": [1]},
            "task_index": {"dtype": "int64", "shape": [1]},
        },
    }
    (root / "meta" / "info.json").write_text(json.dumps(info), encoding="utf-8")
    for video_key in ("observation.images.front", "observation.images.top"):
        path = root / "videos" / video_key / "chunk-000" / "file-000.mp4"
        writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 20, (64, 48))
        for idx in range(4):
            frame = np.full((48, 64, 3), 40 + idx * 30, dtype=np.uint8)
            writer.write(frame)
        writer.release()

    states = [np.asarray([i * 0.01, 0, 0, 0, 0, 0, 0.02], dtype=np.float32) for i in range(4)]
    actions = states[1:] + [states[-1]]
    df = pd.DataFrame(
        {
            "observation.state": states,
            "action": actions,
            "timestamp": [0.0, 0.05, 0.10, 0.15],
            "frame_index": [0, 1, 2, 3],
            "episode_index": [0, 0, 0, 0],
            "index": [0, 1, 2, 3],
            "task_index": [0, 0, 0, 0],
        }
    )
    df.to_parquet(root / "data" / "chunk-000" / "file-000.parquet")


class DatasetValidationTests(unittest.TestCase):
    def test_summarize_dataset_reports_core_quality_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "demo_task"
            make_demo_dataset(root)

            summary = summarize_dataset(root)
            output = format_summary(summary)

        self.assertEqual(summary.episodes, 1)
        self.assertEqual(summary.state_dim, 7)
        self.assertEqual(summary.action_dim, 7)
        self.assertEqual(summary.action_definition, "next_qpos")
        self.assertTrue(summary.schema_passed)
        self.assertIn("Dataset: demo_task", output)
        self.assertIn("LeRobot schema check: passed", output)

    def test_visualize_episode_can_save_png_without_showing_window(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "demo_task"
            output = Path(tmp) / "episode.png"
            make_demo_dataset(root)

            result = visualize(root, episode=0, output=output, show=False)

            self.assertEqual(result, output)
            self.assertTrue(output.exists())
            self.assertGreater(output.stat().st_size, 0)


if __name__ == "__main__":
    unittest.main()
