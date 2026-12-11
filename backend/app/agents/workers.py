"""
=====================================================================
SECTION: LANGGRAPH - WORKER AGENTS (one node per agent)
=====================================================================
Proposal section 6 lists six agents. Each is ONE node function here:

  1. Product Registration Agent  -> registration_node
  2. Bill of Material Agent      -> bom_node
  3. Product Routing Agent       -> routing_node
  4. BOM Validation Agent        -> bom_validation_node
  5. Routing Validation Agent    -> routing_validation_node
  6. Reporting Agent             -> reporting_node
  (+) Human approval gate        -> approval.py

make_workers(llm) builds all of them around ONE injected LLM, the same
way the triage reference passes `llm` into build_graph(). Production
passes a LazyLLM (OpenAI); tests pass a FakeLLM and spend $0.

Every node follows the same recipe:
  a) open its own DB session (state never holds DB objects)
  b) do ONE job (LLM extraction and/or service call)
  c) return {"step": step+1, "messages": [...], ...changed keys}
  d) on failure return {"error": "..."} so route_next() stops the graph

The `agent_node` decorator does (a), the step counter and (d) for you,
so each agent only contains its real logic.
"""
import functools
import json
import logging
import re
import time

from app import schemas
from app.agents.prompts import (BOM_PROMPT, REGISTRATION_PROMPT, REPORT_SUMMARY_PROMPT,
                                ROUTING_DRAFT_PROMPT, ROUTING_EXTRACT_PROMPT)
from app.agents.state import StyleForgeState
from app.database import SessionLocal
from app.guardrails.output_redaction import redact
from app.models import ProductStatus
from app.rules.product_rules import missing_fields
from app.services import product_service as svc

log = logging.getLogger(__name__)


# ------------------------------------------------------------------ helpers
def agent_node(name: str):
    """Decorator: gives the node a DB session, advances the plan, catches errors."""
    def wrap(fn):
        @functools.wraps(fn)
        def inner(state: StyleForgeState) -> dict:
            db = SessionLocal()
            start = time.perf_counter()
            try:
                update = fn(state, db) or {}
                update.setdefault("messages", [])
                update["step"] = state.get("step", 0) + 1
                log.info("agent step", extra={"node": name, "product_id": update.get("product_id",
                         state.get("product_id")), "latency_ms": round((time.perf_counter() - start) * 1000)})
                return update
            except Exception as exc:  # noqa: BLE001
                log.exception("Agent %s failed", name, extra={"node": name})
                detail = redact(f"{type(exc).__name__}: {exc}")[:400]
                return {"error": f"{name} failed: {detail}", "messages": [f"[{name}] ERROR: {detail}"]}
            finally:
                db.close()
        return inner
    return wrap


def _source_text(state: StyleForgeState) -> str:
    """User message + uploaded document = the text agents read.
    The document is already trimmed by the input guardrail (service.py)."""
    parts = [state.get("user_request") or ""]
    if state.get("document_text"):
        parts.append("DOCUMENT:\n" + state["document_text"])
    return "\n\n".join(parts)


def _require_product(state, db):
    pid = state.get("product_id")
    product = svc.get_product(db, pid) if pid else None
    if not product:
        raise ValueError("No product selected. Register a product first.")
    return product


def _product_brief(product) -> str:
    return json.dumps({
        "style_code": product.style_code, "style_name": product.style_name,
        "product_type": product.product_type, "fabric": product.fabric_description,
        "gsm": product.gsm, "sizes": product.size_range, "colors": product.colorways,
    })


def _wants(state: StyleForgeState, word: str) -> bool:
    return word in (state.get("user_request") or "").lower()


_DRIVE_EXPORT = re.compile(r"\b(save|upload|export|store|put)\b.*\b(google )?drive\b")


def _wants_drive_export(state: StyleForgeState) -> bool:
    """'save the report to Drive' -> True; 'process the tech pack from Drive' -> False."""
    return bool(_DRIVE_EXPORT.search((state.get("user_request") or "").lower()))


