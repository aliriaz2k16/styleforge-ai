"""
=====================================================================
SECTION: FASTAPI - SHARED DEPENDENCIES
=====================================================================
get_service      the StyleForgeService built ONCE at startup (main.py lifespan)
require_api_key  optional service-to-service auth for the agent endpoints
"""
from fastapi import Depends, Header, HTTPException, Request, status

from app.agents.service import StyleForgeService
from app.config import Settings, get_settings


def get_service(request: Request) -> StyleForgeService:
    return request.app.state.styleforge_service


def require_api_key(
    x_api_key: str | None = Header(default=None),
    settings: Settings = Depends(get_settings),
) -> None:
    """If SERVICE_API_KEY is set, the caller must send the same value in X-API-Key.
    Empty (the default) disables the check, which the bundled Streamlit UI needs."""
    if settings.service_api_key and x_api_key != settings.service_api_key:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or missing API key")
