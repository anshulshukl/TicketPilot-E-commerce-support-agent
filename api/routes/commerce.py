"""Commerce explorer and benchmark summary endpoints for the TicketPilot UI."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from api.dependencies import get_db
from scripts.seed_db import seed_sample_tickets
from ticketpilot.db.models import Customer, Escalation, Order, Refund, Ticket, Trace

router = APIRouter(prefix="/commerce", tags=["commerce"])


@router.get("/stats")
def get_commerce_stats(session: Annotated[Session, Depends(get_db)]) -> dict[str, Any]:
    """Return high-level counts across commerce and ticketing tables."""
    status_rows = session.execute(
        select(Order.status, func.count(Order.id)).group_by(Order.status)
    ).all()
    order_by_status = {status: int(cnt) for status, cnt in status_rows}

    return {
        "customers": int(session.scalar(select(func.count(Customer.id))) or 0),
        "orders": int(session.scalar(select(func.count(Order.id))) or 0),
        "high_value_orders": int(
            session.scalar(select(func.count(Order.id)).where(Order.is_high_value.is_(True))) or 0
        ),
        "refunds": int(session.scalar(select(func.count(Refund.id))) or 0),
        "tickets": int(session.scalar(select(func.count(Ticket.id))) or 0),
        "pending_escalations": int(
            session.scalar(
                select(func.count(Escalation.id)).where(Escalation.status == "pending")
            )
            or 0
        ),
        "traces": int(session.scalar(select(func.count(Trace.id))) or 0),
        "orders_by_status": order_by_status,
    }


@router.get("/orders")
def list_commerce_orders(
    session: Annotated[Session, Depends(get_db)],
    status: Annotated[str | None, Query()] = None,
    customer_id: Annotated[str | None, Query()] = None,
    high_value_only: Annotated[bool, Query()] = False,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[dict[str, Any]]:
    """Browse seeded orders with customer, item, and shipment details."""
    stmt = (
        select(Order)
        .options(
            selectinload(Order.customer),
            selectinload(Order.items),
            selectinload(Order.shipments),
        )
        .order_by(Order.created_at.desc())
        .limit(limit)
    )
    if status and status != "all":
        stmt = stmt.where(Order.status == status)
    if customer_id:
        stmt = stmt.where(Order.customer_id == customer_id)
    if high_value_only:
        stmt = stmt.where(Order.is_high_value.is_(True))

    orders = list(session.scalars(stmt).all())
    return [
        {
            "order_id": o.id,
            "customer_id": o.customer_id,
            "customer_name": o.customer.name if o.customer else "",
            "customer_tier": o.customer.tier if o.customer else "standard",
            "customer_city": o.customer.city if o.customer else "",
            "fraud_flag": bool(o.customer.fraud_flag) if o.customer else False,
            "status": o.status,
            "total_inr": o.total_inr,
            "payment_method": o.payment_method,
            "is_high_value": o.is_high_value,
            "items": [
                {
                    "product_name": it.product_name,
                    "category": it.category,
                    "unit_price_inr": it.unit_price_inr,
                    "is_refundable": it.is_refundable,
                }
                for it in o.items
            ],
            "shipments": [
                {
                    "carrier": sh.carrier,
                    "tracking_number": sh.tracking_number,
                    "status": sh.status,
                    "last_checkpoint": sh.last_checkpoint,
                }
                for sh in o.shipments
            ],
        }
        for o in orders
    ]


@router.get("/eval-summary")
def get_latest_eval_summary() -> dict[str, Any]:
    """Return the latest persisted evaluation summary JSON if present."""
    summary_path = Path("evals/latest_summary.json")
    if not summary_path.exists():
        return {"available": False}
    data = json.loads(summary_path.read_text(encoding="utf-8"))
    data["available"] = True
    return data


@router.post("/seed-demo")
def trigger_demo_seed(session: Annotated[Session, Depends(get_db)]) -> dict[str, int]:
    """Populate realistic sample tickets, escalations, and traces if not already present."""
    created = seed_sample_tickets(session)
    return {"created_sample_tickets": created}
