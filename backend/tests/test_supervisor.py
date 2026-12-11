"""
=====================================================================
SECTION: TESTS – SUPERVISOR PLAN RULES (pure code, no LLM key)
=====================================================================
"""
from app.agents.supervisor import _fix_plan, _keyword_plan


def test_plan_adds_registration_when_no_product():
    assert _fix_plan(["build_bom"], has_product=False, has_text=True)[0] == "register_product"


def test_plan_adds_validation_after_build():
    plan = _fix_plan(["build_bom", "build_routing"], has_product=True, has_text=True)
    assert plan.index("validate_bom") > plan.index("build_bom")
    assert "validate_routing" in plan


def test_approval_removed_without_both_validations():
    plan = _fix_plan(["validate_bom", "request_approval"], has_product=True, has_text=True)
    assert "request_approval" not in plan


def test_plan_always_ends_with_report():
    assert _fix_plan(["validate_bom"], has_product=True, has_text=True)[-1] == "generate_report"


def test_plan_is_deduplicated_and_ordered():
    plan = _fix_plan(["generate_report", "build_bom", "build_bom"], has_product=True, has_text=True)
    assert plan == ["build_bom", "validate_bom", "generate_report"]


def test_keyword_fallback():
    assert _keyword_plan("please validate style TS-1") == ["validate_bom", "validate_routing", "generate_report"]
    assert _keyword_plan("give me a report") == ["generate_report"]
    # "validate ... and give me a report" must validate, not only report
    assert _keyword_plan("Validate the BOM and routing and give me a report")[0] == "validate_bom"
    assert _keyword_plan("Create a product from this tech pack")[0] == "register_product"
