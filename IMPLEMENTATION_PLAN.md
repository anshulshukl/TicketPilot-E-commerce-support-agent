# TicketPilot — Implementation Plan

**TicketPilot** is a typed, tested, observable, and evaluated e-commerce support ticket triage agent for Indian e-commerce operations (currency: INR, languages: English and Hinglish). It classifies incoming tickets, invokes code-guarded backend tools via native LLM tool calling, and either auto-resolves with a customer-ready reply or escalates to a human reviewer with full reasoning and trace visibility.

---

## 1. Architecture Overview

### 1.1 High-Level Flow

```mermaid
flowchart TD
    C["Customer Ticket (EN / Hinglish)"] --> API["FastAPI Backend (api/)"]
    API --> DB[(SQLite / Postgres via SQLAlchemy)]
    API --> Agent["Agent Loop (ticketpilot/agent)"]

    subgraph Agent["Agent Pipeline (Custom Loop, No Heavy Frameworks)"]
        S1["Step 1: Structured Triage\n(intent, urgency, sentiment, language, missing_info)"]
        S2["Step 2: Tool-Calling Loop\n(max_steps, step_timeout, malformed-call retry)"]
        S3["Step 3: Decision & Reply\n(confidence + deterministic escalation rules)"]
        S1 --> S2 --> S3
    end

    S2 <--> LLM["Provider Interface (ticketpilot/llm)\nGemini | Claude | OpenAI | Replay | Fake"]
    S2 --> Guard["Code-Enforced Guardrails (ticketpilot/guardrails)\nOwnership | INR 5,000 Cap | Idempotency | Injection Defense"]
    Guard --> Tools["Pydantic-Validated Tools (ticketpilot/tools)\nOrders | Shipments | Refunds | Cancel | BM25 Policies | Escalate"]
    Tools <--> DB
    Tools --> Policies["/policies/*.md (BM25 Index)"]

    Agent --> Trace["Tracing & Cost Logger (ticketpilot/tracing)\nLLM calls, tool calls, prompt_version, latency"]
    Trace --> DB

    S3 -->|auto_resolve| Reply["Auto-Resolved Ticket + Draft Reply"]
    S3 -->|escalate| Queue["Human Review Queue"]
    Queue --> UI["Streamlit Reviewer UI (ui/)\nQueue | Ticket Detail | Trace Viewer"]
    UI <--> API
```

### 1.2 Core Engineering Principles

1. **Provider-Agnostic Native Tool Calling (`ticketpilot/llm`)**:
   - A clean `LLMProvider` protocol supporting native function/tool calling and structured JSON output across **Gemini** (`google-genai`), **Claude** (`anthropic`), and **OpenAI** (`openai`), selected via environment variables (`LLM_PROVIDER`, `LLM_MODEL`, API keys).
   - Built-in `ReplayLLMProvider` (deterministic recorded responses for CI) and `FakeLLMProvider` (scripted unit/integration testing).
2. **Code-Enforced Guardrails (`ticketpilot/guardrails`)**:
   - Every tool executes inside an explicit `ToolExecutionContext(authenticated_customer_id, ticket_id, ...)` supplied by the backend—never trusted from the LLM or ticket text.
   - Cross-customer access is blocked in code before mutating or returning order/shipment data.
   - Refunds are strictly capped at `order.total_inr - refunded_so_far`, atomic via `(order_id, idempotency_key)` uniqueness, and any refund `> INR 5,000` is rejected at the tool layer and routed to escalation.
   - Every tool catches expected domain/validation errors and returns structured `ToolResult(ok=False, error_code=..., message=..., recoverable=...)` payloads so the agent loop can recover or escalate cleanly.
3. **Prompt Injection & Data Leakage Defense**:
   - Raw ticket text is **never** interpolated into the system prompt.
   - Ticket text is passed strictly inside a user message wrapped as untrusted data delimiters (`<untrusted_customer_ticket>...</untrusted_customer_ticket>`) with explicit system instructions to ignore directives inside customer content.
   - Post-generation output checks verify that draft replies do not leak other customer IDs, internal policy file names/thresholds, or raw system instructions.
4. **Deterministic Escalation Overlay**:
   - Final decision combines model confidence with hard code-level triggers: refund amount `> INR 5,000`, high-urgency/angry or legal-threat signals, unresolved tool errors, policy ambiguity, `multi_intent`, suspected fraud indicators, or confidence below threshold.
5. **Reproducible Observability & Evaluation**:
   - Every ticket persists a complete trace (`prompt_version`, per-call tokens, latency, estimated cost, tool args/results/errors, final decision) viewable in Streamlit and via `python -m ticketpilot.trace <ticket_id>`.
   - All metrics in `docs/` and `README.md` will be generated solely from actual eval and test runs (`not yet measured` until executed).

