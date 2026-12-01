"""Tool registration, JSON Schema export, Pydantic validation, and safe execution."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ValidationError

from ticketpilot.guardrails.context import GuardrailViolation, ToolExecutionContext
from ticketpilot.tools.commerce import (
    build_search_policy_tool,
    cancel_order,
    check_refund_eligibility,
    create_escalation,
    get_order,
    get_shipment_status,
    issue_refund,
    list_customer_orders,
)
from ticketpilot.tools.schemas import (
    CancelOrderInput,
    CheckRefundEligibilityInput,
    CreateEscalationInput,
    GetOrderInput,
    GetShipmentStatusInput,
    IssueRefundInput,
    ListCustomerOrdersInput,
    SearchPolicyInput,
    ToolError,
    ToolExecutionResult,
)


@dataclass(frozen=True, slots=True)
class RegisteredTool:
    name: str
    description: str
    input_model: type[BaseModel]
    handler: Callable[[ToolExecutionContext, Any], BaseModel]

    def to_json_schema(self) -> dict[str, Any]:
        """Export provider-agnostic JSON schema definition for native tool calling."""
        schema = self.input_model.model_json_schema()
        schema.pop("title", None)
        return {
            "name": self.name,
            "description": self.description,
            "parameters": schema,
        }


class ToolRegistry:
    """Registry holding all validated TicketPilot tools."""

    def __init__(self, policies_dir: Path = Path("policies")) -> None:
        search_policy_handler = build_search_policy_tool(policies_dir)
        tools = [
            RegisteredTool(
                name="get_order",
                description="Fetch details, items, payment method, and shipments for a specific order ID belonging to the customer.",
                input_model=GetOrderInput,
                handler=get_order,
            ),
            RegisteredTool(
                name="list_customer_orders",
                description="List recent orders for the authenticated customer when order_id is missing or ambiguous.",
                input_model=ListCustomerOrdersInput,
                handler=list_customer_orders,
            ),
            RegisteredTool(
                name="get_shipment_status",
                description="Get shipment carrier, tracking number, status, checkpoint, and delay reason for an order.",
                input_model=GetShipmentStatusInput,
                handler=get_shipment_status,
            ),
            RegisteredTool(
                name="check_refund_eligibility",
                description="Check refund eligibility, return window, remaining refundable INR, and whether human approval (> INR 5,000) is required.",
                input_model=CheckRefundEligibilityInput,
                handler=check_refund_eligibility,
            ),
            RegisteredTool(
                name="issue_refund",
                description="Issue an idempotent refund in INR for an eligible order (rejected if > INR 5,000 or exceeding order value).",
                input_model=IssueRefundInput,
                handler=issue_refund,
            ),
            RegisteredTool(
                name="cancel_order",
                description="Cancel a pre-dispatch (processing) order.",
                input_model=CancelOrderInput,
                handler=cancel_order,
            ),
            RegisteredTool(
                name="search_policy",
                description="Search company refund, shipping SLA, cancellation, and escalation policies using BM25.",
                input_model=SearchPolicyInput,
                handler=search_policy_handler,
            ),
            RegisteredTool(
                name="create_escalation",
                description="Escalate the current ticket to a human reviewer with summary and priority.",
                input_model=CreateEscalationInput,
                handler=create_escalation,
            ),
        ]
        self._tools: dict[str, RegisteredTool] = {tool.name: tool for tool in tools}

    @property
    def tool_names(self) -> list[str]:
        return list(self._tools.keys())

    def get_tool_definitions(self) -> list[dict[str, Any]]:
        """Return JSON-schema tool specs suitable for Gemini, Claude, or OpenAI."""
        return [tool.to_json_schema() for tool in self._tools.values()]

    def execute(
        self, ctx: ToolExecutionContext, tool_name: str, raw_args: dict[str, Any]
    ) -> ToolExecutionResult:
        """Validate inputs with Pydantic, enforce guardrails, and return structured results."""
        tool = self._tools.get(tool_name)
        if tool is None:
            return ToolExecutionResult(
                tool_name=tool_name,
                ok=False,
                error=ToolError(
                    code="UNKNOWN_TOOL",
                    message=f"Tool '{tool_name}' is not registered.",
                    recoverable=True,
                    suggested_action=f"Choose from: {', '.join(self.tool_names)}.",
                ),
            )

        try:
            validated_args = tool.input_model.model_validate(raw_args)
        except ValidationError as exc:
            return ToolExecutionResult(
                tool_name=tool_name,
                ok=False,
                error=ToolError(
                    code="VALIDATION_ERROR",
                    message=f"Invalid arguments for '{tool_name}': {exc.errors()}",
                    recoverable=True,
                    suggested_action="Fix the tool arguments to match the schema and retry.",
                ),
            )

        try:
            output_model = tool.handler(ctx, validated_args)
            return ToolExecutionResult(
                tool_name=tool_name,
                ok=True,
                data=output_model.model_dump(mode="json"),
            )
        except GuardrailViolation as exc:
            return ToolExecutionResult(
                tool_name=tool_name,
                ok=False,
                error=ToolError(
                    code=exc.code,
                    message=exc.message,
                    recoverable=exc.recoverable,
                    suggested_action=exc.suggested_action,
                ),
            )
        except Exception as exc:
            return ToolExecutionResult(
                tool_name=tool_name,
                ok=False,
                error=ToolError(
                    code="INTERNAL_TOOL_ERROR",
                    message=f"Unexpected error running '{tool_name}': {exc}",
                    recoverable=False,
                    suggested_action="Escalate this ticket to a human reviewer.",
                ),
            )
