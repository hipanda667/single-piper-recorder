from __future__ import annotations

import argparse

from .dataset_tools import format_summary, summarize_dataset


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate a Piper LeRobot dataset.")
    parser.add_argument("dataset", help="Dataset root, e.g. ./data/demo_task")
    args = parser.parse_args()

    summary = summarize_dataset(args.dataset)
    print(format_summary(summary))
    return 0 if summary.schema_passed and summary.joint_range_passed and summary.gripper_range_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())

