"""Typed repository helpers for commerce, ticketing, and trace operations."""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from ticketpilot.db.models import (
    Customer,
    Escalation,
    Order,
    Refund,
    Shipment,
    Ticket,
    Trace,
)


def get_customer(session: Session, customer_id: str) -> Customer | None:
    """Fetch a customer by ID."""
    return session.get(Customer, customer_id)


def get_order_with_details(session: Session, order_id: str) -> Order | None:
    """Fetch an order along with its items, shipments, and refunds."""
    stmt = (
        select(Order)
        .where(Order.id == order_id)
        .options(
            selectinload(Order.items),
            selectinload(Order.shipments),
            selectinload(Order.refunds),
        )
    )
    return session.scalar(stmt)


def list_orders_for_customer(session: Session, customer_id: str, limit: int = 20) -> list[Order]:
    """List recent orders belonging to a specific customer."""
    stmt = (
        select(Order)
        .where(Order.customer_id == customer_id)
        .options(selectinload(Order.items), selectinload(Order.shipments))
        .order_by(Order.created_at.desc())
        .limit(limit)
    )
    return list(session.scalars(stmt).all())


def get_shipments_for_order(session: Session, order_id: str) -> list[Shipment]:
    """Fetch all shipments associated with an order."""
    stmt = select(Shipment).where(Shipment.order_id == order_id).order_by(Shipment.id.asc())
    return list(session.scalars(stmt).all())


def get_refund_by_idempotency(
    session: Session, order_id: str, idempotency_key: str
) -> Refund | None:
    """Look up an existing refund for an order and idempotency key."""
    stmt = select(Refund).where(
        Refund.order_id == order_id,
        Refund.idempotency_key == idempotency_key,
    )
    return session.scalar(stmt)


def get_total_refunded_inr(session: Session, order_id: str) -> float:
    """Return cumulative completed/pending refund amount in INR for an order."""
    stmt = select(func.coalesce(func.sum(Refund.amount_inr), 0.0)).where(
        Refund.order_id == order_id,
        Refund.status.in_(["completed", "pending_approval"]),
    )
    total = session.scalar(stmt)
    return float(total or 0.0)


def get_ticket(session: Session, ticket_id: str) -> Ticket | None:
    """Fetch a ticket by ID with escalation and traces loaded."""
    stmt = (
        select(Ticket)
        .where(Ticket.id == ticket_id)
        .options(selectinload(Ticket.escalation), selectinload(Ticket.traces))
    )
    return session.scalar(stmt)


def get_escalation_by_ticket(session: Session, ticket_id: str) -> Escalation | None:
    """Fetch an escalation record for a ticket."""
    stmt = select(Escalation).where(Escalation.ticket_id == ticket_id)
    return session.scalar(stmt)


def list_pending_escalations(session: Session, limit: int = 100) -> list[Escalation]:
    """List pending escalations ordered by creation time."""
    stmt = (
        select(Escalation)
        .where(Escalation.status == "pending")
        .options(selectinload(Escalation.ticket))
        .order_by(Escalation.created_at.asc())
        .limit(limit)
    )
    return list(session.scalars(stmt).all())


def get_latest_trace_for_ticket(session: Session, ticket_id: str) -> Trace | None:
    """Return the most recent trace persisted for a ticket."""
    stmt = (
        select(Trace)
        .where(Trace.ticket_id == ticket_id)
        .order_by(Trace.created_at.desc())
        .limit(1)
    )
    return session.scalar(stmt)
