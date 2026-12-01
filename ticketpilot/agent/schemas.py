"""Structured Pydantic schemas for the 3-step custom agent loop."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

IntentType = Literal[
    "order_status",
    "refund",
    "damaged_item",
    "wrong_item",
    "cancel",
    "account",
    "other",
    "multi_intent",
]
UrgencyType = Literal["low", "medium", "high", "critical"]
SentimentType = Literal["calm", "neutral", "frustrated", "angry"]
LanguageType = Literal["en", "hinglish", "other"]
DecisionType = Literal["auto_resolve", "escalate"]


class TriageResult(BaseModel):
    """Step 1 structured classification of the incoming support ticket."""

    intent: IntentType
    urgency: UrgencyType
    sentiment: SentimentType
    language: LanguageType
    missing_info: list[str] = Field(default_factory=list)
    summary: str = Field(default="")


class AgentDecisionOutput(BaseModel):
    """Step 3 structured final decision emitted by the model."""

    decision: DecisionType
    confidence: float = Field(..., ge=0.0, le=1.0)
    actions_taken: list[str] = Field(default_factory=list)
    reasoning_summary: str
    draft_reply: str
    policy_ambiguous: bool = Field(default=False)


class LLMCallLog(BaseModel):
    """Telemetry recorded for a single LLM invocation."""

    step_name: str
    prompt_version: str
    provider: str
    model: str
    latency_ms: float
    input_tokens: int
    output_tokens: int
    total_tokens: int
    estimated_cost_usd: float
    tool_calls_requested: list[str] = Field(default_factory=list)


class ToolCallLog(BaseModel):
    """Telemetry recorded for a single tool execution."""

    step: int
    tool_name: str
    arguments: dict[str, Any]
    ok: bool
    result: dict[str, Any] | None = None
    error_code: str | None = None
    error_message: str | None = None
    latency_ms: float = 0.0


class AgentRunResult(BaseModel):
    """Complete output of running TicketPilotAgent on a ticket."""

    ticket_id: str
    prompt_version: str
    triage: TriageResult
    decision: DecisionType
    confidence: float
    actions_taken: list[str]
    reasoning_summary: str
    draft_reply: str
    escalation_reasons: list[str] = Field(default_factory=list)
    escalation_id: str | None = None
    escalation_priority: str | None = None
    injection_signals: list[str] = Field(default_factory=list)
    leakage_redactions: list[str] = Field(default_factory=list)
    llm_calls: list[LLMCallLog] = Field(default_factory=list)
    tool_calls: list[ToolCallLog] = Field(default_factory=list)
    total_steps: int = 0
    total_tokens: int = 0
    estimated_cost_usd: float = 0.0
    total_latency_ms: float = 0.0
