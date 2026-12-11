"""
=====================================================================
SECTION: FASTAPI - HUMAN APPROVALS
=====================================================================
  GET  /approvals?pending_only=true    approval queue for reviewers
  POST /approvals/{id}/decide          approve/reject -> resumes LangGraph

The decide endpoint is the "other half" of interrupt() in approval.py:
it calls service.resume(), the graph continues from the approval node,
records the decision, then runs the Reporting Agent.

Status codes:
  404  unknown approval id
  409  approval already decided (double click, second reviewer)
If the paused graph is gone (MemorySaver + backend restart), the decision
is still recorded in the database so the approval never gets stuck.
"""
from fastapi import APIRouter, Depends, HTTPException
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models, schemas
from app.agents.service import StyleForgeService
from app.api.dependencies import get_service, require_api_key
from app.database import get_db
from app.services import product_service as svc

router = APIRouter(prefix="/approvals", tags=["Approvals"], dependencies=[Depends(require_api_key)])


@router.get("", response_model=list[schemas.ApprovalRead])
def list_approvals(pending_only: bool = True, db: Session = Depends(get_db)):
    stmt = select(models.ApprovalRequest).order_by(models.ApprovalRequest.id.desc())
    if pending_only:
        stmt = stmt.where(models.ApprovalRequest.status == models.ApprovalStatus.PENDING)
    return list(db.scalars(stmt))


@router.post("/{approval_id}/decide", response_model=schemas.AgentRunResponse)
async def decide(approval_id: int, decision: schemas.ApprovalDecision,
                 db: Session = Depends(get_db), service: StyleForgeService = Depends(get_service)):
    req = db.get(models.ApprovalRequest, approval_id)
    if not req:
        raise HTTPException(404, "Approval request not found")
    if req.status != models.ApprovalStatus.PENDING:
        raise HTTPException(409, f"Already {req.status.value}")

    try:
        # Resume the paused graph. The approval node writes the decision to the DB.
        return await run_in_threadpool(service.resume, req.thread_id, decision.approved,
                                       decision.reviewer, decision.comment)
    except LookupError:
        # Graph state is gone -> record the human decision directly,
        # unless another reviewer decided it a moment ago.
        db.refresh(req)
        if req.status != models.ApprovalStatus.PENDING:
            raise HTTPException(409, f"Already {req.status.value}") from None
        svc.decide_approval(db, req, decision.approved, decision.reviewer, decision.comment)
        verdict = "APPROVED" if decision.approved else "REJECTED"
        return {
            "thread_id": req.thread_id, "status": "completed", "outcome": "completed",
            "product_id": req.product_id,
            "messages": [f"[Approval] {verdict} by {decision.reviewer}. The paused workflow was no longer "
                         "in memory, so the decision was recorded directly. Open Reports for the report."],
            "approval_request": None, "report": None,
        }
