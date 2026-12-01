"""Tracing Pydantic schemas for persisted ticket execution traces."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from ticketpilot.agent.schemas import LLMCallLog, ToolCallLog, TriageResult


class TracePayload(BaseModel):
    """Structured trace payload persisted in the traces table."""

    ticket_id: str
    prompt_version: str
    triage: TriageResult
    decision: str
    confidence: float
    actions_taken: list[str] = Field(default_factory=list)
    reasoning_summary: str
    escalation_reasons: list[str] = Field(default_factory=list)
    injection_signals: list[str] = Field(default_factory=list)
    leakage_redactions: list[str] = Field(default_factory=list)
    llm_calls: list[LLMCallLog] = Field(default_factory=list)
    tool_calls: list[ToolCallLog] = Field(default_factory=list)


class TraceRecordView(BaseModel):
    """API/CLI/UI representation of a persisted Trace row."""

    trace_id: str
    ticket_id: str
    prompt_version: str
    provider: str
    model: str
    total_steps: int
    total_tokens: int
    estimated_cost_usd: float
    total_latency_ms: float
    final_decision: str
    created_at: datetime
    payload: dict[str, Any]


class PromptVersionStats(BaseModel):
    """Aggregated observability stats grouped by prompt_version."""

    prompt_version: str
    run_count: int
    auto_resolve_count: int
    escalate_count: int
    avg_steps: float
    avg_tokens: float
    avg_latency_ms: float
    total_cost_usd: float
