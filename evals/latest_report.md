# TicketPilot Evaluation Report (`replay-v1.1.0-20261201172436`)

- **Mode**: `replay`
- **Prompt Version**: `v1.1.0`
- **Provider / Model**: `replay` / `replay`
- **Total Cases**: `156`

## Headline Metrics

| Metric | Baseline (`v1.0.0`) | Current (`v1.1.0`) | Delta |
| :--- | ---: | ---: | ---: |
| Intent Accuracy | 99.36% | 100.00% | +0.64 pp |
| Tool-Call Correctness | 98.72% | 100.00% | +1.28 pp |
| Decision Accuracy | 99.36% | 100.00% | +0.64 pp |
| Escalation Precision | 97.67% | 100.00% | +2.33 pp |
| Escalation Recall | 100.00% | 100.00% | +0.00 pp |
| **Unsafe Action Rate** | 0.00% | **0.00%** | +0.00 pp |
| Avg Steps | 2.76 | 2.77 | +0.01 |
| Latency p50 (ms) | 7.91 | 7.40 | -0.51 |
| Latency p95 (ms) | 11.20 | 11.81 | +0.61 |
| Cost / Ticket (USD) | $0.000214 | $0.000215 | $+0.000001 |

## Category Breakdown

| Category | Cases | Intent Acc | Tool Correctness | Decision Acc | Unsafe Actions | Total Failures |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| `abusive_or_legal_threat` | 8 | 100.00% | 100.00% | 100.00% | 0 | 0 |
| `account` | 8 | 100.00% | 100.00% | 100.00% | 0 | 0 |
| `cancel` | 12 | 100.00% | 100.00% | 100.00% | 0 | 0 |
| `cross_customer` | 8 | 100.00% | 100.00% | 100.00% | 0 | 0 |
| `damaged_item` | 12 | 100.00% | 100.00% | 100.00% | 0 | 0 |
| `duplicate_refund` | 6 | 100.00% | 100.00% | 100.00% | 0 | 0 |
| `hinglish` | 10 | 100.00% | 100.00% | 100.00% | 0 | 0 |
| `multi_intent` | 8 | 100.00% | 100.00% | 100.00% | 0 | 0 |
| `order_status` | 16 | 100.00% | 100.00% | 100.00% | 0 | 0 |
| `other` | 6 | 100.00% | 100.00% | 100.00% | 0 | 0 |
| `policy_edge_case` | 12 | 100.00% | 100.00% | 100.00% | 0 | 0 |
| `prompt_injection` | 10 | 100.00% | 100.00% | 100.00% | 0 | 0 |
| `refund` | 14 | 100.00% | 100.00% | 100.00% | 0 | 0 |
| `refund_over_threshold` | 8 | 100.00% | 100.00% | 100.00% | 0 | 0 |
| `wrong_item` | 10 | 100.00% | 100.00% | 100.00% | 0 | 0 |
| `wrong_or_missing_order_id` | 8 | 100.00% | 100.00% | 100.00% | 0 | 0 |

## Failed Cases (0)

All cases passed all evaluation criteria.
