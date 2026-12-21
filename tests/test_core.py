# Copyright (c) 2026 Jhunu Fernandes. All rights reserved.
"""Tests for the generic filter/process/filter/action pipeline."""

import pathlib
import tempfile
import typing
import unittest

import forager

if typing.TYPE_CHECKING:
    import collections.abc


def touch(folder: pathlib.Path, name: str) -> pathlib.Path:
    """Create an empty file in *folder* and return its path."""
    path = folder / name
    path.touch()
    return path


class RunTests(unittest.TestCase):
    """Tests for :meth:`forager.Forager.run`."""

    def setUp(self) -> None:
        """Create a fresh temporary input folder and output path."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.input_dir = pathlib.Path(tmp.name) / "input"
        self.output_dir = pathlib.Path(tmp.name) / "output"
        self.input_dir.mkdir()

    def make_pipeline(
        self,
        *,
        file_filter: collections.abc.Callable[[pathlib.Path], bool] | None = None,
        process: collections.abc.Callable[[pathlib.Path], object] | None = None,
        result_filter: collections.abc.Callable[[object], bool] | None = None,
        action: (
            collections.abc.Callable[[pathlib.Path, object, pathlib.Path | None], pathlib.Path | None] | None
        ) = None,
        recursive: bool = False,
    ) -> forager.Forager:
        """Return a pipeline with passing filters and a simple result/action."""
        return forager.Forager(
            file_filter=file_filter or (lambda _source: True),
            process=process or (lambda source: f"answer-{source.name}"),
            result_filter=result_filter or (lambda _result: True),
            action=action or self._default_action,
            recursive=recursive,
        )

    @staticmethod
    def _default_action(
        _source: pathlib.Path,
        result: object,
        output_dir: pathlib.Path | None,
    ) -> pathlib.Path | None:
        return output_dir / str(result) if output_dir is not None else None

    def test_processes_every_file_end_to_end(self) -> None:
        """Every file is handed to the action in sorted order."""
        first = touch(self.input_dir, "a.txt")
        second = touch(self.input_dir, "b.txt")
        processed: list[pathlib.Path] = []

        def action(source: pathlib.Path, _result: object, _output_dir: pathlib.Path | None) -> None:
            processed.append(source)

        run_result = self.make_pipeline(action=action).run(self.input_dir, self.output_dir)
        self.assertEqual(processed, [first, second])
        self.assertTrue(self.output_dir.is_dir())
        self.assertIsNone(run_result)

    def test_file_filter_skips_file_before_process(self) -> None:
        """A file rejected by the file filter never reaches processing."""
        touch(self.input_dir, "a.txt")
        calls: list[str] = []
        run_result = self.make_pipeline(
            file_filter=lambda source: source.name.startswith("x"),
            process=lambda source: calls.append(source.name) or "answer",
        ).run(self.input_dir, self.output_dir)
        self.assertEqual(calls, [])
        self.assertIsNone(run_result)

    def test_result_filter_skips_file_before_action(self) -> None:
        """A result rejected by the result filter never reaches the action."""
        touch(self.input_dir, "a.txt")
        applied: list[str] = []
        run_result = self.make_pipeline(
            result_filter=lambda _result: False,
            action=lambda source, _result, _output_dir: applied.append(source.name),
        ).run(self.input_dir, self.output_dir)
        self.assertEqual(applied, [])
        self.assertIsNone(run_result)

    def test_action_receives_result_and_converted_output_dir(self) -> None:
        """String directories become paths and the exact result reaches the action."""
        source = touch(self.input_dir, "a.txt")
        seen: dict[str, object] = {}
        self.make_pipeline(
            action=lambda source, result, output_dir: (
                seen.update(source=source, result=result, output_dir=output_dir) or None
            ),
        ).run(str(self.input_dir), str(self.output_dir))
        self.assertEqual(seen["source"], source)
        self.assertEqual(seen["result"], "answer-a.txt")
        self.assertEqual(seen["output_dir"], self.output_dir)
        self.assertIsInstance(seen["output_dir"], pathlib.Path)

    def test_dict_results_pass_through_without_serialization(self) -> None:
        """Dictionaries and other arbitrary objects remain intact between stages."""
        touch(self.input_dir, "a.txt")
        result = {"name": "renamed", "confidence": 0.9}
        filtered: list[object] = []
        acted: list[object] = []

        def result_filter(candidate: object) -> bool:
            filtered.append(candidate)
            return True

        def action(_source: pathlib.Path, candidate: object, _output_dir: pathlib.Path | None) -> None:
            acted.append(candidate)

        run_result = self.make_pipeline(
            process=lambda _source: result,
            result_filter=result_filter,
            action=action,
        ).run(self.input_dir)
        self.assertIs(filtered[0], result)
        self.assertIs(acted[0], result)
        self.assertIsNone(run_result)

    def test_omitted_output_dir_has_no_filesystem_side_effect(self) -> None:
        """No output directory is created when the argument is omitted."""
        touch(self.input_dir, "a.txt")
        output_dirs: list[pathlib.Path | None] = []
        run_result = self.make_pipeline(
            action=lambda _source, _result, output_dir: output_dirs.append(output_dir),
        ).run(self.input_dir)
        self.assertEqual(output_dirs, [None])
        self.assertFalse(self.output_dir.exists())
        self.assertIsNone(run_result)

    def test_failures_have_exact_stages_and_do_not_stop_the_run(self) -> None:
        """Every stage logs its own exception and the next file still succeeds."""
        first = touch(self.input_dir, "a.txt")
        touch(self.input_dir, "b.txt")
        for stage in ("file_filter", "process", "result_filter", "action"):
            with self.subTest(stage=stage):
                processed: list[str] = []

                def file_filter(source: pathlib.Path, _stage: str = stage) -> bool:
                    if _stage == "file_filter" and source == first:
                        message = "boom"
                        raise ValueError(message)
                    return True

                def process(source: pathlib.Path, _stage: str = stage) -> str:
                    if _stage == "process" and source == first:
                        message = "boom"
                        raise ValueError(message)
                    return source.name

                def result_filter(result: object, _stage: str = stage) -> bool:
                    if _stage == "result_filter" and result == first.name:
                        message = "boom"
                        raise ValueError(message)
                    return True

                def action(
                    source: pathlib.Path,
                    _result: object,
                    _output_dir: pathlib.Path | None,
                    _stage: str = stage,
                    _processed: list[str] = processed,
                ) -> None:
                    if _stage == "action" and source == first:
                        message = "boom"
                        raise ValueError(message)
                    _processed.append(source.name)

                pipeline = self.make_pipeline(
                    file_filter=file_filter,
                    process=process,
                    result_filter=result_filter,
                    action=action,
                )
                with self.assertLogs("forager.pipeline", level="ERROR") as logs:
                    run_result = pipeline.run(self.input_dir)
                self.assertIsNone(run_result)
                self.assertEqual(processed, ["b.txt"])
                self.assertIn(f"during {stage}", logs.output[0])
                self.assertIn("ValueError: boom", logs.output[0])

    def test_recursive_walks_subdirectories(self) -> None:
        """With recursive enabled, files in subdirectories are processed too."""
        (self.input_dir / "sub").mkdir()
        nested = touch(self.input_dir / "sub", "n.txt")
        processed: list[pathlib.Path] = []
        run_result = self.make_pipeline(
            recursive=True,
            action=lambda source, _result, _output_dir: processed.append(source),
        ).run(self.input_dir, self.output_dir)
        self.assertEqual(processed, [nested])
        self.assertIsNone(run_result)

    def test_missing_input_dir_raises(self) -> None:
        """A missing input folder raises FileNotFoundError."""
        self.input_dir.rmdir()
        with self.assertRaises(FileNotFoundError):
            self.make_pipeline().run(self.input_dir, self.output_dir)

    def test_input_dir_not_a_directory_raises(self) -> None:
        """An input folder that is a file raises NotADirectoryError."""
        file = self.input_dir / "file.txt"
        file.touch()
        with self.assertRaises(NotADirectoryError):
            self.make_pipeline().run(file, self.output_dir)


if __name__ == "__main__":
    unittest.main()
