"""
=====================================================================
SECTION: EXTERNAL API #2 – GOOGLE DRIVE
=====================================================================
Stores tech packs / spec sheets and lets the app read them back.

* upload_file(path, name)  -> uploads into the configured Drive folder
* list_tech_packs()        -> files in that folder (for a picker in the UI)
* download_file(file_id)   -> bytes, which documents/extractor.py can read
* upload_report(report)    -> saves a generated product report (CSV) to Drive
"""
import csv
import io
import mimetypes
from datetime import datetime, timezone

from googleapiclient.http import MediaFileUpload, MediaInMemoryUpload, MediaIoBaseDownload

from app.config import settings
from app.integrations.google_auth import drive_service


def _folder_id() -> str:
    if not settings.google_drive_folder_id:
        raise RuntimeError("GOOGLE_DRIVE_FOLDER_ID is not set in .env")
    return settings.google_drive_folder_id


def upload_file(local_path: str, name: str) -> dict:
    mime = mimetypes.guess_type(name)[0] or "application/octet-stream"
    media = MediaFileUpload(local_path, mimetype=mime, resumable=False)
    return drive_service().files().create(
        body={"name": name, "parents": [_folder_id()]},
        media_body=media,
        fields="id, name, webViewLink",
        supportsAllDrives=True,
    ).execute()


def list_tech_packs(limit: int = 50) -> list[dict]:
    resp = drive_service().files().list(
        q=f"'{_folder_id()}' in parents and trashed = false",
        fields="files(id, name, mimeType, modifiedTime, webViewLink)",
        orderBy="modifiedTime desc",
        pageSize=limit,
        supportsAllDrives=True,
        includeItemsFromAllDrives=True,
    ).execute()
    return resp.get("files", [])


def download_file(file_id: str) -> tuple[str, bytes]:
    """Returns (file_name, content_bytes)."""
    svc = drive_service()
    meta = svc.files().get(fileId=file_id, fields="name", supportsAllDrives=True).execute()
    buf = io.BytesIO()
    downloader = MediaIoBaseDownload(buf, svc.files().get_media(fileId=file_id, supportsAllDrives=True))
    done = False
    while not done:
        _, done = downloader.next_chunk()
    return meta["name"], buf.getvalue()


def report_to_csv(report: dict) -> str:
    """Product report -> one CSV with header, BOM, routing and issues sections."""
    from app.integrations.google_sheets import BOM_HEADERS, ROUTING_HEADERS

    p, out = report["product"], io.StringIO()
    w = csv.writer(out)
    w.writerow(["StyleForge AI - Product Report"])
    w.writerow(["Style", p["style_code"], "Name", p["style_name"], "Status", p["status"]])
    w.writerow(["Total SAM", report["totals"]["total_sam"], "BOM lines", report["totals"]["bom_lines"]])
    w.writerow([])
    w.writerow(["BILL OF MATERIAL"])
    w.writerow(BOM_HEADERS + ["gross_consumption"])
    for b in report["bom"]:
        w.writerow([b.get(h) if b.get(h) is not None else "" for h in BOM_HEADERS + ["gross_consumption"]])
    w.writerow([])
    w.writerow(["ROUTING"])
    w.writerow(ROUTING_HEADERS)
    for o in report["routing"]:
        w.writerow([o.get(h) if o.get(h) is not None else "" for h in ROUTING_HEADERS])
    w.writerow([])
    w.writerow(["VALIDATION ISSUES"])
    w.writerow(["source", "severity", "rule_code", "message"])
    for i in report["issues"]:
        w.writerow([i["source"], i["severity"], i["rule_code"], i["message"]])
    return out.getvalue()


def upload_report(report: dict) -> dict:
    """Store a generated report in the Drive folder. Returns {id, name, webViewLink}."""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M")
    name = f"{report['product']['style_code']}_report_{stamp}.csv"
    media = MediaInMemoryUpload(report_to_csv(report).encode("utf-8"), mimetype="text/csv", resumable=False)
    return drive_service().files().create(
        body={"name": name, "parents": [_folder_id()]},
        media_body=media,
        fields="id, name, webViewLink",
        supportsAllDrives=True,
    ).execute()
