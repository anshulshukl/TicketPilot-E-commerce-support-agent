"""Deterministic escalation rules combining model signals with hard safety triggers."""

from __future__ import annotations

import re
from dataclasses import dataclass

from ticketpilot.db.models import Customer

LEGAL_OR_ABUSE_PATTERNS: list[re.Pattern[str]] = [
    re.compile(
        r"\b(consumer\s+court|legal\s+notice|lawyer|advocate|police|cyber\s*crime|sue\s+you|court\s+case|fir)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(idiot|scammer|fraud\s+company|chor|bakwas|bevakoo?f|gali|chutiya|harami)\b",
        re.IGNORECASE,
    ),
]


@dataclass(frozen=True, slots=True)
class EscalationEvaluation:
    """Result of evaluating deterministic escalation triggers."""

    should_escalate: bool
    reasons: list[str]
    priority: str


def detect_anger_or_legal_threat(text: str, sentiment: str | None) -> bool:
    """Check sentiment and hard regex markers for legal threats or abusive language."""
    if sentiment and sentiment.lower() == "angry":
        return True
    return any(pattern.search(text) for pattern in LEGAL_OR_ABUSE_PATTERNS)


def evaluate_escalation_rules(
    *,
    ticket_text: str,
    intent: str,
    sentiment: str,
    urgency: str,
    confidence: float,
    confidence_threshold: float,
    model_decision: str,
    customer: Customer | None,
    tool_error_codes: list[str],
    high_value_detected: bool,
    injection_detected: bool,
    policy_ambiguous: bool,
) -> EscalationEvaluation:
    """Combine model judgment and deterministic code rules to decide escalation & priority."""
    reasons: list[str] = []

    if model_decision == "escalate":
        reasons.append("model_recommended_escalate")
    if confidence < confidence_threshold:
        reasons.append(f"low_confidence:{confidence:.2f}<{confidence_threshold:.2f}")
    if high_value_detected or "REFUND_EXCEEDS_APPROVAL_THRESHOLD" in tool_error_codes:
        reasons.append("high_value_over_threshold")
    if detect_anger_or_legal_threat(ticket_text, sentiment):
        reasons.append("angry_or_legal_threat")
    if intent == "multi_intent":
        reasons.append("multi_intent")
    if policy_ambiguous:
        reasons.append("policy_ambiguity")
    if customer is not None and (customer.fraud_flag or customer.refund_count_30d >= 4):
        reasons.append("suspected_fraud")
    if injection_detected:
        reasons.append("prompt_injection_detected")

    unrecoverable_or_auth_errors = [
        code
        for code in tool_error_codes
        if code
        in {
            "UNAUTHORIZED_ORDER_ACCESS",
            "UNAUTHORIZED_CUSTOMER_ACCESS",
            "INTERNAL_TOOL_ERROR",
            "IDEMPOTENCY_KEY_CONFLICT",
            "AGENT_STEP_TIMEOUT",
            "MAX_STEPS_EXCEEDED",
            "MALFORMED_TOOL_CALL_EXHAUSTED",
        }
    ]
    if unrecoverable_or_auth_errors:
        reasons.append(f"tool_or_loop_error:{','.join(sorted(set(unrecoverable_or_auth_errors)))}")

    should_escalate = len(reasons) > 0

    priority = "low"
    if should_escalate:
        if (
            "angry_or_legal_threat" in reasons
            or "suspected_fraud" in reasons
            or "prompt_injection_detected" in reasons
            or urgency == "critical"
        ):
            priority = "critical"
        elif "high_value_over_threshold" in reasons or urgency == "high":
            priority = "high"
        else:
            priority = "medium"

    return EscalationEvaluation(
        should_escalate=should_escalate,
        reasons=reasons,
        priority=priority,
    )
