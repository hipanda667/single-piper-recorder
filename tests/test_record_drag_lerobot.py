import time
import unittest
from queue import Queue
from pathlib import Path
from unittest import mock

import numpy as np

from scripts import record_drag_lerobot as record


class DatasetTargetTests(unittest.TestCase):
    def test_save_dir_uses_repo_id_leaf_as_dataset_root(self):
        root = record.resolve_dataset_root(
            repo_id="local/piper_drag_20260703_120000_123",
            root_arg="/tmp/ignored_root",
            save_dir_arg="/data/piper_runs",
        )

        self.assertEqual(root, Path("/data/piper_runs/piper_drag_20260703_120000_123"))

    def test_existing_root_gets_unique_repo_and_root_suffix(self):
        class ExistingPath:
            def __init__(self, value):
                self.value = value

            def exists(self):
                return self.value in {"/data/run", "/data/run_01"}

            def with_name(self, name):
                return ExistingPath(f"/data/{name}")

            @property
            def name(self):
                return self.value.rsplit("/", 1)[-1]

            def __str__(self):
                return self.value

        repo_id, root = record.choose_available_dataset_target(
            "local/piper_drag_run",
            ExistingPath("/data/run"),
        )

        self.assertEqual(repo_id, "local/piper_drag_run_02")
        self.assertEqual(str(root), "/data/run_02")

    def test_create_dataset_passes_requested_video_codec(self):
        with mock.patch.object(record.LeRobotDataset, "create", return_value="dataset") as create:
            dataset = record.create_dataset(
                "local/test",
                Path("/tmp/test"),
                fps=24,
                width=640,
                height=480,
                dual=True,
                vcodec="h264",
            )

        self.assertEqual(dataset, "dataset")
        self.assertEqual(create.call_args.kwargs["vcodec"], "h264")

    def test_save_episode_uses_serial_encoding(self):
        dataset = mock.Mock()

        record.save_episode_with_progress(
            dataset=dataset,
            episode_idx=0,
            preview=None,
            preview_images={},
            root=Path("/tmp/run"),
            frame_count=12,
            fps=24.0,
            vcodec="h264",
            heartbeat_s=0.001,
        )

        dataset.save_episode.assert_called_once_with(parallel_encoding=False)

    def test_save_episode_refreshes_preview_from_live_cameras(self):
        class Preview:
            enabled = True

            def __init__(self):
                self.calls = []

            def show(self, images, status_lines, expected_keys=None):
                self.calls.append(images)
                return -1

        class Camera:
            def __init__(self, frame):
                self.frame = frame

            def read(self):
                return self.frame

        dataset = mock.Mock()
        dataset.save_episode.side_effect = lambda parallel_encoding=False: time.sleep(0.03)
        preview = Preview()
        fallback = np.full((2, 3, 3), 1, dtype=np.uint8)
        live = np.full((2, 3, 3), 9, dtype=np.uint8)

        record.save_episode_with_progress(
            dataset=dataset,
            episode_idx=0,
            preview=preview,
            preview_images={"front": fallback},
            root=Path("/tmp/run"),
            frame_count=12,
            fps=24.0,
            vcodec="h264",
            heartbeat_s=0.001,
            cameras=[Camera(live)],
            camera_keys=["front"],
        )

        self.assertTrue(preview.calls)
        self.assertTrue(any(call["front"] is live for call in preview.calls))


class RunTimerTests(unittest.TestCase):
    def test_run_timer_prefixes_messages_when_enabled(self):
        timer = record.RunTimer(enabled=True, clock=lambda: 12.5)
        timer._start = 10.0

        self.assertEqual(timer.format("开始采集"), "[T+2.5s] 开始采集")

    def test_run_timer_leaves_messages_plain_when_disabled(self):
        timer = record.RunTimer(enabled=False, clock=lambda: 12.5)
        timer._start = 10.0

        self.assertEqual(timer.format("开始采集"), "开始采集")


