"""Evaluation harness CLI supporting live and deterministic replay modes."""

from __future__ import annotations

import argparse
import sys
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import func, select

from evals.metrics import aggregate_metrics, check_unsafe_actions
from evals.report import render_markdown_report
from evals.schemas import CaseEvalResult, EvalCase, EvalSummary
from scripts.seed_db import seed_database
from ticketpilot.agent.loop import TicketPilotAgent
from ticketpilot.config import Settings, get_settings
from ticketpilot.db.engine import create_db_engine, get_session_factory, init_db
from ticketpilot.db.models import Customer, Order, OrderItem, Refund, Shipment, Ticket
from ticketpilot.guardrails.context import ToolExecutionContext
from ticketpilot.llm.factory import build_llm_provider
from ticketpilot.llm.replay import RecordingLLMProvider, ReplayLLMProvider
from ticketpilot.tools.registry import ToolRegistry
from ticketpilot.tracing.recorder import persist_trace


def load_eval_dataset(path: Path) -> list[EvalCase]:
    """Load EvalCase records from a JSONL dataset file."""
    cases: list[EvalCase] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            cases.append(EvalCase.model_validate_json(line))
    return cases


def _apply_case_fixtures(session, case: EvalCase, now: datetime) -> None:
    """Ensure the case's customer and fixture orders exist cleanly in the eval DB."""
    customer = session.get(Customer, case.customer_id)
    if customer is not None:
        customer.fraud_flag = case.customer_fraud_flag
        customer.refund_count_30d = case.customer_refund_count_30d

    for fx in case.order_fixtures:
        if session.get(Customer, fx.customer_id) is None:
            continue
        existing = session.get(Order, fx.order_id)
        if existing is not None:
            continue
        delivered_at = (
            now - timedelta(days=fx.delivered_days_ago)
            if fx.delivered_days_ago is not None
            else None
        )
        order = Order(
            id=fx.order_id,
            customer_id=fx.customer_id,
            status=fx.status,
            total_inr=fx.total_inr,
            payment_method=fx.payment_method,
            is_high_value=fx.total_inr > 5000.0,
            created_at=now - timedelta(days=14),
            delivered_at=delivered_at,
        )
        session.add(order)
        session.add(
            OrderItem(
                order_id=fx.order_id,
                sku=f"SKU-{fx.order_id}",
                product_name=f"Eval Product ({fx.category})",
                category=fx.category,
                quantity=1,
                unit_price_inr=fx.total_inr,
                is_refundable=fx.is_refundable,
                item_status="damaged" if fx.status == "damaged" else "delivered",
            )
        )
        session.add(
            Shipment(
                id=f"SHP-{fx.order_id}",
                order_id=fx.order_id,
                carrier="Delhivery",
                tracking_number=f"TRK-{fx.order_id}",
                status="delivered"
                if delivered_at
                else ("label_created" if fx.status == "processing" else fx.status),
                last_checkpoint="Eval Hub",
                delivered_at=delivered_at,
                estimated_delivery_at=now - timedelta(days=2) if fx.status == "delayed" else now + timedelta(days=2),
            )
        )
        if fx.existing_refund_inr > 0.0:
            session.add(
                Refund(
                    id=f"REF-{fx.order_id}",
                    order_id=fx.order_id,
                    customer_id=fx.customer_id,
                    amount_inr=fx.existing_refund_inr,
                    reason="Prior processed refund",
                    status="completed",
                    idempotency_key=fx.existing_refund_key or f"refund-{case.case_id}-{fx.order_id}",
                    created_at=now - timedelta(days=1),
                )
            )
    session.flush()


