"""End-to-end FastAPI endpoint tests for TicketPilot human-in-the-loop workflow."""

from __future__ import annotations

import json
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api.dependencies import get_llm_provider
from api.main import create_app
from ticketpilot.config import Settings
from ticketpilot.db.models import Order, OrderItem, Shipment
from ticketpilot.llm.base import LLMResponse, ToolCallRequest
from ticketpilot.llm.fake import FakeLLMProvider


@pytest.fixture()
def api_client(tmp_path: Path) -> Generator[tuple[TestClient, FakeLLMProvider, object], None, None]:
    db_path = tmp_path / "api_test.db"
    settings = Settings(
        database_url=f"sqlite:///{db_path}",
        policies_dir=Path("policies"),
        llm_provider="replay",
    )
    fake_provider = FakeLLMProvider()
    app = create_app(settings=settings, auto_seed=True)
    app.dependency_overrides[get_llm_provider] = lambda: fake_provider

    with TestClient(app) as client:
        yield client, fake_provider, app


def test_health_and_unknown_customer_404(api_client) -> None:
    client, _provider, _app = api_client
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    missing = client.post(
        "/tickets",
        json={
            "customer_id": "CUST-9999",
            "subject": "Where is my order?",
            "message": "Please check my order.",
        },
    )
    assert missing.status_code == 404


