"""
=====================================================================
SECTION: LANGGRAPH – SHARED STATE
=====================================================================
The State is the "shared notebook" every agent reads and writes.
LangGraph passes it from node to node and saves it after every step
(the checkpointer), which is what makes pause/resume for human approval
possible.

Rules for nodes:
  * A node RECEIVES the full state.
  * A node RETURNS ONLY the keys it changed (a partial dict).
  * Keys with a "reducer" (Annotated[..., operator.add]) are APPENDED to,
    not overwritten – that is how every agent adds to `messages`.

Keep the state small and JSON-friendly (ids, short dicts). Big data lives
in PostgreSQL; the state just holds product_id to find it.
"""
import operator
from typing import Annotated, Literal, TypedDict

# The names of worker nodes the supervisor can put in a plan.
Step = Literal[
    "register_product",
    "build_bom",
    "build_routing",
    "validate_bom",
    "validate_routing",
    "request_approval",
    "generate_report",
]


class StyleForgeState(TypedDict, total=False):
    # ---- input
    user_request: str                  # what the user typed
    document_text: str | None          # text extracted from an uploaded tech pack

    # ---- working data
    product_id: int | None             # set by registration agent (or passed in)
    plan: list[Step]                   # ordered steps chosen by the supervisor
    step: int                          # index of the next step in `plan`
    bom_passed: bool | None
    routing_passed: bool | None

    # ---- outputs
    messages: Annotated[list[str], operator.add]   # appended by every agent
    issues: list[dict]                 # latest validation issues
    approval: dict | None              # {"approval_id", "approved", "reviewer", "comment"}
    report: dict | None                # final report from reporting agent
    error: str | None                  # set when a node fails → graph stops
