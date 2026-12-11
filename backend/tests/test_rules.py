"""
=====================================================================
SECTION: TESTS – RULE ENGINES (no LLM, no database needed)
=====================================================================
Run from backend/:   pytest -v
Each test builds a small product/BOM/routing as plain dicts and checks
which rule codes fire. Add a test every time you add a rule.
"""
from app.rules.bom_rules import validate_bom
from app.rules.routing_rules import validate_routing

PRODUCT = {"style_code": "TS-1001", "product_type": "T-Shirt",
           "size_range": ["S", "M", "L"], "colorways": ["Navy"]}

GOOD_BOM = [
    {"category": "FABRIC", "description": "100% Cotton Single Jersey 160 GSM", "placement": "Body",
     "uom": "KG", "consumption": 0.22, "wastage_pct": 5},
    {"category": "FABRIC", "description": "1x1 Rib 220 GSM", "placement": "Neck rib",
     "uom": "KG", "consumption": 0.01, "wastage_pct": 5},
    {"category": "TRIM", "description": "Sewing thread 40/2", "uom": "CONE", "consumption": 0.05, "wastage_pct": 0},
    {"category": "TRIM", "description": "Woven main label", "uom": "PCS", "consumption": 1, "wastage_pct": 2},
    {"category": "TRIM", "description": "Printed care label", "uom": "PCS", "consumption": 1, "wastage_pct": 2},
    {"category": "PACKING", "description": "Polybag", "uom": "PCS", "consumption": 1, "wastage_pct": 1},
]

GOOD_ROUTING = [
    {"sequence": 10, "department": "CUTTING", "operation_name": "Cut panels", "machine_type": "CUT", "sam": 0.8},
    {"sequence": 20, "department": "SEWING", "operation_name": "Shoulder join", "machine_type": "OL", "sam": 0.6},
    {"sequence": 30, "department": "SEWING", "operation_name": "Neck rib attach", "machine_type": "OL", "sam": 0.9},
    {"sequence": 40, "department": "SEWING", "operation_name": "Back neck tape", "machine_type": "SNLS", "sam": 0.7},
    {"sequence": 50, "department": "SEWING", "operation_name": "Sleeve attach", "machine_type": "OL", "sam": 1.4},
    {"sequence": 60, "department": "SEWING", "operation_name": "Side seam", "machine_type": "OL", "sam": 1.5},
    {"sequence": 70, "department": "SEWING", "operation_name": "Sleeve hem", "machine_type": "FL", "sam": 0.9},
    {"sequence": 80, "department": "SEWING", "operation_name": "Bottom hem", "machine_type": "FL", "sam": 0.8},
    {"sequence": 90, "department": "FINISHING", "operation_name": "Thread trim + iron", "machine_type": "IRON", "sam": 0.9},
    {"sequence": 100, "department": "PACKING", "operation_name": "Fold + polybag", "machine_type": "MANUAL", "sam": 0.5},
]


def codes(issues):
    return {i["rule_code"] for i in issues}


# ------------------------------------------------------------------ BOM
def test_good_bom_has_no_errors():
    issues = validate_bom(PRODUCT, GOOD_BOM)
    assert not [i for i in issues if i["severity"] == "ERROR"], issues


def test_empty_bom():
    assert "BOM_EMPTY" in codes(validate_bom(PRODUCT, []))


def test_missing_fabric():
    bom = [b for b in GOOD_BOM if b["category"] != "FABRIC"]
    assert "BOM_NO_FABRIC" in codes(validate_bom(PRODUCT, bom))


def test_missing_required_trim():
    bom = [b for b in GOOD_BOM if "care label" not in b["description"].lower()]
    assert "BOM_MISSING_TRIM" in codes(validate_bom(PRODUCT, bom))


def test_fabric_in_pcs_is_error():
    bom = [dict(GOOD_BOM[0], uom="PCS")] + GOOD_BOM[1:]
    assert "BOM_FABRIC_UOM" in codes(validate_bom(PRODUCT, bom))


def test_zero_consumption():
    bom = [dict(GOOD_BOM[0], consumption=0)] + GOOD_BOM[1:]
    assert "BOM_BAD_CONSUMPTION" in codes(validate_bom(PRODUCT, bom))


def test_high_wastage_is_warning():
    bom = [dict(GOOD_BOM[0], wastage_pct=15)] + GOOD_BOM[1:]
    issues = [i for i in validate_bom(PRODUCT, bom) if i["rule_code"] == "BOM_HIGH_WASTAGE"]
    assert issues and issues[0]["severity"] == "WARNING"


# ------------------------------------------------------------------ Routing
def test_good_routing_has_no_errors():
    issues = validate_routing(PRODUCT, GOOD_ROUTING)
    assert not issues, issues


def test_duplicate_sequence():
    ops = GOOD_ROUTING + [dict(GOOD_ROUTING[1], operation_name="Extra")]
    assert "ROUTING_DUP_SEQ" in codes(validate_routing(PRODUCT, ops))


def test_missing_packing_department():
    ops = [o for o in GOOD_ROUTING if o["department"] != "PACKING"]
    assert "ROUTING_MISSING_DEPT" in codes(validate_routing(PRODUCT, ops))


def test_packing_before_sewing_is_error():
    ops = [dict(o) for o in GOOD_ROUTING]
    ops[-1]["sequence"] = 15          # packing now sits between cutting and sewing
    assert "ROUTING_ORDER" in codes(validate_routing(PRODUCT, ops))


def test_total_sam_out_of_range():
    ops = [dict(o, sam=5.0) if o["department"] == "SEWING" else o for o in GOOD_ROUTING]
    assert "ROUTING_TOTAL_SAM" in codes(validate_routing(PRODUCT, ops))


# ------------------------------------------------------------------ added in v1.1
def test_duplicate_bom_line_warns():
    bom = GOOD_BOM + [GOOD_BOM[2]]
    issues = validate_bom(PRODUCT, bom)
    assert any(i["rule_code"] == "BOM_DUPLICATE" and i["severity"] == "WARNING" for i in issues)


def test_product_required_fields():
    from app.rules.product_rules import missing_fields, validate_product
    assert missing_fields({"style_code": "X", "style_name": "Y", "product_type": "Polo",
                           "fabric_description": "Pique", "size_range": ["M"], "colorways": ["Red"]}) == []
    issues = validate_product({"style_code": "X", "style_name": "Y"})
    assert {i["message"].split("'")[1] for i in issues} >= {"product_type", "size_range", "colorways"}
