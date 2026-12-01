"""Tests for execution trace persistence, prompt-version comparison, API routes, and CLI."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from api.dependencies import get_llm_provider
from api.main import create_app
from ticketpilot.agent.loop import TicketPilotAgent
from ticketpilot.config import Settings
from ticketpilot.db.models import Order, OrderItem, Ticket
from ticketpilot.guardrails.context import ToolExecutionContext
from ticketpilot.llm.base import LLMResponse, TokenUsage, ToolCallRequest
from ticketpilot.llm.fake import FakeLLMProvider
from ticketpilot.tools.registry import ToolRegistry
from ticketpilot.trace import main as trace_cli_main
from ticketpilot.tracing.recorder import compare_prompt_versions, find_trace, persist_trace


def _create_sample_order_and_ticket(
    session: Session, *, order_id: str, ticket_id: str, total_inr: float = 1499.0
) -> Ticket:
    now = datetime.now(UTC)
    if session.get(Order, order_id) is None:
        session.add(
            Order(
                id=order_id,
                customer_id="CUST-0001",
                status="damaged",
                total_inr=total_inr,
                payment_method="upi",
                is_high_value=total_inr > 5000.0,
                created_at=now - timedelta(days=4),
                delivered_at=now - timedelta(days=1),
            )
        )
        session.add(
            OrderItem(
                order_id=order_id,
                sku="SKU-TRC-1",
                product_name="Trace Test Item",
                category="fashion",
                quantity=1,
                unit_price_inr=total_inr,
                is_refundable=True,
                item_status="damaged",
            )
        )
    tkt = Ticket(
        id=ticket_id,
        customer_id="CUST-0001",
        order_id=order_id,
        subject="Damaged item",
        message="Damaged product received, refund please.",
        language="en",
        status="open",
    )
    session.add(tkt)
    session.flush()
    return tkt


def _fake_resolve_provider(order_id: str) -> FakeLLMProvider:
    return FakeLLMProvider(
        responses=[
            LLMResponse(
                content=json.dumps(
                    {
                        "intent": "damaged_item",
                        "urgency": "medium",
                        "sentiment": "neutral",
                        "language": "en",
                        "missing_info": [],
                        "summary": "Damaged product refund.",
                    }
                ),
                usage=TokenUsage(input_tokens=100, output_tokens=40, total_tokens=140),
                estimated_cost_usd=0.0001,
            ),
            LLMResponse(
                tool_calls=[
                    ToolCallRequest(
                        id="c1",
                        name="get_order",
                        arguments={"order_id": order_id},
                    )
                ],
                usage=TokenUsage(input_tokens=150, output_tokens=30, total_tokens=180),
                estimated_cost_usd=0.0002,
            ),
            LLMResponse(content="Checked order."),
            LLMResponse(
                content=json.dumps(
                    {
                        "decision": "auto_resolve",
                        "confidence": 0.9,
                        "actions_taken": [f"Checked {order_id}"],
                        "reasoning_summary": "Verified order.",
                        "draft_reply": "Checked your order.",
                        "policy_ambiguous": False,
                    }
                ),
                usage=TokenUsage(input_tokens=180, output_tokens=60, total_tokens=240),
                estimated_cost_usd=0.0003,
            ),
        ]
    )


def test_trace_persistence_and_prompt_version_comparison(seeded_session: Session) -> None:
    t1 = _create_sample_order_and_ticket(
        seeded_session, order_id="ORD-TRC-1", ticket_id="TKT-TRC-1"
    )
    t2 = _create_sample_order_and_ticket(
        seeded_session, order_id="ORD-TRC-2", ticket_id="TKT-TRC-2"
    )

    registry = ToolRegistry(Path("policies"))
    a1 = TicketPilotAgent(
        provider=_fake_resolve_provider("ORD-TRC-1"),
        registry=registry,
        prompt_version="v1.0.0",
    )
    r1 = a1.run(
        ToolExecutionContext(session=seeded_session, authenticated_customer_id="CUST-0001", ticket_id=t1.id),
        t1,
    )
    tr1 = persist_trace(seeded_session, r1)

    a2 = TicketPilotAgent(
        provider=_fake_resolve_provider("ORD-TRC-2"),
        registry=registry,
        prompt_version="v1.1.0",
    )
    r2 = a2.run(
        ToolExecutionContext(session=seeded_session, authenticated_customer_id="CUST-0001", ticket_id=t2.id),
        t2,
    )
    tr2 = persist_trace(seeded_session, r2)
    seeded_session.commit()

    assert tr1.prompt_version == "v1.0.0"
    assert tr2.prompt_version == "v1.1.0"
    assert tr1.total_tokens > 0
    assert len(tr1.trace_payload["llm_calls"]) >= 3
    assert len(tr1.trace_payload["tool_calls"]) == 1

    found_by_tkt = find_trace(seeded_session, t1.id)
    found_by_trc = find_trace(seeded_session, tr1.id)
    assert found_by_tkt is not None and found_by_trc is not None
    assert found_by_tkt.id == found_by_trc.id

    comparison = compare_prompt_versions(seeded_session)
    versions = {c.prompt_version: c for c in comparison}
    assert "v1.0.0" in versions and "v1.1.0" in versions
    assert versions["v1.0.0"].run_count == 1
    assert versions["v1.1.0"].run_count == 1


def test_trace_cli_and_api_endpoints(tmp_path: Path, capsys) -> None:
    db_path = tmp_path / "trace_cli.db"
    db_url = f"sqlite:///{db_path}"
    settings = Settings(database_url=db_url, policies_dir=Path("policies"), llm_provider="replay")
    provider = _fake_resolve_provider("ORD-10001")
    app = create_app(settings=settings, auto_seed=True)
    app.dependency_overrides[get_llm_provider] = lambda: provider

    with TestClient(app) as client:
        # Look up an order belonging to CUST-0001 via seeded DB
        with app.state.session_factory() as session:
            from ticketpilot.db.repository import list_orders_for_customer

            cust_orders = list_orders_for_customer(session, "CUST-0001", limit=1)
            order_id = cust_orders[0].id
        provider._queue = _fake_resolve_provider(order_id)._queue

        resp = client.post(
            "/tickets",
            json={
                "customer_id": "CUST-0001",
                "order_id": order_id,
                "subject": "Status check",
                "message": "Where is my order?",
            },
        )
        assert resp.status_code == 201
        ticket_id = resp.json()["ticket_id"]

        trace_resp = client.get(f"/tickets/{ticket_id}/trace")
        assert trace_resp.status_code == 200
        assert trace_resp.json()["ticket_id"] == ticket_id

        all_traces = client.get("/traces").json()
        assert len(all_traces) == 1

        compare = client.get("/traces/compare").json()
        assert len(compare) == 1
        assert compare[0]["prompt_version"] == settings.prompt_version

    # CLI lookup by ticket_id
    exit_code = trace_cli_main([ticket_id, "--database-url", db_url])
    assert exit_code == 0
    out = capsys.readouterr().out
    assert ticket_id in out
    assert "Prompt Version" in out

    # CLI compare flag
    cmp_code = trace_cli_main(["--compare", "--json", "--database-url", db_url])
    assert cmp_code == 0
    cmp_out = json.loads(capsys.readouterr().out)
    assert cmp_out[0]["run_count"] == 1

    # CLI missing ID exits 1
    miss_code = trace_cli_main(["TKT-DOES-NOT-EXIST", "--database-url", db_url])
    assert miss_code == 1
