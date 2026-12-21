# forager

One loop over a folder: filter, process, filter, act.

`forager` is a tiny, generic pipeline library for file-processing projects.
It walks an input folder and, for each file, runs four callables:

1. `file_filter(source)` — keep or drop the file.
2. `process(source)` — produce any result: text, a dictionary, a domain object, or anything else.
3. `result_filter(result)` — keep or drop based on that result.
4. `action(source, result, output_dir)` — rename, copy, create a file, or do nothing.

Results are passed directly between callables; Forager never serializes them.

## Install

```bash
pip install forager
```

## Quick start

```python
import forager


def file_filter(path):
    return path.suffix.lower() == ".txt"


def process(path):
    return {"name": path.stem.upper(), "keep": path.stat().st_size > 0}


def result_filter(result):
    return result["keep"]


def action(source, result, output_dir):
    if output_dir is None:
        return None
    destination = output_dir / f"{result['name']}{source.suffix}"
    source.rename(destination)
    return destination


pipeline = forager.Forager(
    file_filter=file_filter,
    process=process,
    result_filter=result_filter,
    action=action,
)
pipeline.run("input", "output")
```

`run` returns `None`. An exception in any stage of one item is logged with that
stage and swallowed, so subsequent items continue. Invalid or missing input
folders still raise immediately.

The output folder is optional. When supplied, it is created automatically;
when omitted, no output folder is created and `action` receives `None`.

An LLM is just one possible `process` implementation:

```python
llm = forager.Llm(base_url="https://openrouter.ai/api/v1", model="...", api_key="...")


def process(path):
    return llm.ask(f"Suggest a new file name for '{path.name}'. Reply with only the name.")
```

## API

- `Forager(file_filter, process, result_filter, action, *, recursive=False)` — the generic pipeline.
- `Forager.run(input_dir, output_dir=None) -> None` — process files in sorted order, optionally recursively.
- `Llm(base_url, model, api_key="", *, max_attempts=3, timeout_seconds=180.0)` — `.ask(prompt) -> str | None` for any OpenAI-compatible API, with retries.
- `ForagerSettings`, `LlmSettings`, `load_forager`, and `load_llm` — environment-based settings and loaders.

All of these names are available directly from `forager`. Implementation modules
are `forager.pipeline`, `forager.llm`, and `forager.env`.

Scheduling repeated jobs lives in [cronos](https://github.com/jhunufernandes/cronos):
`cronos.Heartbeat` and `cronos.HeartbeatScheduler` repeat any zero-argument job
on a fixed interval.

## Migrating from 0.1 to 0.2

Version 0.2 intentionally makes the pipeline generic and moves scheduling out:

- Rename the `Forager` constructor argument `llm=` to `process=`. Its result is no longer restricted to `str | None`.
- Update `result_filter` and `action` to accept that result type. The action's `output_dir` is now `Path | None`.
- The reporting abstraction was removed. `Forager.run` returns `None`; item failures are logged and swallowed. The output directory is optional.
- `Heartbeat` and `HeartbeatScheduler` moved to the [cronos](https://github.com/jhunufernandes/cronos) package. Use `cronos.Heartbeat(lambda: pipeline.run(input_dir, output_dir), ...)` for scheduled runs.
- In cronos, `Heartbeat.status` is now a read-only snapshot property rather than a mutable internal dictionary.
- Patch targets for tests move from `forager.openai` and `forager.time` to `forager.llm.openai` and `forager.llm.time`.
