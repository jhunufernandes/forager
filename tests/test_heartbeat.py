# Copyright (c) 2026 Jhunu Fernandes. All rights reserved.
"""Tests for forager.heartbeat: the scheduled pipeline loop."""

import pathlib
import tempfile
import threading
import time
import unittest
from unittest import mock

import forager


def touch(folder: pathlib.Path, name: str) -> pathlib.Path:
    """Create an empty file in *folder* and return its path."""
    path = folder / name
    path.touch()
    return path


MIN_CYCLES = 2  # cycles awaited in the repeat test
GRID_CYCLES = 3  # cycles awaited in the fixed-grid test


class HeartbeatTests(unittest.TestCase):
    """Tests for :class:`forager.Heartbeat`."""

    def setUp(self) -> None:
        """Create a fresh temporary input folder and pipeline counters."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.input_dir = pathlib.Path(tmp.name) / "input"
        self.output_dir = pathlib.Path(tmp.name) / "output"
        self.input_dir.mkdir()
        self.calls: list[pathlib.Path] = []

        def llm(source: pathlib.Path) -> str | None:
            self.calls.append(source)
            return "ok"

        self.pipeline = forager.Forager(
            file_filter=lambda _source: True,
            llm=llm,
            result_filter=bool,
            action=lambda _source, _response, _output_dir: None,
        )

    def make_heartbeat(self, interval_seconds: float = 300.0) -> forager.Heartbeat:
        """Build a heartbeat with the test pipeline and *interval_seconds*."""
        return forager.Heartbeat(
            self.pipeline,
            self.input_dir,
            self.output_dir,
            interval_seconds=interval_seconds,
        )

    def test_init_rejects_non_positive_interval(self) -> None:
        """A non-positive interval is refused."""
        with self.assertRaises(ValueError):
            self.make_heartbeat(interval_seconds=0.0)

    def test_run_once_processes_files(self) -> None:
        """A manual cycle runs the pipeline over the input folder."""
        touch(self.input_dir, "a.txt")
        hb = self.make_heartbeat()
        hb.run_once()
        self.assertEqual(self.calls, [self.input_dir / "a.txt"])
        self.assertEqual(hb.status["runs"], 1)
        self.assertIsNone(hb.status["last_error"])
        self.assertIsNotNone(hb.status["last_run_at"])
        self.assertIsInstance(hb.status["last_duration_seconds"], float)

    def test_run_once_survives_pipeline_failure(self) -> None:
        """A failing cycle is recorded in status without raising."""
        hb = self.make_heartbeat()
        with mock.patch.object(self.pipeline, "run", side_effect=FileNotFoundError("gone")):
            hb.run_once()
        self.assertEqual(hb.status["runs"], 1)
        self.assertIn("gone", hb.status["last_error"])

    def test_start_repeats_and_stop_joins(self) -> None:
        """The loop repeats on schedule and stop() terminates cleanly."""
        touch(self.input_dir, "a.txt")
        hb = self.make_heartbeat(interval_seconds=0.05)
        hb.start()
        try:
            deadline = time.monotonic() + 5.0
            while hb.status["runs"] < MIN_CYCLES and time.monotonic() < deadline:
                time.sleep(0.01)
            self.assertGreaterEqual(hb.status["runs"], MIN_CYCLES)
        finally:
            hb.stop(timeout=5.0)
        self.assertFalse(hb.running)

    def test_start_is_idempotent(self) -> None:
        """Calling start twice keeps a single loop thread."""
        hb = self.make_heartbeat(interval_seconds=3600.0)
        with mock.patch("forager.heartbeat.threading.Thread", wraps=threading.Thread) as factory:
            hb.start()
            hb.start()
            self.assertEqual(factory.call_count, 1)
        hb.stop(timeout=5.0)

    def test_stop_before_start_is_safe(self) -> None:
        """Stopping without a running thread does not raise."""
        hb = self.make_heartbeat()
        hb.stop()

    def test_slow_cycle_does_not_drift_schedule(self) -> None:
        """A slow cycle shortens the pause instead of postponing the grid."""
        touch(self.input_dir, "a.txt")
        interval = 0.2
        hb = self.make_heartbeat(interval_seconds=interval)
        original_run_once = hb.run_once
        cycle_started_at: list[float] = []

        def timed_run_once() -> None:
            cycle_started_at.append(time.monotonic())
            original_run_once()
            time.sleep(0.1)  # longer than half the interval

        with mock.patch.object(hb, "run_once", timed_run_once):
            started = time.monotonic()
            hb.start()
            try:
                deadline = started + 5.0
                while len(cycle_started_at) < GRID_CYCLES and time.monotonic() < deadline:
                    time.sleep(0.01)
            finally:
                hb.stop(timeout=5.0)

        self.assertEqual(len(cycle_started_at), GRID_CYCLES)
        # Fixed grid: cycles start ~interval apart, so 3 cycles take ~2*interval.
        # With drift (sleeping the full interval after a slow run) it would
        # take ~3*(interval + 0.1).
        self.assertLess(time.monotonic() - started, 3 * interval)


if __name__ == "__main__":
    unittest.main()
