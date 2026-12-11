"""
=====================================================================
SECTION: PRODUCT REGISTRATION RULES (deterministic - no LLM)
=====================================================================
Proposal, agent 1: the Product Registration Agent "validates required
product registration fields". The list of required fields lives in
rules.yaml (product.required_fields) so a merchandiser can change it.

Returns plain issue dicts, the same shape as the BOM/routing rules.
"""
from app.rules.rule_config import RuleConfig, load_rule_config

Issue = dict


def _missing(value) -> bool:
    return value is None or (isinstance(value, str) and not value.strip()) or value == []


def validate_product(product: dict, cfg: RuleConfig | None = None) -> list[Issue]:
    cfg = cfg or load_rule_config()
    return [
        {"source": "PRODUCT", "rule_code": "PRODUCT_MISSING_FIELD", "severity": "WARNING",
         "message": f"Required product field '{field}' is missing."}
        for field in cfg.product.required_fields
        if _missing(product.get(field))
    ]


def missing_fields(product: dict, cfg: RuleConfig | None = None) -> list[str]:
    cfg = cfg or load_rule_config()
    return [f for f in cfg.product.required_fields if _missing(product.get(f))]
