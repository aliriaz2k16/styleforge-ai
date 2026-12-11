"""
=====================================================================
SECTION: GOOGLE APIs – AUTHENTICATION (shared by Sheets + Drive)
=====================================================================
We use a SERVICE ACCOUNT (a robot Google user) – no browser login needed,
which is perfect for a backend running in Docker.

One-time setup (Day 21 in the plan):
  1. Google Cloud Console → create project → enable "Google Sheets API"
     and "Google Drive API".
  2. IAM & Admin → Service Accounts → create → Keys → Add key → JSON.
     Save it as backend/secrets/service_account.json  (never commit it!).
  3. Open your Google Sheet and Drive folder → Share → paste the service
     account e-mail (xxx@xxx.iam.gserviceaccount.com) as Editor.
  4. Put the path + ids in .env.
"""
from functools import lru_cache

from google.oauth2.service_account import Credentials
from googleapiclient.discovery import build

from app.config import settings

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]


def _credentials() -> Credentials:
    if not settings.google_service_account_file:
        raise RuntimeError("GOOGLE_SERVICE_ACCOUNT_FILE is not set in .env")
    return Credentials.from_service_account_file(settings.google_service_account_file, scopes=SCOPES)


@lru_cache
def sheets_service():
    return build("sheets", "v4", credentials=_credentials(), cache_discovery=False)


@lru_cache
def drive_service():
    return build("drive", "v3", credentials=_credentials(), cache_discovery=False)
