# Copyright (c) 2026 Jhunu Fernandes. All rights reserved.
"""A generic four-stage pipeline over the files in a folder."""

import collections.abc  # noqa: TC003 -- annotations are resolved by inspect.signature
import logging
import pathlib

_LOGGER = logging.getLogger(__name__)


class Forager[ResultT]:
    """Pipeline over an input folder: filter, process, filter, act."""

    def __init__(
        self,
        file_filter: collections.abc.Callable[[pathlib.Path], bool],
        process: collections.abc.Callable[[pathlib.Path], ResultT],
        result_filter: collections.abc.Callable[[ResultT], bool],
        action: collections.abc.Callable[[pathlib.Path, ResultT, pathlib.Path | None], pathlib.Path | None],
        *,
        recursive: bool = False,
    ) -> None:
        """Store the pipeline configuration; :meth:`run` performs the walk.

        Args:
            file_filter: Decides whether a file enters the pipeline.
            process: Produces an arbitrary result for each accepted file.
            result_filter: Decides whether a result proceeds to *action*.
            action: Executes on the file and result, optionally using *output_dir*.
            recursive: When true, walk subdirectories as well.
        """
        self._file_filter = file_filter
        self._process = process
        self._result_filter = result_filter
        self._action = action
        self._recursive = recursive

    def run(
        self,
        input_dir: str | pathlib.Path,
        output_dir: str | pathlib.Path | None = None,
    ) -> None:
        """Process every collected file.

        For each file, in sorted order:

        1. Skip it when ``file_filter(source)`` is false.
        2. Produce ``result = process(source)``.
        3. Skip it when ``result_filter(result)`` is false.
        4. Apply ``action(source, result, output_dir)``.

        A failure on one file is logged with its stage and never interrupts subsequent files.

        Args:
            input_dir: Folder whose files enter the pipeline.
            output_dir: Optional folder handed to *action*; created when supplied.

        Raises:
            FileNotFoundError: When *input_dir* does not exist.
            NotADirectoryError: When *input_dir* is not a directory.
        """
        input_dir = pathlib.Path(input_dir)
        output_dir = pathlib.Path(output_dir) if output_dir is not None else None
        if not input_dir.exists():
            message = f"Input folder '{input_dir}' does not exist"
            raise FileNotFoundError(message)
        if not input_dir.is_dir():
            message = f"Input folder '{input_dir}' is not a directory"
            raise NotADirectoryError(message)
        if output_dir is not None:
            output_dir.mkdir(parents=True, exist_ok=True)

        files = self._collect(input_dir)
        _LOGGER.info("Found %s file(s) in %s.", len(files), input_dir)
        for source in files:
            self._run_item(source, output_dir)

    def _collect(self, input_dir: pathlib.Path) -> list[pathlib.Path]:
        """Return the files inside *input_dir*, sorted by path."""
        pattern = "**/*" if self._recursive else "*"
        return sorted((path for path in input_dir.glob(pattern) if path.is_file()), key=str)

    def _run_item(self, source: pathlib.Path, output_dir: pathlib.Path | None) -> None:
        """Run all four stages for one file, logging any failure."""
        stage = "file_filter"
        try:
            if not self._file_filter(source):
                return
            stage = "process"
            result = self._process(source)
            stage = "result_filter"
            if not self._result_filter(result):
                return
            stage = "action"
            self._action(source, result, output_dir)
        except Exception:
            _LOGGER.exception("Processing failed for %s during %s", source, stage)
            return
        _LOGGER.info("Processed %s.", source.name)
