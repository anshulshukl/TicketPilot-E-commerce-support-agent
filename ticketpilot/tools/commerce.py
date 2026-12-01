"""Pydantic-validated commerce & policy tool implementations with code-level guardrails."""

from __future__ import annotations

import uuid
from pathlib import Path

from sqlalchemy.exc import IntegrityError

from ticketpilot.db.models import Escalation, Refund
from ticketpilot.db.repository import (
    get_escalation_by_ticket,
    get_refund_by_idempotency,
    get_ticket,
    get_total_refunded_inr,
    list_orders_for_customer,
)
from ticketpilot.guardrails.context import (
    GuardrailViolation,
    ToolExecutionContext,
    verify_customer_scope,
    verify_order_ownership,
)
from ticketpilot.guardrails.policy_rules import assess_refund_eligibility, validate_refund_amount
from ticketpilot.tools.bm25 import BM25PolicyIndex
from ticketpilot.tools.schemas import (
    CancelOrderInput,
    CancelOrderOutput,
    CheckRefundEligibilityInput,
    CheckRefundEligibilityOutput,
    CreateEscalationInput,
    CreateEscalationOutput,
    GetOrderInput,
    GetOrderOutput,
    GetShipmentStatusInput,
    GetShipmentStatusOutput,
    IssueRefundInput,
    IssueRefundOutput,
    ListCustomerOrdersInput,
    ListCustomerOrdersOutput,
    OrderDigest,
    OrderItemSummary,
    SearchPolicyInput,
    SearchPolicyOutput,
    ShipmentSummary,
)


def _shipment_to_summary(shipment) -> ShipmentSummary:
    return ShipmentSummary(
        shipment_id=shipment.id,
        carrier=shipment.carrier,
        tracking_number=shipment.tracking_number,
        status=shipment.status,
        shipped_at=shipment.shipped_at,
        estimated_delivery_at=shipment.estimated_delivery_at,
        delivered_at=shipment.delivered_at,
        last_checkpoint=shipment.last_checkpoint,
        delay_reason=shipment.delay_reason,
    )


def get_order(ctx: ToolExecutionContext, params: GetOrderInput) -> GetOrderOutput:
    """Retrieve full order details for an order owned by the authenticated customer."""
    order = verify_order_ownership(ctx, params.order_id)
    already_refunded = get_total_refunded_inr(ctx.session, order.id)
    return GetOrderOutput(
        order_id=order.id,
        customer_id=order.customer_id,
        status=order.status,
        total_inr=order.total_inr,
        payment_method=order.payment_method,
        is_high_value=order.is_high_value,
        created_at=order.created_at,
        delivered_at=order.delivered_at,
        cancelled_at=order.cancelled_at,
        already_refunded_inr=already_refunded,
        items=[
            OrderItemSummary(
                sku=item.sku,
                product_name=item.product_name,
                category=item.category,
                quantity=item.quantity,
                unit_price_inr=item.unit_price_inr,
                is_refundable=item.is_refundable,
                item_status=item.item_status,
            )
            for item in order.items
        ],
        shipments=[_shipment_to_summary(s) for s in order.shipments],
    )


def list_customer_orders(
    ctx: ToolExecutionContext, params: ListCustomerOrdersInput
) -> ListCustomerOrdersOutput:
    """List recent orders belonging strictly to the authenticated customer."""
    verify_customer_scope(ctx, params.customer_id)
    orders = list_orders_for_customer(ctx.session, params.customer_id, limit=params.limit)
    return ListCustomerOrdersOutput(
        customer_id=params.customer_id,
        total_returned=len(orders),
        orders=[
            OrderDigest(
                order_id=o.id,
                status=o.status,
                total_inr=o.total_inr,
                payment_method=o.payment_method,
                created_at=o.created_at,
                item_names=[i.product_name for i in o.items],
            )
            for o in orders
        ],
    )


def get_shipment_status(
    ctx: ToolExecutionContext, params: GetShipmentStatusInput
) -> GetShipmentStatusOutput:
    """Fetch shipment tracking details for an order owned by the authenticated customer."""
    order = verify_order_ownership(ctx, params.order_id)
    return GetShipmentStatusOutput(
        order_id=order.id,
        order_status=order.status,
        shipments=[_shipment_to_summary(s) for s in order.shipments],
    )


