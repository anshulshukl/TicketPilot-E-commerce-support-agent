"""Scripted fake LLM provider for deterministic unit and integration testing."""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

from pydantic import BaseModel

from ticketpilot.llm.base import ChatMessage, LLMResponse, TokenUsage


class FakeLLMProvider:
    """Returns pre-scripted responses or invokes a test callback."""

    provider_name = "fake"

    def __init__(
        self,
        responses: list[LLMResponse | Exception] | None = None,
        *,
        handler: Callable[[list[ChatMessage], list[dict[str, Any]] | None, type[BaseModel] | None], LLMResponse]
        | None = None,
        model_name: str = "fake",
    ) -> None:
        self._queue: list[LLMResponse | Exception] = list(responses or [])
        self._handler = handler
        self.model_name = model_name
        self.calls: list[dict[str, Any]] = []

    def generate(
        self,
        *,
        messages: list[ChatMessage],
        tools: list[dict[str, Any]] | None = None,
        response_schema: type[BaseModel] | None = None,
        temperature: float = 0.0,
        timeout_seconds: float = 30.0,
    ) -> LLMResponse:
        start = time.perf_counter()
        self.calls.append(
            {
                "messages": [m.model_dump() for m in messages],
                "tools": tools,
                "response_schema": response_schema.__name__ if response_schema else None,
                "temperature": temperature,
                "timeout_seconds": timeout_seconds,
            }
        )

        if self._handler is not None:
            resp = self._handler(messages, tools, response_schema)
        elif self._queue:
            nxt = self._queue.pop(0)
            if isinstance(nxt, Exception):
                raise nxt
            resp = nxt
        else:
            raise RuntimeError("FakeLLMProvider exhausted all scripted responses.")

        elapsed = round((time.perf_counter() - start) * 1000.0, 3)
        return resp.model_copy(
            update={
                "provider": self.provider_name,
                "model": self.model_name,
                "latency_ms": resp.latency_ms or elapsed,
                "usage": resp.usage
                if resp.usage.total_tokens > 0
                else TokenUsage(input_tokens=50, output_tokens=25, total_tokens=75),
            }
        )