class ConsoleEnterSignalTests(unittest.TestCase):
    def test_console_command_signal_sets_event_when_reader_returns_start_command(self):
        signal = record.ConsoleCommandSignal(reader=lambda: "s\n")

        signal.start()

        self.assertTrue(signal.wait(timeout=1.0))

    def test_console_command_monitor_reuses_one_reader_across_episodes(self):
        commands = Queue()
        monitor = record.ConsoleCommandMonitor(reader=commands.get, enabled=True)

        monitor.start()
        monitor.start()
        mark_1 = monitor.mark()
        commands.put("s\n")
        self.assertTrue(monitor.wait_after(mark_1, timeout=1.0))

        mark_2 = monitor.mark()
        commands.put("\n")
        self.assertTrue(monitor.wait_after(mark_2, timeout=1.0))

        self.assertEqual(monitor._start_count, 1)

    def test_console_command_poller_reads_ready_stdin_command(self):
        poller = record.ConsoleCommandPoller(
            reader=lambda: "\n",
            select_fn=lambda readers, _w, _x, timeout: (readers, [], []),
            enabled=True,
        )

        self.assertTrue(poller.poll())

    def test_console_command_poller_ignores_when_not_ready(self):
        poller = record.ConsoleCommandPoller(
            reader=lambda: "\n",
            select_fn=lambda _r, _w, _x, _timeout: ([], [], []),
            enabled=True,
        )

        self.assertFalse(poller.poll())

    def test_console_command_poller_does_not_treat_eof_as_start(self):
        poller = record.ConsoleCommandPoller(
            reader=lambda: "",
            select_fn=lambda readers, _w, _x, timeout: (readers, [], []),
            enabled=True,
        )

        self.assertFalse(poller.poll())

    def test_start_key_accepts_common_preview_keys(self):
        for key in (10, 13, 32, ord("s"), ord("S"), 1048586, 1048589):
            self.assertTrue(record.is_start_key(key), key)

    def test_start_key_accepts_enter_with_high_modifier_bits(self):
        for key in (0x210000D, 0x210000A, 0x2000020, 0x2100073):
            self.assertTrue(record.is_start_key(key), key)

    def test_countdown_signal_starts_after_deadline(self):
        signal = record.CountdownStartSignal(seconds=0.01)

        self.assertFalse(signal.is_set())
        self.assertTrue(signal.wait(timeout=1.0))


