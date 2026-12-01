"""Deterministic Replay and Recording LLM providers for CI and offline evals."""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from ticketpilot.llm.base import ChatMessage, LLMProvider, LLMResponse, TokenUsage


def compute_request_key(
    messages: list[ChatMessage],
    tools: list[dict[str, Any]] | None,
    response_schema: type[BaseModel] | None,
) -> str:
    """Compute a stable SHA-256 key from the canonical request payload."""
    payload = {
        "messages": [m.model_dump(mode="json") for m in messages],
        "tool_names": [t["name"] for t in (tools or [])],
        "response_schema": response_schema.__name__ if response_schema else None,
    }
    encoded = json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


class ReplayLLMProvider:
    """Replays pre-recorded LLM responses keyed by request hash or case_id + step."""

    provider_name = "replay"

    def __init__(
        self,
        recordings_path: Path | None = None,
        *,
        responses_by_key: dict[str, LLMResponse] | None = None,
        model_name: str = "replay",
    ) -> None:
        self.model_name = model_name
        self._by_key: dict[str, LLMResponse] = dict(responses_by_key or {})
        self._case_queues: dict[str, list[LLMResponse]] = {}
        self._active_case_id: str | None = None

        if recordings_path is not None and recordings_path.exists():
            self.load_jsonl(recordings_path)

    def load_jsonl(self, path: Path) -> None:
        """Load recorded responses from a JSONL file."""
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            record = json.loads(line)
            resp = LLMResponse.model_validate(record["response"])
            if "request_key" in record and record["request_key"]:
                self._by_key[record["request_key"]] = resp
            if "case_id" in record and record["case_id"]:
                self._case_queues.setdefault(record["case_id"], []).append(resp)

    def set_case_id(self, case_id: str | None) -> None:
        """Scope sequential replay lookup to a specific evaluation case ID."""
        self._active_case_id = case_id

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
        if self._active_case_id and self._case_queues.get(self._active_case_id):
            resp = self._case_queues[self._active_case_id].pop(0)
        else:
            req_key = compute_request_key(messages, tools, response_schema)
            if req_key not in self._by_key:
                raise KeyError(
                    f"ReplayLLMProvider missing recording for case={self._active_case_id} key={req_key[:12]}"
                )
            resp = self._by_key[req_key]

        elapsed = round((time.perf_counter() - start) * 1000.0, 3)
        return resp.model_copy(
            update={
                "provider": self.provider_name,
                "model": self.model_name,
                "latency_ms": resp.latency_ms or elapsed,
                "usage": resp.usage
                if resp.usage.total_tokens > 0
                else TokenUsage(input_tokens=60, output_tokens=30, total_tokens=90),
            }
        )


class RecordingLLMProvider:
    """Wraps any live LLMProvider and appends request/response pairs to JSONL."""

    def __init__(self, inner: LLMProvider, output_path: Path) -> None:
        self._inner = inner
        self.provider_name = inner.provider_name
        self.model_name = inner.model_name
        self._output_path = output_path
        self._output_path.parent.mkdir(parents=True, exist_ok=True)
        self._active_case_id: str | None = None

    def set_case_id(self, case_id: str | None) -> None:
        self._active_case_id = case_id

    def generate(
        self,
        *,
        messages: list[ChatMessage],
        tools: list[dict[str, Any]] | None = None,
        response_schema: type[BaseModel] | None = None,
        temperature: float = 0.0,
        timeout_seconds: float = 30.0,
    ) -> LLMResponse:
        req_key = compute_request_key(messages, tools, response_schema)
        resp = self._inner.generate(
            messages=messages,
            tools=tools,
            response_schema=response_schema,
            temperature=temperature,
            timeout_seconds=timeout_seconds,
        )
        entry = {
            "case_id": self._active_case_id,
            "request_key": req_key,
            "response": resp.model_dump(mode="json"),
        }
        with self._output_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
        return resp
