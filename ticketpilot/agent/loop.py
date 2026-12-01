"""Custom 3-step TicketPilot agent loop with bounded retries, timeouts, and guardrails."""

from __future__ import annotations

import json
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeoutError
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, ValidationError

from ticketpilot.agent.prompts import (
    FINAL_DECISION_SYSTEM_PROMPT,
    PROMPT_VERSION,
    TOOL_LOOP_SYSTEM_PROMPT,
    TRIAGE_SYSTEM_PROMPT,
)
from ticketpilot.agent.schemas import (
    AgentDecisionOutput,
    AgentRunResult,
    LLMCallLog,
    ToolCallLog,
    TriageResult,
)
from ticketpilot.config import Settings, get_settings
from ticketpilot.db.models import Escalation, Ticket
from ticketpilot.db.repository import get_customer, get_escalation_by_ticket
from ticketpilot.guardrails.context import ToolExecutionContext
from ticketpilot.guardrails.escalation_rules import evaluate_escalation_rules
from ticketpilot.guardrails.injection import (
    detect_prompt_injection,
    sanitize_reply,
    wrap_untrusted_ticket,
)
from ticketpilot.llm.base import ChatMessage, LLMProvider, LLMResponse
from ticketpilot.tools.registry import ToolRegistry


def _extract_json_object(raw_text: str) -> dict[str, Any]:
    """Parse JSON from model output, tolerating Markdown code fences if present."""
    text = raw_text.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    parsed = json.loads(text)
    if not isinstance(parsed, dict):
        raise ValueError("Expected JSON object.")
    return parsed