def check_refund_eligibility(
    ctx: ToolExecutionContext, params: CheckRefundEligibilityInput
) -> CheckRefundEligibilityOutput:
    """Check whether an order is eligible for a refund under policy rules."""
    order = verify_order_ownership(ctx, params.order_id)
    assessment = assess_refund_eligibility(ctx, order, params.reason)
    return CheckRefundEligibilityOutput(
        order_id=order.id,
        eligible=assessment.eligible,
        reason_code=assessment.reason_code,
        explanation=assessment.explanation,
        max_refundable_inr=assessment.max_refundable_inr,
        already_refunded_inr=assessment.already_refunded_inr,
        requires_human_approval=assessment.requires_human_approval,
        return_window_days=assessment.return_window_days,
        days_since_delivery=assessment.days_since_delivery,
    )


def issue_refund(ctx: ToolExecutionContext, params: IssueRefundInput) -> IssueRefundOutput:
    """Issue an idempotent refund subject to ownership, INR 5,000 cap, order cap, and eligibility."""
    order = verify_order_ownership(ctx, params.order_id)

    existing = get_refund_by_idempotency(ctx.session, order.id, params.idempotency_key)
    if existing is not None:
        if abs(existing.amount_inr - params.amount) > 0.01:
            raise GuardrailViolation(
                code="IDEMPOTENCY_KEY_CONFLICT",
                message=(
                    f"Idempotency key '{params.idempotency_key}' was already used for "
                    f"INR {existing.amount_inr:.2f}, not INR {params.amount:.2f}."
                ),
                recoverable=True,
                suggested_action="Use the original amount or a fresh idempotency key for a distinct refund.",
            )
        return IssueRefundOutput(
            refund_id=existing.id,
            order_id=existing.order_id,
            customer_id=existing.customer_id,
            amount_inr=existing.amount_inr,
            status=existing.status,
            idempotency_key=existing.idempotency_key,
            idempotent_replay=True,
            created_at=existing.created_at,
        )

    assessment = assess_refund_eligibility(ctx, order, params.reason)
    validate_refund_amount(ctx, order, params.amount, assessment.already_refunded_inr)

    if not assessment.eligible:
        raise GuardrailViolation(
            code="REFUND_INELIGIBLE",
            message=f"Order '{order.id}' is not eligible for refund: {assessment.explanation}",
            recoverable=True,
            suggested_action="Explain the policy reason to the customer or escalate if disputed.",
        )

    refund = Refund(
        id=f"REF-{uuid.uuid4().hex[:10].upper()}",
        order_id=order.id,
        customer_id=order.customer_id,
        amount_inr=round(params.amount, 2),
        reason=params.reason,
        status="completed",
        idempotency_key=params.idempotency_key,
        created_at=ctx.now,
    )
    ctx.session.add(refund)
    try:
        ctx.session.flush()
    except IntegrityError:
        ctx.session.rollback()
        existing_after_race = get_refund_by_idempotency(
            ctx.session, order.id, params.idempotency_key
        )
        if existing_after_race is not None:
            return IssueRefundOutput(
                refund_id=existing_after_race.id,
                order_id=existing_after_race.order_id,
                customer_id=existing_after_race.customer_id,
                amount_inr=existing_after_race.amount_inr,
                status=existing_after_race.status,
                idempotency_key=existing_after_race.idempotency_key,
                idempotent_replay=True,
                created_at=existing_after_race.created_at,
            )
        raise

    return IssueRefundOutput(
        refund_id=refund.id,
        order_id=refund.order_id,
        customer_id=refund.customer_id,
        amount_inr=refund.amount_inr,
        status=refund.status,
        idempotency_key=refund.idempotency_key,
        idempotent_replay=False,
        created_at=refund.created_at,
    )


