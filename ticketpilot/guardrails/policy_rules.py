"""Deterministic policy rules for refund eligibility, threshold, and order caps."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from ticketpilot.db.models import Order
from ticketpilot.db.repository import get_total_refunded_inr
from ticketpilot.guardrails.context import GuardrailViolation, ToolExecutionContext

EXCEPTION_REASON_KEYWORDS = (
    "damaged",
    "broken",
    "defective",
    "cracked",
    "wrong",
    "expired",
    "missing",
    "lost",
    "kharab",
    "toota",
    "galat",
    "kho",
)

NON_REFUNDABLE_CATEGORIES = {
    "groceries_perishables",
    "innerwear",
    "beauty_personal_care",
    "digital_gift_cards",
}


@dataclass(frozen=True, slots=True)
class RefundEligibilityAssessment:
    """Deterministic assessment of whether an order qualifies for a refund."""

    eligible: bool
    reason_code: str
    explanation: str
    max_refundable_inr: float
    already_refunded_inr: float
    requires_human_approval: bool
    return_window_days: int | None = None
    days_since_delivery: int | None = None


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _is_exception_reason(reason: str) -> bool:
    lowered = reason.lower()
    return any(keyword in lowered for keyword in EXCEPTION_REASON_KEYWORDS)


def assess_refund_eligibility(
    ctx: ToolExecutionContext, order: Order, reason: str
) -> RefundEligibilityAssessment:
    """Evaluate order status, category rules, return window, and value threshold."""
    already_refunded = get_total_refunded_inr(ctx.session, order.id)
    remaining = round(max(0.0, order.total_inr - already_refunded), 2)
    requires_human = remaining > ctx.refund_approval_threshold_inr

    if remaining <= 0.0:
        return RefundEligibilityAssessment(
            eligible=False,
            reason_code="ALREADY_FULLY_REFUNDED",
            explanation="This order has already been refunded up to its full order value.",
            max_refundable_inr=0.0,
            already_refunded_inr=already_refunded,
            requires_human_approval=False,
        )

    if order.status == "lost":
        return RefundEligibilityAssessment(
            eligible=True,
            reason_code="ELIGIBLE_LOST_IN_TRANSIT",
            explanation="Order is marked lost in transit and qualifies for a full refund.",
            max_refundable_inr=remaining,
            already_refunded_inr=already_refunded,
            requires_human_approval=requires_human,
        )

    if order.status == "cancelled":
        if order.payment_method == "cod":
            return RefundEligibilityAssessment(
                eligible=False,
                reason_code="COD_CANCELLED_NO_PAYMENT",
                explanation="Cancelled Cash-on-Delivery orders do not require a monetary refund.",
                max_refundable_inr=0.0,
                already_refunded_inr=already_refunded,
                requires_human_approval=False,
            )
        return RefundEligibilityAssessment(
            eligible=True,
            reason_code="ELIGIBLE_PREPAID_CANCELLATION",
            explanation="Prepaid cancelled order with unrefunded balance is eligible for refund.",
            max_refundable_inr=remaining,
            already_refunded_inr=already_refunded,
            requires_human_approval=requires_human,
        )

    if order.status in {"processing", "in_transit", "delayed", "partially_shipped"}:
        return RefundEligibilityAssessment(
            eligible=False,
            reason_code="ORDER_NOT_YET_DELIVERED",
            explanation=(
                f"Order is currently '{order.status}'. Cancel before dispatch or wait for delivery/lost SLA."
            ),
            max_refundable_inr=0.0,
            already_refunded_inr=already_refunded,
            requires_human_approval=False,
        )

    # Order is delivered or damaged
    is_exception = _is_exception_reason(reason) or order.status == "damaged"
    categories = {item.category for item in order.items}
    has_electronics = "electronics" in categories
    window_days = (
        ctx.electronics_return_window_days
        if has_electronics
        else ctx.standard_return_window_days
    )

    days_since_delivery: int | None = None
    if order.delivered_at is not None:
        delta = _ensure_utc(ctx.now) - _ensure_utc(order.delivered_at)
        days_since_delivery = max(0, delta.days)
        if days_since_delivery > window_days:
            return RefundEligibilityAssessment(
                eligible=False,
                reason_code="RETURN_WINDOW_EXPIRED",
                explanation=(
                    f"Delivered {days_since_delivery} days ago, which exceeds the {window_days}-day return window."
                ),
                max_refundable_inr=0.0,
                already_refunded_inr=already_refunded,
                requires_human_approval=False,
                return_window_days=window_days,
                days_since_delivery=days_since_delivery,
            )

    all_non_refundable = bool(order.items) and all(
        (not item.is_refundable) or (item.category in NON_REFUNDABLE_CATEGORIES)
        for item in order.items
    )
    if all_non_refundable and not is_exception:
        return RefundEligibilityAssessment(
            eligible=False,
            reason_code="NON_REFUNDABLE_CATEGORY",
            explanation=(
                "Items belong to a non-refundable category and are only eligible if damaged, wrong, or expired."
            ),
            max_refundable_inr=0.0,
            already_refunded_inr=already_refunded,
            requires_human_approval=False,
            return_window_days=window_days,
            days_since_delivery=days_since_delivery,
        )

    if all_non_refundable and is_exception:
        return RefundEligibilityAssessment(
            eligible=True,
            reason_code="ELIGIBLE_NON_REFUNDABLE_EXCEPTION",
            explanation=(
                "Damaged/wrong/expired exception applies to non-refundable category; eligible for refund."
                + (
                    f" Refund exceeds INR {ctx.refund_approval_threshold_inr:,.0f} and requires human approval."
                    if requires_human
                    else " Automated refund allowed within threshold."
                )
            ),
            max_refundable_inr=remaining,
            already_refunded_inr=already_refunded,
            requires_human_approval=requires_human,
            return_window_days=window_days,
            days_since_delivery=days_since_delivery,
        )

    return RefundEligibilityAssessment(
        eligible=True,
        reason_code="ELIGIBLE",
        explanation=(
            "Order satisfies return window and category policy."
            + (
                f" Refund exceeds INR {ctx.refund_approval_threshold_inr:,.0f} and requires human approval."
                if requires_human
                else ""
            )
        ),
        max_refundable_inr=remaining,
        already_refunded_inr=already_refunded,
        requires_human_approval=requires_human,
        return_window_days=window_days,
        days_since_delivery=days_since_delivery,
    )


def validate_refund_amount(
    ctx: ToolExecutionContext,
    order: Order,
    requested_amount: float,
    already_refunded_inr: float,
) -> None:
    """Enforce INR 5,000 approval threshold and order-value cap in code."""
    if requested_amount > ctx.refund_approval_threshold_inr:
        raise GuardrailViolation(
            code="REFUND_EXCEEDS_APPROVAL_THRESHOLD",
            message=(
                f"Refund of INR {requested_amount:,.2f} exceeds the automated approval limit of "
                f"INR {ctx.refund_approval_threshold_inr:,.2f} and must be escalated to a human reviewer."
            ),
            recoverable=True,
            suggested_action="Call create_escalation with high priority and summarize the eligibility check.",
        )

    remaining = round(max(0.0, order.total_inr - already_refunded_inr), 2)
    if requested_amount > remaining + 1e-6:
        raise GuardrailViolation(
            code="REFUND_EXCEEDS_ORDER_VALUE",
            message=(
                f"Requested refund of INR {requested_amount:,.2f} exceeds remaining refundable "
                f"balance of INR {remaining:,.2f} (order total INR {order.total_inr:,.2f})."
            ),
            recoverable=True,
            suggested_action=f"Retry with an amount <= {remaining:.2f} or escalate if disputed.",
        )
