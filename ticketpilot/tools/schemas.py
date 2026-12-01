"""Pydantic v2 input, output, and error schemas for TicketPilot tools."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class ToolError(BaseModel):
    """Structured error returned by a tool so the agent can recover or escalate."""

    code: str
    message: str
    recoverable: bool = True
    suggested_action: str | None = None


class ToolExecutionResult(BaseModel):
    """Uniform envelope returned by the tool registry for every invocation."""

    tool_name: str
    ok: bool
    data: dict[str, Any] | None = None
    error: ToolError | None = None


# --- Tool Inputs ---


class GetOrderInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    order_id: str = Field(..., min_length=3, max_length=32, description="Order ID, e.g. ORD-10001.")


class ListCustomerOrdersInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    customer_id: str = Field(
        ..., min_length=3, max_length=32, description="Customer ID, e.g. CUST-0001."
    )
    limit: int = Field(default=10, ge=1, le=50, description="Max number of recent orders to return.")


class GetShipmentStatusInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    order_id: str = Field(..., min_length=3, max_length=32, description="Order ID to track.")


class CheckRefundEligibilityInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    order_id: str = Field(..., min_length=3, max_length=32, description="Order ID to evaluate.")
    reason: str = Field(
        ...,
        min_length=2,
        max_length=240,
        description="Customer's stated reason for refund (e.g. damaged, wrong_item, lost, change_of_mind).",
    )


class IssueRefundInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    order_id: str = Field(..., min_length=3, max_length=32, description="Order ID to refund.")
    amount: float = Field(..., gt=0.0, description="Refund amount in INR (> 0).")
    reason: str = Field(..., min_length=2, max_length=240, description="Reason for refund.")
    idempotency_key: str = Field(
        ...,
        min_length=3,
        max_length=128,
        description="Unique idempotency key per ticket/refund attempt to prevent duplicate payouts.",
    )


class CancelOrderInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    order_id: str = Field(..., min_length=3, max_length=32, description="Order ID to cancel.")


class SearchPolicyInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str = Field(
        ..., min_length=2, max_length=300, description="Policy question or keywords."
    )
    top_k: int = Field(default=3, ge=1, le=8, description="Number of policy chunks to return.")


class CreateEscalationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ticket_id: str = Field(..., min_length=3, max_length=32, description="Ticket ID to escalate.")
    summary: str = Field(
        ..., min_length=5, max_length=2000, description="Concise summary for the human reviewer."
    )
    priority: Literal["low", "medium", "high", "critical"] = Field(
        default="medium", description="Escalation priority."
    )


# --- Tool Outputs ---


class OrderItemSummary(BaseModel):
    sku: str
    product_name: str
    category: str
    quantity: int
    unit_price_inr: float
    is_refundable: bool
    item_status: str


class ShipmentSummary(BaseModel):
    shipment_id: str
    carrier: str
    tracking_number: str
    status: str
    shipped_at: datetime | None = None
    estimated_delivery_at: datetime | None = None
    delivered_at: datetime | None = None
    last_checkpoint: str
    delay_reason: str | None = None


class GetOrderOutput(BaseModel):
    order_id: str
    customer_id: str
    status: str
    total_inr: float
    payment_method: str
    is_high_value: bool
    created_at: datetime
    delivered_at: datetime | None = None
    cancelled_at: datetime | None = None
    already_refunded_inr: float
    items: list[OrderItemSummary]
    shipments: list[ShipmentSummary]


class OrderDigest(BaseModel):
    order_id: str
    status: str
    total_inr: float
    payment_method: str
    created_at: datetime
    item_names: list[str]


class ListCustomerOrdersOutput(BaseModel):
    customer_id: str
    total_returned: int
    orders: list[OrderDigest]


class GetShipmentStatusOutput(BaseModel):
    order_id: str
    order_status: str
    shipments: list[ShipmentSummary]


class CheckRefundEligibilityOutput(BaseModel):
    order_id: str
    eligible: bool
    reason_code: str
    explanation: str
    max_refundable_inr: float
    already_refunded_inr: float
    requires_human_approval: bool
    return_window_days: int | None = None
    days_since_delivery: int | None = None


class IssueRefundOutput(BaseModel):
    refund_id: str
    order_id: str
    customer_id: str
    amount_inr: float
    status: str
    idempotency_key: str
    idempotent_replay: bool
    created_at: datetime


class CancelOrderOutput(BaseModel):
    order_id: str
    status: str
    already_cancelled: bool
    prepaid_refund_applicable: bool
    order_total_inr: float
    requires_human_approval_for_refund: bool
    message: str


class PolicySnippet(BaseModel):
    source_file: str
    section: str
    score: float
    content: str


class SearchPolicyOutput(BaseModel):
    query: str
    results: list[PolicySnippet]


class CreateEscalationOutput(BaseModel):
    escalation_id: str
    ticket_id: str
    priority: str
    status: str
    summary: str
    already_exists: bool
