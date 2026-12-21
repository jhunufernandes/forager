# Copyright (c) 2026 Jhunu Fernandes. All rights reserved.
"""Tests for public API introspection."""

import inspect
import unittest

import forager


class PublicApiTests(unittest.TestCase):
    """Public annotations must be resolvable by Python 3.14 introspection."""

    def test_signatures_are_runtime_resolvable(self) -> None:
        """Signatures do not raise NameError when annotations are evaluated."""
        callables = (
            forager.Forager,
            forager.Forager.run,
            forager.Llm,
        )
        for callable_object in callables:
            with self.subTest(callable=callable_object.__qualname__):
                self.assertIsNotNone(inspect.signature(callable_object))

    def test_heartbeat_api_moved_to_cronos(self) -> None:
        """Scheduling no longer belongs to forager's public API."""
        self.assertNotIn("Heartbeat", forager.__all__)
        self.assertNotIn("HeartbeatScheduler", forager.__all__)
        self.assertFalse(hasattr(forager, "Heartbeat"))
        self.assertFalse(hasattr(forager, "HeartbeatScheduler"))


if __name__ == "__main__":
    unittest.main()