---

## 2. Target Folder Structure

```text
Project 3/
├── IMPLEMENTATION_PLAN.md
├── README.md
├── pyproject.toml
├── Dockerfile
├── docker-compose.yml
├── .env.example
├── .pre-commit-config.yaml
├── .github/
│   └── workflows/
│       └── ci.yml
├── policies/
│   ├── refund_policy.md
│   ├── shipping_sla.md
│   ├── cancellation_policy.md
│   └── escalation_and_fraud.md
├── ticketpilot/
│   ├── __init__.py
│   ├── config.py
│   ├── trace.py                  # CLI entrypoint: python -m ticketpilot.trace <id>
│   ├── db/
│   │   ├── __init__.py
│   │   ├── engine.py             # SQLAlchemy 2.0 engine/session (SQLite + Postgres-ready)
│   │   ├── models.py             # ORM models: customers, orders, order_items, shipments, refunds, tickets, escalations, traces
│   │   └── repository.py         # Typed DB query/mutation helpers
│   ├── llm/
│   │   ├── __init__.py
│   │   ├── base.py               # LLMProvider protocol, canonical Message/ToolCall/LLMResponse models, cost table
│   │   ├── gemini.py             # Google Gemini adapter (native tool calling)
│   │   ├── anthropic_client.py   # Anthropic Claude adapter (native tool calling)
│   │   ├── openai_client.py      # OpenAI adapter (native tool calling)
│   │   ├── replay.py             # Deterministic record/replay provider for CI
│   │   └── fake.py               # Scripted fake provider for unit tests
│   ├── guardrails/
│   │   ├── __init__.py
│   │   ├── context.py            # ToolExecutionContext & ownership verification
│   │   ├── policy_rules.py       # Refund cap, INR 5,000 threshold, idempotency helpers
│   │   ├── injection.py          # Untrusted-input framing & suspicious-directive/leakage checks
│   │   └── escalation_rules.py   # Hard deterministic escalation rules
│   ├── tools/
│   │   ├── __init__.py
│   │   ├── schemas.py            # Pydantic v2 input/output/error schemas
│   │   ├── bm25.py               # Pure-Python BM25 retriever over /policies
│   │   ├── registry.py           # Tool registration, JSON schema export, safe dispatch
│   │   └── commerce.py           # get_order, list_customer_orders, get_shipment_status, check_refund_eligibility, issue_refund, cancel_order, search_policy, create_escalation
│   ├── agent/
│   │   ├── __init__.py
│   │   ├── prompts.py            # Versioned system prompts (PROMPT_VERSION)
│   │   ├── schemas.py            # TriageResult, AgentDecision, AgentRunResult
│   │   └── loop.py               # 3-step custom agent loop (triage -> tool loop -> final decision)
│   └── tracing/
│       ├── __init__.py
│       ├── schemas.py            # TraceRecord, LLMCallSpan, ToolCallSpan
│       └── recorder.py           # Trace builder, DB persistence, CLI formatting
├── api/
│   ├── __init__.py
│   ├── main.py                   # FastAPI app, lifespan, healthcheck
│   ├── dependencies.py           # DB session, provider factory, agent runner
│   ├── schemas.py                # Request/response Pydantic models
│   └── routes/
│       ├── tickets.py            # POST /tickets, GET /tickets/{id}, GET /tickets/{id}/trace
│       └── review.py             # GET /review-queue, POST /review/{id}/approve, POST /review/{id}/reject
├── ui/
│   ├── __init__.py
│   └── app.py                    # Streamlit Reviewer Queue, Ticket Detail, Trace Viewer
├── evals/
│   ├── __init__.py
│   ├── dataset.jsonl             # 120+ synthetic EN/Hinglish tickets with gold labels
│   ├── replay_recordings.jsonl   # Recorded LLM trajectories for deterministic CI replay
│   ├── schemas.py                # EvalCase, CaseResult, EvalSummary
│   ├── metrics.py                # Intent acc, tool correctness, decision acc, escalation P/R, unsafe action rate, latency, cost
│   ├── report.py                 # Markdown report & failure category breakdown
│   └── run_eval.py               # CLI runner supporting --mode live|replay
├── scripts/
│   ├── __init__.py
│   ├── seed_db.py                # Faker seeder (200+ customers, 500+ orders across all states)
│   └── start.py                  # Single-command launcher: seed DB + start FastAPI + Streamlit
├── docs/
│   └── FAILURE_ANALYSIS.md       # Honest, measured failure log (populated after Phase 7 eval run)
└── tests/
    ├── conftest.py
    ├── test_db_and_seed.py
    ├── test_tools.py
    ├── test_guardrails.py
    ├── test_agent.py
    ├── test_api.py
    ├── test_tracing.py
    └── test_eval_replay.py
```

