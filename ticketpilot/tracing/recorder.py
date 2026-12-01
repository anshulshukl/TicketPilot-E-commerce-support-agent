"""Trace persistence, prompt-version comparison, and CLI formatting utilities."""

from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from ticketpilot.agent.schemas import AgentRunResult
from ticketpilot.db.models import Trace
from ticketpilot.tracing.schemas import PromptVersionStats, TracePayload, TraceRecordView


def persist_trace(session: Session, result: AgentRunResult) -> Trace:
    """Persist a complete execution trace for an AgentRunResult."""
    provider = result.llm_calls[0].provider if result.llm_calls else "unknown"
    model = result.llm_calls[0].model if result.llm_calls else "unknown"

    payload = TracePayload(
        ticket_id=result.ticket_id,
        prompt_version=result.prompt_version,
        triage=result.triage,
        decision=result.decision,
        confidence=result.confidence,
        actions_taken=result.actions_taken,
        reasoning_summary=result.reasoning_summary,
        escalation_reasons=result.escalation_reasons,
        injection_signals=result.injection_signals,
        leakage_redactions=result.leakage_redactions,
        llm_calls=result.llm_calls,
        tool_calls=result.tool_calls,
    )

    trace = Trace(
        id=f"TRC-{uuid.uuid4().hex[:10].upper()}",
        ticket_id=result.ticket_id,
        prompt_version=result.prompt_version,
        provider=provider,
        model=model,
        total_steps=result.total_steps,
        total_tokens=result.total_tokens,
        estimated_cost_usd=result.estimated_cost_usd,
        total_latency_ms=result.total_latency_ms,
        final_decision=result.decision,
        trace_payload=payload.model_dump(mode="json"),
        created_at=datetime.now(UTC),
    )
    session.add(trace)
    session.flush()
    return trace


def trace_to_view(trace: Trace) -> TraceRecordView:
    """Convert an ORM Trace row into a TraceRecordView."""
    return TraceRecordView(
        trace_id=trace.id,
        ticket_id=trace.ticket_id,
        prompt_version=trace.prompt_version,
        provider=trace.provider,
        model=trace.model,
        total_steps=trace.total_steps,
        total_tokens=trace.total_tokens,
        estimated_cost_usd=trace.estimated_cost_usd,
        total_latency_ms=trace.total_latency_ms,
        final_decision=trace.final_decision,
        created_at=trace.created_at,
        payload=trace.trace_payload,
    )


def find_trace(session: Session, identifier: str) -> Trace | None:
    """Find the most recent Trace matching either trace_id or ticket_id."""
    stmt = (
        select(Trace)
        .where((Trace.id == identifier) | (Trace.ticket_id == identifier))
        .order_by(Trace.created_at.desc())
        .limit(1)
    )
    return session.scalar(stmt)


def list_traces(
    session: Session, *, prompt_version: str | None = None, limit: int = 100
) -> list[Trace]:
    """List persisted traces ordered newest-first."""
    stmt = select(Trace).order_by(Trace.created_at.desc()).limit(limit)
    if prompt_version:
        stmt = stmt.where(Trace.prompt_version == prompt_version)
    return list(session.scalars(stmt).all())


def compare_prompt_versions(session: Session) -> list[PromptVersionStats]:
    """Aggregate execution metrics per prompt_version for side-by-side comparison."""
    traces = list(session.scalars(select(Trace).order_by(Trace.created_at.asc())).all())
    grouped: dict[str, list[Trace]] = defaultdict(list)
    for t in traces:
        grouped[t.prompt_version].append(t)

    stats: list[PromptVersionStats] = []
    for version, rows in sorted(grouped.items()):
        n = len(rows)
        auto_cnt = sum(1 for r in rows if r.final_decision == "auto_resolve")
        esc_cnt = sum(1 for r in rows if r.final_decision == "escalate")
        stats.append(
            PromptVersionStats(
                prompt_version=version,
                run_count=n,
                auto_resolve_count=auto_cnt,
                escalate_count=esc_cnt,
                avg_steps=round(sum(r.total_steps for r in rows) / n, 2),
                avg_tokens=round(sum(r.total_tokens for r in rows) / n, 2),
                avg_latency_ms=round(sum(r.total_latency_ms for r in rows) / n, 2),
                total_cost_usd=round(sum(r.estimated_cost_usd for r in rows), 6),
            )
        )
    return stats


def format_trace_text(view: TraceRecordView) -> str:
    """Format a TraceRecordView into a human-readable CLI report."""
    payload = view.payload
    lines = [
        f"Trace ID       : {view.trace_id}",
        f"Ticket ID      : {view.ticket_id}",
        f"Prompt Version : {view.prompt_version}",
        f"Provider/Model : {view.provider} / {view.model}",
        f"Decision       : {view.final_decision} (confidence={payload.get('confidence', 'n/a')})",
        f"Steps / Tokens : {view.total_steps} steps | {view.total_tokens} tokens | ${view.estimated_cost_usd:.6f}",
        f"Latency        : {view.total_latency_ms:.2f} ms",
        f"Reasoning      : {payload.get('reasoning_summary', '')}",
    ]
    reasons = payload.get("escalation_reasons") or []
    if reasons:
        lines.append(f"Escalation     : {', '.join(reasons)}")

    llm_calls = payload.get("llm_calls") or []
    lines.append(f"\nLLM Calls ({len(llm_calls)}):")
    for idx, call in enumerate(llm_calls, start=1):
        lines.append(
            f"  {idx}. [{call.get('step_name')}] model={call.get('model')} "
            f"tokens={call.get('total_tokens')} latency={call.get('latency_ms')}ms "
            f"cost=${call.get('estimated_cost_usd', 0.0):.6f} "
            f"tools={call.get('tool_calls_requested', [])}"
        )

    tool_calls = payload.get("tool_calls") or []
    lines.append(f"\nTool Calls ({len(tool_calls)}):")
    for idx, tc in enumerate(tool_calls, start=1):
        status = "OK" if tc.get("ok") else f"ERR:{tc.get('error_code')}"
        lines.append(
            f"  {idx}. step={tc.get('step')} {tc.get('tool_name')} args={tc.get('arguments')} -> {status}"
        )
    return "\n".join(lines)
