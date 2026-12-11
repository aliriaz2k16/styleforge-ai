"""
=====================================================================
SECTION: RULE CONFIGURATION LOADER
=====================================================================
Loads rules.yaml into typed Pydantic objects so a typo in the YAML
fails loudly at startup instead of silently skipping a rule.
"""
from functools import lru_cache
from pathlib import Path

import yaml
from pydantic import BaseModel

DEFAULT_RULES_FILE = Path(__file__).with_name("rules.yaml")


class ProductRuleConfig(BaseModel):
    required_fields: list[str] = ["style_code", "style_name", "product_type", "size_range", "colorways"]


class BOMRuleConfig(BaseModel):
    required_trim_keywords: list[str]
    allowed_uoms: list[str]
    fabric_uoms: list[str]
    max_wastage_pct: float
    max_consumption_by_uom: dict[str, float]


class RoutingRuleConfig(BaseModel):
    department_order: list[str]
    mandatory_departments: list[str]
    allowed_machines: list[str]
    min_op_sam: float
    max_op_sam: float
    sam_targets: dict[str, tuple[float, float]]


class RuleConfig(BaseModel):
    product: ProductRuleConfig = ProductRuleConfig()
    bom: BOMRuleConfig
    routing: RoutingRuleConfig


@lru_cache
def load_rule_config(path: str | None = None) -> RuleConfig:
    file = Path(path) if path else DEFAULT_RULES_FILE
    with file.open(encoding="utf-8") as fh:
        return RuleConfig.model_validate(yaml.safe_load(fh))
