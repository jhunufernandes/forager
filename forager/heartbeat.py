# Copyright (c) 2026 Jhunu Fernandes. All rights reserved.
"""Heartbeat: repeats a :class:`~forager.Forager` pipeline on a fixed schedule."""

import datetime
import logging
import pathlib
import threading
import time
import typing

if typing.TYPE_CHECKING:
    from forager import Forager

_LOGGER = logging.getLogger(__name__)


class Heartbeat:
    """Runs a :class:`~forager.Forager` pipeline on a fixed interval.

    The loop lives in a daemon thread, so it works in plain scripts and
    inside event-loop applications alike. Each cycle calls
    :meth:`forager.Forager.run` once; a failing cycle never kills the
    loop — the error is recorded in :attr:`status` and the next cycle
    starts on schedule.
    """

    def __init__(
        self,
        pipeline: Forager,
        input_dir: pathlib.Path,
        output_dir: pathlib.Path,
        *,
        interval_seconds: float = 300.0,
    ) -> None:
        """Store the pipeline and the schedule; :meth:`start` runs the loop.

        Args:
            pipeline: The :class:`forager.Forager` pipeline to repeat.
            input_dir: Folder handed to ``pipeline.run`` on every cycle.
            output_dir: Folder handed to ``pipeline.run`` on every cycle.
            interval_seconds: Pause between the *start* of consecutive
                cycles; a slow cycle shortens the pause instead of
                delaying the schedule (fixed grid).

        Raises:
            ValueError: When *interval_seconds* is not positive.
        """
        if interval_seconds <= 0:
            message = f"interval_seconds must be positive, got {interval_seconds}"
            raise ValueError(message)
        self._pipeline = pipeline
        self._input_dir = pathlib.Path(input_dir)
        self._output_dir = pathlib.Path(output_dir)
        self._interval_seconds = float(interval_seconds)
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self.status: dict[str, str | int | float | None] = {
            "last_run_at": None,
            "last_duration_seconds": None,
            "runs": 0,
            "last_error": None,
        }

    @property
    def running(self) -> bool:
        """Whether the background loop thread is alive."""
        return self._thread is not None and self._thread.is_alive()

    def run_once(self) -> None:
        """Perform a single cycle: one full ``pipeline.run``.

        Safe to call manually (tests, one-off runs); the background loop
        calls the same method. Failures are caught and recorded.
        """
        started = time.monotonic()
        status = self.status
        status["last_error"] = None
        try:
            self._pipeline.run(self._input_dir, self._output_dir)
        except Exception as exception:
            _LOGGER.exception("Heartbeat cycle failed")
            status["last_error"] = str(exception)
        status["runs"] = typing.cast("int", status["runs"]) + 1
        status["last_duration_seconds"] = round(time.monotonic() - started, 3)
        status["last_run_at"] = datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds")

    def start(self) -> None:
        """Start the background loop (no-op when already running)."""
        if self.running:
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._loop, name="forager-heartbeat", daemon=True)
        self._thread.start()

    def stop(self, *, timeout: float | None = None) -> None:
        """Signal the loop to stop and wait for the thread to finish.

        A cycle already in progress finishes before the thread exits.

        Args:
            timeout: Maximum seconds to wait for the current cycle;
                ``None`` waits indefinitely.
        """
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout)

    def _loop(self) -> None:
        """Repeat :meth:`run_once` on a fixed grid until stopped."""
        while not self._stop_event.is_set():
            started = time.monotonic()
            self.run_once()
            remaining = self._interval_seconds - (time.monotonic() - started)
            self._stop_event.wait(max(remaining, 0.0))