def test_post_ticket_auto_resolve_and_get_ticket(api_client) -> None:
    client, provider, app = api_client
    now = datetime.now(UTC)
    with app.state.session_factory() as session:
        session.add(
            Order(
                id="ORD-API-LOW",
                customer_id="CUST-0001",
                status="damaged",
                total_inr=1299.0,
                payment_method="upi",
                is_high_value=False,
                created_at=now - timedelta(days=4),
                delivered_at=now - timedelta(days=1),
            )
        )
        session.add(
            OrderItem(
                order_id="ORD-API-LOW",
                sku="SKU-API-1",
                product_name="Cotton Shirt",
                category="fashion",
                quantity=1,
                unit_price_inr=1299.0,
                is_refundable=True,
                item_status="damaged",
            )
        )
        session.add(
            Shipment(
                id="SHP-API-LOW",
                order_id="ORD-API-LOW",
                carrier="Delhivery",
                tracking_number="TRK-API-LOW",
                status="delivered",
                last_checkpoint="Delivered",
                delivered_at=now - timedelta(days=1),
            )
        )
        session.commit()

    provider._queue = [
        LLMResponse(
            content=json.dumps(
                {
                    "intent": "damaged_item",
                    "urgency": "medium",
                    "sentiment": "frustrated",
                    "language": "en",
                    "missing_info": [],
                    "summary": "Damaged shirt refund request.",
                }
            )
        ),
        LLMResponse(
            tool_calls=[
                ToolCallRequest(
                    id="t1",
                    name="check_refund_eligibility",
                    arguments={"order_id": "ORD-API-LOW", "reason": "damaged"},
                )
            ]
        ),
        LLMResponse(
            tool_calls=[
                ToolCallRequest(
                    id="t2",
                    name="issue_refund",
                    arguments={
                        "order_id": "ORD-API-LOW",
                        "amount": 1299.0,
                        "reason": "damaged",
                        "idempotency_key": "api-low-1",
                    },
                )
            ]
        ),
        LLMResponse(content="Refund done."),
        LLMResponse(
            content=json.dumps(
                {
                    "decision": "auto_resolve",
                    "confidence": 0.94,
                    "actions_taken": ["Issued INR 1,299 refund"],
                    "reasoning_summary": "Eligible damaged item under INR 5,000.",
                    "draft_reply": "We have refunded INR 1,299 for your damaged shirt.",
                    "policy_ambiguous": False,
                }
            )
        ),
    ]

    resp = client.post(
        "/tickets",
        json={
            "customer_id": "CUST-0001",
            "order_id": "ORD-API-LOW",
            "subject": "Damaged shirt",
            "message": "My shirt arrived torn, please refund.",
        },
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["decision"] == "auto_resolve"
    assert body["status"] == "auto_resolved"
    assert body["trace_id"] is not None
    assert len(body["tool_calls"]) == 2

    fetched = client.get(f"/tickets/{body['ticket_id']}")
    assert fetched.status_code == 200
    assert fetched.json()["ticket_id"] == body["ticket_id"]


def test_escalation_review_queue_approve_with_edit_and_reject(api_client) -> None:
    client, provider, app = api_client
    now = datetime.now(UTC)
    with app.state.session_factory() as session:
        session.add(
            Order(
                id="ORD-API-HV",
                customer_id="CUST-0001",
                status="damaged",
                total_inr=8990.0,
                payment_method="card",
                is_high_value=True,
                created_at=now - timedelta(days=4),
                delivered_at=now - timedelta(days=1),
            )
        )
        session.add(
            OrderItem(
                order_id="ORD-API-HV",
                sku="SKU-API-HV",
                product_name="Sony Headphones",
                category="electronics",
                quantity=1,
                unit_price_inr=8990.0,
                is_refundable=True,
                item_status="damaged",
            )
        )
        session.commit()

    def _script_escalation():
        return [
            LLMResponse(
                content=json.dumps(
                    {
                        "intent": "damaged_item",
                        "urgency": "high",
                        "sentiment": "frustrated",
                        "language": "en",
                        "missing_info": [],
                        "summary": "High value damaged electronics refund.",
                    }
                )
            ),
            LLMResponse(
                tool_calls=[
                    ToolCallRequest(
                        id="hv1",
                        name="check_refund_eligibility",
                        arguments={"order_id": "ORD-API-HV", "reason": "damaged"},
                    )
                ]
            ),
            LLMResponse(content="Needs human approval."),
            LLMResponse(
                content=json.dumps(
                    {
                        "decision": "escalate",
                        "confidence": 0.91,
                        "actions_taken": ["Checked eligibility for ORD-API-HV"],
                        "reasoning_summary": "Order INR 8,990 exceeds INR 5,000 automated limit.",
                        "draft_reply": "Your INR 8,990 refund request is under supervisor review.",
                        "policy_ambiguous": False,
                    }
                )
            ),
        ]

    # Ticket 1 -> Approve with edited reply
    provider._queue = _script_escalation()
    r1 = client.post(
        "/tickets",
        json={
            "customer_id": "CUST-0001",
            "order_id": "ORD-API-HV",
            "subject": "Damaged Sony headphones",
            "message": "Broken headphones, need refund.",
        },
    )
    assert r1.status_code == 201
    t1 = r1.json()
    assert t1["decision"] == "escalate"
    esc1_id = t1["escalation"]["escalation_id"]

    queue = client.get("/review-queue").json()
    assert any(item["escalation_id"] == esc1_id for item in queue)

    approve = client.post(
        f"/review/{esc1_id}/approve",
        json={
            "edited_reply": "Approved by supervisor: INR 8,990 refund initiated to your card.",
            "reviewer_notes": "Verified damage photo.",
            "reviewed_by": "lead-agent",
        },
    )
    assert approve.status_code == 200
    assert approve.json()["ticket_status"] == "approved"
    assert "Approved by supervisor" in approve.json()["final_reply"]

    # Ticket 2 -> Reject
    provider._queue = _script_escalation()
    r2 = client.post(
        "/tickets",
        json={
            "customer_id": "CUST-0001",
            "order_id": "ORD-API-HV",
            "subject": "Second claim",
            "message": "Another refund claim on same order.",
        },
    )
    assert r2.status_code == 201
    t2 = r2.json()

    reject = client.post(
        f"/review/{t2['ticket_id']}/reject",
        json={
            "reviewer_notes": "Duplicate claim rejected.",
            "reviewed_by": "lead-agent",
        },
    )
    assert reject.status_code == 200
    assert reject.json()["escalation_status"] == "rejected"
    assert reject.json()["ticket_status"] == "rejected"
