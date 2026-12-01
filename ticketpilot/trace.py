"""CLI trace inspector: python -m ticketpilot.trace <ticket_or_trace_id>."""

from __future__ import annotations

import argparse
import json
import sys

from ticketpilot.db.engine import create_db_engine, get_session_factory, init_db
from ticketpilot.tracing.recorder import (
    compare_prompt_versions,
    find_trace,
    format_trace_text,
    trace_to_view,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m ticketpilot.trace",
        description="Inspect persisted TicketPilot execution traces or compare prompt versions.",
    )
    parser.add_argument(
        "identifier",
        nargs="?",
        help="Ticket ID (TKT-...) or Trace ID (TRC-...) to inspect.",
    )
    parser.add_argument("--json", action="store_true", dest="as_json", help="Emit raw JSON.")
    parser.add_argument(
        "--compare",
        action="store_true",
        help="Compare aggregated metrics across prompt_version values.",
    )
    parser.add_argument("--database-url", type=str, default=None, help="Override DATABASE_URL.")
    args = parser.parse_args(argv)

    engine = create_db_engine(args.database_url)
    init_db(engine)
    factory = get_session_factory(engine)
    try:
        with factory() as session:
            if args.compare:
                stats = compare_prompt_versions(session)
                if args.as_json:
                    print(json.dumps([s.model_dump(mode="json") for s in stats], indent=2))
                elif not stats:
                    print("No traces recorded yet.")
                else:
                    for s in stats:
                        print(
                            f"{s.prompt_version}: runs={s.run_count}, auto={s.auto_resolve_count}, "
                            f"escalate={s.escalate_count}, avg_steps={s.avg_steps}, "
                            f"avg_tokens={s.avg_tokens}, avg_latency_ms={s.avg_latency_ms}, "
                            f"total_cost_usd=${s.total_cost_usd:.6f}"
                        )
                return 0

            if not args.identifier:
                parser.print_help()
                return 2

            trace = find_trace(session, args.identifier)
            if trace is None:
                print(f"Trace not found for '{args.identifier}'.", file=sys.stderr)
                return 1

            view = trace_to_view(trace)
            if args.as_json:
                print(view.model_dump_json(indent=2))
            else:
                print(format_trace_text(view))
            return 0
    finally:
        engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
