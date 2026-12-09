"""FastAPI web application serving the map discovery UI and REST API."""

from __future__ import annotations

import mimetypes
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Header, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

# Windows Registry often maps .js to text/plain, which breaks ES module scripts
mimetypes.add_type("application/javascript", ".js")
mimetypes.add_type("text/css", ".css")

from app.cache import SQLiteCache
from app.config import settings
from app.core.categories import SUBCATEGORY_META
from app.models import DiscoveryResponse, MainCategory
from app.providers.registry import DiscoveryService

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"

app = FastAPI(
    title="Attraction Circle",
    description="Spontaneous map-based discovery of natural, cultural, historical, and recreational sights.",
    version="1.0.0",
)

cache = SQLiteCache(settings.sqlite_db_path)
discovery_service = DiscoveryService(cache)

if STATIC_DIR.is_dir():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/", include_in_schema=False)
async def index() -> FileResponse:
    """Serve the single-page interactive map explorer."""
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/health")
async def health() -> dict[str, str]:
    """Liveness check endpoint."""
    return {"status": "ok"}


@app.get("/api/categories")
async def get_categories() -> dict[str, Any]:
    """Return all attraction categories and subcategories for UI filters."""
    grouped: dict[str, dict[str, Any]] = {
        MainCategory.NATURE.value: {"label": "Nature", "subcategories": []},
        MainCategory.HISTORY.value: {"label": "History & Archaeology", "subcategories": []},
        MainCategory.ARCHITECTURE_CULTURE.value: {
            "label": "Architecture & Culture",
            "subcategories": [],
        },
        MainCategory.RECREATION.value: {"label": "Outdoor Recreation", "subcategories": []},
    }
    for key, (main_cat, label) in SUBCATEGORY_META.items():
        grouped[main_cat.value]["subcategories"].append({"key": key, "label": label})
    return grouped


@app.get("/api/discover", response_model=DiscoveryResponse)
async def discover_attractions(
    lat: float = Query(..., ge=-90.0, le=90.0, description="Center latitude"),
    lon: float = Query(..., ge=-180.0, le=180.0, description="Center longitude"),
    radius_km: float = Query(
        default=10.0,
        ge=0.5,
        le=50.0,
        description="Search radius in kilometers (0.5 to 50)",
    ),
    include_biodiversity: bool = Query(
        default=False,
        description="Include clustered iNaturalist wildlife biodiversity hotspots",
    ),
    bypass_cache: bool = Query(default=False, description="Force live refresh"),
    x_opentripmap_key: str | None = Header(default=None),
) -> DiscoveryResponse:
    """Discover interesting sights within radius_km around (lat, lon)."""
    return await discovery_service.discover(
        lat=lat,
        lon=lon,
        radius_km=radius_km,
        include_biodiversity=include_biodiversity,
        opentripmap_api_key=x_opentripmap_key,
        bypass_cache=bypass_cache,
    )
