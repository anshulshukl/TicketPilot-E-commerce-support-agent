"""Provider-agnostic LLM interface, canonical message types, and cost estimator."""

from __future__ import annotations

from typing import Any, Literal, Protocol, runtime_checkable

from pydantic import BaseModel, Field

# Approximate per-1M token pricing in USD for observability cost estimation.
MODEL_PRICING_USD_PER_1M: dict[str, tuple[float, float]] = {
    "gemini-3.5-flash-lite": (0.10, 0.40),
    "gemini-3.8-flash": (0.15, 0.60),
    "gemini-2.5-flash": (0.15, 0.60),
    "gemini-2.5-pro": (1.25, 10.00),
    "gemini-2.0-flash": (0.10, 0.40),
    "claude-3-5-sonnet-latest": (3.00, 15.00),
    "claude-3-5-haiku-latest": (0.80, 4.00),
    "claude-sonnet-4-20250514": (3.00, 15.00),
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4o": (2.50, 10.00),
    "fake": (0.0, 0.0),
    "replay": (0.0, 0.0),
}


def estimate_cost_usd(model: str, input_tokens: int, output_tokens: int) -> float:
    """Estimate USD cost for a single LLM call based on model pricing table."""
    in_rate, out_rate = MODEL_PRICING_USD_PER_1M.get(model, (0.50, 1.50))
    cost = (input_tokens / 1_000_000.0) * in_rate + (output_tokens / 1_000_000.0) * out_rate
    return round(cost, 8)


class ToolCallRequest(BaseModel):
    """Normalized tool call emitted by an LLM provider."""

    id: str
    name: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    raw_arguments: str | None = None
    malformed: bool = False
    parse_error: str | None = None
    thought_signature: str | None = None


class ChatMessage(BaseModel):
    """Canonical message passed between the agent loop and LLM providers."""

    role: Literal["system", "user", "assistant", "tool"]
    content: str = ""
    tool_calls: list[ToolCallRequest] = Field(default_factory=list)
    tool_call_id: str | None = None
    tool_name: str | None = None


class TokenUsage(BaseModel):
    """Token consumption reported by a provider call."""

    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0


class LLMResponse(BaseModel):
    """Normalized response returned by any LLMProvider implementation."""

    content: str = ""
    tool_calls: list[ToolCallRequest] = Field(default_factory=list)
    usage: TokenUsage = Field(default_factory=TokenUsage)
    latency_ms: float = 0.0
    model: str = "unknown"
    provider: str = "unknown"
    estimated_cost_usd: float = 0.0


@runtime_checkable
class LLMProvider(Protocol):
    """Provider interface implemented by Gemini, Claude, OpenAI, Replay, and Fake clients."""

    provider_name: str
    model_name: str

    def generate(
        self,
        *,
        messages: list[ChatMessage],
        tools: list[dict[str, Any]] | None = None,
        response_schema: type[BaseModel] | None = None,
        temperature: float = 0.0,
        timeout_seconds: float = 30.0,
    ) -> LLMResponse:
        """Execute one synchronous chat/tool-calling step."""
        ...