# ------------------------------------------------------------------ factory
def make_workers(llm) -> dict:
    """Return {node_name: node_function} with `llm` captured in each closure."""

    def extract(schema, prompt: str):
        return llm.with_structured_output(schema).invoke(prompt)

    # -------------------------------------------------------------- 1. Registration
    @agent_node("Product Registration Agent")
    def registration_node(state: StyleForgeState, db) -> dict:
        # If a product was already chosen in the UI, don't create a new one.
        if state.get("product_id") and svc.get_product(db, state["product_id"]):
            return {"messages": [f"[Registration] Using existing product #{state['product_id']}."]}

        extracted: schemas.ProductCreate = extract(
            schemas.ProductCreate, REGISTRATION_PROMPT.format(text=_source_text(state)))
        existing = svc.get_product_by_code(db, extracted.style_code)
        if existing:
            return {"product_id": existing.id,
                    "messages": [f"[Registration] Style {existing.style_code} already exists "
                                 f"(#{existing.id}); reusing it."]}

        product = svc.create_product(db, extracted, actor="agent:registration")
        msgs = [f"[Registration] Created product #{product.id} {product.style_code} – {product.style_name}."]
        missing = missing_fields(extracted.model_dump())
        if missing:
            msgs.append(f"[Registration] WARNING – required fields missing: {', '.join(missing)}. "
                        "Complete them on the Products page.")
        return {"product_id": product.id, "messages": msgs}

    # -------------------------------------------------------------- 2. BOM
    @agent_node("Bill of Material Agent")
    def bom_node(state: StyleForgeState, db) -> dict:
        product = _require_product(state, db)
        result: schemas.BOMExtraction = extract(
            schemas.BOMExtraction, BOM_PROMPT.format(product=_product_brief(product), text=_source_text(state)))
        if not result.items:
            # Don't wipe an existing BOM just because this message had no BOM in it.
            return {"messages": ["[BOM] No BOM lines found in the input; existing BOM kept."]}
        svc.replace_bom(db, product, result.items, actor="agent:bom")
        return {"messages": [f"[BOM] Saved {len(result.items)} BOM lines for {product.style_code}."]}

    # -------------------------------------------------------------- 3. Routing
    @agent_node("Product Routing Agent")
    def routing_node(state: StyleForgeState, db) -> dict:
        product = _require_product(state, db)
        result: schemas.RoutingExtraction = extract(
            schemas.RoutingExtraction,
            ROUTING_EXTRACT_PROMPT.format(product=_product_brief(product), text=_source_text(state)))
        note = "extracted from input"
        if not result.operations:
            if product.operations:
                return {"messages": ["[Routing] No operations in input; existing routing kept."]}
            # Nothing given and nothing saved -> let the AI propose a DRAFT for human review.
            bom = [f"{b.category.value}: {b.description}" for b in product.bom_items]
            result = extract(schemas.RoutingExtraction, ROUTING_DRAFT_PROMPT.format(
                product=_product_brief(product), bom="; ".join(bom) or "n/a"))
            note = "AI-proposed DRAFT – please review"
        svc.replace_routing(db, product, result.operations, actor="agent:routing")
        total = round(sum(o.sam for o in result.operations), 2)
        return {"messages": [f"[Routing] Saved {len(result.operations)} operations, total SAM {total} ({note})."]}

    # -------------------------------------------------------------- 4. BOM validation
    @agent_node("BOM Validation Agent")
    def bom_validation_node(state: StyleForgeState, db) -> dict:
        product = _require_product(state, db)
        res = svc.run_validation(db, product, which="BOM", actor="agent:bom_validation")
        errors = sum(1 for i in res.issues if i.severity == "ERROR")
        return {
            "bom_passed": res.passed,
            "issues": [i.model_dump(mode="json") for i in res.issues],
            "messages": [f"[BOM Validation] {'PASSED' if res.passed else 'FAILED'} – "
                         f"{errors} errors, {len(res.issues) - errors} warnings."],
        }

    # -------------------------------------------------------------- 5. Routing validation
    @agent_node("Routing Validation Agent")
    def routing_validation_node(state: StyleForgeState, db) -> dict:
        product = _require_product(state, db)
        res = svc.run_validation(db, product, which="ROUTING", actor="agent:routing_validation")
        errors = sum(1 for i in res.issues if i.severity == "ERROR")
        # Combine with BOM issues from the previous step (if any) for the approval summary.
        combined = [i for i in state.get("issues", []) if i["source"] == "BOM"]
        combined += [i.model_dump(mode="json") for i in res.issues]
        if state.get("bom_passed") is not False and res.passed:
            svc.set_status(db, product, ProductStatus.VALIDATED, "agent:routing_validation")
        return {
            "routing_passed": res.passed,
            "issues": combined,
            "messages": [f"[Routing Validation] {'PASSED' if res.passed else 'FAILED'} – "
                         f"{errors} errors, {len(res.issues) - errors} warnings."],
        }

    # -------------------------------------------------------------- 6. Reporting
    @agent_node("Reporting Agent")
    def reporting_node(state: StyleForgeState, db) -> dict:
        product = _require_product(state, db)
        db.refresh(product)
        report = svc.build_product_report(product)

        # Optional AI narrative. If the LLM fails, the numeric report is still returned.
        try:
            slim = {k: report[k] for k in ("product", "totals", "issues")}
            report["ai_summary"] = llm.invoke(
                REPORT_SUMMARY_PROMPT.format(report=json.dumps(slim, default=str))).content
        except Exception as exc:  # noqa: BLE001
            report["ai_summary"] = redact(f"(AI summary unavailable: {type(exc).__name__}: {exc})")[:300]

        msgs = [f"[Reporting] Report ready: {report['totals']['bom_lines']} BOM lines, "
                f"{report['totals']['operations']} operations, total SAM {report['totals']['total_sam']}."]

        # External actions run only when the user asked for them.
        if _wants(state, "sheet"):
            from app.integrations.google_sheets import export_product_report
            try:
                report["sheet_url"] = export_product_report(report)
                svc.audit(db, "agent:reporting", "EXPORTED_TO_SHEETS", product.id)
                msgs.append(f"[Reporting] Exported to Google Sheets: {report['sheet_url']}")
            except Exception as exc:  # noqa: BLE001
                msgs.append(redact(f"[Reporting] Google Sheets export skipped: {exc}")[:300])
        if _wants_drive_export(state):
            from app.integrations.google_drive import upload_report
            try:
                info = upload_report(report)
                report["drive_file"] = info
                svc.audit(db, "agent:reporting", "REPORT_SAVED_TO_DRIVE", product.id, file_id=info.get("id"))
                msgs.append(f"[Reporting] Report saved to Google Drive: {info.get('webViewLink') or info.get('id')}")
            except Exception as exc:  # noqa: BLE001
                msgs.append(redact(f"[Reporting] Google Drive upload skipped: {exc}")[:300])

        svc.audit(db, "agent:reporting", "REPORT_GENERATED", product.id)
        return {"report": report, "messages": msgs}

    return {
        "register_product": registration_node,
        "build_bom": bom_node,
        "build_routing": routing_node,
        "validate_bom": bom_validation_node,
        "validate_routing": routing_validation_node,
        "generate_report": reporting_node,
    }
