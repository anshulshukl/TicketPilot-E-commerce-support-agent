"""Trace inspection and prompt-version comparison endpoints."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from api.dependencies import get_db
from ticketpilot.tracing.recorder import (
    compare_prompt_versions,
    find_trace,
    list_traces,
    trace_to_view,
)
from ticketpilot.tracing.schemas import PromptVersionStats, TraceRecordView

router = APIRouter(prefix="/traces", tags=["traces"])


@router.get("", response_model=list[TraceRecordView])
def list_all_traces(
    session: Annotated[Session, Depends(get_db)],
    prompt_version: Annotated[str | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> list[TraceRecordView]:
    """List persisted execution traces, optionally filtered by prompt_version."""
    rows = list_traces(session, prompt_version=prompt_version, limit=limit)
    return [trace_to_view(r) for r in rows]


@router.get("/compare", response_model=list[PromptVersionStats])
def compare_prompts(session: Annotated[Session, Depends(get_db)]) -> list[PromptVersionStats]:
    """Compare aggregated latency, tokens, cost, and decision counts per prompt_version."""
    return compare_prompt_versions(session)


@router.get("/{identifier}", response_model=TraceRecordView)
def get_trace_by_id(
    identifier: str, session: Annotated[Session, Depends(get_db)]
) -> TraceRecordView:
    """Retrieve a trace by trace_id (TRC-...) or ticket_id (TKT-...)."""
    trace = find_trace(session, identifier)
    if trace is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Trace not found for '{identifier}'.",
        )
    return trace_to_view(trace)
