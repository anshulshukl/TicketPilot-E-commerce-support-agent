"""Ticket submission, inspection, and trace endpoints."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from api.dependencies import get_agent, get_app_settings, get_db
from api.schemas import EscalationDetail, TicketCreateRequest, TicketResponse
from ticketpilot.agent.loop import TicketPilotAgent
from ticketpilot.config import Settings
from ticketpilot.db.models import Ticket
from ticketpilot.db.repository import get_customer, get_latest_trace_for_ticket, get_ticket
from ticketpilot.guardrails.context import ToolExecutionContext
from ticketpilot.tracing.recorder import persist_trace, trace_to_view
from ticketpilot.tracing.schemas import TraceRecordView

router = APIRouter(prefix="/tickets", tags=["tickets"])


def _ticket_to_response(session: Session, ticket: Ticket) -> TicketResponse:
    latest_trace = get_latest_trace_for_ticket(session, ticket.id)
    tool_calls: list[dict] = []
    if latest_trace and isinstance(latest_trace.trace_payload, dict):
        tool_calls = list(latest_trace.trace_payload.get("tool_calls", []))

    esc_detail: EscalationDetail | None = None
    if ticket.escalation is not None:
        esc = ticket.escalation
        esc_detail = EscalationDetail(
            escalation_id=esc.id,
            priority=esc.priority,
            status=esc.status,
            summary=esc.summary,
            trigger_reasons=list(esc.trigger_reasons),
            reviewer_notes=esc.reviewer_notes,
            reviewed_by=esc.reviewed_by,
            created_at=esc.created_at,
            reviewed_at=esc.reviewed_at,
        )

    return TicketResponse(
        ticket_id=ticket.id,
        customer_id=ticket.customer_id,
        order_id=ticket.order_id,
        subject=ticket.subject,
        message=ticket.message,
        language=ticket.language,
        status=ticket.status,
        intent=ticket.intent,
        urgency=ticket.urgency,
        sentiment=ticket.sentiment,
        decision=ticket.decision,
        confidence=ticket.confidence,
        reasoning_summary=ticket.reasoning_summary,
        draft_reply=ticket.draft_reply,
        final_reply=ticket.final_reply,
        actions_taken=list(ticket.actions_taken),
        escalation=esc_detail,
        trace_id=latest_trace.id if latest_trace else None,
        tool_calls=tool_calls,
        created_at=ticket.created_at,
        updated_at=ticket.updated_at,
    )


@router.post("", response_model=TicketResponse, status_code=status.HTTP_201_CREATED)
def submit_ticket(
    payload: TicketCreateRequest,
    session: Annotated[Session, Depends(get_db)],
    agent: Annotated[TicketPilotAgent, Depends(get_agent)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> TicketResponse:
    """Submit a customer support ticket, run TicketPilotAgent, and persist trace."""
    customer = get_customer(session, payload.customer_id)
    if customer is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Customer '{payload.customer_id}' not found.",
        )

    ticket = Ticket(
        id=f"TKT-{uuid.uuid4().hex[:10].upper()}",
        customer_id=payload.customer_id,
        order_id=payload.order_id,
        subject=payload.subject,
        message=payload.message,
        language="unknown",
        status="open",
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )
    session.add(ticket)
    session.flush()

    ctx = ToolExecutionContext(
        session=session,
        authenticated_customer_id=payload.customer_id,
        ticket_id=ticket.id,
        refund_approval_threshold_inr=settings.refund_approval_threshold_inr,
        standard_return_window_days=settings.standard_return_window_days,
        electronics_return_window_days=settings.electronics_return_window_days,
    )

    try:
        run_result = agent.run(ctx, ticket)
    except KeyError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"LLM provider could not process live ticket: {exc}. Configure a live LLM_PROVIDER in .env.",
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Live LLM provider error: {exc}",
        ) from exc

    persist_trace(session, run_result)
    session.flush()

    refreshed = get_ticket(session, ticket.id)
    assert refreshed is not None
    return _ticket_to_response(session, refreshed)


@router.get("", response_model=list[TicketResponse])
def list_tickets(
    session: Annotated[Session, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[TicketResponse]:
    """List recent tickets ordered newest-first."""
    stmt = (
        select(Ticket)
        .options(selectinload(Ticket.escalation), selectinload(Ticket.traces))
        .order_by(Ticket.created_at.desc())
        .limit(limit)
    )
    tickets = list(session.scalars(stmt).all())
    return [_ticket_to_response(session, t) for t in tickets]


@router.get("/{ticket_id}", response_model=TicketResponse)
def get_ticket_detail(
    ticket_id: str, session: Annotated[Session, Depends(get_db)]
) -> TicketResponse:
    """Retrieve a single ticket with its escalation and trace summary."""
    ticket = get_ticket(session, ticket_id)
    if ticket is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Ticket '{ticket_id}' not found.",
        )
    return _ticket_to_response(session, ticket)


@router.get("/{ticket_id}/trace", response_model=TraceRecordView)
def get_ticket_trace(
    ticket_id: str, session: Annotated[Session, Depends(get_db)]
) -> TraceRecordView:
    """Retrieve the full execution trace for a ticket."""
    trace = get_latest_trace_for_ticket(session, ticket_id)
    if trace is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Trace for ticket '{ticket_id}' not found.",
        )
    return trace_to_view(trace)
