"""
=====================================================================
SECTION: FASTAPI – REPORTS, DASHBOARD STATS, AUDIT LOG, GOOGLE APIs
=====================================================================
  GET  /reports/products/{id}               full BOM + routing report (JSON)
  POST /reports/products/{id}/export-sheets push report to Google Sheets
  GET  /reports/dashboard                   counts for the Streamlit dashboard
  GET  /reports/audit?product_id=           activity log
  POST /reports/documents/extract           upload file → extracted text (debugging OCR)
  POST /reports/drive/upload                upload tech pack to Google Drive
  GET  /reports/drive/files                 list tech packs in Drive
  GET  /reports/drive/files/{id}/extract    download a Drive file -> extracted text
  POST /reports/products/{id}/export-drive  save the report (CSV) to Google Drive
"""
import os
import tempfile

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import models
from app.database import get_db
from app.documents.extractor import extract_text
from app.guardrails.output_redaction import redact
from app.services import product_service as svc

router = APIRouter(prefix="/reports", tags=["Reports & Integrations"])


@router.get("/products/{product_id}")
def product_report(product_id: int, db: Session = Depends(get_db)):
    product = svc.get_product(db, product_id)
    if not product:
        raise HTTPException(404, "Product not found")
    return svc.build_product_report(product)


@router.post("/products/{product_id}/export-sheets")
def export_to_sheets(product_id: int, db: Session = Depends(get_db)):
    from app.integrations.google_sheets import export_product_report

    product = svc.get_product(db, product_id)
    if not product:
        raise HTTPException(404, "Product not found")
    try:
        url = export_product_report(svc.build_product_report(product))
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(502, redact(f"Google Sheets export failed: {exc}")[:300]) from exc
    svc.audit(db, "user", "EXPORTED_TO_SHEETS", product_id)
    return {"sheet_url": url}


@router.post("/products/{product_id}/export-drive")
def export_to_drive(product_id: int, db: Session = Depends(get_db)):
    """Proposal 7: store a generated report in Google Drive."""
    from app.integrations.google_drive import upload_report

    product = svc.get_product(db, product_id)
    if not product:
        raise HTTPException(404, "Product not found")
    try:
        info = upload_report(svc.build_product_report(product))
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(502, redact(f"Google Drive upload failed: {exc}")[:300]) from exc
    svc.audit(db, "user", "REPORT_SAVED_TO_DRIVE", product_id, file_id=info.get("id"))
    return info


@router.get("/dashboard")
def dashboard(db: Session = Depends(get_db)):
    by_status = dict(db.execute(
        select(models.Product.status, func.count()).group_by(models.Product.status)
    ).all())
    open_errors = db.scalar(select(func.count()).select_from(models.ValidationIssue)
                            .where(models.ValidationIssue.severity == models.Severity.ERROR))
    pending = db.scalar(select(func.count()).select_from(models.ApprovalRequest)
                        .where(models.ApprovalRequest.status == models.ApprovalStatus.PENDING))
    return {
        "products_total": sum(by_status.values()),
        "products_by_status": {k.value: v for k, v in by_status.items()},
        "open_validation_errors": open_errors or 0,
        "pending_approvals": pending or 0,
    }


@router.get("/audit")
def audit_log(product_id: int | None = None, limit: int = 100, db: Session = Depends(get_db)):
    stmt = select(models.AuditLog).order_by(models.AuditLog.id.desc()).limit(limit)
    if product_id:
        stmt = stmt.where(models.AuditLog.product_id == product_id)
    return [
        {"time": a.created_at, "actor": a.actor, "action": a.action,
         "product_id": a.product_id, "details": a.details}
        for a in db.scalars(stmt)
    ]


@router.post("/documents/extract")
def extract_document(file: UploadFile = File(...)):
    try:
        text = extract_text(file.filename or "upload", file.file.read())
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except Exception as exc:  # noqa: BLE001 - corrupt PDF etc.
        raise HTTPException(400, f"Could not read the file: {type(exc).__name__}") from exc
    return {"filename": file.filename, "characters": len(text), "text": text}


@router.post("/drive/upload")
def drive_upload(file: UploadFile = File(...)):
    from app.integrations.google_drive import upload_file

    with tempfile.NamedTemporaryFile(delete=False) as tmp:
        tmp.write(file.file.read())
        path = tmp.name
    try:
        return upload_file(path, file.filename or "tech_pack")
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(502, redact(f"Google Drive upload failed: {exc}")[:300]) from exc
    finally:
        os.remove(path)                      # never leave uploaded tech packs in /tmp


@router.get("/drive/files")
def drive_files():
    from app.integrations.google_drive import list_tech_packs

    try:
        return list_tech_packs()
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(502, redact(f"Google Drive error: {exc}")[:300]) from exc


@router.get("/drive/files/{file_id}/extract")
def drive_extract(file_id: str):
    """Retrieve a tech pack from Drive and return its text (PyMuPDF/OCR)."""
    from app.integrations.google_drive import download_file

    try:
        name, data = download_file(file_id)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(502, redact(f"Google Drive download failed: {exc}")[:300]) from exc
    try:
        text = extract_text(name, data)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"file_id": file_id, "filename": name, "characters": len(text), "text": text}