class PreviewUiTests(unittest.TestCase):
    def test_read_preview_images_waits_until_each_camera_has_a_frame(self):
        class FlakyCamera:
            def __init__(self, frames):
                self.frames = list(frames)

            def read(self):
                return self.frames.pop(0) if self.frames else None

        front = np.full((2, 3, 3), 11, dtype=np.uint8)
        top = np.full((2, 3, 3), 22, dtype=np.uint8)

        images = record.read_preview_images_until_complete(
            [FlakyCamera([None, front]), FlakyCamera([None, None, top])],
            ["front", "top"],
            timeout_s=0.2,
            poll_s=0.001,
        )

        self.assertIs(images["front"], front)
        self.assertIs(images["top"], top)

    def test_preview_state_can_refresh_from_live_cameras(self):
        class Preview:
            enabled = True

            def __init__(self):
                self.calls = []

            def show(self, images, status_lines, expected_keys=None):
                self.calls.append((images, status_lines))
                return -1

        class Camera:
            def __init__(self, frame):
                self.frame = frame

            def read(self):
                return self.frame

        preview = Preview()
        front = np.full((2, 3, 3), 11, dtype=np.uint8)
        top = np.full((2, 3, 3), 22, dtype=np.uint8)

        key = record.refresh_preview_state(
            preview=preview,
            fallback_images={},
            state="saving",
            episode_idx=0,
            num_episodes=2,
            frame_count=24,
            elapsed_s=1.5,
            target_s=10.0,
            fps=24.0,
            drop_count=0,
            root=Path("/tmp/run"),
            cameras=[Camera(front), Camera(top)],
            camera_keys=["front", "top"],
        )

        self.assertEqual(key, -1)
        self.assertEqual(len(preview.calls), 1)
        self.assertIs(preview.calls[0][0]["front"], front)
        self.assertIs(preview.calls[0][0]["top"], top)
        self.assertIn(record.STATE_LABELS["saving"], "\n".join(preview.calls[0][1]))

    def test_status_lines_describe_waiting_episode_in_chinese(self):
        lines = record.format_status_lines(
            state="waiting",
            episode_idx=1,
            num_episodes=3,
            frame_count=0,
            elapsed_s=0.0,
            target_s=10.0,
            fps=30.0,
            drop_count=0,
            root=Path("/tmp/piper_drag_run"),
        )

        joined = "\n".join(lines)
        self.assertIn("状态：等待开始", joined)
        self.assertIn("第 2/3 条", joined)
        self.assertIn("按 Enter", joined)
        self.assertIn("/tmp/piper_drag_run", joined)

    def test_compose_preview_frame_stacks_two_rgb_images_with_status_area(self):
        front = np.full((12, 16, 3), [255, 0, 0], dtype=np.uint8)
        top = np.full((12, 16, 3), [0, 255, 0], dtype=np.uint8)

        preview = record.compose_preview_frame(
            {
                "observation.images.front": front,
                "observation.images.top": top,
            },
            ["状态：正在采集", "第 1/2 条 | 8 帧"],
            scale=1.0,
        )

        self.assertEqual(preview.dtype, np.uint8)
        self.assertEqual(preview.shape[2], 3)
        self.assertGreater(preview.shape[0], front.shape[0])
        self.assertGreaterEqual(preview.shape[1], front.shape[1] + top.shape[1])
        self.assertFalse(np.shares_memory(preview, front))

    def test_compose_preview_frame_keeps_dual_camera_panels_when_one_frame_missing(self):
        front = np.full((12, 16, 3), [255, 0, 0], dtype=np.uint8)

        preview = record.compose_preview_frame(
            {"observation.images.front": front},
            ["waiting"],
            scale=1.0,
            expected_keys=["observation.images.front", "observation.images.top"],
        )

        expected_min_width = front.shape[1] * 2
        self.assertEqual(preview.dtype, np.uint8)
        self.assertGreaterEqual(preview.shape[1], expected_min_width)

    def test_preview_window_requires_graphical_display(self):
        with mock.patch.dict("os.environ", {}, clear=True):
            with self.assertRaises(SystemExit) as cm:
                record.PreviewWindow(True, "preview", 1.0)

        self.assertIn("实时预览需要", str(cm.exception))

    def test_preview_window_reports_headless_opencv(self):
        with mock.patch.dict("os.environ", {"DISPLAY": ":0"}, clear=True):
            with mock.patch.object(record.cv2, "namedWindow", side_effect=record.cv2.error("headless")):
                with self.assertRaises(SystemExit) as cm:
                    record.PreviewWindow(True, "preview", 1.0)

        self.assertIn("OpenCV 图形窗口不可用", str(cm.exception))


    def test_preview_window_starts_with_larger_default_size(self):
        with mock.patch.dict("os.environ", {"DISPLAY": ":0"}, clear=True):
            with mock.patch.object(record.cv2, "namedWindow") as named_window:
                with mock.patch.object(record.cv2, "resizeWindow") as resize_window:
                    record.PreviewWindow(True, "preview", 1.0)

        named_window.assert_called_once()
        resize_window.assert_called_once_with(
            "preview",
            record.DEFAULT_PREVIEW_WINDOW_WIDTH,
            record.DEFAULT_PREVIEW_WINDOW_HEIGHT,
        )


if __name__ == "__main__":
    unittest.main()