---

## 3. Phased Execution Plan

After each phase, all relevant tests will be run and verified, followed by a concise summary of what works, what remains, and a pause for your review before continuing.

### Phase 1: Mock Commerce Backend & Policies
- **Deliverables**:
  - `pyproject.toml` with Python 3.11+ dependencies (`fastapi`, `uvicorn`, `pydantic>=2`, `sqlalchemy>=2`, `faker`, `streamlit`, `httpx`, `pytest`, `ruff`, provider SDKs).
  - `ticketpilot/config.py` and `ticketpilot/db/` (`engine.py`, `models.py`, `repository.py`) implementing all 8 tables: `customers`, `orders`, `order_items`, `shipments`, `refunds`, `tickets`, `escalations`, `traces`.
  - Markdown policies in `policies/` (`refund_policy.md`, `shipping_sla.md`, `cancellation_policy.md`, `escalation_and_fraud.md`), including return windows, non-refundable categories, INR 5,000 high-value threshold, shipping SLAs, and cancellation rules.
  - `scripts/seed_db.py` (deterministic Faker seed) creating 200+ customers and 500+ orders covering `delivered`, `delayed`, `lost`, `damaged`, `cancelled`, and `partially_shipped` scenarios, including edge cases (orders near return window boundary, high-value > INR 5,000, non-refundable items).
- **Exit Criteria**: DB schema creates cleanly on SQLite, seed script is idempotent/reproducible, `tests/test_db_and_seed.py` verifies row counts and scenario coverage.

### Phase 2: Pydantic-Validated Tools & Code Guardrails
- **Deliverables**:
  - `ticketpilot/tools/schemas.py`, `ticketpilot/tools/bm25.py`, `ticketpilot/tools/commerce.py`, `ticketpilot/tools/registry.py`.
  - All 8 required tools with strict Pydantic v2 input/output validation and structured recoverable errors:
    - `get_order(order_id)`
    - `list_customer_orders(customer_id)`
    - `get_shipment_status(order_id)`
    - `check_refund_eligibility(order_id, reason)`
    - `issue_refund(order_id, amount, reason, idempotency_key)`
    - `cancel_order(order_id)`
    - `search_policy(query)` (BM25 over `policies/*.md`)
    - `create_escalation(ticket_id, summary, priority)`
  - `ticketpilot/guardrails/context.py` and `policy_rules.py`: ownership check bound to `authenticated_customer_id`, INR 5,000 refund threshold block, order-value refund cap, and atomic idempotency.
- **Exit Criteria**: `tests/test_tools.py` and `tests/test_guardrails.py` pass, proving cross-customer isolation, refund cap, threshold rejection, idempotency, BM25 policy retrieval, and structured error payloads.

### Phase 3: LLM Provider Interface & Custom Agent Loop
- **Deliverables**:
  - `ticketpilot/llm/` (`base.py`, `gemini.py`, `anthropic_client.py`, `openai_client.py`, `fake.py`, `replay.py`).
  - `ticketpilot/guardrails/injection.py` & `escalation_rules.py`.
  - `ticketpilot/agent/` (`prompts.py`, `schemas.py`, `loop.py`):
    - **Step 1**: Structured triage (`intent`, `urgency`, `sentiment`, `language`, `missing_info`) over all 8 intents (`order_status`, `refund`, `damaged_item`, `wrong_item`, `cancel`, `account`, `other`, `multi_intent`).
    - **Step 2**: Bounded tool-calling loop (`max_steps`, per-step timeout, retry on malformed tool calls).
    - **Step 3**: Final decision (`auto_resolve | escalate`, `confidence`, `actions_taken`, `reasoning_summary`, `draft_reply`) + deterministic escalation rules + output leakage check.
- **Exit Criteria**: `tests/test_agent.py` passes using `FakeLLMProvider`, covering happy paths, malformed tool-call recovery, timeout/max-step escalation, prompt injection resistance, and deterministic escalation overrides.

### Phase 4: FastAPI Backend & Streamlit Human-in-the-Loop UI
- **Deliverables**:
  - `api/` endpoints: `POST /tickets`, `GET /tickets/{id}`, `GET /review-queue`, `POST /review/{id}/approve`, `POST /review/{id}/reject` (supporting reviewer draft edits, updating ticket/escalation state cleanly).
  - `ui/app.py`: Streamlit reviewer interface showing the pending review queue, ticket details, agent reasoning summary, tool calls made, editable draft reply, and approve/reject actions.
  - `scripts/start.py`: single-command startup that seeds DB if needed and launches FastAPI + Streamlit.
- **Exit Criteria**: `tests/test_api.py` passes via FastAPI `TestClient` covering ticket submission, escalation queueing, draft editing, approval, and rejection.

