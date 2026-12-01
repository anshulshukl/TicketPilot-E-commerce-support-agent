"""API request and response Pydantic v2 schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class TicketCreateRequest(BaseModel):
    customer_id: str = Field(..., min_length=3, max_length=32, examples=["CUST-0001"])
    order_id: str | None = Field(default=None, max_length=32, examples=["ORD-10001"])
    subject: str = Field(..., min_length=3, max_length=200)
    message: str = Field(..., min_length=3, max_length=5000)


class EscalationDetail(BaseModel):
    escalation_id: str
    priority: str
    status: str
    summary: str
    trigger_reasons: list[str]
    reviewer_notes: str | None = None
    reviewed_by: str | None = None
    created_at: datetime
    reviewed_at: datetime | None = None


class TicketResponse(BaseModel):
    ticket_id: str
    customer_id: str
    order_id: str | None
    subject: str
    message: str
    language: str
    status: str
    intent: str | None
    urgency: str | None
    sentiment: str | None
    decision: str | None
    confidence: float | None
    reasoning_summary: str | None
    draft_reply: str | None
    final_reply: str | None
    actions_taken: list[dict[str, Any]]
    escalation: EscalationDetail | None = None
    trace_id: str | None = None
    tool_calls: list[dict[str, Any]] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class ReviewQueueItem(BaseModel):
    escalation_id: str
    ticket_id: str
    customer_id: str
    order_id: str | None
    subject: str
    message: str
    intent: str | None
    urgency: str | None
    sentiment: str | None
    priority: str
    status: str
    summary: str
    trigger_reasons: list[str]
    reasoning_summary: str | None
    draft_reply: str | None
    tool_calls: list[dict[str, Any]] = Field(default_factory=list)
    created_at: datetime


class ReviewActionRequest(BaseModel):
    edited_reply: str | None = Field(default=None, max_length=5000)
    reviewer_notes: str | None = Field(default=None, max_length=2000)
    reviewed_by: str = Field(default="human-reviewer", min_length=1, max_length=80)


class ReviewActionResponse(BaseModel):
    escalation_id: str
    ticket_id: str
    escalation_status: str
    ticket_status: str
    final_reply: str | None
    reviewed_by: str
    reviewed_at: datetime