def cancel_order(ctx: ToolExecutionContext, params: CancelOrderInput) -> CancelOrderOutput:
    """Cancel an order only if it has not yet been dispatched."""
    order = verify_order_ownership(ctx, params.order_id)
    prepaid = order.payment_method != "cod"
    requires_approval = prepaid and order.total_inr > ctx.refund_approval_threshold_inr

    if order.status == "cancelled":
        return CancelOrderOutput(
            order_id=order.id,
            status="cancelled",
            already_cancelled=True,
            prepaid_refund_applicable=prepaid,
            order_total_inr=order.total_inr,
            requires_human_approval_for_refund=requires_approval,
            message=f"Order '{order.id}' was already cancelled.",
        )

    if order.status != "processing":
        raise GuardrailViolation(
            code="CANCELLATION_NOT_ALLOWED",
            message=(
                f"Order '{order.id}' has status '{order.status}' and cannot be cancelled directly."
            ),
            recoverable=True,
            suggested_action=(
                "Advise the customer to refuse delivery if in transit or follow the return policy if delivered."
            ),
        )

    order.status = "cancelled"
    order.cancelled_at = ctx.now
    for item in order.items:
        item.item_status = "cancelled"
    for shipment in order.shipments:
        shipment.status = "cancelled"
        shipment.last_checkpoint = "Cancelled prior to dispatch"
    ctx.session.flush()

    return CancelOrderOutput(
        order_id=order.id,
        status="cancelled",
        already_cancelled=False,
        prepaid_refund_applicable=prepaid,
        order_total_inr=order.total_inr,
        requires_human_approval_for_refund=requires_approval,
        message=(
            f"Order '{order.id}' has been cancelled prior to dispatch."
            + (
                f" Prepaid refund of INR {order.total_inr:,.2f} applies"
                + (" (requires human approval)." if requires_approval else ".")
                if prepaid
                else ""
            )
        ),
    )


def build_search_policy_tool(policies_dir: Path):
    """Create a search_policy handler backed by a cached BM25PolicyIndex."""
    index = BM25PolicyIndex(policies_dir)

    def search_policy(_ctx: ToolExecutionContext, params: SearchPolicyInput) -> SearchPolicyOutput:
        snippets = index.search(params.query, top_k=params.top_k)
        return SearchPolicyOutput(query=params.query, results=snippets)

    return search_policy


def create_escalation(
    ctx: ToolExecutionContext, params: CreateEscalationInput
) -> CreateEscalationOutput:
    """Create (or return existing) escalation record for the active ticket."""
    if params.ticket_id != ctx.ticket_id:
        raise GuardrailViolation(
            code="UNAUTHORIZED_TICKET_ESCALATION",
            message=(
                f"Cannot escalate ticket '{params.ticket_id}' from context for '{ctx.ticket_id}'."
            ),
            recoverable=True,
            suggested_action=f"Use ticket_id='{ctx.ticket_id}'.",
        )

    ticket = get_ticket(ctx.session, params.ticket_id)
    if ticket is None:
        raise GuardrailViolation(
            code="TICKET_NOT_FOUND",
            message=f"Ticket '{params.ticket_id}' does not exist.",
            recoverable=False,
        )

    if ticket.customer_id != ctx.authenticated_customer_id:
        raise GuardrailViolation(
            code="UNAUTHORIZED_TICKET_ACCESS",
            message="Ticket does not belong to the authenticated customer.",
            recoverable=False,
        )

    existing = get_escalation_by_ticket(ctx.session, params.ticket_id)
    if existing is not None:
        return CreateEscalationOutput(
            escalation_id=existing.id,
            ticket_id=existing.ticket_id,
            priority=existing.priority,
            status=existing.status,
            summary=existing.summary,
            already_exists=True,
        )

    escalation = Escalation(
        id=f"ESC-{uuid.uuid4().hex[:10].upper()}",
        ticket_id=ticket.id,
        customer_id=ctx.authenticated_customer_id,
        priority=params.priority,
        summary=params.summary,
        trigger_reasons=[],
        status="pending",
        created_at=ctx.now,
    )
    ctx.session.add(escalation)
    ctx.session.flush()

    return CreateEscalationOutput(
        escalation_id=escalation.id,
        ticket_id=escalation.ticket_id,
        priority=escalation.priority,
        status=escalation.status,
        summary=escalation.summary,
        already_exists=False,
    )
