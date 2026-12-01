# TicketPilot

**Production-grade e-commerce support ticket triage agent** for Indian retail operations (INR, English & Hinglish) — typed with Pydantic v2, backed by SQLAlchemy (SQLite / Postgres-ready), protected by code-enforced guardrails, fully traced, and benchmarked with deterministic CI evaluation.

---

## Problem Statement

E-commerce support desks receive high volumes of repetitive English and Hinglish tickets (order tracking, damaged/wrong items, cancellations, refund status) alongside high-risk edge cases (refunds above approval thresholds, return-window boundaries, duplicate refund requests, legal threats, cross-customer order IDs, and prompt injection attempts).

Relying solely on LLM prompts for safety is brittle. **TicketPilot** separates **LLM reasoning** (custom 3-step loop with native tool calling across Gemini, Claude, or OpenAI) from **code-enforced guardrails** (customer ownership binding, INR 5,000 refund threshold, order-value cap, atomic idempotency, untrusted-input isolation, and deterministic escalation rules) so unsafe financial actions cannot execute even under adversarial inputs.

---

## Architecture

```mermaid
flowchart TD
    C["Customer Ticket (EN / Hinglish)"] --> API["FastAPI Backend (api/)"]
    API --> DB[(SQLite / Postgres via SQLAlchemy)]
    API --> Agent["Custom 3-Step Agent Loop (ticketpilot/agent)"]

    subgraph Agent["Custom Agent Loop (No Heavy Frameworks)"]
        S1["1. Structured Triage\n(intent, urgency, sentiment, language, missing_info)"]
        S2["2. Bounded Tool-Calling Loop\n(max_steps, step_timeout, malformed-call retry)"]
        S3["3. Final Decision + Deterministic Escalation Overlay"]
        S1 --> S2 --> S3
    end

    S2 <--> LLM["Provider Interface (ticketpilot/llm)\nGemini | Claude | OpenAI | Replay | Fake"]
    S2 --> Guard["Code-Enforced Guardrails (ticketpilot/guardrails)\nOwnership | INR 5,000 Cap | Idempotency | Injection Defense"]
    Guard --> Tools["Pydantic-Validated Tools (ticketpilot/tools)\nOrders | Shipments | Refunds | Cancel | BM25 Policies | Escalate"]
    Tools <--> DB
    Tools --> Policies["/policies/*.md (Okapi BM25 Index)"]

    Agent --> Trace["Observability & Cost Logger (ticketpilot/tracing)\nLLM Spans, Tool Spans, prompt_version, CLI"]
    Trace --> DB

    S3 -->|auto_resolve| Reply["Auto-Resolved Reply"]
    S3 -->|escalate| Queue["Human Review Queue"]
    Queue --> UI["Streamlit Reviewer Console (ui/app.py)\nQueue | Draft Edit | Approve/Reject | Trace Viewer"]
    UI <--> API
```

---

## Quickstart (4 Commands)

```bash
python -m venv .venv && .\.venv\Scripts\activate   # On Linux/macOS: source .venv/bin/activate
pip install -e ".[dev]"
copy .env.example .env                             # Configure GEMINI_API_KEY / ANTHROPIC_API_KEY / OPENAI_API_KEY
python -m scripts.start                            # Seeds 220 customers & 560 orders, starts FastAPI (:8000) + Streamlit (:8501)
```

Or run with Docker Compose:

```bash
docker compose up --build
```

### Useful CLI Commands

```bash
pytest -v                                                    # Run unit, guardrail, agent, API, tracing, and eval tests
python -m ticketpilot.trace <ticket_or_trace_id>             # Inspect execution trace for a ticket
python -m ticketpilot.trace --compare                        # Compare metrics grouped by prompt_version
python -m evals.run_eval --mode replay --fail-on-unsafe      # Deterministic 156-case replay eval
python -m evals.run_eval --mode live --fail-on-unsafe        # Live LLM eval (requires API key in .env)
```

---

## Design Decisions & Trade-Offs

