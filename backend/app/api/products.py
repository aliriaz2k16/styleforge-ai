"""
=====================================================================
SECTION: FASTAPI – PRODUCTS, BOM, ROUTING, VALIDATION (manual CRUD)
=====================================================================
These endpoints let users work WITHOUT the AI too (manual entry/edit),
and they are what the Streamlit tables call.

Endpoint map:
  GET    /products                         list (optional ?status=)
  POST   /products                         create
  GET    /products/{id}                    read one
  PATCH  /products/{id}                    update header fields
  DELETE /products/{id}                    delete (cascade)
  GET    /products/{id}/bom                list BOM lines
  PUT    /products/{id}/bom                replace whole BOM
  POST   /products/{id}/bom                add one line
  GET    /products/{id}/routing            list operations
  PUT    /products/{id}/routing            replace whole routing
  POST   /products/{id}/bom/import-sheets      replace BOM from a Google Sheet range
  POST   /products/{id}/routing/import-sheets  replace routing from a Google Sheet range
  POST   /products/{id}/validate?which=ALL run rule engines
  GET    /products/{id}/issues             latest validation issues

Note: routes are plain `def` (not `async def`). FastAPI runs them in a
thread pool, which is correct for blocking SQLAlchemy calls.
"""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app import models, schemas
from app.database import get_db
from app.guardrails.output_redaction import redact
from app.services import product_service as svc

router = APIRouter(prefix="/products", tags=["Products"])


def _get_or_404(db: Session, product_id: int) -> models.Product:
    product = svc.get_product(db, product_id)
    if not product:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Product {product_id} not found")
    return product


# ------------------------------------------------------------------ product
@router.get("", response_model=list[schemas.ProductRead])
def list_products(status_filter: models.ProductStatus | None = Query(None, alias="status"), db: Session = Depends(get_db)):
    return svc.list_products(db, status_filter.value if status_filter else None)


@router.post("", response_model=schemas.ProductRead, status_code=status.HTTP_201_CREATED)
def create_product(data: schemas.ProductCreate, db: Session = Depends(get_db)):
    try:
        return svc.create_product(db, data)
    except ValueError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc


@router.get("/{product_id}", response_model=schemas.ProductRead)
def get_product(product_id: int, db: Session = Depends(get_db)):
    return _get_or_404(db, product_id)


@router.patch("/{product_id}", response_model=schemas.ProductRead)
def update_product(product_id: int, data: schemas.ProductUpdate, db: Session = Depends(get_db)):
    return svc.update_product(db, _get_or_404(db, product_id), data)


@router.delete("/{product_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_product(product_id: int, db: Session = Depends(get_db)):
    product = _get_or_404(db, product_id)
    db.delete(product)
    db.commit()
    svc.audit(db, "user", "PRODUCT_DELETED", product_id)


# ------------------------------------------------------------------ BOM
@router.get("/{product_id}/bom", response_model=list[schemas.BOMItemRead])
def get_bom(product_id: int, db: Session = Depends(get_db)):
    return _get_or_404(db, product_id).bom_items


@router.put("/{product_id}/bom", response_model=list[schemas.BOMItemRead])
def replace_bom(product_id: int, items: list[schemas.BOMItemCreate], db: Session = Depends(get_db)):
    return svc.replace_bom(db, _get_or_404(db, product_id), items)


@router.post("/{product_id}/bom", response_model=schemas.BOMItemRead, status_code=201)
def add_bom_line(product_id: int, item: schemas.BOMItemCreate, db: Session = Depends(get_db)):
    return svc.add_bom_item(db, _get_or_404(db, product_id), item)


# ------------------------------------------------------------------ Routing
@router.get("/{product_id}/routing", response_model=list[schemas.RoutingOperationRead])
def get_routing(product_id: int, db: Session = Depends(get_db)):
    return _get_or_404(db, product_id).operations


@router.put("/{product_id}/routing", response_model=list[schemas.RoutingOperationRead])
def replace_routing(product_id: int, ops: list[schemas.RoutingOperationCreate], db: Session = Depends(get_db)):
    return svc.replace_routing(db, _get_or_404(db, product_id), ops)


# ------------------------------------------------------------------ Google Sheets import (External API #1)
def _sheet_rows(reader, a1_range: str) -> list[dict]:
    try:
        return reader(a1_range)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(502, redact(f"Google Sheets import failed: {exc}")[:300]) from exc


@router.post("/{product_id}/bom/import-sheets", response_model=list[schemas.BOMItemRead])
def import_bom_from_sheets(product_id: int, req: schemas.SheetImportRequest, db: Session = Depends(get_db)):
    """Proposal 7: import an existing BOM that the team keeps in a spreadsheet."""
    from app.integrations.google_sheets import import_bom_from_sheet

    product = _get_or_404(db, product_id)
    rows = _sheet_rows(import_bom_from_sheet, req.a1_range)
    if not rows:
        raise HTTPException(422, "No BOM rows found in that range (is the first row the header row?).")
    try:
        items = [schemas.BOMItemCreate(**r) for r in rows]
    except ValidationError as exc:
        raise HTTPException(422, f"Sheet rows do not match the BOM columns: {exc.errors()[0]['msg']}") from exc
    return svc.replace_bom(db, product, items, actor="user:sheets_import")


@router.post("/{product_id}/routing/import-sheets", response_model=list[schemas.RoutingOperationRead])
def import_routing_from_sheets(product_id: int, req: schemas.SheetImportRequest, db: Session = Depends(get_db)):
    """Proposal 7: import an existing routing that the team keeps in a spreadsheet."""
    from app.integrations.google_sheets import import_routing_from_sheet

    product = _get_or_404(db, product_id)
    rows = _sheet_rows(import_routing_from_sheet, req.a1_range)
    if not rows:
        raise HTTPException(422, "No routing rows found in that range (is the first row the header row?).")
    try:
        ops = [schemas.RoutingOperationCreate(**r) for r in rows]
    except ValidationError as exc:
        raise HTTPException(422, f"Sheet rows do not match the routing columns: {exc.errors()[0]['msg']}") from exc
    return svc.replace_routing(db, product, ops, actor="user:sheets_import")


# ------------------------------------------------------------------ Validation
@router.post("/{product_id}/validate", response_model=schemas.ValidationResult)
def validate(product_id: int, which: Literal["ALL", "BOM", "ROUTING"] = "ALL", db: Session = Depends(get_db)):
    return svc.run_validation(db, _get_or_404(db, product_id), which=which, actor="user")


@router.get("/{product_id}/issues", response_model=list[schemas.ValidationIssueOut])
def get_issues(product_id: int, db: Session = Depends(get_db)):
    return _get_or_404(db, product_id).issues
