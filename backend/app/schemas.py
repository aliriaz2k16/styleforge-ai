"""
=====================================================================
SECTION: PYDANTIC SCHEMAS (API contracts + LLM output contracts)
=====================================================================
These classes play TWO roles:

1. FastAPI request/response bodies (validated automatically, shown in /docs).
2. LLM "structured output" targets. LangChain's `llm.with_structured_output(X)`
   forces the model to return JSON matching class X. The `Field(description=...)`
   texts are sent to the LLM, so write them like instructions!

Naming:
    XxxCreate  -> data coming IN (no id)
    XxxRead    -> data going OUT (has id, from ORM via from_attributes=True)
"""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.models import ApprovalStatus, BOMCategory, ProductStatus, Severity


# =================================================================== Product
class ProductBase(BaseModel):
    style_code: str = Field(description="Unique style/article number, e.g. 'TS-1001'.")
    style_name: str = Field(description="Short style name, e.g. 'Men's Crew Neck Tee'.")
    buyer: str | None = Field(default=None, description="Buyer/brand name if mentioned.")
    season: str | None = Field(default=None, description="Season code like 'SS27' or 'AW26'.")
    product_type: str | None = Field(default=None, description="Garment type: T-Shirt, Polo, Hoodie, Trouser...")
    gender: str | None = Field(default=None, description="Men, Women, Boys, Girls or Unisex.")
    fabric_description: str | None = Field(default=None, description="Main fabric, e.g. '100% Cotton Single Jersey'.")
    gsm: float | None = Field(default=None, description="Main fabric weight in grams per square meter.")
    colorways: list[str] = Field(default_factory=list, description="List of colors.")
    size_range: list[str] = Field(default_factory=list, description="List of sizes, e.g. ['S','M','L'].")


class ProductCreate(ProductBase):
    pass


class ProductUpdate(BaseModel):
    """All fields optional – used for PATCH."""
    style_name: str | None = None
    buyer: str | None = None
    season: str | None = None
    product_type: str | None = None
    gender: str | None = None
    fabric_description: str | None = None
    gsm: float | None = None
    colorways: list[str] | None = None
    size_range: list[str] | None = None


class ProductRead(ProductBase):
    model_config = ConfigDict(from_attributes=True)
    id: int
    status: ProductStatus
    created_at: datetime
    updated_at: datetime


# =================================================================== BOM
class BOMItemBase(BaseModel):
    category: BOMCategory = Field(description="FABRIC, TRIM, ACCESSORY or PACKING.")
    item_code: str | None = Field(default=None, description="Material code if given.")
    description: str = Field(description="Material description, e.g. '1x1 Rib 220 GSM'.")
    placement: str | None = Field(default=None, description="Where it is used: Body, Neck rib, Care label position...")
    supplier: str | None = Field(default=None, description="Supplier name if given.")
    uom: str = Field(description="Unit of measure: MTR, YDS, KG, PCS, CONE, SET.")
    consumption: float = Field(description="Quantity needed per ONE garment.")
    wastage_pct: float = Field(default=0.0, description="Wastage percentage, e.g. 3 for 3%.")
    color: str | None = Field(default=None, description="Material color if given.")


class BOMItemCreate(BOMItemBase):
    pass


class BOMItemRead(BOMItemBase):
    model_config = ConfigDict(from_attributes=True)
    id: int
    product_id: int


class BOMExtraction(BaseModel):
    """LLM target: a whole BOM extracted from free text / a tech pack."""
    items: list[BOMItemCreate] = Field(description="Every BOM line found in the text.")


# =================================================================== Routing
class RoutingOperationBase(BaseModel):
    sequence: int = Field(description="Operation order number. Use steps of 10: 10, 20, 30...")
    department: Literal["CUTTING", "SEWING", "PRINTING", "EMBROIDERY", "WASHING", "FINISHING", "PACKING"] = Field(
        description="Department where the operation happens."
    )
    operation_name: str = Field(description="Operation, e.g. 'Shoulder join with tape'.")
    machine_type: str | None = Field(
        default=None,
        description="Machine code: SNLS (single needle lockstitch), OL (overlock), FL (flatlock), "
        "BH (buttonhole), BT (button attach), BTK (bartack), IRON, MANUAL, CUT.",
    )
    sam: float = Field(description="Standard Allowed Minutes for this operation.")


class RoutingOperationCreate(RoutingOperationBase):
    pass


class RoutingOperationRead(RoutingOperationBase):
    model_config = ConfigDict(from_attributes=True)
    id: int
    product_id: int


class RoutingExtraction(BaseModel):
    """LLM target: a whole routing extracted from free text."""
    operations: list[RoutingOperationCreate]


# =================================================================== Validation
class ValidationIssueOut(BaseModel):
    """Produced by the rule engines (rules/*.py); also read from the DB."""
    model_config = ConfigDict(from_attributes=True)
    source: Literal["BOM", "ROUTING"]
    rule_code: str
    severity: Severity
    message: str


class ValidationResult(BaseModel):
    product_id: int
    passed: bool                       # True when there are zero ERROR issues
    issues: list[ValidationIssueOut]


# =================================================================== Approvals
class ApprovalRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    product_id: int
    thread_id: str
    summary: str
    status: ApprovalStatus
    reviewer: str | None
    comment: str | None
    created_at: datetime


class ApprovalDecision(BaseModel):
    approved: bool
    reviewer: str = Field(default="reviewer", min_length=1, max_length=120)
    comment: str | None = Field(default=None, max_length=1000)


# =================================================================== Agent API
class AgentRunRequest(BaseModel):
    message: str = Field(min_length=1, max_length=5000, description="What the user wants, in plain English.")
    product_id: int | None = Field(default=None, description="Existing product to work on, if any.")
    document_text: str | None = Field(default=None, description="Text extracted from an uploaded tech pack.")
    thread_id: str | None = Field(default=None, max_length=80, pattern=r"^[A-Za-z0-9_-]+$",
                                 description="Continue an existing conversation.")


class AgentRunFromDriveRequest(BaseModel):
    """Run the agents on a tech pack that is stored in Google Drive."""
    message: str = Field(min_length=1, max_length=5000)
    file_id: str = Field(min_length=5, max_length=200, pattern=r"^[A-Za-z0-9_-]+$",
                         description="Google Drive file id (from GET /reports/drive/files).")
    product_id: int | None = None


class AgentRunResponse(BaseModel):
    thread_id: str
    status: Literal["completed", "waiting_for_approval", "error"]
    product_id: int | None
    outcome: Literal["completed", "waiting_for_approval", "blocked", "error"] | None = None
    messages: list[str]                # human-readable log of what each agent did
    approval_request: dict | None = None
    report: dict | None = None


# =================================================================== Integrations
class SheetImportRequest(BaseModel):
    """A1 range in the configured spreadsheet, e.g. "BOM_TS1001!A1:I50".
    The first row must hold the column headers."""
    a1_range: str = Field(min_length=2, max_length=200)


class HealthResponse(BaseModel):
    status: str
    app: str
    version: str
    llm_provider: str
    checkpointer: str
    langsmith_tracing: bool
