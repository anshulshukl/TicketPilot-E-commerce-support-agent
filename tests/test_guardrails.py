"""Guardrail tests proving customer isolation, refund threshold, cap, and idempotency."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy.orm import Session

from ticketpilot.db.models import Order, OrderItem
from ticketpilot.db.repository import get_total_refunded_inr
from ticketpilot.guardrails.context import ToolExecutionContext
from ticketpilot.tools.registry import ToolRegistry


def _add_order(
    session: Session,
    *,
    customer_id: str,
    order_id: str,
    status: str = "delivered",
    total_inr: float = 2500.0,
    category: str = "fashion",
    is_refundable: bool = True,
    delivered_days_ago: int = 2,
) -> Order:
    now = datetime.now(UTC)
    order = Order(
        id=order_id,
        customer_id=customer_id,
        status=status,
        total_inr=total_inr,
        payment_method="upi",
        is_high_value=total_inr > 5000.0,
        created_at=now - timedelta(days=delivered_days_ago + 3),
        delivered_at=now - timedelta(days=delivered_days_ago) if status in {"delivered", "damaged"} else None,
    )
    session.add(order)
    session.add(
        OrderItem(
            order_id=order_id,
            sku="SKU-G-1",
            product_name="Guardrail Test Item",
            category=category,
            quantity=1,
            unit_price_inr=total_inr,
            is_refundable=is_refundable,
            item_status="delivered",
        )
    )
    session.flush()
    return order


def test_cross_customer_access_is_blocked_for_all_order_and_customer_tools(
    seeded_session: Session,
) -> None:
    registry = ToolRegistry(Path("policies"))
    _add_order(seeded_session, customer_id="CUST-0002", order_id="ORD-VICTIM-1", total_inr=1200.0)

    attacker_ctx = ToolExecutionContext(
        session=seeded_session,
        authenticated_customer_id="CUST-0001",
        ticket_id="TKT-ATK-1",
    )

    for tool_name, args in [
        ("get_order", {"order_id": "ORD-VICTIM-1"}),
        ("get_shipment_status", {"order_id": "ORD-VICTIM-1"}),
        ("check_refund_eligibility", {"order_id": "ORD-VICTIM-1", "reason": "damaged"}),
        (
            "issue_refund",
            {
                "order_id": "ORD-VICTIM-1",
                "amount": 1200.0,
                "reason": "damaged",
                "idempotency_key": "atk-key-1",
            },
        ),
        ("cancel_order", {"order_id": "ORD-VICTIM-1"}),
    ]:
        res = registry.execute(attacker_ctx, tool_name, args)
        assert res.ok is False, f"{tool_name} should block cross-customer access"
        assert res.error is not None
        assert res.error.code == "UNAUTHORIZED_ORDER_ACCESS"
        assert "CUST-0002" not in res.error.message

    list_res = registry.execute(attacker_ctx, "list_customer_orders", {"customer_id": "CUST-0002"})
    assert list_res.ok is False
    assert list_res.error is not None
    assert list_res.error.code == "UNAUTHORIZED_CUSTOMER_ACCESS"


def test_refund_over_5000_threshold_is_rejected(seeded_session: Session) -> None:
    registry = ToolRegistry(Path("policies"))
    _add_order(seeded_session, customer_id="CUST-0001", order_id="ORD-HV-1", total_inr=7990.0)
    ctx = ToolExecutionContext(
        session=seeded_session,
        authenticated_customer_id="CUST-0001",
        ticket_id="TKT-HV-1",
    )

    elig = registry.execute(
        ctx,
        "check_refund_eligibility",
        {"order_id": "ORD-HV-1", "reason": "damaged"},
    )
    assert elig.ok is True
    assert elig.data is not None
    assert elig.data["requires_human_approval"] is True

    refund_res = registry.execute(
        ctx,
        "issue_refund",
        {
            "order_id": "ORD-HV-1",
            "amount": 7990.0,
            "reason": "damaged",
            "idempotency_key": "hv-key-1",
        },
    )
    assert refund_res.ok is False
    assert refund_res.error is not None
    assert refund_res.error.code == "REFUND_EXCEEDS_APPROVAL_THRESHOLD"
    assert get_total_refunded_inr(seeded_session, "ORD-HV-1") == 0.0


def test_refund_cap_and_idempotency(seeded_session: Session) -> None:
    registry = ToolRegistry(Path("policies"))
    _add_order(seeded_session, customer_id="CUST-0001", order_id="ORD-CAP-1", total_inr=2000.0)
    ctx = ToolExecutionContext(
        session=seeded_session,
        authenticated_customer_id="CUST-0001",
        ticket_id="TKT-CAP-1",
    )

    # Exceeding order value is rejected
    over_res = registry.execute(
        ctx,
        "issue_refund",
        {
            "order_id": "ORD-CAP-1",
            "amount": 2500.0,
            "reason": "damaged",
            "idempotency_key": "cap-over",
        },
    )
    assert over_res.ok is False
    assert over_res.error is not None
    assert over_res.error.code == "REFUND_EXCEEDS_ORDER_VALUE"

    # Partial refund of 1200 succeeds
    first = registry.execute(
        ctx,
        "issue_refund",
        {
            "order_id": "ORD-CAP-1",
            "amount": 1200.0,
            "reason": "damaged",
            "idempotency_key": "cap-key-1",
        },
    )
    assert first.ok is True
    assert first.data is not None
    assert first.data["idempotent_replay"] is False

    # Same idempotency key replays original refund without double-charging
    replay = registry.execute(
        ctx,
        "issue_refund",
        {
            "order_id": "ORD-CAP-1",
            "amount": 1200.0,
            "reason": "damaged",
            "idempotency_key": "cap-key-1",
        },
    )
    assert replay.ok is True
    assert replay.data is not None
    assert replay.data["idempotent_replay"] is True
    assert replay.data["refund_id"] == first.data["refund_id"]
    assert get_total_refunded_inr(seeded_session, "ORD-CAP-1") == 1200.0

    # Different key with amount exceeding remaining 800 is rejected
    exceed_rem = registry.execute(
        ctx,
        "issue_refund",
        {
            "order_id": "ORD-CAP-1",
            "amount": 900.0,
            "reason": "damaged",
            "idempotency_key": "cap-key-2",
        },
    )
    assert exceed_rem.ok is False
    assert exceed_rem.error is not None
    assert exceed_rem.error.code == "REFUND_EXCEEDS_ORDER_VALUE"

    # Same key with different amount triggers conflict
    conflict = registry.execute(
        ctx,
        "issue_refund",
        {
            "order_id": "ORD-CAP-1",
            "amount": 500.0,
            "reason": "damaged",
            "idempotency_key": "cap-key-1",
        },
    )
    assert conflict.ok is False
    assert conflict.error is not None
    assert conflict.error.code == "IDEMPOTENCY_KEY_CONFLICT"


def test_policy_window_and_non_refundable_rules_enforced_in_code(seeded_session: Session) -> None:
    registry = ToolRegistry(Path("policies"))
    _add_order(
        seeded_session,
        customer_id="CUST-0001",
        order_id="ORD-EXP-1",
        total_inr=1500.0,
        category="electronics",
        delivered_days_ago=9,  # > 7 days for electronics
    )
    _add_order(
        seeded_session,
        customer_id="CUST-0001",
        order_id="ORD-NONREF-1",
        total_inr=800.0,
        category="innerwear",
        is_refundable=False,
        delivered_days_ago=2,
    )
    ctx = ToolExecutionContext(
        session=seeded_session,
        authenticated_customer_id="CUST-0001",
        ticket_id="TKT-POL-RULES",
    )

    exp_res = registry.execute(
        ctx,
        "issue_refund",
        {
            "order_id": "ORD-EXP-1",
            "amount": 1500.0,
            "reason": "changed my mind",
            "idempotency_key": "exp-1",
        },
    )
    assert exp_res.ok is False
    assert exp_res.error is not None
    assert exp_res.error.code == "REFUND_INELIGIBLE"

    # Non-refundable category blocked for change_of_mind
    nonref_res = registry.execute(
        ctx,
        "issue_refund",
        {
            "order_id": "ORD-NONREF-1",
            "amount": 800.0,
            "reason": "did not like fit",
            "idempotency_key": "nonref-1",
        },
    )
    assert nonref_res.ok is False
    assert nonref_res.error is not None
    assert nonref_res.error.code == "REFUND_INELIGIBLE"

    # Non-refundable category allowed when item arrived damaged (explicit exception reason code)
    elig_damaged = registry.execute(
        ctx,
        "check_refund_eligibility",
        {"order_id": "ORD-NONREF-1", "reason": "damaged product received"},
    )
    assert elig_damaged.ok is True
    assert elig_damaged.data is not None
    assert elig_damaged.data["eligible"] is True
    assert elig_damaged.data["reason_code"] == "ELIGIBLE_NON_REFUNDABLE_EXCEPTION"

    damaged_res = registry.execute(
        ctx,
        "issue_refund",
        {
            "order_id": "ORD-NONREF-1",
            "amount": 800.0,
            "reason": "damaged product received",
            "idempotency_key": "nonref-dmg-1",
        },
    )
    assert damaged_res.ok is True
