"""
=====================================================================
SECTION: BOM VALIDATION RULES (deterministic – no LLM)
=====================================================================
DESIGN DECISION (important for your viva/presentation):
  The LLM *extracts and explains*; plain Python *validates*.
  Rules must give the same answer every time, be testable with pytest,
  and be easy for a merchandiser to read. An LLM is none of those.

Each rule is a small function:   (product, items, config) -> list[issue]
Register it in BOM_RULES at the bottom. To add a rule:
  1. Write the function.  2. Add to BOM_RULES.  3. Add a test in tests/.

The functions accept plain dicts (not ORM objects) so they can be tested
without a database. Use `to_dict()` helpers in services.py to convert.
"""
from collections.abc import Callable

from app.rules.rule_config import RuleConfig, load_rule_config

Issue = dict  # {"source","rule_code","severity","message"}
BOMRule = Callable[[dict, list[dict], RuleConfig], list[Issue]]


def _issue(code: str, severity: str, message: str) -> Issue:
    return {"source": "BOM", "rule_code": code, "severity": severity, "message": message}


# ------------------------------------------------------------------ rules
def rule_bom_not_empty(product, items, cfg):
    if not items:
        return [_issue("BOM_EMPTY", "ERROR", "The Bill of Material has no lines.")]
    return []


def rule_has_main_fabric(product, items, cfg):
    if items and not any(i["category"] == "FABRIC" for i in items):
        return [_issue("BOM_NO_FABRIC", "ERROR", "No FABRIC line found – every garment needs a main fabric.")]
    return []


def rule_required_trims(product, items, cfg):
    """Every garment needs e.g. sewing thread and labels. List comes from rules.yaml."""
    issues = []
    text = " ".join(i["description"].lower() for i in items)
    for keyword in cfg.bom.required_trim_keywords:
        if keyword.lower() not in text:
            issues.append(_issue("BOM_MISSING_TRIM", "ERROR", f"Required trim missing: '{keyword}'."))
    return issues


def rule_positive_consumption(product, items, cfg):
    return [
        _issue("BOM_BAD_CONSUMPTION", "ERROR", f"'{i['description']}' has consumption {i['consumption']} (must be > 0).")
        for i in items
        if (i.get("consumption") or 0) <= 0
    ]


def rule_valid_uom(product, items, cfg):
    allowed = {u.upper() for u in cfg.bom.allowed_uoms}
    return [
        _issue("BOM_INVALID_UOM", "ERROR", f"'{i['description']}' uses unit '{i['uom']}'. Allowed: {sorted(allowed)}.")
        for i in items
        if (i.get("uom") or "").upper() not in allowed
    ]


def rule_fabric_uom(product, items, cfg):
    """Fabric should be in length or weight units, never PCS."""
    allowed = {u.upper() for u in cfg.bom.fabric_uoms}
    return [
        _issue("BOM_FABRIC_UOM", "ERROR", f"Fabric '{i['description']}' must use {sorted(allowed)}, not '{i['uom']}'.")
        for i in items
        if i["category"] == "FABRIC" and (i.get("uom") or "").upper() not in allowed
    ]


def rule_wastage_range(product, items, cfg):
    mx = cfg.bom.max_wastage_pct
    return [
        _issue("BOM_HIGH_WASTAGE", "WARNING", f"'{i['description']}' wastage {i['wastage_pct']}% is above {mx}%.")
        for i in items
        if (i.get("wastage_pct") or 0) > mx
    ]


def rule_consumption_limits(product, items, cfg):
    """Sanity check: e.g. 5 meters of fabric for a T-shirt is suspicious."""
    issues = []
    for i in items:
        limit = cfg.bom.max_consumption_by_uom.get((i.get("uom") or "").upper())
        if limit is not None and (i.get("consumption") or 0) > limit:
            issues.append(_issue(
                "BOM_CONSUMPTION_HIGH", "WARNING",
                f"'{i['description']}' consumption {i['consumption']} {i['uom']} looks too high (limit {limit}).",
            ))
    return issues


def rule_duplicate_lines(product, items, cfg):
    seen, issues = set(), []
    for i in items:
        key = (i["category"], i["description"].strip().lower(), (i.get("placement") or "").lower())
        if key in seen:
            issues.append(_issue("BOM_DUPLICATE", "WARNING", f"Duplicate line: '{i['description']}'."))
        seen.add(key)
    return issues


def rule_size_and_color(product, items, cfg):
    issues = []
    if not product.get("size_range"):
        issues.append(_issue("PRODUCT_NO_SIZES", "WARNING", "Product has no size range."))
    if not product.get("colorways"):
        issues.append(_issue("PRODUCT_NO_COLORS", "WARNING", "Product has no colorways."))
    return issues


# Order matters only for how issues are listed in the report.
BOM_RULES: list[BOMRule] = [
    rule_bom_not_empty,
    rule_has_main_fabric,
    rule_required_trims,
    rule_positive_consumption,
    rule_valid_uom,
    rule_fabric_uom,
    rule_wastage_range,
    rule_consumption_limits,
    rule_duplicate_lines,
    rule_size_and_color,
]


def validate_bom(product: dict, items: list[dict], cfg: RuleConfig | None = None) -> list[Issue]:
    """Run every BOM rule and return all issues found."""
    cfg = cfg or load_rule_config()
    issues: list[Issue] = []
    for rule in BOM_RULES:
        issues.extend(rule(product, items, cfg))
    return issues
