"""OpenAI provider adapter using native function calling."""

from __future__ import annotations

import json
import time
from typing import Any

from openai import OpenAI
from pydantic import BaseModel

from ticketpilot.llm.base import (
    ChatMessage,
    LLMResponse,
    TokenUsage,
    ToolCallRequest,
    estimate_cost_usd,
)


class OpenAIProvider:
    """Native tool-calling adapter for OpenAI Chat Completions."""

    provider_name = "openai"

    def __init__(self, api_key: str, model_name: str = "gpt-4o-mini") -> None:
        if not api_key:
            raise ValueError("OPENAI_API_KEY is required when LLM_PROVIDER=openai.")
        self.model_name = model_name
        self._client = OpenAI(api_key=api_key)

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
        oai_messages: list[dict[str, Any]] = []
        for msg in messages:
            if msg.role in {"system", "user"}:
                oai_messages.append({"role": msg.role, "content": msg.content})
            elif msg.role == "assistant":
                entry: dict[str, Any] = {"role": "assistant", "content": msg.content or None}
                if msg.tool_calls:
                    entry["tool_calls"] = [
                        {
                            "id": tc.id,
                            "type": "function",
                            "function": {
                                "name": tc.name,
                                "arguments": json.dumps(tc.arguments),
                            },
                        }
                        for tc in msg.tool_calls
                    ]
                oai_messages.append(entry)
            elif msg.role == "tool":
                oai_messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": msg.tool_call_id or "",
                        "content": msg.content,
                    }
                )

        kwargs: dict[str, Any] = {
            "model": self.model_name,
            "messages": oai_messages,
            "temperature": temperature,
            "timeout": timeout_seconds,
        }
        if tools:
            kwargs["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": t["name"],
                        "description": t["description"],
                        "parameters": t["parameters"],
                    },
                }
                for t in tools
            ]
        if response_schema is not None:
            kwargs["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": response_schema.__name__,
                    "schema": response_schema.model_json_schema(),
                    "strict": False,
                },
            }

        completion = self._client.chat.completions.create(**kwargs)
        choice = completion.choices[0].message

        tool_calls: list[ToolCallRequest] = []
        for tc in choice.tool_calls or []:
            raw_args = tc.function.arguments or "{}"
            try:
                parsed = json.loads(raw_args)
                if not isinstance(parsed, dict):
                    raise ValueError("Tool arguments must decode to a JSON object.")
                tool_calls.append(
                    ToolCallRequest(id=tc.id, name=tc.function.name, arguments=parsed)
                )
            except Exception as exc:
                tool_calls.append(
                    ToolCallRequest(
                        id=tc.id,
                        name=tc.function.name,
                        arguments={},
                        raw_arguments=raw_args,
                        malformed=True,
                        parse_error=str(exc),
                    )
                )

        usage_obj = getattr(completion, "usage", None)
        in_tok = int(getattr(usage_obj, "prompt_tokens", 0) or 0)
        out_tok = int(getattr(usage_obj, "completion_tokens", 0) or 0)
        tot_tok = int(getattr(usage_obj, "total_tokens", 0) or (in_tok + out_tok))
        latency_ms = round((time.perf_counter() - start) * 1000.0, 2)

        return LLMResponse(
            content=(choice.content or "").strip(),
            tool_calls=tool_calls,
            usage=TokenUsage(input_tokens=in_tok, output_tokens=out_tok, total_tokens=tot_tok),
            latency_ms=latency_ms,
            model=self.model_name,
            provider=self.provider_name,
            estimated_cost_usd=estimate_cost_usd(self.model_name, in_tok, out_tok),
        )
