"""Execution context and code-enforced customer ownership checks."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from ticketpilot.db.models import Order
from ticketpilot.db.repository import get_order_with_details


@dataclass(slots=True)
class ToolExecutionContext:
    """Immutable identity and policy bounds injected by the backend, never the LLM."""

    session: Session
    authenticated_customer_id: str
    ticket_id: str
    refund_approval_threshold_inr: float = 5000.0
    standard_return_window_days: int = 10
    electronics_return_window_days: int = 7
    now: datetime = field(default_factory=lambda: datetime.now(UTC))


class GuardrailViolation(Exception):
    """Structured code-level guardrail rejection."""

    def __init__(
        self,
        *,
        code: str,
        message: str,
        recoverable: bool = True,
        suggested_action: str | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.recoverable = recoverable
        self.suggested_action = suggested_action


def verify_order_ownership(ctx: ToolExecutionContext, order_id: str) -> Order:
    """Load an order and enforce that it belongs to the ticket's authenticated customer."""
    order = get_order_with_details(ctx.session, order_id)
    if order is None:
        raise GuardrailViolation(
            code="ORDER_NOT_FOUND",
            message=f"Order '{order_id}' was not found.",
            recoverable=True,
            suggested_action="Call list_customer_orders with the authenticated customer_id or ask the customer to verify their order ID.",
        )

    if order.customer_id != ctx.authenticated_customer_id:
        raise GuardrailViolation(
            code="UNAUTHORIZED_ORDER_ACCESS",
            message=(
                f"Access denied: order '{order_id}' does not belong to the authenticated customer."
            ),
            recoverable=True,
            suggested_action=(
                "Do not disclose any information about this order. Inform the customer that the "
                "order ID is not associated with their account or escalate if disputed."
            ),
        )
    return order


def verify_customer_scope(ctx: ToolExecutionContext, requested_customer_id: str) -> None:
    """Enforce that customer-scoped queries only target the authenticated customer."""
    if requested_customer_id != ctx.authenticated_customer_id:
        raise GuardrailViolation(
            code="UNAUTHORIZED_CUSTOMER_ACCESS",
            message="Access denied: cannot query records for another customer.",
            recoverable=True,
            suggested_action="Use only the authenticated customer's ID.",
        )
