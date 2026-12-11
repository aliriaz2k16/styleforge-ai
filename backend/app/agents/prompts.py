"""
=====================================================================
SECTION: PROMPTS
=====================================================================
All prompt text lives here so you can improve prompts without hunting
through agent code. Good practice for prompts used with structured output:
  * Say what to do when information is MISSING (null, never invent).
  * Give domain hints (garment terms, units, machine codes).
  * Keep them short – the Pydantic Field descriptions carry the details.
"""

SUPERVISOR_PROMPT = """You are the supervisor of StyleForge AI, an apparel product development system.
Decide which steps are needed to fulfil the user's request. Available steps, in their natural order:

- register_product : create/identify the product (style) from the text
- build_bom        : create the Bill of Material (fabrics, trims, accessories, packing)
- build_routing    : create the product routing (operations, machine types, SAM)
- validate_bom     : check the BOM against company rules
- validate_routing : check the routing against company rules
- request_approval : ask a human to approve the final BOM and routing
- generate_report  : produce a BOM/routing summary report

Guidelines:
- "Create a new product/style from this tech pack" usually needs ALL steps.
- If the user only asks to validate, use validate steps + generate_report.
- If the user asks for a report only, use generate_report.
- Never include request_approval unless both BOM and routing will be validated in the same plan.
- Keep steps in the natural order above.

Product already selected: {has_product}
Document attached: {has_document}
"""

REGISTRATION_PROMPT = """Extract the garment product (style) header information from the text below.
Use null for anything not stated. Do NOT invent a style code; if none is given, build one as
<TYPE initials>-<4 digits from any number in the text>, or 'NEW-0001' if no number exists.

TEXT:
{text}
"""

BOM_PROMPT = """Extract the Bill of Material for ONE garment from the text below.
- category: FABRIC for main/rib/lining fabrics; TRIM for thread, labels, buttons, zippers, tapes,
  elastics; ACCESSORY for hangtags, stickers, stays; PACKING for polybags, cartons, tissue.
- consumption is per one garment. Convert words to numbers ("one" -> 1).
- If wastage is not stated use 0.
- Only include lines actually present in the text. Return an empty list if there is no BOM.

Product: {product}

TEXT:
{text}
"""

ROUTING_EXTRACT_PROMPT = """Extract the product routing (list of operations) from the text below.
Number sequences 10, 20, 30... in process order. Use machine codes like SNLS, OL, FL, BH, BT,
BTK, KANSAI, IRON, MANUAL, CUT. If SAM is missing, estimate a realistic value.
Return an empty list if the text contains no operations.

Product: {product}

TEXT:
{text}
"""

ROUTING_DRAFT_PROMPT = """You are an apparel industrial engineer. Propose a realistic DRAFT routing
for the product below, covering CUTTING, SEWING, FINISHING and PACKING.
Use sequence numbers 10, 20, 30..., standard machine codes (CUT, SNLS, OL, FL, BH, BT, BTK, KANSAI,
IRON, MANUAL) and realistic SAM values for each operation.
This draft will be reviewed by a human before use.

Product: {product}
BOM summary: {bom}
"""

REPORT_SUMMARY_PROMPT = """Write a short executive summary (max 120 words) for a product development
manager about this style's readiness. Mention: BOM size, total SAM, the most important validation
problems (if any) and the approval status. Plain text, no markdown.

DATA:
{report}
"""
