"""
=====================================================================
SECTION: LANGGRAPH – SUPERVISOR AGENT (orchestrator)
=====================================================================
The supervisor reads the user's request and writes a PLAN: an ordered list
of worker steps. After every worker finishes, `route_next()` sends the flow
to the next step in the plan (or to END).

          ┌────────────┐
 START ──>│ supervisor │──plan──> worker 1 ──> worker 2 ──> ... ──> END
          └────────────┘            (route_next decides each hop)

Two layers of safety:
  1. The LLM chooses steps using structured output (RoutePlan).
  2. `_fix_plan()` applies hard rules on top (e.g. you cannot build a BOM
     without a product, approval needs both validations). LLMs are good at
     intent, but business rules must be enforced in code.
If the LLM call fails, a keyword fallback keeps the system usable.
The LLM is INJECTED (make_supervisor(llm)) so tests can use a fake one.
"""
import logging

from langgraph.graph import END
from pydantic import BaseModel, Field

from app.agents.prompts import SUPERVISOR_PROMPT
from app.agents.state import Step, StyleForgeState

log = logging.getLogger(__name__)

STEP_ORDER: list[str] = [
    "register_product", "build_bom", "build_routing",
    "validate_bom", "validate_routing", "request_approval", "generate_report",
]


class RoutePlan(BaseModel):
    """LLM output for the supervisor."""
    steps: list[Step] = Field(description="Ordered list of steps to run.")
    reason: str = Field(description="One sentence explaining the plan.")


def _keyword_plan(text: str) -> list[str]:
    """Fallback when the LLM is unavailable – simple but predictable."""
    t = text.lower()
    building = any(w in t for w in ("create", "new", "build", "tech pack", "register"))
    if not building and ("validat" in t or "check" in t):
        return ["validate_bom", "validate_routing", "generate_report"]
    if not building and "report" in t:
        return ["generate_report"]
    return STEP_ORDER.copy()


def _fix_plan(steps: list[str], has_product: bool, has_text: bool) -> list[str]:
    """Enforce business rules on whatever plan the LLM produced."""
    plan = [s for s in STEP_ORDER if s in set(steps)]          # de-dupe + correct order
    needs_product = any(s != "register_product" for s in plan)
    if needs_product and not has_product and "register_product" not in plan and has_text:
        plan.insert(0, "register_product")
    # build steps must be validated before approval
    if "build_bom" in plan and "validate_bom" not in plan:
        plan.insert(plan.index("build_bom") + 1, "validate_bom")
        plan = [s for s in STEP_ORDER if s in plan]
    if "build_routing" in plan and "validate_routing" not in plan:
        plan.append("validate_routing")
        plan = [s for s in STEP_ORDER if s in plan]
    if "request_approval" in plan and not {"validate_bom", "validate_routing"} <= set(plan):
        plan.remove("request_approval")
    if "generate_report" not in plan:
        plan.append("generate_report")                         # always finish with a report
    return plan


def make_supervisor(llm):
    """Build the supervisor node around an injected LLM (real, lazy or fake)."""
    planner = None

    def supervisor_node(state: StyleForgeState) -> dict:
        nonlocal planner
        has_product = state.get("product_id") is not None
        has_doc = bool(state.get("document_text"))
        request = state.get("user_request", "")

        try:
            planner = planner or llm.with_structured_output(RoutePlan)
            result: RoutePlan = planner.invoke(
                SUPERVISOR_PROMPT.format(has_product=has_product, has_document=has_doc)
                + "\nUSER REQUEST:\n" + request
            )
            steps, reason = list(result.steps), result.reason
        except Exception as exc:  # noqa: BLE001 - any LLM/network error -> fallback
            log.warning("Supervisor LLM failed (%s); using keyword fallback.", type(exc).__name__)
            steps, reason = _keyword_plan(request), "Keyword fallback plan (LLM unavailable)."

        plan = _fix_plan(steps, has_product, has_text=bool(request or has_doc))
        log.info("supervisor planned", extra={"node": "supervisor", "plan": plan})
        return {
            "plan": plan,
            "step": 0,
            "messages": [f"[Supervisor] Plan: {' → '.join(plan)}. {reason}"],
        }

    return supervisor_node


def route_next(state: StyleForgeState) -> str:
    """
    Conditional edge used after the supervisor AND after every worker.
    Returns the name of the next node, or END.
    """
    if state.get("error"):
        return END
    plan, i = state.get("plan", []), state.get("step", 0)
    return plan[i] if i < len(plan) else END
