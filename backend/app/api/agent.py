"""
=====================================================================
SECTION: FASTAPI - AI AGENT ENDPOINTS (LangGraph entry points)
=====================================================================
  POST /agent/run             JSON body: message (+ product_id, document_text)
  POST /agent/run-with-file   multipart form: message + file (tech pack)
  POST /agent/run-from-drive  JSON body: message + Google Drive file_id
  GET  /agent/graph           Mermaid text of the agent graph
  GET  /agent/threads/{id}    current saved state of a conversation

Resuming after approval is done through /approvals/{id}/decide
(see approvals.py) so the reviewer only needs the approval id.

The graph call is blocking I/O (LLM + database), so each route runs it in
the thread pool with run_in_threadpool - the event loop stays free.
"""
import logging

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool

from app import schemas
from app.agents.service import StyleForgeService
from app.api.dependencies import get_service, require_api_key
from app.config import settings
from app.documents.extractor import extract_text
from app.guardrails.output_redaction import redact

router = APIRouter(prefix="/agent", tags=["AI Agents"], dependencies=[Depends(require_api_key)])
log = logging.getLogger(__name__)


@router.post("/run", response_model=schemas.AgentRunResponse)
async def run_agent(req: schemas.AgentRunRequest, service: StyleForgeService = Depends(get_service)):
    # The service never raises for agent failures; it returns status="error".
    return await run_in_threadpool(service.run, req.message, req.product_id, req.document_text, req.thread_id)


@router.post("/run-with-file", response_model=schemas.AgentRunResponse)
async def run_agent_with_file(
    message: str = Form(..., min_length=1, max_length=5000),
    product_id: int | None = Form(None),
    file: UploadFile = File(...),
    service: StyleForgeService = Depends(get_service),
):
    data = await file.read()
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(413, f"File larger than {settings.max_upload_mb} MB")
    try:
        text = await run_in_threadpool(extract_text, file.filename or "upload", data)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except Exception as exc:  # noqa: BLE001 - corrupt PDF etc.
        raise HTTPException(400, f"Could not read the file: {type(exc).__name__}") from exc
    return await run_in_threadpool(service.run, message, product_id, text)


@router.post("/run-from-drive", response_model=schemas.AgentRunResponse)
async def run_agent_from_drive(req: schemas.AgentRunFromDriveRequest,
                               service: StyleForgeService = Depends(get_service)):
    """Proposal 7: retrieve a tech pack from Google Drive, extract it, run the agents."""
    from app.integrations.google_drive import download_file

    try:
        name, data = await run_in_threadpool(download_file, req.file_id)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(502, redact(f"Google Drive download failed: {exc}")[:300]) from exc
    try:
        text = await run_in_threadpool(extract_text, name, data)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return await run_in_threadpool(service.run, req.message, req.product_id, text)


@router.get("/graph")
def get_graph_diagram(service: StyleForgeService = Depends(get_service)):
    return {"mermaid": service.mermaid()}


@router.get("/threads/{thread_id}")
def get_thread(thread_id: str, service: StyleForgeService = Depends(get_service)):
    thread = service.get_thread(thread_id)
    if thread is None:
        raise HTTPException(404, "Thread not found")
    return thread
