"""FastAPI web application serving the map discovery UI and REST API."""

from __future__ import annotations

from contextlib import asynccontextmanager, nullcontext
import mimetypes
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI, Header, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

# Windows Registry often maps .js to text/plain, which breaks ES module scripts
mimetypes.add_type("application/javascript", ".js")
mimetypes.add_type("text/css", ".css")
mimetypes.add_type("image/x-icon", ".ico")

from app.cache import SQLiteCache
from app.config import settings
from app.core.categories import SUBCATEGORY_META
from app.core.geo import parse_coordinates_text, parse_wkt_lines
from app.models import DiscoveryResponse, GeocodeResponse, GeocodeResult, MainCategory
from app.providers.base import get_json_with_retry
from app.providers.osm import fetch_trail_wkt
from app.providers.registry import DiscoveryService

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"

@asynccontextmanager
async def _lifespan(fastapi_app: FastAPI):
    shared_client = httpx.AsyncClient(
        follow_redirects=True,
        limits=httpx.Limits(max_connections=20, max_keepalive_connections=5),
    )
    fastapi_app.state.http_client = shared_client
    try:
        yield
    finally:
        await shared_client.aclose()


app = FastAPI(
    title="Attraction Circle",
    description="Spontaneous map-based discovery of natural, cultural, historical, and recreational sights.",
    version="1.0.0",
    lifespan=_lifespan,
)


def _client_ctx():
    shared = getattr(app.state, "http_client", None)
    if shared is not None:
        return nullcontext(shared)
    return httpx.AsyncClient(
        follow_redirects=True,
        limits=httpx.Limits(max_connections=20, max_keepalive_connections=5),
    )

cache = SQLiteCache(settings.sqlite_db_path)
discovery_service = DiscoveryService(cache)

if STATIC_DIR.is_dir():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/", include_in_schema=False)
async def index() -> FileResponse:
    """Serve the single-page interactive map explorer."""
    return FileResponse(
        STATIC_DIR / "index.html",
        headers={"Cache-Control": "no-cache"},
    )


@app.get("/favicon.ico", include_in_schema=False)
async def favicon() -> FileResponse:
    """Serve the site favicon."""
    return FileResponse(STATIC_DIR / "favicon.ico")


@app.get("/api/health")
async def health() -> dict[str, str]:
    """Liveness check endpoint."""
    return {"status": "ok"}


@app.get("/api/geocode", response_model=GeocodeResponse)
async def geocode_place(
    q: str = Query(..., min_length=1, max_length=160, description="Place name or lat, lon coordinates"),
) -> GeocodeResponse:
    """Resolve user-entered coordinates or place names to geographic candidates."""
    cleaned = q.strip()
    coords = parse_coordinates_text(cleaned)
    if coords is not None:
        lat, lon = coords
        return GeocodeResponse(
            query=cleaned,
            results=[
                GeocodeResult(
                    name=f"{lat:.5f}, {lon:.5f}",
                    subtitle="Direct coordinates",
                    lat=lat,
                    lon=lon,
                    source="coordinates",
                )
            ],
        )

    cache_key = f"geocode:{cleaned.lower()}"
    cached = cache.get(cache_key)
    if cached is not None:
        return GeocodeResponse.model_validate(cached)

    headers = {"User-Agent": settings.user_agent}
    results: list[GeocodeResult] = []
    async with _client_ctx() as client:
        try:
            payload = await get_json_with_retry(
                client,
                settings.photon_geocode_url,
                params={"q": cleaned, "limit": 5, "lang": "en"},
                headers=headers,
                timeout=8.0,
                retries=0,
            )
            for feat in payload.get("features", []):
                g_coords = (feat.get("geometry") or {}).get("coordinates") or []
                props = feat.get("properties") or {}
                if len(g_coords) < 2:
                    continue
                name = (props.get("name") or props.get("city") or cleaned).strip()
                parts = [
                    p
                    for p in (
                        props.get("city") if props.get("city") != name else None,
                        props.get("state"),
                        props.get("country"),
                    )
                    if p
                ]
                results.append(
                    GeocodeResult(
                        name=name,
                        subtitle=", ".join(parts),
                        lat=float(g_coords[1]),
                        lon=float(g_coords[0]),
                        source="photon",
                    )
                )
        except Exception:
            pass

        if not results:
            try:
                payload = await get_json_with_retry(
                    client,
                    settings.open_meteo_geocode_url,
                    params={"name": cleaned, "count": 5, "language": "en", "format": "json"},
                    headers=headers,
                    timeout=8.0,
                    retries=0,
                )
                for item in payload.get("results", []):
                    parts = [
                        p
                        for p in (item.get("admin1"), item.get("country"))
                        if p
                    ]
                    results.append(
                        GeocodeResult(
                            name=item.get("name") or cleaned,
                            subtitle=", ".join(parts),
                            lat=float(item["latitude"]),
                            lon=float(item["longitude"]),
                            source="open-meteo",
                        )
                    )
            except Exception:
                pass

    response = GeocodeResponse(query=cleaned, results=results)
    if results:
        cache.set(cache_key, response.model_dump(mode="json"), 7 * 24 * 3600)
    return response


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
        MainCategory.UTILITIES.value: {"label": "Shelters, Water & Bike", "subcategories": []},
    }
    for key, (main_cat, label) in SUBCATEGORY_META.items():
        grouped[main_cat.value]["subcategories"].append({"key": key, "label": label})
    return grouped