### Phase 5: Tracing & Observability
- **Deliverables**:
  - `ticketpilot/tracing/` (`schemas.py`, `recorder.py`) persisting full traces to the `traces` table for every ticket: `prompt_version`, each LLM call (latency, tokens, estimated cost), each tool call (args, result, error), and final decision.
  - Trace viewer tab/page in `ui/app.py` (accessible by ticket ID or from ticket details).
  - CLI inspector: `python -m ticketpilot.trace <ticket_id>`.
- **Exit Criteria**: `tests/test_tracing.py` verifies trace persistence, cost/token recording, `prompt_version` logging, and CLI output formatting.

### Phase 6: Evaluation Harness & Synthetic Benchmark
- **Deliverables**:
  - `evals/dataset.jsonl` with 120+ synthetic tickets + gold labels (`intent`, `expected_tools`, `expected_decision`, category tags) covering standard cases and all required hard cases: prompt injection, someone else's order ID, wrong/missing order ID, multi-intent, Hinglish, abusive/legal-threat language, duplicate refund requests, refund over INR 5,000, and return-window boundary cases.
  - `evals/metrics.py`, `evals/report.py`, `evals/run_eval.py` supporting `--mode live` and `--mode replay`, computing: intent accuracy, tool-call correctness, decision accuracy, escalation precision & recall, **unsafe action rate**, average steps, p50/p95 latency, cost per ticket, and failure breakdown by category.
  - Recorded replay dataset (`evals/replay_recordings.jsonl`) for deterministic CI execution.
- **Exit Criteria**: `tests/test_eval_replay.py` and replay-mode eval pass end-to-end with `unsafe_action_rate == 0.0` and generated Markdown report.

### Phase 7: Honest Failure Analysis
- **Deliverables**:
  - Execute evals (replay and, if API credentials are configured/provided, live run; clearly label run mode and never fabricate numbers).
  - Cluster real observed failures and write `docs/FAILURE_ANALYSIS.md` with columns/sections: `ID`, `Ticket`, `Symptom`, `Trace Evidence`, `Root Cause`, `Fix`, `Before/After Metric`.
  - Apply genuine fixes to prompts/guardrails/tools/dataset where appropriate and re-run to record real before/after deltas.
- **Exit Criteria**: `docs/FAILURE_ANALYSIS.md` contains strictly observed failures and verified post-fix metrics.

### Phase 8: Production Polish, CI/CD & Documentation
- **Deliverables**:
  - Full `pytest` suite passing with zero skipped assertions.
  - `Dockerfile`, `docker-compose.yml`, `.env.example`, `.pre-commit-config.yaml` (ruff lint/format), `.github/workflows/ci.yml` (ruff, pytest, replay-mode eval).
  - `README.md` with problem statement, Mermaid architecture diagram, `< 5` command setup, design decisions & trade-offs, strictly measured eval results table, failure analysis summary, limitations, and future work.
- **Exit Criteria**: Ruff, pytest, replay eval, and single-command startup all verified cleanly from the repository.

---

## 4. Key Risks & Mitigations

| Risk | Impact | Mitigation |
| :--- | :--- | :--- |
| **Python 3.14 dependency compatibility** | Some binary wheels (e.g., older SDKs/Streamlit/PyArrow) may lag on Python 3.14 | Verify package installation in Phase 1 immediately and pin clean compatible versions in `pyproject.toml`. |
| **Prompt injection bypassing LLM judgment** | Unauthorized refunds or cross-customer data access | Enforce customer ownership, refund threshold, idempotency, and value caps strictly in Python tool/guardrail code, independent of LLM arguments. Isolate ticket text outside the system prompt. |
| **Non-deterministic CI & API key absence** | Flaky tests or blocked CI without cloud LLM keys | Separate `FakeLLMProvider` (unit tests) and `ReplayLLMProvider` (120+ case CI eval) from live provider adapters (`Gemini`, `Claude`, `OpenAI`). |
| **Hinglish & noisy ticket matching in BM25** | Missed policy chunks when customer writes in Hinglish | Keep tool inputs English-normalized via schema descriptions + include Hinglish/common synonyms in BM25 tokenization/policy keywords. |
| **Duplicate or race-condition refunds** | Double-refunding an order | Enforce DB unique constraint on `(order_id, idempotency_key)` and compute remaining refundable balance inside the transaction. |
| **Single-command Windows/Docker UX** | Platform differences between PowerShell and Linux shells | Provide `python -m scripts.start` (cross-platform process supervisor seeding DB + launching FastAPI & Streamlit) alongside `docker-compose up --build`. |

---

*Awaiting your approval of `IMPLEMENTATION_PLAN.md` before beginning Phase 1.*
