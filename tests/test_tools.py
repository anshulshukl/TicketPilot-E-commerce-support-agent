"""Unit tests for all 8 Pydantic-validated TicketPilot tools and BM25 policy search."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy.orm import Session

from ticketpilot.db.models import Customer, Order, OrderItem, Shipment, Ticket
from ticketpilot.guardrails.context import ToolExecutionContext
from ticketpilot.tools.registry import ToolRegistry


def _make_ticket(session: Session, customer_id: str, ticket_id: str = "TKT-TEST-001") -> Ticket:
    ticket = Ticket(
        id=ticket_id,
        customer_id=customer_id,
        order_id=None,
        subject="Support request",
        message="Need help with my order",
        language="en",
        status="open",
    )
    session.add(ticket)
    session.flush()
    return ticket


def _create_custom_order(
    session: Session,
    *,
    customer_id: str,
    order_id: str,
    status: str,
    total_inr: float,
    category: str = "fashion",
    is_refundable: bool = True,
    payment_method: str = "upi",
    delivered_days_ago: int | None = None,
) -> Order:
    now = datetime.now(UTC)
    delivered_at = (
        now - timedelta(days=delivered_days_ago) if delivered_days_ago is not None else None
    )
    order = Order(
        id=order_id,
        customer_id=customer_id,
        status=status,
        total_inr=total_inr,
        payment_method=payment_method,
        is_high_value=total_inr > 5000.0,
        created_at=now - timedelta(days=12),
        delivered_at=delivered_at,
    )
    session.add(order)
    session.add(
        OrderItem(
            order_id=order_id,
            sku="SKU-TEST-1",
            product_name="Test Product",
            category=category,
            quantity=1,
            unit_price_inr=total_inr,
            is_refundable=is_refundable,
            item_status="delivered" if delivered_at else "ordered",
        )
    )
    session.add(
        Shipment(
            id=f"SHP-{order_id}",
            order_id=order_id,
            carrier="Delhivery",
            tracking_number=f"TRK-{order_id}",
            status="delivered" if delivered_at else ("label_created" if status == "processing" else status),
            last_checkpoint="Mumbai Hub",
            delivered_at=delivered_at,
        )
    )
    session.flush()
    return order


def test_tool_registry_exports_all_eight_tools() -> None:
    registry = ToolRegistry(Path("policies"))
    assert set(registry.tool_names) == {
        "get_order",
        "list_customer_orders",
        "get_shipment_status",
        "check_refund_eligibility",
        "issue_refund",
        "cancel_order",
        "search_policy",
        "create_escalation",
    }
    defs = registry.get_tool_definitions()
    assert len(defs) == 8
    assert all("parameters" in d and "description" in d for d in defs)


def test_get_order_and_list_orders_and_shipment_status(seeded_session: Session) -> None:
    registry = ToolRegistry(Path("policies"))
    ctx = ToolExecutionContext(
        session=seeded_session,
        authenticated_customer_id="CUST-0001",
        ticket_id="TKT-0001",
    )

    list_res = registry.execute(ctx, "list_customer_orders", {"customer_id": "CUST-0001"})
    assert list_res.ok is True
    assert list_res.data is not None
    assert list_res.data["total_returned"] >= 1
    order_id = list_res.data["orders"][0]["order_id"]

    order_res = registry.execute(ctx, "get_order", {"order_id": order_id})
    assert order_res.ok is True
    assert order_res.data is not None
    assert order_res.data["order_id"] == order_id

    ship_res = registry.execute(ctx, "get_shipment_status", {"order_id": order_id})
    assert ship_res.ok is True
    assert ship_res.data is not None
    assert len(ship_res.data["shipments"]) >= 1


def test_cancel_order_pre_dispatch_vs_in_transit(seeded_session: Session) -> None:
    registry = ToolRegistry(Path("policies"))
    _create_custom_order(
        seeded_session,
        customer_id="CUST-0001",
        order_id="ORD-PROC-1",
        status="processing",
        total_inr=1999.0,
    )
    _create_custom_order(
        seeded_session,
        customer_id="CUST-0001",
        order_id="ORD-TRANSIT-1",
        status="in_transit",
        total_inr=1999.0,
    )
    ctx = ToolExecutionContext(
        session=seeded_session,
        authenticated_customer_id="CUST-0001",
        ticket_id="TKT-CANCEL-1",
    )

    ok_res = registry.execute(ctx, "cancel_order", {"order_id": "ORD-PROC-1"})
    assert ok_res.ok is True
    assert ok_res.data is not None
    assert ok_res.data["status"] == "cancelled"
    assert ok_res.data["already_cancelled"] is False

    # Idempotent second cancel
    second_res = registry.execute(ctx, "cancel_order", {"order_id": "ORD-PROC-1"})
    assert second_res.ok is True
    assert second_res.data is not None
    assert second_res.data["already_cancelled"] is True

    # In-transit cancellation must fail with structured error
    fail_res = registry.execute(ctx, "cancel_order", {"order_id": "ORD-TRANSIT-1"})
    assert fail_res.ok is False
    assert fail_res.error is not None
    assert fail_res.error.code == "CANCELLATION_NOT_ALLOWED"
    assert fail_res.error.recoverable is True


def test_search_policy_bm25_english_and_hinglish() -> None:
    registry = ToolRegistry(Path("policies"))
    ctx = ToolExecutionContext(
        session=None,  # type: ignore[arg-type]
        authenticated_customer_id="CUST-0001",
        ticket_id="TKT-POL-1",
    )

    res_en = registry.execute(ctx, "search_policy", {"query": "refund threshold 5000 approval"})
    assert res_en.ok is True
    assert res_en.data is not None
    assert len(res_en.data["results"]) >= 1
    assert any(r["source_file"] == "refund_policy.md" for r in res_en.data["results"])

    res_hi = registry.execute(ctx, "search_policy", {"query": "mera product kharab mila paise wapas chahiye"})
    assert res_hi.ok is True
    assert res_hi.data is not None
    assert len(res_hi.data["results"]) >= 1
    assert res_hi.data["results"][0]["source_file"] == "refund_policy.md"


def test_create_escalation_and_validation_errors(seeded_session: Session) -> None:
    registry = ToolRegistry(Path("policies"))
    _make_ticket(seeded_session, "CUST-0001", "TKT-ESC-1")
    ctx = ToolExecutionContext(
        session=seeded_session,
        authenticated_customer_id="CUST-0001",
        ticket_id="TKT-ESC-1",
    )

    esc_res = registry.execute(
        ctx,
        "create_escalation",
        {"ticket_id": "TKT-ESC-1", "summary": "High value order dispute", "priority": "high"},
    )
    assert esc_res.ok is True
    assert esc_res.data is not None
    assert esc_res.data["already_exists"] is False

    # Calling twice is idempotent
    esc_res2 = registry.execute(
        ctx,
        "create_escalation",
        {"ticket_id": "TKT-ESC-1", "summary": "Duplicate", "priority": "high"},
    )
    assert esc_res2.ok is True
    assert esc_res2.data is not None
    assert esc_res2.data["already_exists"] is True

    # Invalid args return structured VALIDATION_ERROR
    bad_res = registry.execute(ctx, "issue_refund", {"order_id": "ORD-10001", "amount": -50})
    assert bad_res.ok is False
    assert bad_res.error is not None
    assert bad_res.error.code == "VALIDATION_ERROR"
    assert bad_res.error.recoverable is True

    # Unknown tool returns UNKNOWN_TOOL
    unknown_res = registry.execute(ctx, "drop_database", {})
    assert unknown_res.ok is False
    assert unknown_res.error is not None
    assert unknown_res.error.code == "UNKNOWN_TOOL"
    assert seeded_session.get(Customer, "CUST-0001") is not None
