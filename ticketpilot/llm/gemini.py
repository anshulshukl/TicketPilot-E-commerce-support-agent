"""Google Gemini provider adapter using native tool calling and JSON schema outputs."""

from __future__ import annotations

import base64
import json
import time
import uuid
from typing import Any

from google import genai
from google.genai import errors as genai_errors
from google.genai import types
from pydantic import BaseModel

from ticketpilot.llm.base import (
    ChatMessage,
    LLMResponse,
    TokenUsage,
    ToolCallRequest,
    estimate_cost_usd,
)

GEMINI_TRANSIENT_FALLBACKS: tuple[str, ...] = (
    "gemini-3.5-flash-lite",
    "gemini-3.8-flash",
    "gemini-3.7-flash",
    "gemini-3.6-flash",
)


class GeminiProvider:
    """Native tool-calling adapter for Google Gemini via google-genai."""

    provider_name = "gemini"

    def __init__(self, api_key: str, model_name: str = "gemini-3.5-flash-lite") -> None:
        if not api_key:
            raise ValueError("GEMINI_API_KEY is required when LLM_PROVIDER=gemini.")
        self.model_name = model_name
        self._client = genai.Client(api_key=api_key)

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
        system_instruction = "\n\n".join(system_parts) if system_parts else None

        contents: list[types.Content] = []
        for msg in messages:
            if msg.role == "system":
                continue
            if msg.role == "user":
                contents.append(
                    types.Content(role="user", parts=[types.Part.from_text(text=msg.content)])
                )
            elif msg.role == "assistant":
                parts: list[types.Part] = []
                if msg.content:
                    parts.append(types.Part.from_text(text=msg.content))
                for tc in msg.tool_calls:
                    sig_bytes = (
                        base64.b64decode(tc.thought_signature)
                        if tc.thought_signature
                        else None
                    )
                    parts.append(
                        types.Part(
                            function_call=types.FunctionCall(
                                name=tc.name, args=dict(tc.arguments)
                            ),
                            thought_signature=sig_bytes,
                        )
                    )
                if parts:
                    contents.append(types.Content(role="model", parts=parts))
            elif msg.role == "tool":
                try:
                    payload = json.loads(msg.content) if msg.content else {}
                except json.JSONDecodeError:
                    payload = {"result": msg.content}
                contents.append(
                    types.Content(
                        role="user",
                        parts=[
                            types.Part.from_function_response(
                                name=msg.tool_name or "tool",
                                response=payload if isinstance(payload, dict) else {"result": payload},
                            )
                        ],
                    )
                )

        gemini_tools: list[types.Tool] | None = None
        if tools:
            decls = [
                types.FunctionDeclaration(
                    name=t["name"],
                    description=t["description"],
                    parameters_json_schema=t["parameters"],
                )
                for t in tools
            ]
            gemini_tools = [types.Tool(function_declarations=decls)]

        config_kwargs: dict[str, Any] = {
            "temperature": temperature,
            "system_instruction": system_instruction,
            "http_options": types.HttpOptions(timeout=int(min(timeout_seconds, 12.0) * 1000)),
        }
        if gemini_tools:
            config_kwargs["tools"] = gemini_tools
        if response_schema is not None:
            config_kwargs["response_mime_type"] = "application/json"
            config_kwargs["response_json_schema"] = response_schema.model_json_schema()

        candidate_models = [self.model_name] + [
            m for m in GEMINI_TRANSIENT_FALLBACKS if m != self.model_name
        ]
        used_model = self.model_name
        response = None
        last_exc: Exception | None = None
        for idx, model_candidate in enumerate(candidate_models):
            try:
                response = self._client.models.generate_content(
                    model=model_candidate,
                    contents=contents,
                    config=types.GenerateContentConfig(**config_kwargs),
                )
                used_model = model_candidate
                break
            except genai_errors.ServerError as exc:
                last_exc = exc
                if idx < len(candidate_models) - 1:
                    time.sleep(0.4 * (idx + 1))
                    continue
                raise

        if response is None:
            assert last_exc is not None
            raise last_exc

        text_chunks: list[str] = []
        tool_calls: list[ToolCallRequest] = []
        if response.candidates:
            candidate = response.candidates[0]
            if candidate.content and candidate.content.parts:
                for part in candidate.content.parts:
                    if part.text:
                        text_chunks.append(part.text)
                    if part.function_call:
                        fc = part.function_call
                        args = dict(fc.args) if fc.args else {}
                        raw_sig = getattr(part, "thought_signature", None)
                        sig_b64 = (
                            base64.b64encode(raw_sig).decode("ascii")
                            if isinstance(raw_sig, (bytes, bytearray))
                            else None
                        )
                        tool_calls.append(
                            ToolCallRequest(
                                id=f"call_{uuid.uuid4().hex[:12]}",
                                name=fc.name or "",
                                arguments=args,
                                thought_signature=sig_b64,
                            )
                        )

        usage_meta = getattr(response, "usage_metadata", None)
        in_tok = int(getattr(usage_meta, "prompt_token_count", 0) or 0)
        out_tok = int(getattr(usage_meta, "candidates_token_count", 0) or 0)
        tot_tok = int(getattr(usage_meta, "total_token_count", 0) or (in_tok + out_tok))
        latency_ms = round((time.perf_counter() - start) * 1000.0, 2)

        return LLMResponse(
            content="\n".join(text_chunks).strip(),
            tool_calls=tool_calls,
            usage=TokenUsage(input_tokens=in_tok, output_tokens=out_tok, total_tokens=tot_tok),
            latency_ms=latency_ms,
            model=used_model,
            provider=self.provider_name,
            estimated_cost_usd=estimate_cost_usd(used_model, in_tok, out_tok),
        )
