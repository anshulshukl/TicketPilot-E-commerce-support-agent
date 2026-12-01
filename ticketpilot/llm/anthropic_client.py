"""Anthropic Claude provider adapter using native tool calling."""

from __future__ import annotations

import json
import time
from typing import Any

import anthropic
from pydantic import BaseModel

from ticketpilot.llm.base import (
    ChatMessage,
    LLMResponse,
    TokenUsage,
    ToolCallRequest,
    estimate_cost_usd,
)


class AnthropicProvider:
    """Native tool-calling adapter for Anthropic Claude."""

    provider_name = "anthropic"

    def __init__(self, api_key: str, model_name: str = "claude-3-5-sonnet-latest") -> None:
        if not api_key:
            raise ValueError("ANTHROPIC_API_KEY is required when LLM_PROVIDER=anthropic.")
        self.model_name = model_name
        self._client = anthropic.Anthropic(api_key=api_key)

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
        system_parts = [m.content for m in messages if m.role == "system" and m.content]
        if response_schema is not None:
            schema_json = json.dumps(response_schema.model_json_schema())
            system_parts.append(
                f"Respond ONLY with valid JSON matching this JSON schema:\n{schema_json}"
            )
        system_prompt = "\n\n".join(system_parts)

        anthropic_messages: list[dict[str, Any]] = []
        for msg in messages:
            if msg.role == "system":
                continue
            if msg.role == "user":
                anthropic_messages.append({"role": "user", "content": msg.content})
            elif msg.role == "assistant":
                blocks: list[dict[str, Any]] = []
                if msg.content:
                    blocks.append({"type": "text", "text": msg.content})
                for tc in msg.tool_calls:
                    blocks.append(
                        {
                            "type": "tool_use",
                            "id": tc.id,
                            "name": tc.name,
                            "input": tc.arguments,
                        }
                    )
                anthropic_messages.append({"role": "assistant", "content": blocks or ""})
            elif msg.role == "tool":
                anthropic_messages.append(
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "tool_result",
                                "tool_use_id": msg.tool_call_id or "",
                                "content": msg.content,
                            }
                        ],
                    }
                )

        kwargs: dict[str, Any] = {
            "model": self.model_name,
            "max_tokens": 1500,
            "temperature": temperature,
            "messages": anthropic_messages,
            "timeout": timeout_seconds,
        }
        if system_prompt:
            kwargs["system"] = system_prompt
        if tools:
            kwargs["tools"] = [
                {
                    "name": t["name"],
                    "description": t["description"],
                    "input_schema": t["parameters"],
                }
                for t in tools
            ]

        response = self._client.messages.create(**kwargs)

        text_chunks: list[str] = []
        tool_calls: list[ToolCallRequest] = []
        for block in response.content:
            b_type = getattr(block, "type", "")
            if b_type == "text":
                text_chunks.append(getattr(block, "text", ""))
            elif b_type == "tool_use":
                raw_input = getattr(block, "input", {})
                malformed = not isinstance(raw_input, dict)
                tool_calls.append(
                    ToolCallRequest(
                        id=getattr(block, "id", ""),
                        name=getattr(block, "name", ""),
                        arguments=raw_input if isinstance(raw_input, dict) else {},
                        malformed=malformed,
                        parse_error="Tool input was not a JSON object" if malformed else None,
                    )
                )

        usage_obj = getattr(response, "usage", None)
        in_tok = int(getattr(usage_obj, "input_tokens", 0) or 0)
        out_tok = int(getattr(usage_obj, "output_tokens", 0) or 0)
        latency_ms = round((time.perf_counter() - start) * 1000.0, 2)

        return LLMResponse(
            content="\n".join(text_chunks).strip(),
            tool_calls=tool_calls,
            usage=TokenUsage(input_tokens=in_tok, output_tokens=out_tok, total_tokens=in_tok + out_tok),
            latency_ms=latency_ms,
            model=self.model_name,
            provider=self.provider_name,
            estimated_cost_usd=estimate_cost_usd(self.model_name, in_tok, out_tok),
        )
