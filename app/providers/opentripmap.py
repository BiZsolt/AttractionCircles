"""OpenTripMap tourism POI provider (requires free or commercial API key)."""

from __future__ import annotations

import time
from typing import Any

import httpx

from app.config import settings
from app.core.categories import classify_from_text, subcategory_info
from app.models import RawPlace, SourceStatus
from app.providers.base import BaseProvider, ProviderResult, extract_qid, get_json_with_retry

_KIND_TO_SUBCAT: list[tuple[str, str]] = [
    ("waterfalls", "waterfall"),
    ("caves", "cave"),
    ("view_points", "viewpoint"),
    ("mountain_peaks", "mountain_peak"),
    ("natural_springs", "spring"),
    ("geological_formations", "geological_formation"),
    ("castles", "castle_fortification"),
    ("fortifications", "castle_fortification"),
    ("archaeology", "archaeological_site"),
    ("ruins", "ruins"),
    ("bridges", "historic_bridge"),
    ("industrial_facilities", "industrial_heritage"),
    ("monuments_and_memorials", "historic_monument"),
    ("museums", "museum"),
    ("churches", "church_monastery"),
    ("cathedrals", "church_monastery"),
    ("monasteries", "church_monastery"),
    ("sculptures", "sculpture_monument"),
    ("historic_architecture", "historic_building"),
    ("gardens_and_parks", "cultural_landscape"),
    ("nature_reserves", "forest_area"),
]


class OpenTripMapProvider(BaseProvider):
    """Fetches tourist attractions from OpenTripMap when an API key is configured."""

    name = "opentripmap"
    label = "OpenTripMap"

    async def fetch(
        self,
        client: httpx.AsyncClient,
        lat: float,
        lon: float,
        radius_km: float,
        **options: Any,
    ) -> ProviderResult:
        t0 = time.perf_counter()
        api_key = (options.get("opentripmap_api_key") or settings.opentripmap_api_key).strip()
        if not api_key:
            return ProviderResult(
                places=[],
                status=SourceStatus(
                    name=self.name,
                    label=self.label,
                    status="key_required",
                    count=0,
                    elapsed_ms=0,
                    message="Optional API key not set (OPENTRIPMAP_API_KEY)",
                ),
            )

        headers = {"User-Agent": settings.user_agent}
        radius_m = int(min(50000, max(500, radius_km * 1000)))
        try:
            payload = await get_json_with_retry(
                client,
                f"{settings.opentripmap_api_url}/radius",
                params={
                    "radius": radius_m,
                    "lon": f"{lon:.6f}",
                    "lat": f"{lat:.6f}",
                    "kinds": "interesting_places,natural,cultural,historic,architecture,religion",
                    "rate": 2,
                    "format": "json",
                    "limit": 80,
                    "apikey": api_key,
                },
                headers=headers,
                timeout=10.0,
                retries=1,
            )
            items = payload if isinstance(payload, list) else payload.get("features", [])
            places: list[RawPlace] = []
            for item in items:
                props = item.get("properties", item)
                geom = item.get("geometry", {})
                coords = geom.get("coordinates")
                p_lat = props.get("point", {}).get("lat") or (coords[1] if coords else None)
                p_lon = props.get("point", {}).get("lon") or (coords[0] if coords else None)
                name = (props.get("name") or "").strip()
                if not name or p_lat is None or p_lon is None:
                    continue

                kinds = (props.get("kinds") or "").lower()
                subcat = None
                for k_prefix, mapped in _KIND_TO_SUBCAT:
                    if k_prefix in kinds:
                        subcat = mapped
                        break
                if not subcat:
                    subcat = classify_from_text(name, kinds) or "historic_building"
                main_cat, _ = subcategory_info(subcat)

                places.append(
                    RawPlace(
                        source="opentripmap",
                        source_id=str(props.get("xid") or name),
                        name=name,
                        lat=float(p_lat),
                        lon=float(p_lon),
                        category=main_cat,
                        subcategory=subcat,
                        wikidata_id=extract_qid(props.get("wikidata")),
                        raw_score_hint=float(props.get("rate") or 0) * 3.0,
                        tags={"otm_kinds": kinds},
                    )
                )

            return ProviderResult(
                places=places,
                status=SourceStatus(
                    name=self.name,
                    label=self.label,
                    status="ok",
                    count=len(places),
                    elapsed_ms=int((time.perf_counter() - t0) * 1000),
                    message="Active",
                ),
            )
        except Exception as exc:
            return ProviderResult(
                places=[],
                status=SourceStatus(
                    name=self.name,
                    label=self.label,
                    status="error",
                    count=0,
                    elapsed_ms=int((time.perf_counter() - t0) * 1000),
                    message=str(exc),
                ),
            )
