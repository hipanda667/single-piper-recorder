#!/usr/bin/env python3
import argparse
from pathlib import Path

from lerobot.datasets.lerobot_dataset import LeRobotDataset


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo-id", default="local/piper_drag_push_cube")
    parser.add_argument("--root", default="/home/33/piper_lerobot_drag/data/piper_drag_push_cube")
    args = parser.parse_args()

    dataset = LeRobotDataset(repo_id=args.repo_id, root=Path(args.root).expanduser())
    print(dataset)
    print("length:", len(dataset))
    sample = dataset[0]
    for key in sorted(sample.keys()):
        value = sample[key]
        shape = getattr(value, "shape", None)
        print(key, shape if shape is not None else type(value))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