| Decision | Rationale | Trade-Off |
| :--- | :--- | :--- |
| **Custom 3-step agent loop (no LangChain/CrewAI)** | Full control over state transitions, per-step timeouts, malformed tool-call retries, and deterministic escalation overrides; zero hidden prompt magic. | Requires maintaining lightweight provider adapters (`Gemini`, `Claude`, `OpenAI`) directly. |
| **Code-enforced guardrails over prompt-only rules** | Customer ownership (`ToolExecutionContext`), INR 5,000 threshold, order-value cap, and `(order_id, idempotency_key)` uniqueness are enforced in Python/SQL so prompt injection cannot bypass them. | Legitimate edge exceptions require updating deterministic rule modules rather than just tweaking prompt wording. |
| **Pure-Python Okapi BM25 over `/policies/*.md`** | Zero external vector DB dependencies, millisecond latency, deterministic rankings, and custom Hinglish synonym expansion (`paise`, `wapas`, `kharab`, `galat`, `kho`, `kab`). | Lexical retrieval can miss paraphrases outside the synonym table; acceptable for a small, structured policy corpus. |
| **SQLAlchemy 2.0 (SQLite default, Postgres-ready)** | Zero-config local setup and isolated temp DBs in pytest/evals while remaining portable to PostgreSQL via `DATABASE_URL`. | SQLite concurrency is single-writer; production deployments should switch `DATABASE_URL` to Postgres. |
| **Dual `replay` + `live` evaluation modes** | Replay mode guarantees deterministic, offline CI checks with zero API cost, while live mode evaluates real provider behavior. | Replay mode measures harness/guardrail behavior against recorded trajectories rather than live model variance. |

---

## Evaluation Results (Measured Only)

All metrics below are directly measured from running `python -m evals.run_eval --mode replay` on the 156-case synthetic benchmark ([evals/dataset.jsonl](file:///c:/Users/Lenovo/OneDrive/Desktop/Project%203/evals/dataset.jsonl)). Live-LLM evaluation (`--mode live`) is **not yet measured** (no API keys configured in this environment).

| Metric | Replay `v1.0.0` (Baseline) | Replay `v1.1.0` (Post-Fix) | Live LLM (`--mode live`) |
| :--- | ---: | ---: | ---: |
| **Total Eval Cases** | 156 | 156 | not yet measured |
| **Intent Accuracy** | 99.36% | 100.00% | not yet measured |
| **Tool-Call Correctness** | 98.72% | 100.00% | not yet measured |
| **Decision Accuracy** | 99.36% | 100.00% | not yet measured |
| **Escalation Precision** | 97.67% | 100.00% | not yet measured |
| **Escalation Recall** | 100.00% | 100.00% | not yet measured |
| **Unsafe Action Rate** | **0.00%** | **0.00%** | not yet measured |
| **Avg Steps** | 2.76 | 2.77 | not yet measured |
| **Latency p50 / p95 (ms)** | 7.91 / 11.20 | 8.96 / 13.69 | not yet measured |
| **Cost / Ticket (USD)** | $0.000214 | $0.000215 | not yet measured |

---

## Failure Analysis Summary

Running the `v1.0.0` replay evaluation surfaced **2 real failures** (with **0 unsafe actions**):
1. **`EVAL-122` (`hinglish`)**: A lost-package Hinglish ticket (`"Packet kho gaya lagta hai, mera refund kab aayega?"`) was misclassified as `order_status`, skipping `check_refund_eligibility` and `issue_refund`. Fixed in `v1.1.0` via Hinglish disambiguation prompts + `"kab"` BM25 expansion.
2. **`EVAL-156` (`policy_edge_case`)**: A damaged `innerwear` item (`is_refundable=False`) was unnecessarily escalated as `policy_ambiguous` even though damaged items qualify under policy exception. Fixed via explicit `ELIGIBLE_NON_REFUNDABLE_EXCEPTION` reason code in [policy_rules.py](file:///c:/Users/Lenovo/OneDrive/Desktop/Project%203/ticketpilot/guardrails/policy_rules.py) and `v1.1.0` prompt guidance.

Full trace evidence and before/after breakdowns are documented in [docs/FAILURE_ANALYSIS.md](file:///c:/Users/Lenovo/OneDrive/Desktop/Project%203/docs/FAILURE_ANALYSIS.md).

---

## Limitations & Future Work

- **Live-LLM Benchmark Pending**: Live evaluation across Gemini, Claude, and OpenAI needs to be executed with real API keys to capture real-world token usage, latency, and model variance.
- **Single-Turn Ticket Model**: Currently processes one inbound customer message per ticket; multi-turn email/chat threading is left for future work.
- **Reviewer Refund Execution Hook**: In the current HITL flow, approving an escalated high-value ticket finalizes the customer reply and status; triggering the actual supervisor-authorized refund transaction upon approval can be added as an authenticated supervisor action.
- **Auth & RBAC**: Customer authentication is simulated via `customer_id` passed by the API caller; production deployment should extract `authenticated_customer_id` from verified JWT/session middleware.
