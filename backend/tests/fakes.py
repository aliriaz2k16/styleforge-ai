"""A fake chat model so tests never call OpenAI: fast, free, deterministic.

    llm = FakeLLM(structured={
        "RoutePlan":         [RoutePlan(steps=[...], reason="...")],
        "ProductCreate":     [ProductCreate(...)],
        "BOMExtraction":     [BOMExtraction(items=[...])],
        "RoutingExtraction": [RoutingExtraction(operations=[...])],
    }, text="AI summary")

Each with_structured_output(Schema).invoke() pops the next object queued
under Schema's class name. Plain .invoke() returns an AIMessage(text).
`error` makes every call raise (simulates a wrong key or an outage).
"""
from langchain_core.messages import AIMessage


class FakeLLM:
    def __init__(self, structured: dict | None = None, text: str = "Fake AI summary.",
                 error: Exception | None = None):
        self.structured = {k: list(v) for k, v in (structured or {}).items()}
        self.text = text
        self.error = error
        self.calls = 0
        self.prompts: list[str] = []

    def with_structured_output(self, schema, **_):
        llm = self

        class _Structured:
            def invoke(self, prompt):
                llm.calls += 1
                llm.prompts.append(str(prompt))
                if llm.error:
                    raise llm.error
                queue = llm.structured.get(schema.__name__)
                if not queue:
                    raise AssertionError(f"FakeLLM has no queued {schema.__name__}")
                return queue.pop(0)
        return _Structured()

    def invoke(self, prompt):
        self.calls += 1
        self.prompts.append(str(prompt))
        if self.error:
            raise self.error
        return AIMessage(content=self.text)


# ------------------------------------------------------------------ ready-made TS-1001 data
def ts1001_llm(plan: list[str] | None = None, **kwargs) -> FakeLLM:
    """A FakeLLM that 'extracts' the sample tech pack correctly."""
    from app import schemas
    from app.agents.supervisor import STEP_ORDER, RoutePlan

    product = schemas.ProductCreate(
        style_code="TS-1001", style_name="Men's Classic Crew Neck Tee", buyer="NorthPeak Apparel",
        season="SS27", product_type="T-Shirt", gender="Men",
        fabric_description="100% Combed Cotton Single Jersey", gsm=160,
        colorways=["Navy", "White", "Heather Grey"], size_range=["S", "M", "L", "XL", "XXL"])
    bom = schemas.BOMExtraction(items=[
        schemas.BOMItemCreate(category="FABRIC", description="100% Cotton Single Jersey 160 GSM",
                              placement="Body", uom="KG", consumption=0.22, wastage_pct=5),
        schemas.BOMItemCreate(category="FABRIC", description="1x1 Rib 220 GSM", placement="Neck",
                              uom="KG", consumption=0.012, wastage_pct=5),
        schemas.BOMItemCreate(category="TRIM", description="Sewing thread 40/2", uom="cone", consumption=0.05),
        schemas.BOMItemCreate(category="TRIM", description="Woven main label", uom="PCS", consumption=1),
        schemas.BOMItemCreate(category="TRIM", description="Printed care label", uom="PCS", consumption=1),
        schemas.BOMItemCreate(category="PACKING", description="Polybag 12x16", uom="pcs ", consumption=1),
    ])
    ops = [("CUTTING", "Spread and cut", "CUT", 0.8), ("SEWING", "Shoulder join", "OL", 0.55),
           ("SEWING", "Neck rib attach", "OL", 0.85), ("SEWING", "Back neck tape", "SNLS", 0.7),
           ("SEWING", "Sleeve attach", "OL", 1.4), ("SEWING", "Side seam", "OL", 1.5),
           ("SEWING", "Sleeve hem", "FL", 0.9), ("SEWING", "Bottom hem", "FL", 0.8),
           ("FINISHING", "Final pressing", "IRON", 0.5), ("PACKING", "Fold and polybag", "MANUAL", 0.55)]
    routing = schemas.RoutingExtraction(operations=[
        schemas.RoutingOperationCreate(sequence=(n + 1) * 10, department=d, operation_name=o,
                                       machine_type=m, sam=s) for n, (d, o, m, s) in enumerate(ops)])
    return FakeLLM(structured={
        "RoutePlan": [RoutePlan(steps=plan or STEP_ORDER.copy(), reason="Full pipeline.")],
        "ProductCreate": [product],
        "BOMExtraction": [bom],
        "RoutingExtraction": [routing],
    }, **kwargs)
