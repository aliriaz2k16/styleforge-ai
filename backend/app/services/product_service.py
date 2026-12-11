"""
=====================================================================
SECTION: SERVICE LAYER (business logic)
=====================================================================
Why a service layer?
  Both the FastAPI routes AND the LangGraph agents need to create products,
  save BOMs, run validation... Putting that logic here means it is written
  ONCE and both callers share it. Routes stay thin; agents stay thin.

    FastAPI route ─┐
                   ├──> product_service ──> SQLAlchemy models ──> PostgreSQL
    LangGraph node ┘
"""
import logging
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models, schemas
from app.rules.bom_rules import validate_bom
from app.rules.routing_rules import validate_routing

log = logging.getLogger(__name__)


# ------------------------------------------------------------------ audit
def audit(db: Session, actor: str, action: str, product_id: int | None = None, **details) -> None:
    """Write one activity-tracking row. Call after every important action."""
    db.add(models.AuditLog(actor=actor, action=action, product_id=product_id, details=details or None))
    db.commit()
    log.info("AUDIT %s %s product=%s %s", actor, action, product_id, details)


# ------------------------------------------------------------------ dict helpers
# Rule engines work on plain dicts so they can be unit-tested without a DB.
def product_to_dict(p: models.Product) -> dict:
    return schemas.ProductRead.model_validate(p).model_dump(mode="json")


def bom_to_dicts(p: models.Product) -> list[dict]:
    return [schemas.BOMItemRead.model_validate(i).model_dump(mode="json") for i in p.bom_items]


def ops_to_dicts(p: models.Product) -> list[dict]:
    return [schemas.RoutingOperationRead.model_validate(o).model_dump(mode="json") for o in p.operations]


# ------------------------------------------------------------------ products
def get_product(db: Session, product_id: int) -> models.Product | None:
    return db.get(models.Product, product_id)


def get_product_by_code(db: Session, style_code: str) -> models.Product | None:
    return db.scalar(select(models.Product).where(models.Product.style_code == style_code))


def list_products(db: Session, status: str | None = None) -> list[models.Product]:
    stmt = select(models.Product).order_by(models.Product.id.desc())
    if status:
        stmt = stmt.where(models.Product.status == status)
    return list(db.scalars(stmt))


def create_product(db: Session, data: schemas.ProductCreate, actor: str = "user") -> models.Product:
    if get_product_by_code(db, data.style_code):
        raise ValueError(f"Style code '{data.style_code}' already exists.")
    product = models.Product(**data.model_dump())
    db.add(product)
    db.commit()
    db.refresh(product)
    audit(db, actor, "PRODUCT_CREATED", product.id, style_code=product.style_code)
    return product


def update_product(db: Session, product: models.Product, data: schemas.ProductUpdate, actor: str = "user"):
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(product, field, value)
    db.commit()
    db.refresh(product)
    audit(db, actor, "PRODUCT_UPDATED", product.id, fields=list(data.model_dump(exclude_unset=True)))
    return product


def set_status(db: Session, product: models.Product, status: models.ProductStatus, actor: str) -> None:
    product.status = status
    db.commit()
    audit(db, actor, "STATUS_CHANGED", product.id, status=status.value)


# ------------------------------------------------------------------ BOM
def _normalise_bom(item: schemas.BOMItemCreate) -> dict:
    """Clean LLM/user input: 'pcs ' -> 'PCS', None wastage -> 0."""
    data = item.model_dump()
    data["uom"] = (data.get("uom") or "").strip().upper()
    data["wastage_pct"] = data.get("wastage_pct") or 0.0
    return data


def replace_bom(db: Session, product: models.Product, items: list[schemas.BOMItemCreate], actor: str = "user"):
    """Replace the whole BOM (simplest + avoids half-updated BOMs)."""
    product.bom_items.clear()
    for item in items:
        product.bom_items.append(models.BOMItem(**_normalise_bom(item)))
    if product.status == models.ProductStatus.DRAFT:
        product.status = models.ProductStatus.BOM_READY
    db.commit()
    db.refresh(product)
    audit(db, actor, "BOM_SAVED", product.id, lines=len(items))
    return product.bom_items


def add_bom_item(db: Session, product: models.Product, item: schemas.BOMItemCreate, actor: str = "user"):
    row = models.BOMItem(product_id=product.id, **_normalise_bom(item))
    db.add(row)
    db.commit()
    db.refresh(row)
    audit(db, actor, "BOM_LINE_ADDED", product.id, description=item.description)
    return row


