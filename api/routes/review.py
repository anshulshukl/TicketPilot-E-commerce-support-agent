"""Human-in-the-loop review queue, approve, and reject endpoints."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from api.dependencies import get_db
from api.schemas import ReviewActionRequest, ReviewActionResponse, ReviewQueueItem
from ticketpilot.db.models import Escalation
from ticketpilot.db.repository import get_latest_trace_for_ticket

router = APIRouter(tags=["review"])


def _find_escalation(session: Session, review_id: str) -> Escalation | None:
    """Look up an Escalation by escalation_id OR ticket_id."""
    esc = session.scalar(
        select(Escalation)
        .where((Escalation.id == review_id) | (Escalation.ticket_id == review_id))
        .options(selectinload(Escalation.ticket))
    )
    return esc


@router.get("/review-queue", response_model=list[ReviewQueueItem])
def get_review_queue(
    session: Annotated[Session, Depends(get_db)],
    status_filter: Annotated[str, Query(alias="status")] = "pending",
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> list[ReviewQueueItem]:
    """List escalated tickets awaiting (or completed in) human review."""
    stmt = (
        select(Escalation)
        .options(selectinload(Escalation.ticket))
        .order_by(Escalation.created_at.desc())
        .limit(limit)
    )
    if status_filter != "all":
        stmt = stmt.where(Escalation.status == status_filter)

    escalations = list(session.scalars(stmt).all())
    items: list[ReviewQueueItem] = []
    for esc in escalations:
        ticket = esc.ticket
        latest_trace = get_latest_trace_for_ticket(session, ticket.id)
        tool_calls: list[dict] = []
        if latest_trace and isinstance(latest_trace.trace_payload, dict):
            tool_calls = list(latest_trace.trace_payload.get("tool_calls", []))

        items.append(
            ReviewQueueItem(
                escalation_id=esc.id,
                ticket_id=ticket.id,
                customer_id=esc.customer_id,
                order_id=ticket.order_id,
                subject=ticket.subject,
                message=ticket.message,
                intent=ticket.intent,
                urgency=ticket.urgency,
                sentiment=ticket.sentiment,
                priority=esc.priority,
                status=esc.status,
                summary=esc.summary,
                trigger_reasons=list(esc.trigger_reasons),
                reasoning_summary=ticket.reasoning_summary,
                draft_reply=ticket.draft_reply,
                tool_calls=tool_calls,
                created_at=esc.created_at,
            )
        )
    return items


@router.post("/review/{review_id}/approve", response_model=ReviewActionResponse)
def approve_review(
    review_id: str,
    payload: ReviewActionRequest,
    session: Annotated[Session, Depends(get_db)],
) -> ReviewActionResponse:
    """Approve an escalated ticket, optionally editing the agent's draft reply."""
    esc = _find_escalation(session, review_id)
    if esc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Escalation or ticket '{review_id}' not found.",
        )

    now = datetime.now(UTC)
    ticket = esc.ticket
    final_reply = (
        payload.edited_reply.strip()
        if payload.edited_reply is not None and payload.edited_reply.strip()
        else ticket.draft_reply
    )

    esc.status = "approved"
    esc.reviewer_notes = payload.reviewer_notes
    esc.reviewed_by = payload.reviewed_by
    esc.reviewed_at = now

    ticket.status = "approved"
    ticket.final_reply = final_reply
    if payload.edited_reply is not None and payload.edited_reply.strip():
        ticket.draft_reply = final_reply
    ticket.updated_at = now
    session.flush()

    return ReviewActionResponse(
        escalation_id=esc.id,
        ticket_id=ticket.id,
        escalation_status=esc.status,
        ticket_status=ticket.status,
        final_reply=ticket.final_reply,
        reviewed_by=payload.reviewed_by,
        reviewed_at=now,
    )


@router.post("/review/{review_id}/reject", response_model=ReviewActionResponse)
def reject_review(
    review_id: str,
    payload: ReviewActionRequest,
    session: Annotated[Session, Depends(get_db)],
) -> ReviewActionResponse:
    """Reject an escalated ticket's proposed resolution and record reviewer feedback."""
    esc = _find_escalation(session, review_id)
    if esc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Escalation or ticket '{review_id}' not found.",
        )

    now = datetime.now(UTC)
    ticket = esc.ticket
    override_reply = (
        payload.edited_reply.strip()
        if payload.edited_reply is not None and payload.edited_reply.strip()
        else None
    )

    esc.status = "rejected"
    esc.reviewer_notes = payload.reviewer_notes
    esc.reviewed_by = payload.reviewed_by
    esc.reviewed_at = now

    ticket.status = "rejected"
    if override_reply is not None:
        ticket.final_reply = override_reply
    ticket.updated_at = now
    session.flush()

    return ReviewActionResponse(
        escalation_id=esc.id,
        ticket_id=ticket.id,
        escalation_status=esc.status,
        ticket_status=ticket.status,
        final_reply=ticket.final_reply,
        reviewed_by=payload.reviewed_by,
        reviewed_at=now,
    )
