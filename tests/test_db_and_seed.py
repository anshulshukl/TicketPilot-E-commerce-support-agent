"""Tests for database schema, repository helpers, policies, and Faker seeder."""

from __future__ import annotations

from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from scripts.seed_db import seed_database
from ticketpilot.db.models import Customer, Order, OrderItem, Refund, Shipment
from ticketpilot.db.repository import get_order_with_details, list_orders_for_customer


def test_seed_counts_and_scenarios(seeded_session: Session) -> None:
    customer_count = seeded_session.scalar(select(func.count(Customer.id)))
    order_count = seeded_session.scalar(select(func.count(Order.id)))
    item_count = seeded_session.scalar(select(func.count(OrderItem.id)))
    shipment_count = seeded_session.scalar(select(func.count(Shipment.id)))
    refund_count = seeded_session.scalar(select(func.count(Refund.id)))

    assert customer_count is not None and customer_count >= 200
    assert order_count is not None and order_count >= 500
    assert item_count is not None and item_count >= order_count
    assert shipment_count is not None and shipment_count >= order_count
    assert refund_count is not None and refund_count > 0

    statuses = set(seeded_session.scalars(select(Order.status).distinct()).all())
    assert {
        "delivered",
        "delayed",
        "lost",
        "damaged",
        "cancelled",
        "partially_shipped",
        "processing",
    }.issubset(statuses)


def test_seed_is_idempotent_without_reset(seeded_session: Session) -> None:
    counts = seed_database(seeded_session, reset=False)
    assert counts == {
        "customers": 0,
        "orders": 0,
        "order_items": 0,
        "shipments": 0,
        "refunds": 0,
    }


def test_repository_queries(seeded_session: Session) -> None:
    orders = list_orders_for_customer(seeded_session, "CUST-0001")
    assert len(orders) >= 1
    first = get_order_with_details(seeded_session, orders[0].id)
    assert first is not None
    assert len(first.items) >= 1
    assert len(first.shipments) >= 1


def test_policy_docs_exist_and_cover_threshold() -> None:
    policies_dir = Path("policies")
    expected_files = [
        "refund_policy.md",
        "shipping_sla.md",
        "cancellation_policy.md",
        "escalation_and_fraud.md",
    ]
    for name in expected_files:
        path = policies_dir / name
        assert path.exists(), f"Missing policy doc: {path}"
        assert path.read_text(encoding="utf-8").strip()

    refund_text = (policies_dir / "refund_policy.md").read_text(encoding="utf-8")
    assert "5,000" in refund_text