# ------------------------------------------------------------------ Routing
def replace_routing(db: Session, product: models.Product, ops: list[schemas.RoutingOperationCreate], actor="user"):
    product.operations.clear()
    for op in ops:
        product.operations.append(models.RoutingOperation(**op.model_dump()))
    if product.status in (models.ProductStatus.DRAFT, models.ProductStatus.BOM_READY):
        product.status = models.ProductStatus.ROUTING_READY
    db.commit()
    db.refresh(product)
    audit(db, actor, "ROUTING_SAVED", product.id, operations=len(ops))
    return product.operations


# ------------------------------------------------------------------ Validation
def run_validation(db: Session, product: models.Product, which: str = "ALL", actor: str = "system"):
    """
    Run BOM and/or routing rules, store issues in DB, return ValidationResult.
    `which` = "BOM" | "ROUTING" | "ALL".
    Old issues of the same source are deleted first so the list stays current.
    """
    pdict = product_to_dict(product)
    new_issues: list[dict] = []
    sources = ["BOM", "ROUTING"] if which == "ALL" else [which]

    for source in sources:
        # remove stale issues for this source
        # remove from the collection; delete-orphan cascade deletes the rows
        for old in [i for i in product.issues if i.source == source]:
            product.issues.remove(old)
        if source == "BOM":
            new_issues += validate_bom(pdict, bom_to_dicts(product))
        else:
            new_issues += validate_routing(pdict, ops_to_dicts(product))

    for i in new_issues:
        product.issues.append(models.ValidationIssue(**{**i, "severity": models.Severity(i["severity"])}))

    passed = not any(i["severity"] == "ERROR" for i in new_issues)
    if which == "ALL" and passed:
        product.status = models.ProductStatus.VALIDATED
    db.commit()
    audit(db, actor, f"{which}_VALIDATED", product.id, passed=passed, issues=len(new_issues))

    return schemas.ValidationResult(
        product_id=product.id, passed=passed,
        issues=[schemas.ValidationIssueOut(**i) for i in new_issues],
    )


# ------------------------------------------------------------------ Approvals
def create_approval(db: Session, product: models.Product, thread_id: str, summary: str) -> models.ApprovalRequest:
    req = models.ApprovalRequest(product_id=product.id, thread_id=thread_id, summary=summary)
    db.add(req)
    product.status = models.ProductStatus.PENDING_APPROVAL
    db.commit()
    db.refresh(req)
    audit(db, "agent:supervisor", "APPROVAL_REQUESTED", product.id, approval_id=req.id)
    return req


def decide_approval(db: Session, req: models.ApprovalRequest, approved: bool, reviewer: str, comment: str | None):
    req.status = models.ApprovalStatus.APPROVED if approved else models.ApprovalStatus.REJECTED
    req.reviewer, req.comment = reviewer, comment
    req.decided_at = datetime.now(timezone.utc)
    req.product.status = models.ProductStatus.APPROVED if approved else models.ProductStatus.REJECTED
    db.commit()
    audit(db, f"user:{reviewer}", "APPROVED" if approved else "REJECTED", req.product_id, comment=comment)
    return req


# ------------------------------------------------------------------ Reports
def build_product_report(product: models.Product) -> dict:
    """Plain-dict report used by the Reporting Agent, the API and Google Sheets export."""
    bom = bom_to_dicts(product)
    ops = ops_to_dicts(product)
    for line in bom:
        # gross requirement per garment incl. wastage
        line["gross_consumption"] = round(line["consumption"] * (1 + line["wastage_pct"] / 100), 4)
    sam_by_dept: dict[str, float] = {}
    for o in ops:
        sam_by_dept[o["department"]] = round(sam_by_dept.get(o["department"], 0) + o["sam"], 3)
    return {
        "product": product_to_dict(product),
        "bom": bom,
        "routing": ops,
        "totals": {
            "bom_lines": len(bom),
            "fabric_lines": sum(1 for b in bom if b["category"] == "FABRIC"),
            "operations": len(ops),
            "total_sam": round(sum(o["sam"] for o in ops), 3),
            "sam_by_department": sam_by_dept,
        },
        "issues": [
            {"source": i.source, "rule_code": i.rule_code, "severity": i.severity.value, "message": i.message}
            for i in product.issues
        ],
    }
