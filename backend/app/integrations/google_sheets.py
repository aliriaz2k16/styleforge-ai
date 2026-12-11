"""
=====================================================================
SECTION: EXTERNAL API #1 – GOOGLE SHEETS
=====================================================================
* export_product_report(report) – writes one tab per style:
      header block, BOM table, routing table, validation issues.
* import_bom_from_sheet(range)      – reads BOM rows that teams already keep
      in spreadsheets (columns must match BOM_HEADERS).
* import_routing_from_sheet(range)  – the same for routing (ROUTING_HEADERS).

Google Sheets API basics:
  spreadsheets().batchUpdate(...)        -> structural changes (add tab)
  spreadsheets().values().update(...)    -> write cell values
  spreadsheets().values().get(...)       -> read cell values
"""
from googleapiclient.errors import HttpError

from app.config import settings
from app.integrations.google_auth import sheets_service

BOM_HEADERS = ["category", "item_code", "description", "placement", "supplier",
               "uom", "consumption", "wastage_pct", "color"]
ROUTING_HEADERS = ["sequence", "department", "operation_name", "machine_type", "sam"]


def _spreadsheet_id() -> str:
    if not settings.google_sheets_spreadsheet_id:
        raise RuntimeError("GOOGLE_SHEETS_SPREADSHEET_ID is not set in .env")
    return settings.google_sheets_spreadsheet_id


def _ensure_tab(title: str) -> None:
    """Create the worksheet tab if it doesn't exist yet."""
    svc, sid = sheets_service(), _spreadsheet_id()
    meta = svc.spreadsheets().get(spreadsheetId=sid).execute()
    if any(s["properties"]["title"] == title for s in meta["sheets"]):
        # Clear old content so re-exports don't leave stale rows behind.
        svc.spreadsheets().values().clear(spreadsheetId=sid, range=f"'{title}'").execute()
        return
    svc.spreadsheets().batchUpdate(
        spreadsheetId=sid, body={"requests": [{"addSheet": {"properties": {"title": title}}}]}
    ).execute()


def export_product_report(report: dict) -> str:
    """Write the report to a tab named after the style code. Returns the sheet URL."""
    p = report["product"]
    tab = p["style_code"][:90]          # tab names max 100 chars
    _ensure_tab(tab)

    rows: list[list] = [
        ["StyleForge AI – Product Report"],
        ["Style", p["style_code"], "Name", p["style_name"]],
        ["Buyer", p.get("buyer") or "", "Season", p.get("season") or ""],
        ["Status", p["status"], "Total SAM", report["totals"]["total_sam"]],
        [],
        ["BILL OF MATERIAL"],
        BOM_HEADERS + ["gross_consumption"],
        *[[b.get(h, "") if b.get(h) is not None else "" for h in BOM_HEADERS + ["gross_consumption"]]
          for b in report["bom"]],
        [],
        ["ROUTING"],
        ROUTING_HEADERS,
        *[[o.get(h, "") if o.get(h) is not None else "" for h in ROUTING_HEADERS] for o in report["routing"]],
        [],
        ["VALIDATION ISSUES"],
        ["source", "severity", "rule_code", "message"],
        *[[i["source"], i["severity"], i["rule_code"], i["message"]] for i in report["issues"]],
    ]

    try:
        sheets_service().spreadsheets().values().update(
            spreadsheetId=_spreadsheet_id(), range=f"'{tab}'!A1",
            valueInputOption="USER_ENTERED", body={"values": rows},
        ).execute()
    except HttpError as exc:
        raise RuntimeError(f"Google Sheets error: {exc}") from exc

    return f"https://docs.google.com/spreadsheets/d/{_spreadsheet_id()}"


def _read_rows(a1_range: str) -> list[dict]:
    """Read a range whose first row is a header row -> list of {header: value}."""
    try:
        values = sheets_service().spreadsheets().values().get(
            spreadsheetId=_spreadsheet_id(), range=a1_range
        ).execute().get("values", [])
    except HttpError as exc:
        raise RuntimeError(f"Google Sheets error: {exc}") from exc
    if not values:
        return []
    headers = [h.strip().lower() for h in values[0]]
    return [dict(zip(headers, row)) for row in values[1:]]


def _num(value, default: float = 0.0) -> float:
    try:
        return float(str(value).replace(",", "").strip()) if str(value).strip() else default
    except ValueError:
        return default


def import_bom_from_sheet(a1_range: str) -> list[dict]:
    """
    Read BOM rows, e.g. a1_range="BOM_TS1001!A1:I50".
    First row must be the headers in BOM_HEADERS (order can differ).
    Rows without a description are skipped.
    """
    items = []
    for rec in _read_rows(a1_range):
        if not (rec.get("description") or "").strip():
            continue
        items.append({
            "category": (rec.get("category") or "TRIM").strip().upper(),
            "item_code": rec.get("item_code") or None,
            "description": rec["description"].strip(),
            "placement": rec.get("placement") or None,
            "supplier": rec.get("supplier") or None,
            "uom": (rec.get("uom") or "").strip().upper(),
            "consumption": _num(rec.get("consumption")),
            "wastage_pct": _num(rec.get("wastage_pct")),
            "color": rec.get("color") or None,
        })
    return items


def import_routing_from_sheet(a1_range: str) -> list[dict]:
    """
    Read routing rows, e.g. a1_range="ROUTING_TS1001!A1:E40".
    First row must be the headers in ROUTING_HEADERS (order can differ).
    """
    ops = []
    for rec in _read_rows(a1_range):
        if not (rec.get("operation_name") or "").strip():
            continue
        ops.append({
            "sequence": int(_num(rec.get("sequence"), 0)),
            "department": (rec.get("department") or "SEWING").strip().upper(),
            "operation_name": rec["operation_name"].strip(),
            "machine_type": (rec.get("machine_type") or "").strip().upper() or None,
            "sam": _num(rec.get("sam")),
        })
    return ops
