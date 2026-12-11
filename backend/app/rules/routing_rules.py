"""
=====================================================================
SECTION: ROUTING VALIDATION RULES (deterministic – no LLM)
=====================================================================
Checks the operation list (cutting → sewing → finishing → packing) for:
  * empty routing, duplicate/unsorted sequence numbers
  * missing mandatory departments (configured in rules.yaml)
  * department order (you cannot pack before you sew)
  * unknown machine codes, SAM outside sensible range
  * total SAM against the target for this garment type

Same pattern as bom_rules.py: small functions + a registry list.
"""
from collections.abc import Callable

from app.rules.rule_config import RuleConfig, load_rule_config

Issue = dict
RoutingRule = Callable[[dict, list[dict], RuleConfig], list[Issue]]


def _issue(code: str, severity: str, message: str) -> Issue:
    return {"source": "ROUTING", "rule_code": code, "severity": severity, "message": message}


def rule_routing_not_empty(product, ops, cfg):
    if not ops:
        return [_issue("ROUTING_EMPTY", "ERROR", "The routing has no operations.")]
    return []


def rule_unique_sequence(product, ops, cfg):
    seqs = [o["sequence"] for o in ops]
    dupes = sorted({s for s in seqs if seqs.count(s) > 1})
    if dupes:
        return [_issue("ROUTING_DUP_SEQ", "ERROR", f"Duplicate sequence numbers: {dupes}.")]
    return []


def rule_mandatory_departments(product, ops, cfg):
    present = {o["department"] for o in ops}
    return [
        _issue("ROUTING_MISSING_DEPT", "ERROR", f"Mandatory department missing: {d}.")
        for d in cfg.routing.mandatory_departments
        if ops and d not in present
    ]


def rule_department_order(product, ops, cfg):
    """Walk operations in sequence order; department rank must never go backwards."""
    rank = {d: i for i, d in enumerate(cfg.routing.department_order)}
    issues, highest, highest_dept = [], -1, None
    for o in sorted(ops, key=lambda x: x["sequence"]):
        r = rank.get(o["department"])
        if r is None:
            continue
        if r < highest:
            issues.append(_issue(
                "ROUTING_ORDER", "ERROR",
                f"Op {o['sequence']} '{o['operation_name']}' ({o['department']}) comes after {highest_dept}.",
            ))
        if r > highest:
            highest, highest_dept = r, o["department"]
    return issues


def rule_machine_codes(product, ops, cfg):
    allowed = {m.upper() for m in cfg.routing.allowed_machines}
    return [
        _issue("ROUTING_MACHINE", "WARNING", f"Op {o['sequence']}: unknown machine '{o.get('machine_type')}'.")
        for o in ops
        if (o.get("machine_type") or "").upper() not in allowed
    ]


def rule_sam_range(product, ops, cfg):
    lo, hi = cfg.routing.min_op_sam, cfg.routing.max_op_sam
    return [
        _issue("ROUTING_SAM_RANGE", "ERROR" if (o.get("sam") or 0) <= 0 else "WARNING",
               f"Op {o['sequence']} '{o['operation_name']}' SAM {o.get('sam')} outside {lo}–{hi}.")
        for o in ops
        if not (lo <= (o.get("sam") or 0) <= hi)
    ]


def rule_total_sam_target(product, ops, cfg):
    """Compare total sewing SAM with the target range for the product type."""
    ptype = (product.get("product_type") or "").strip().lower()
    target = cfg.routing.sam_targets.get(ptype)
    if not target or not ops:
        return []
    total = round(sum(o.get("sam") or 0 for o in ops if o["department"] == "SEWING"), 2)
    lo, hi = target
    if not (lo <= total <= hi):
        return [_issue("ROUTING_TOTAL_SAM", "WARNING",
                       f"Total sewing SAM {total} is outside the usual {lo}–{hi} for a {ptype}.")]
    return []


ROUTING_RULES: list[RoutingRule] = [
    rule_routing_not_empty,
    rule_unique_sequence,
    rule_mandatory_departments,
    rule_department_order,
    rule_machine_codes,
    rule_sam_range,
    rule_total_sam_target,
]


def validate_routing(product: dict, ops: list[dict], cfg: RuleConfig | None = None) -> list[Issue]:
    cfg = cfg or load_rule_config()
    issues: list[Issue] = []
    for rule in ROUTING_RULES:
        issues.extend(rule(product, ops, cfg))
    return issues
