"""
=====================================================================
SECTION: LANGGRAPH – HUMAN-IN-THE-LOOP APPROVAL
=====================================================================
How pausing works in LangGraph:

  1. The node calls `interrupt(payload)`.
  2. LangGraph SAVES the state (checkpointer) and STOPS. graph.invoke() returns.
  3. The API tells the UI "waiting_for_approval" and shows `payload`.
  4. A reviewer clicks Approve/Reject in Streamlit → API calls
        graph.invoke(Command(resume={"approved": True, ...}), config)
  5. LangGraph RE-RUNS THIS NODE FROM THE TOP; this time `interrupt()`
     returns the resume value instead of pausing.

⚠ Because of step 5, any code BEFORE interrupt() runs twice. So creating
the ApprovalRequest row must be idempotent – we look for an existing
PENDING request for this thread before creating a new one.

The approval gate is skipped automatically when validation has ERRORs:
there is nothing to approve until the data is corrected.
"""
from langchain_core.runnables import RunnableConfig
from langgraph.types import interrupt
from sqlalchemy import select

from app import models
from app.agents.state import StyleForgeState
from app.database import SessionLocal
from app.services import product_service as svc


def approval_node(state: StyleForgeState, config: RunnableConfig) -> dict:
    step = state.get("step", 0) + 1
    if not (state.get("bom_passed") and state.get("routing_passed")):
        return {"step": step,
                "messages": ["[Approval] Skipped – fix validation ERRORS first, then run validation again."]}

    thread_id = config["configurable"]["thread_id"]
    db = SessionLocal()
    try:
        product = svc.get_product(db, state["product_id"])

        # ---- idempotent: reuse the pending request if this node is re-running after resume
        req = db.scalar(select(models.ApprovalRequest).where(
            models.ApprovalRequest.thread_id == thread_id,
            models.ApprovalRequest.status == models.ApprovalStatus.PENDING,
        ))
        if req is None:
            warnings = [i["message"] for i in state.get("issues", []) if i["severity"] == "WARNING"]
            summary = (
                f"Style {product.style_code} – {product.style_name}\n"
                f"BOM lines: {len(product.bom_items)} | Operations: {len(product.operations)} | "
                f"Total SAM: {round(sum(o.sam for o in product.operations), 2)}\n"
                f"Warnings ({len(warnings)}): " + ("; ".join(warnings[:5]) or "none")
            )
            req = svc.create_approval(db, product, thread_id, summary)

        # ---- PAUSE HERE until a human answers
        decision = interrupt({
            "approval_id": req.id,
            "product_id": product.id,
            "summary": req.summary,
            "question": "Approve this BOM and routing for production?",
        })

        # ---- resumed: decision = {"approved": bool, "reviewer": str, "comment": str}
        svc.decide_approval(db, req, bool(decision.get("approved")),
                            decision.get("reviewer", "reviewer"), decision.get("comment"))
        verdict = "APPROVED" if decision.get("approved") else "REJECTED"
        return {
            "step": step,
            "approval": {"approval_id": req.id, **decision},
            "messages": [f"[Approval] {verdict} by {decision.get('reviewer', 'reviewer')}."
                         + (f" Comment: {decision['comment']}" if decision.get("comment") else "")],
        }
    finally:
        db.close()
