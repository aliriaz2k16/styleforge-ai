"""
=====================================================================
SECTION: DATABASE MODELS (tables)
=====================================================================
Data model for apparel product development:

    Product (style)                 1 ──< BOMItem          (fabrics, trims...)
                                    1 ──< RoutingOperation (sewing ops, SAM...)
                                    1 ──< ValidationIssue  (rule failures)
                                    1 ──< ApprovalRequest  (human-in-the-loop)
    AuditLog                        (who/what/when for every important action)

Product.status lifecycle:
    DRAFT → BOM_READY → ROUTING_READY → VALIDATED → PENDING_APPROVAL
          → APPROVED  (or REJECTED, which sends it back for correction)
"""
from datetime import datetime, timezone
from enum import Enum

from sqlalchemy import JSON, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------- Enums
class ProductStatus(str, Enum):
    DRAFT = "DRAFT"
    BOM_READY = "BOM_READY"
    ROUTING_READY = "ROUTING_READY"
    VALIDATED = "VALIDATED"
    PENDING_APPROVAL = "PENDING_APPROVAL"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class BOMCategory(str, Enum):
    FABRIC = "FABRIC"
    TRIM = "TRIM"              # buttons, zippers, labels, thread...
    ACCESSORY = "ACCESSORY"
    PACKING = "PACKING"        # polybags, cartons, hangtags...


class Severity(str, Enum):
    ERROR = "ERROR"            # blocks approval
    WARNING = "WARNING"        # allowed, but reviewer should look


class ApprovalStatus(str, Enum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


# ---------------------------------------------------------------- Tables
class Product(Base):
    __tablename__ = "products"

    id: Mapped[int] = mapped_column(primary_key=True)
    style_code: Mapped[str] = mapped_column(String(50), unique=True, index=True)
    style_name: Mapped[str] = mapped_column(String(200))
    buyer: Mapped[str | None] = mapped_column(String(120))
    season: Mapped[str | None] = mapped_column(String(40))          # e.g. "SS27"
    product_type: Mapped[str | None] = mapped_column(String(80))    # e.g. "T-Shirt"
    gender: Mapped[str | None] = mapped_column(String(20))
    fabric_description: Mapped[str | None] = mapped_column(String(300))
    gsm: Mapped[float | None] = mapped_column(Float)                # fabric weight
    colorways: Mapped[list | None] = mapped_column(JSON, default=list)  # ["Navy", "White"]
    size_range: Mapped[list | None] = mapped_column(JSON, default=list) # ["S","M","L","XL"]
    status: Mapped[ProductStatus] = mapped_column(SAEnum(ProductStatus), default=ProductStatus.DRAFT)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    # cascade="all, delete-orphan" → deleting a product deletes its children.
    bom_items: Mapped[list["BOMItem"]] = relationship(back_populates="product", cascade="all, delete-orphan")
    operations: Mapped[list["RoutingOperation"]] = relationship(
        back_populates="product", cascade="all, delete-orphan", order_by="RoutingOperation.sequence"
    )
    issues: Mapped[list["ValidationIssue"]] = relationship(back_populates="product", cascade="all, delete-orphan")
    approvals: Mapped[list["ApprovalRequest"]] = relationship(back_populates="product", cascade="all, delete-orphan")


class BOMItem(Base):
    __tablename__ = "bom_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    category: Mapped[BOMCategory] = mapped_column(SAEnum(BOMCategory))
    item_code: Mapped[str | None] = mapped_column(String(60))
    description: Mapped[str] = mapped_column(String(300))
    placement: Mapped[str | None] = mapped_column(String(120))     # "Body", "Neck rib", "Back neck"
    supplier: Mapped[str | None] = mapped_column(String(120))
    uom: Mapped[str] = mapped_column(String(20))                   # MTR, YDS, KG, PCS, CONE...
    consumption: Mapped[float] = mapped_column(Float)              # qty per garment
    wastage_pct: Mapped[float] = mapped_column(Float, default=0.0)
    color: Mapped[str | None] = mapped_column(String(60))

    product: Mapped[Product] = relationship(back_populates="bom_items")


class RoutingOperation(Base):
    __tablename__ = "routing_operations"

    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    sequence: Mapped[int] = mapped_column(Integer)                 # 10, 20, 30 ...
    department: Mapped[str] = mapped_column(String(40))            # CUTTING, SEWING, FINISHING, PACKING
    operation_name: Mapped[str] = mapped_column(String(200))       # "Attach neck rib"
    machine_type: Mapped[str | None] = mapped_column(String(40))   # SNLS, OL, FL, BH, BT, MANUAL...
    sam: Mapped[float] = mapped_column(Float)                      # standard allowed minutes

    product: Mapped[Product] = relationship(back_populates="operations")


class ValidationIssue(Base):
    __tablename__ = "validation_issues"

    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    source: Mapped[str] = mapped_column(String(20))                # "BOM" or "ROUTING"
    rule_code: Mapped[str] = mapped_column(String(40))             # e.g. "BOM_NO_FABRIC"
    severity: Mapped[Severity] = mapped_column(SAEnum(Severity))
    message: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    product: Mapped[Product] = relationship(back_populates="issues")


class ApprovalRequest(Base):
    __tablename__ = "approval_requests"

    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    thread_id: Mapped[str] = mapped_column(String(80), index=True)  # LangGraph thread to resume
    summary: Mapped[str] = mapped_column(Text)
    status: Mapped[ApprovalStatus] = mapped_column(SAEnum(ApprovalStatus), default=ApprovalStatus.PENDING)
    reviewer: Mapped[str | None] = mapped_column(String(120))
    comment: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    product: Mapped[Product] = relationship(back_populates="approvals")


class AuditLog(Base):
    """Activity tracking – required by the proposal ('human approval and activity tracking')."""

    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    actor: Mapped[str] = mapped_column(String(120))        # "user:ali" or "agent:bom_agent"
    action: Mapped[str] = mapped_column(String(80))        # "PRODUCT_CREATED", "BOM_VALIDATED"...
    product_id: Mapped[int | None] = mapped_column(Integer, index=True)
    details: Mapped[dict | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
