"""UNESCO World Heritage Centre dataset provider (cached locally in SQLite)."""

from __future__ import annotations

import time
from typing import Any

import httpx

from app.cache import SQLiteCache
from app.config import settings
from app.core.geo import haversine_km
from app.models import MainCategory, RawPlace, SourceStatus
from app.providers.base import BaseProvider, ProviderResult, get_json_with_retry

_UNESCO_CACHE_KEY = "static:unesco_whc001_v2"
_UNESCO_TTL_SECONDS = 7 * 24 * 3600


class UnescoProvider(BaseProvider):
    """Queries official UNESCO World Heritage sites (CC BY-SA 4.0) with local caching."""

    name = "unesco"
    label = "UNESCO World Heritage"

    def __init__(self, cache: SQLiteCache) -> None:
        self._cache = cache
        self._mem_sites: list[dict[str, Any]] | None = None
        self._mem_expires_at: float = 0.0

    async def fetch(
        self,
        client: httpx.AsyncClient,
        lat: float,
        lon: float,
        radius_km: float,
        **options: Any,
    ) -> ProviderResult:
        t0 = time.perf_counter()
        try:
            sites, from_cache = await self._load_sites(client)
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

        places: list[RawPlace] = []
        for site in sites:
            dist = haversine_km(lat, lon, site["lat"], site["lon"])
            if dist <= radius_km:
                cat_str = (site.get("category") or "").lower()
                main_cat = (
                    MainCategory.NATURE
                    if cat_str == "natural"
                    else MainCategory.ARCHITECTURE_CULTURE
                )
                subcat = (
                    "natural_monument" if cat_str == "natural" else "unesco_heritage"
                )
                uid = str(site["id"])
                places.append(
                    RawPlace(
                        source="unesco",
                        source_id=uid,
                        name=site["name"],
                        lat=site["lat"],
                        lon=site["lon"],
                        category=main_cat,
                        subcategory=subcat,
                        description=site.get("description", ""),
                        short_description=f"UNESCO {site.get('category', '')} World Heritage Site".strip(),
                        thumb_url=site.get("image_url"),
                        image_url=site.get("image_url"),
                        source_url=f"https://whc.unesco.org/en/list/{uid}",
                        official_url=f"https://whc.unesco.org/en/list/{uid}",
                        is_unesco=True,
                        unesco_id=uid,
                        inception=str(site.get("date_inscribed") or "") or None,
                        heritage_status="UNESCO World Heritage",
                        tags={
                            "unesco_category": site.get("category", ""),
                            "states": site.get("states", ""),
                            "danger": str(site.get("danger", False)),
                        },
                    )
                )

        return ProviderResult(
            places=places,
            status=SourceStatus(
                name=self.name,
                label=self.label,
                status="cached" if from_cache else "ok",
                count=len(places),
                elapsed_ms=int((time.perf_counter() - t0) * 1000),
                message=f"Matched from {len(sites)} World Heritage sites",
            ),
        )

    async def _load_sites(self, client: httpx.AsyncClient) -> tuple[list[dict[str, Any]], bool]:
        if self._mem_sites is not None and time.time() < self._mem_expires_at:
            return self._mem_sites, True
        cached = self._cache.get(_UNESCO_CACHE_KEY)
        if cached is not None:
            self._mem_sites = cached
            self._mem_expires_at = time.time() + 3600
            return cached, True

        headers = {"User-Agent": settings.user_agent}
        sites: list[dict[str, Any]] = []
        offset = 0
        limit = 100

        while True:
            payload = await get_json_with_retry(
                client,
                settings.unesco_api_url,
                params={"limit": limit, "offset": offset},
                headers=headers,
                timeout=15.0,
                retries=1,
            )
            records = payload.get("results", [])
            if not records:
                break
            for rec in records:
                pt = rec.get("geo_point_2d") or {}
                r_lat = pt.get("lat")
                r_lon = pt.get("lon")
                name = (rec.get("name_en") or rec.get("name_fr") or "").strip()
                if r_lat is None or r_lon is None or not name:
                    continue
                states_raw = rec.get("states_names")
                states = (
                    ", ".join(states_raw)
                    if isinstance(states_raw, list)
                    else str(states_raw or "")
                )
                img_obj = rec.get("main_image_url")
                img_url = (
                    img_obj.get("url")
                    if isinstance(img_obj, dict)
                    else (img_obj if isinstance(img_obj, str) else None)
                )
                sites.append(
                    {
                        "id": rec.get("id_no") or rec.get("uuid") or name,
                        "name": name,
                        "lat": float(r_lat),
                        "lon": float(r_lon),
                        "description": (rec.get("short_description_en") or "").strip(),
                        "category": rec.get("category") or "Cultural",
                        "date_inscribed": rec.get("date_inscribed"),
                        "states": states,
                        "image_url": img_url,
                        "danger": bool(rec.get("danger")),
                    }
                )
            offset += limit
            total = int(payload.get("total_count") or 0)
            if offset >= total or len(records) < limit:
                break

        if sites:
            self._cache.set(_UNESCO_CACHE_KEY, sites, _UNESCO_TTL_SECONDS)
            self._mem_sites = sites
            self._mem_expires_at = time.time() + 3600
        return sites, False
