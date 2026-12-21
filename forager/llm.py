# Copyright (c) 2026 Jhunu Fernandes. All rights reserved.
"""OpenAI-compatible chat client with retries."""

import logging
import time
import typing

import openai

_LOGGER = logging.getLogger(__name__)


class Llm:
    """OpenAI-compatible chat client with retries."""

    _SYSTEM_PROMPT = "You read documents and reply with exactly one answer and nothing else."
    _BACKOFF_SECONDS = 3
    _EXHAUSTED_ATTEMPTS = "Failed to query the LLM after {attempts} attempts"

    def __init__(
        self,
        base_url: str,
        model: str,
        api_key: str = "",
        *,
        max_attempts: int = 3,
        timeout_seconds: float = 180.0,
    ) -> None:
        """Build the client.

        Args:
            base_url: Root URL of the chat completions API.
            model: Model name to request.
            api_key: Bearer token; falls back to a placeholder when empty.
            max_attempts: How many times to retry a failing call.
            timeout_seconds: Per-request timeout.
        """
        self._model = model
        self._max_attempts = max_attempts
        self._client = openai.OpenAI(base_url=base_url, api_key=api_key or "not-needed", timeout=timeout_seconds)

    def ask(self, prompt: str, *, image: str | None = None, media_type: str = "image/png") -> str | None:
        """Ask the model and return its reply, retrying on failure.

        Args:
            prompt: The user prompt to send.
            image: Optional base64-encoded image sent with the prompt.
            media_type: MIME type of *image*; ignored when it is ``None``.

        Returns:
            The model's reply (possibly empty).

        Raises:
            RuntimeError: When every attempt fails.
        """
        content: str | list[dict[str, typing.Any]] = prompt
        if image is not None:
            content = [
                {"type": "text", "text": prompt},
                {"type": "image_url", "image_url": {"url": f"data:{media_type};base64,{image}"}},
            ]
        last_exception: Exception | None = None
        for attempt in range(1, self._max_attempts + 1):
            try:
                response = self._client.chat.completions.create(
                    model=self._model,
                    temperature=0.0,
                    messages=[
                        {"role": "system", "content": self._SYSTEM_PROMPT},
                        {"role": "user", "content": content},
                    ],
                )
                return response.choices[0].message.content
            except Exception as exception:
                last_exception = exception
                _LOGGER.exception("Attempt %s/%s failed", attempt, self._max_attempts)
                if attempt < self._max_attempts:
                    time.sleep(self._BACKOFF_SECONDS * attempt)
        raise RuntimeError(self._EXHAUSTED_ATTEMPTS.format(attempts=self._max_attempts)) from last_exception
