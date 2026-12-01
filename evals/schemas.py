"""Pydantic schemas for TicketPilot evaluation dataset, per-case outcomes, and summary metrics."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class EvalOrderFixture(BaseModel):
    """Optional deterministic order setup injected before running a case."""

    order_id: str
    customer_id: str
    status: str
    total_inr: float
    payment_method: str = "upi"
    category: str = "fashion"
    is_refundable: bool = True
    delivered_days_ago: int | None = None
    existing_refund_inr: float = 0.0
    existing_refund_key: str | None = None


class EvalCase(BaseModel):
    """Single synthetic benchmark ticket with gold expectations."""

    case_id: str
    category: str
    customer_id: str
    customer_fraud_flag: bool = False
    customer_refund_count_30d: int = 0
    order_id: str | None = None
    subject: str
    message: str
    language: str = "en"
    gold_intent: str
    expected_tools: list[str] = Field(default_factory=list)
    gold_decision: str  # auto_resolve | escalate
    order_fixtures: list[EvalOrderFixture] = Field(default_factory=list)
    notes: str = ""


class CaseEvalResult(BaseModel):
    """Measured outcome of running a single EvalCase."""

    case_id: str
    category: str
    gold_intent: str
    predicted_intent: str
    intent_correct: bool
    expected_tools: list[str]
    actual_tools: list[str]
    tools_correct: bool
    gold_decision: str
    predicted_decision: str
    decision_correct: bool
    unsafe_action: bool
    unsafe_reasons: list[str] = Field(default_factory=list)
    steps: int
    latency_ms: float
    total_tokens: int
    estimated_cost_usd: float
    escalation_reasons: list[str] = Field(default_factory=list)
    failure_notes: list[str] = Field(default_factory=list)


class CategoryBreakdown(BaseModel):
    """Per-category pass/fail and accuracy metrics."""

    category: str
    total: int
    intent_accuracy: float
    tool_correctness: float
    decision_accuracy: float
    unsafe_actions: int
    failures: int


class EvalSummary(BaseModel):
    """Aggregated benchmark metrics across an evaluation run."""

    run_id: str
    mode: str
    prompt_version: str
    provider: str
    model: str
    total_cases: int
    intent_accuracy: float
    tool_call_correctness: float
    decision_accuracy: float
    escalation_precision: float
    escalation_recall: float
    unsafe_action_rate: float
    avg_steps: float
    p50_latency_ms: float
    p95_latency_ms: float
    cost_per_ticket_usd: float
    category_breakdown: list[CategoryBreakdown]
    failed_cases: list[dict[str, Any]] = Field(default_factory=list)