@app.get("/api/reverse-country")
async def reverse_country(
    lat: float = Query(..., ge=-90.0, le=90.0),
    lon: float = Query(..., ge=-180.0, le=180.0),
) -> dict[str, str]:
    """Resolve coordinates to an ISO country code for automatic language selection."""
    cache_key = f"revcountry:{round(lat, 1)}:{round(lon, 1)}"
    cached = cache.get(cache_key)
    if cached is not None:
        return cached
    country_code = ""
    async with _client_ctx() as client:
        try:
            payload = await get_json_with_retry(
                client,
                "https://photon.komoot.io/reverse",
                params={"lat": f"{lat:.5f}", "lon": f"{lon:.5f}", "limit": 1},
                headers={"User-Agent": settings.user_agent},
                timeout=6.0,
                retries=0,
            )
            features = payload.get("features") or []
            if features:
                country_code = str(
                    (features[0].get("properties") or {}).get("countrycode") or ""
                ).upper()
        except Exception:
            country_code = ""
    res = {"country_code": country_code}
    if country_code:
        cache.set(cache_key, res, 7 * 24 * 3600)
    return res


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
    include_shelters: bool = Query(
        default=False,
        description="Include remote cabins, shelters, bivouacs, and free/backcountry camps",
    ),
    include_water: bool = Query(
        default=False,
        description="Include drinking water taps and potable springs",
    ),
    include_bike_repair: bool = Query(
        default=False,
        description="Include public bicycle repair stations and bike shops",
    ),
    include_trails: bool = Query(
        default=True,
        description="Include local and regional marked hiking/cycling trails whose center lies within radius",
    ),
    include_toilets: bool = Query(
        default=False,
        description="Include public restrooms and accessible toilets",
    ),
    include_pit_stops: bool = Query(
        default=False,
        description="Include cafés, teahouses, and bakeries along the route",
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
        include_shelters=include_shelters,
        include_water=include_water,
        include_bike_repair=include_bike_repair,
        include_trails=include_trails,
        include_toilets=include_toilets,
        include_pit_stops=include_pit_stops,
        opentripmap_api_key=x_opentripmap_key,
        bypass_cache=bypass_cache,
        http_client=getattr(app.state, "http_client", None),
    )


@app.get("/api/osm/trail-geometry")
async def get_trail_geometry(
    osm_id: str = Query(..., pattern=r"^(relation|way)/\d+$", description="OSM relation or way ID"),
) -> dict[str, Any]:
    """Fetch full trail geometry from OSM (QLever) on explicit user request."""
    cache_key = f"trail_geom:{osm_id}"
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    async with _client_ctx() as client:
        wkt = await fetch_trail_wkt(client, osm_id)
    lines = parse_wkt_lines(wkt) if wkt else []
    payload = {
        "osm_id": osm_id,
        "lines": lines,
        "point_count": sum(len(seg) for seg in lines),
    }
    if lines:
        cache.set(cache_key, payload, 7 * 24 * 3600)
    return payload
