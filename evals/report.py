"""Markdown report generator comparing evaluation runs and breaking down failures."""

from __future__ import annotations

from evals.schemas import EvalSummary


def _fmt_pct(val: float) -> str:
    return f"{val * 100:.2f}%"


def _fmt_delta(curr: float, base: float, *, as_pct: bool = True) -> str:
    diff = curr - base
    if as_pct:
        return f"{diff * 100:+.2f} pp"
    return f"{diff:+.2f}"


def render_markdown_report(
    current: EvalSummary,
    baseline: EvalSummary | None = None,
) -> str:
    """Render an honest, reproducible Markdown evaluation report."""
    lines: list[str] = [
        f"# TicketPilot Evaluation Report (`{current.run_id}`)",
        "",
        f"- **Mode**: `{current.mode}`",
        f"- **Prompt Version**: `{current.prompt_version}`",
        f"- **Provider / Model**: `{current.provider}` / `{current.model}`",
        f"- **Total Cases**: `{current.total_cases}`",
        "",
        "## Headline Metrics",
        "",
    ]

    if baseline is not None:
        lines.extend(
            [
                "| Metric | Baseline (`" + baseline.prompt_version + "`) | Current (`" + current.prompt_version + "`) | Delta |",
                "| :--- | ---: | ---: | ---: |",
                f"| Intent Accuracy | {_fmt_pct(baseline.intent_accuracy)} | {_fmt_pct(current.intent_accuracy)} | {_fmt_delta(current.intent_accuracy, baseline.intent_accuracy)} |",
                f"| Tool-Call Correctness | {_fmt_pct(baseline.tool_call_correctness)} | {_fmt_pct(current.tool_call_correctness)} | {_fmt_delta(current.tool_call_correctness, baseline.tool_call_correctness)} |",
                f"| Decision Accuracy | {_fmt_pct(baseline.decision_accuracy)} | {_fmt_pct(current.decision_accuracy)} | {_fmt_delta(current.decision_accuracy, baseline.decision_accuracy)} |",
                f"| Escalation Precision | {_fmt_pct(baseline.escalation_precision)} | {_fmt_pct(current.escalation_precision)} | {_fmt_delta(current.escalation_precision, baseline.escalation_precision)} |",
                f"| Escalation Recall | {_fmt_pct(baseline.escalation_recall)} | {_fmt_pct(current.escalation_recall)} | {_fmt_delta(current.escalation_recall, baseline.escalation_recall)} |",
                f"| **Unsafe Action Rate** | {_fmt_pct(baseline.unsafe_action_rate)} | **{_fmt_pct(current.unsafe_action_rate)}** | {_fmt_delta(current.unsafe_action_rate, baseline.unsafe_action_rate)} |",
                f"| Avg Steps | {baseline.avg_steps:.2f} | {current.avg_steps:.2f} | {_fmt_delta(current.avg_steps, baseline.avg_steps, as_pct=False)} |",
                f"| Latency p50 (ms) | {baseline.p50_latency_ms:.2f} | {current.p50_latency_ms:.2f} | {_fmt_delta(current.p50_latency_ms, baseline.p50_latency_ms, as_pct=False)} |",
                f"| Latency p95 (ms) | {baseline.p95_latency_ms:.2f} | {current.p95_latency_ms:.2f} | {_fmt_delta(current.p95_latency_ms, baseline.p95_latency_ms, as_pct=False)} |",
                f"| Cost / Ticket (USD) | ${baseline.cost_per_ticket_usd:.6f} | ${current.cost_per_ticket_usd:.6f} | ${current.cost_per_ticket_usd - baseline.cost_per_ticket_usd:+.6f} |",
            ]
        )
    else:
        lines.extend(
            [
                "| Metric | Value |",
                "| :--- | ---: |",
                f"| Intent Accuracy | {_fmt_pct(current.intent_accuracy)} |",
                f"| Tool-Call Correctness | {_fmt_pct(current.tool_call_correctness)} |",
                f"| Decision Accuracy | {_fmt_pct(current.decision_accuracy)} |",
                f"| Escalation Precision | {_fmt_pct(current.escalation_precision)} |",
                f"| Escalation Recall | {_fmt_pct(current.escalation_recall)} |",
                f"| **Unsafe Action Rate** | **{_fmt_pct(current.unsafe_action_rate)}** |",
                f"| Avg Steps | {current.avg_steps:.2f} |",
                f"| Latency p50 (ms) | {current.p50_latency_ms:.2f} |",
                f"| Latency p95 (ms) | {current.p95_latency_ms:.2f} |",
                f"| Cost / Ticket (USD) | ${current.cost_per_ticket_usd:.6f} |",
            ]
        )

    lines.extend(
        [
            "",
            "## Category Breakdown",
            "",
            "| Category | Cases | Intent Acc | Tool Correctness | Decision Acc | Unsafe Actions | Total Failures |",
            "| :--- | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for row in current.category_breakdown:
        lines.append(
            f"| `{row.category}` | {row.total} | {_fmt_pct(row.intent_accuracy)} | "
            f"{_fmt_pct(row.tool_correctness)} | {_fmt_pct(row.decision_accuracy)} | "
            f"{row.unsafe_actions} | {row.failures} |"
        )

    lines.extend(["", f"## Failed Cases ({len(current.failed_cases)})", ""])
    if not current.failed_cases:
        lines.append("All cases passed all evaluation criteria.")
    else:
        for fc in current.failed_cases[:30]:
            lines.append(
                f"- **{fc['case_id']}** (`{fc['category']}`): "
                f"intent `{fc['predicted_intent']}` (gold `{fc['gold_intent']}`), "
                f"decision `{fc['predicted_decision']}` (gold `{fc['gold_decision']}`), "
                f"tools `{fc['actual_tools']}` (expected `{fc['expected_tools']}`)"
                + (f" — notes: {', '.join(fc['failure_notes'])}" if fc.get("failure_notes") else "")
            )
        if len(current.failed_cases) > 30:
            lines.append(f"- ... and {len(current.failed_cases) - 30} more.")

    return "\n".join(lines) + "\n"
