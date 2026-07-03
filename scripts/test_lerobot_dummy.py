#!/usr/bin/env python3
from pathlib import Path

import numpy as np
from lerobot.datasets.lerobot_dataset import LeRobotDataset


def main() -> int:
    root = Path("/home/33/piper_lerobot_drag/data/dummy_lerobot")
    if root.exists():
        import shutil

        shutil.rmtree(root)

    dataset = LeRobotDataset.create(
        repo_id="local/piper_dummy",
        root=root,
        fps=10,
        robot_type="piper",
        use_videos=True,
        features={
            "observation.state": {
                "dtype": "float32",
                "shape": (7,),
                "names": ["j1", "j2", "j3", "j4", "j5", "j6", "gripper"],
            },
            "action": {
                "dtype": "float32",
                "shape": (7,),
                "names": ["j1", "j2", "j3", "j4", "j5", "j6", "gripper"],
            },
            "observation.images.front": {
                "dtype": "video",
                "shape": (120, 160, 3),
                "names": ["height", "width", "channel"],
            },
        },
    )

    for i in range(12):
        state = np.full((7,), i / 10.0, dtype=np.float32)
        image = np.zeros((120, 160, 3), dtype=np.uint8)
        image[:, :, 0] = i * 20
        image[:, :, 1] = np.arange(160, dtype=np.uint8)[None, :]
        image[:, :, 2] = np.arange(120, dtype=np.uint8)[:, None]
        dataset.add_frame(
            {
                "observation.state": state,
                "action": state,
                "observation.images.front": image,
                "task": "dummy piper dataset test",
            }
        )

    dataset.save_episode()
    dataset.finalize()

    loaded = LeRobotDataset(repo_id="local/piper_dummy", root=root)
    print("dummy dataset length:", len(loaded))
    print("dummy dataset root:", root)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