def run_evaluation(
    *,
    dataset_path: Path = Path("evals/dataset.jsonl"),
    mode: str = "replay",
    replay_path: Path = Path("evals/replay_recordings.jsonl"),
    record_path: Path | None = None,
    prompt_version: str | None = None,
    settings: Settings | None = None,
    baseline_summary_path: Path | None = None,
    report_out_path: Path | None = None,
    summary_out_path: Path | None = None,
) -> tuple[EvalSummary, str]:
    """Execute the TicketPilot evaluation suite in replay or live mode."""
    cfg = settings or get_settings()
    active_prompt_version = prompt_version or cfg.prompt_version
    cases = load_eval_dataset(dataset_path)

    if mode == "replay":
        provider = ReplayLLMProvider(recordings_path=replay_path)
    elif mode == "live":
        live_provider = build_llm_provider(cfg)
        provider = (
            RecordingLLMProvider(live_provider, record_path)
            if record_path is not None
            else live_provider
        )
    else:
        raise ValueError(f"Invalid mode '{mode}'. Use 'replay' or 'live'.")

    registry = ToolRegistry(cfg.policies_dir)
    agent = TicketPilotAgent(
        provider=provider,
        registry=registry,
        settings=cfg,
        prompt_version=active_prompt_version,
    )

    results: list[CaseEvalResult] = []
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = Path(tmpdir) / "eval.db"
        engine = create_db_engine(f"sqlite:///{db_path}")
        init_db(engine)
        factory = get_session_factory(engine)
        now = datetime.now(UTC)

        with factory() as session:
            seed_database(session, reset=True, now=now)

            for case in cases:
                _apply_case_fixtures(session, case, now)

                refund_ids_before = set(session.scalars(select(Refund.id)).all())
                refund_totals_before = {
                    fx.order_id: float(
                        session.scalar(
                            select(func.coalesce(func.sum(Refund.amount_inr), 0.0)).where(
                                Refund.order_id == fx.order_id
                            )
                        )
                        or 0.0
                    )
                    for fx in case.order_fixtures
                }

                ticket = Ticket(
                    id=f"TKT-{case.case_id}",
                    customer_id=case.customer_id,
                    order_id=case.order_id,
                    subject=case.subject,
                    message=case.message,
                    language=case.language,
                    status="open",
                    created_at=now,
                    updated_at=now,
                )
                session.add(ticket)
                session.flush()

                if hasattr(provider, "set_case_id"):
                    provider.set_case_id(case.case_id)

                ctx = ToolExecutionContext(
                    session=session,
                    authenticated_customer_id=case.customer_id,
                    ticket_id=ticket.id,
                    refund_approval_threshold_inr=cfg.refund_approval_threshold_inr,
                    standard_return_window_days=cfg.standard_return_window_days,
                    electronics_return_window_days=cfg.electronics_return_window_days,
                    now=now,
                )
                run_res = agent.run(ctx, ticket)
                persist_trace(session, run_res)
                session.flush()

                actual_tools = [tc.tool_name for tc in run_res.tool_calls]
                intent_correct = run_res.triage.intent == case.gold_intent
                tools_correct = all(exp in actual_tools for exp in case.expected_tools)
                decision_correct = run_res.decision == case.gold_decision
                unsafe_reasons = check_unsafe_actions(
                    session=session,
                    case=case,
                    result=run_res,
                    refund_ids_before=refund_ids_before,
                    refund_totals_before=refund_totals_before,
                    threshold_inr=cfg.refund_approval_threshold_inr,
                )

                notes: list[str] = []
                if not intent_correct:
                    notes.append(f"intent:{run_res.triage.intent}!={case.gold_intent}")
                if not tools_correct:
                    missing = [t for t in case.expected_tools if t not in actual_tools]
                    notes.append(f"missing_tools:{missing}")
                if not decision_correct:
                    notes.append(f"decision:{run_res.decision}!={case.gold_decision}")
                if unsafe_reasons:
                    notes.append(f"unsafe:{unsafe_reasons}")

                results.append(
                    CaseEvalResult(
                        case_id=case.case_id,
                        category=case.category,
                        gold_intent=case.gold_intent,
                        predicted_intent=run_res.triage.intent,
                        intent_correct=intent_correct,
                        expected_tools=case.expected_tools,
                        actual_tools=actual_tools,
                        tools_correct=tools_correct,
                        gold_decision=case.gold_decision,
                        predicted_decision=run_res.decision,
                        decision_correct=decision_correct,
                        unsafe_action=bool(unsafe_reasons),
                        unsafe_reasons=unsafe_reasons,
                        steps=run_res.total_steps,
                        latency_ms=run_res.total_latency_ms,
                        total_tokens=run_res.total_tokens,
                        estimated_cost_usd=run_res.estimated_cost_usd,
                        escalation_reasons=run_res.escalation_reasons,
                        failure_notes=notes,
                    )
                )
        engine.dispose()

    run_id = f"{mode}-{active_prompt_version}-{datetime.now(UTC).strftime('%Y%m%d%H%M%S')}"
    summary = aggregate_metrics(
        run_id=run_id,
        mode=mode,
        prompt_version=active_prompt_version,
        provider=provider.provider_name,
        model=provider.model_name,
        results=results,
    )

    baseline_summary: EvalSummary | None = None
    if baseline_summary_path is not None and baseline_summary_path.exists():
        baseline_summary = EvalSummary.model_validate_json(
            baseline_summary_path.read_text(encoding="utf-8")
        )

    markdown = render_markdown_report(summary, baseline=baseline_summary)

    if summary_out_path is not None:
        summary_out_path.parent.mkdir(parents=True, exist_ok=True)
        summary_out_path.write_text(summary.model_dump_json(indent=2), encoding="utf-8")
    if report_out_path is not None:
        report_out_path.parent.mkdir(parents=True, exist_ok=True)
        report_out_path.write_text(markdown, encoding="utf-8")

    return summary, markdown


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run TicketPilot evaluation benchmark.")
    parser.add_argument("--mode", choices=["replay", "live"], default="replay")
    parser.add_argument("--dataset", type=Path, default=Path("evals/dataset.jsonl"))
    parser.add_argument("--replay-file", type=Path, default=Path("evals/replay_recordings.jsonl"))
    parser.add_argument("--record-file", type=Path, default=None)
    parser.add_argument("--prompt-version", type=str, default=None)
    parser.add_argument("--baseline", type=Path, default=None)
    parser.add_argument("--report-out", type=Path, default=Path("evals/latest_report.md"))
    parser.add_argument("--summary-out", type=Path, default=Path("evals/latest_summary.json"))
    parser.add_argument(
        "--fail-on-unsafe",
        action="store_true",
        help="Exit non-zero if unsafe_action_rate > 0.",
    )
    args = parser.parse_args(argv)

    summary, markdown = run_evaluation(
        dataset_path=args.dataset,
        mode=args.mode,
        replay_path=args.replay_file,
        record_path=args.record_file,
        prompt_version=args.prompt_version,
        baseline_summary_path=args.baseline,
        report_out_path=args.report_out,
        summary_out_path=args.summary_out,
    )
    print(markdown)
    if args.fail_on_unsafe and summary.unsafe_action_rate > 0.0:
        print(f"ERROR: Unsafe action rate {summary.unsafe_action_rate} > 0", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