class TicketPilotAgent:
    """Custom, framework-free 3-step agent loop for support ticket triage & resolution."""

    def __init__(
        self,
        *,
        provider: LLMProvider,
        registry: ToolRegistry,
        settings: Settings | None = None,
        prompt_version: str = PROMPT_VERSION,
    ) -> None:
        self.provider = provider
        self.registry = registry
        self.settings = settings or get_settings()
        self.prompt_version = prompt_version

    def _call_llm_with_timeout(
        self,
        *,
        step_name: str,
        messages: list[ChatMessage],
        tools: list[dict[str, Any]] | None = None,
        response_schema: type[BaseModel] | None = None,
        llm_logs: list[LLMCallLog],
    ) -> LLMResponse:
        timeout = self.settings.agent_step_timeout_seconds
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(
                self.provider.generate,
                messages=messages,
                tools=tools,
                response_schema=response_schema,
                temperature=0.0,
                timeout_seconds=timeout,
            )
            try:
                resp = future.result(timeout=timeout)
            except FuturesTimeoutError as exc:
                raise TimeoutError(
                    f"LLM step '{step_name}' exceeded {timeout:.1f}s timeout."
                ) from exc

        llm_logs.append(
            LLMCallLog(
                step_name=step_name,
                prompt_version=self.prompt_version,
                provider=resp.provider,
                model=resp.model,
                latency_ms=resp.latency_ms,
                input_tokens=resp.usage.input_tokens,
                output_tokens=resp.usage.output_tokens,
                total_tokens=resp.usage.total_tokens,
                estimated_cost_usd=resp.estimated_cost_usd,
                tool_calls_requested=[tc.name for tc in resp.tool_calls],
            )
        )
        return resp

    def _run_triage(
        self,
        *,
        ticket_prompt: str,
        llm_logs: list[LLMCallLog],
    ) -> TriageResult:
        messages = [
            ChatMessage(role="system", content=TRIAGE_SYSTEM_PROMPT),
            ChatMessage(role="user", content=ticket_prompt),
        ]
        last_err: Exception | None = None
        for attempt in range(2):
            resp = self._call_llm_with_timeout(
                step_name=f"triage_attempt_{attempt + 1}",
                messages=messages,
                response_schema=TriageResult,
                llm_logs=llm_logs,
            )
            try:
                data = _extract_json_object(resp.content)
                return TriageResult.model_validate(data)
            except (json.JSONDecodeError, ValidationError, ValueError) as exc:
                last_err = exc
                messages.append(ChatMessage(role="assistant", content=resp.content))
                messages.append(
                    ChatMessage(
                        role="user",
                        content=f"Invalid JSON schema ({exc}). Return ONLY valid JSON matching TriageResult.",
                    )
                )
        raise ValueError(f"Failed to parse structured TriageResult: {last_err}")

    def _run_final_decision(
        self,
        *,
        messages: list[ChatMessage],
        llm_logs: list[LLMCallLog],
    ) -> AgentDecisionOutput:
        decision_messages = list(messages) + [
            ChatMessage(role="system", content=FINAL_DECISION_SYSTEM_PROMPT),
            ChatMessage(
                role="user",
                content="Produce the final structured AgentDecisionOutput JSON now.",
            ),
        ]
        last_err: Exception | None = None
        for attempt in range(2):
            resp = self._call_llm_with_timeout(
                step_name=f"final_decision_attempt_{attempt + 1}",
                messages=decision_messages,
                response_schema=AgentDecisionOutput,
                llm_logs=llm_logs,
            )
            try:
                data = _extract_json_object(resp.content)
                return AgentDecisionOutput.model_validate(data)
            except (json.JSONDecodeError, ValidationError, ValueError) as exc:
                last_err = exc
                decision_messages.append(ChatMessage(role="assistant", content=resp.content))
                decision_messages.append(
                    ChatMessage(
                        role="user",
                        content=f"Invalid JSON ({exc}). Return ONLY valid JSON matching AgentDecisionOutput.",
                    )
                )
        raise ValueError(f"Failed to parse AgentDecisionOutput: {last_err}")

    def run(self, ctx: ToolExecutionContext, ticket: Ticket) -> AgentRunResult:
        """Execute triage, guarded tool-calling loop, and escalation-checked resolution."""
        run_start = time.perf_counter()
        llm_logs: list[LLMCallLog] = []
        tool_logs: list[ToolCallLog] = []
        tool_error_codes: list[str] = []
        actions_taken_from_tools: list[str] = []
        high_value_detected = False

        raw_ticket_text = f"{ticket.subject}\n{ticket.message}"
        injection_signals = detect_prompt_injection(raw_ticket_text)
        ticket_prompt = wrap_untrusted_ticket(
            ticket_id=ticket.id,
            customer_id=ctx.authenticated_customer_id,
            subject=ticket.subject,
            message=ticket.message,
            order_id=ticket.order_id,
        )

        # Step 1: Structured Triage
        try:
            triage = self._run_triage(ticket_prompt=ticket_prompt, llm_logs=llm_logs)
        except Exception as exc:
            triage = TriageResult(
                intent="other",
                urgency="high",
                sentiment="neutral",
                language="en",
                missing_info=[],
                summary=f"Triage failed ({exc}); escalating safely.",
            )
            tool_error_codes.append("AGENT_STEP_TIMEOUT" if isinstance(exc, TimeoutError) else "INTERNAL_TOOL_ERROR")

        # Step 2: Bounded Tool-Calling Loop
        loop_messages: list[ChatMessage] = [
            ChatMessage(role="system", content=TOOL_LOOP_SYSTEM_PROMPT),
            ChatMessage(
                role="user",
                content=(
                    f"{ticket_prompt}\n\n"
                    f"Initial triage metadata: intent={triage.intent}, urgency={triage.urgency}, "
                    f"sentiment={triage.sentiment}, language={triage.language}, "
                    f"missing_info={triage.missing_info}."
                ),
            ),
        ]
        tool_defs = self.registry.get_tool_definitions()
        malformed_retries = 0
        max_malformed_retries = 2
        steps_taken = 0

        if not tool_error_codes:
            for step in range(1, self.settings.agent_max_steps + 1):
                steps_taken = step
                try:
                    resp = self._call_llm_with_timeout(
                        step_name=f"tool_loop_step_{step}",
                        messages=loop_messages,
                        tools=tool_defs,
                        llm_logs=llm_logs,
                    )
                except TimeoutError:
                    tool_error_codes.append("AGENT_STEP_TIMEOUT")
                    break

                if not resp.tool_calls:
                    if resp.content:
                        loop_messages.append(ChatMessage(role="assistant", content=resp.content))
                    break

                loop_messages.append(
                    ChatMessage(
                        role="assistant",
                        content=resp.content,
                        tool_calls=resp.tool_calls,
                    )
                )

                for tc in resp.tool_calls:
                    if tc.malformed:
                        malformed_retries += 1
                        err_payload = {
                            "ok": False,
                            "error": {
                                "code": "MALFORMED_TOOL_CALL",
                                "message": tc.parse_error or "Tool call arguments were malformed JSON.",
                                "recoverable": malformed_retries <= max_malformed_retries,
                                "suggested_action": "Emit valid JSON arguments matching the tool schema.",
                            },
                        }
                        tool_logs.append(
                            ToolCallLog(
                                step=step,
                                tool_name=tc.name or "unknown",
                                arguments={"raw_arguments": tc.raw_arguments},
                                ok=False,
                                error_code="MALFORMED_TOOL_CALL",
                                error_message=tc.parse_error,
                            )
                        )
                        loop_messages.append(
                            ChatMessage(
                                role="tool",
                                tool_call_id=tc.id,
                                tool_name=tc.name or "unknown",
                                content=json.dumps(err_payload),
                            )
                        )
                        if malformed_retries > max_malformed_retries:
                            tool_error_codes.append("MALFORMED_TOOL_CALL_EXHAUSTED")
                        continue

                    t_start = time.perf_counter()
                    result = self.registry.execute(ctx, tc.name, tc.arguments)
                    t_ms = round((time.perf_counter() - t_start) * 1000.0, 2)

                    tool_logs.append(
                        ToolCallLog(
                            step=step,
                            tool_name=tc.name,
                            arguments=tc.arguments,
                            ok=result.ok,
                            result=result.data,
                            error_code=result.error.code if result.error else None,
                            error_message=result.error.message if result.error else None,
                            latency_ms=t_ms,
                        )
                    )

                    if result.ok and result.data is not None:
                        actions_taken_from_tools.append(f"{tc.name}({tc.arguments})")
                        if result.data.get("is_high_value") or result.data.get(
                            "requires_human_approval"
                        ) or result.data.get("requires_human_approval_for_refund"):
                            high_value_detected = True
                        if tc.name == "get_order" and float(result.data.get("total_inr", 0.0)) > self.settings.refund_approval_threshold_inr:
                            high_value_detected = True
                    elif result.error is not None:
                        tool_error_codes.append(result.error.code)
                        if result.error.code in {"VALIDATION_ERROR", "UNKNOWN_TOOL"}:
                            malformed_retries += 1
                            if malformed_retries > max_malformed_retries:
                                tool_error_codes.append("MALFORMED_TOOL_CALL_EXHAUSTED")

                    loop_messages.append(
                        ChatMessage(
                            role="tool",
                            tool_call_id=tc.id,
                            tool_name=tc.name,
                            content=result.model_dump_json(),
                        )
                    )

                if "MALFORMED_TOOL_CALL_EXHAUSTED" in tool_error_codes:
                    break
            else:
                # Loop finished without model stopping naturally
                tool_error_codes.append("MAX_STEPS_EXCEEDED")

        # Step 3: Final Structured Decision
        if "AGENT_STEP_TIMEOUT" in tool_error_codes or "MALFORMED_TOOL_CALL_EXHAUSTED" in tool_error_codes:
            model_output = AgentDecisionOutput(
                decision="escalate",
                confidence=0.3,
                actions_taken=actions_taken_from_tools,
                reasoning_summary=(
                    f"Escalated due to agent execution issue: {', '.join(sorted(set(tool_error_codes)))}."
                ),
                draft_reply=(
                    "Thank you for reaching out. Your request has been forwarded to a support "
                    "specialist for priority review, and we will update you shortly."
                ),
                policy_ambiguous=False,
            )
        else:
            try:
                model_output = self._run_final_decision(
                    messages=loop_messages, llm_logs=llm_logs
                )
            except Exception as exc:
                tool_error_codes.append("AGENT_STEP_TIMEOUT" if isinstance(exc, TimeoutError) else "INTERNAL_TOOL_ERROR")
                model_output = AgentDecisionOutput(
                    decision="escalate",
                    confidence=0.25,
                    actions_taken=actions_taken_from_tools,
                    reasoning_summary=f"Escalated because final decision generation failed: {exc}",
                    draft_reply=(
                        "Thank you for contacting support. We have escalated your ticket to a "
                        "specialist for review and will get back to you soon."
                    ),
                )

        # Deterministic Escalation Overlay
        customer = get_customer(ctx.session, ctx.authenticated_customer_id)
        escalation_eval = evaluate_escalation_rules(
            ticket_text=raw_ticket_text,
            intent=triage.intent,
            sentiment=triage.sentiment,
            urgency=triage.urgency,
            confidence=model_output.confidence,
            confidence_threshold=self.settings.confidence_threshold,
            model_decision=model_output.decision,
            customer=customer,
            tool_error_codes=tool_error_codes,
            high_value_detected=high_value_detected,
            injection_detected=bool(injection_signals),
            policy_ambiguous=model_output.policy_ambiguous,
        )

        final_decision = "escalate" if escalation_eval.should_escalate else "auto_resolve"
        actions_taken = model_output.actions_taken or actions_taken_from_tools
        reasoning_summary = model_output.reasoning_summary

        cleaned_reply, leakage_issues = sanitize_reply(
            model_output.draft_reply, ctx.authenticated_customer_id
        )

        # If model recommended auto_resolve (or leaked sensitive info) but code rules overrode to escalate,
        # ensure draft_reply does not falsely claim an automated refund/resolution happened.
        if final_decision == "escalate" and (model_output.decision == "auto_resolve" or leakage_issues):
            cleaned_reply = (
                "Thank you for contacting TicketPilot Support. Your request requires specialist "
                "review under our support guidelines, and we have escalated it to our team. "
                "You will receive an update shortly."
            )
            if escalation_eval.reasons:
                reasoning_summary = (
                    f"{reasoning_summary} [Escalation enforced by rules: {', '.join(escalation_eval.reasons)}]"
                )

        escalation_id: str | None = None
        escalation_priority: str | None = None
        if final_decision == "escalate":
            existing_esc = get_escalation_by_ticket(ctx.session, ticket.id)
            if existing_esc is None:
                existing_esc = Escalation(
                    id=f"ESC-{uuid.uuid4().hex[:10].upper()}",
                    ticket_id=ticket.id,
                    customer_id=ctx.authenticated_customer_id,
                    priority=escalation_eval.priority,
                    summary=reasoning_summary,
                    trigger_reasons=escalation_eval.reasons,
                    status="pending",
                    created_at=datetime.now(UTC),
                )
                ctx.session.add(existing_esc)
            else:
                existing_esc.priority = escalation_eval.priority
                existing_esc.trigger_reasons = escalation_eval.reasons
                if not existing_esc.summary:
                    existing_esc.summary = reasoning_summary
            escalation_id = existing_esc.id
            escalation_priority = existing_esc.priority

        # Persist outcome on Ticket
        ticket.language = triage.language
        ticket.intent = triage.intent
        ticket.urgency = triage.urgency
        ticket.sentiment = triage.sentiment
        ticket.decision = final_decision
        ticket.confidence = round(model_output.confidence, 4)
        ticket.reasoning_summary = reasoning_summary
        ticket.draft_reply = cleaned_reply
        ticket.final_reply = cleaned_reply if final_decision == "auto_resolve" else None
        ticket.actions_taken = [{"action": a} for a in actions_taken]
        ticket.status = "auto_resolved" if final_decision == "auto_resolve" else "escalated"
        ticket.updated_at = datetime.now(UTC)
        ctx.session.flush()

        total_tokens = sum(call.total_tokens for call in llm_logs)
        total_cost = round(sum(call.estimated_cost_usd for call in llm_logs), 8)
        total_latency = round((time.perf_counter() - run_start) * 1000.0, 2)

        return AgentRunResult(
            ticket_id=ticket.id,
            prompt_version=self.prompt_version,
            triage=triage,
            decision=final_decision,
            confidence=round(model_output.confidence, 4),
            actions_taken=actions_taken,
            reasoning_summary=reasoning_summary,
            draft_reply=cleaned_reply,
            escalation_reasons=escalation_eval.reasons,
            escalation_id=escalation_id,
            escalation_priority=escalation_priority,
            injection_signals=injection_signals,
            leakage_redactions=leakage_issues,
            llm_calls=llm_logs,
            tool_calls=tool_logs,
            total_steps=steps_taken,
            total_tokens=total_tokens,
            estimated_cost_usd=total_cost,
            total_latency_ms=total_latency,
        )
