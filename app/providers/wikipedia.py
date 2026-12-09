"""Wikipedia Geosearch provider with ring sampling for radii > 10 km."""

from __future__ import annotations

import asyncio
import time
from typing import Any

import httpx

from app.config import settings
from app.core.categories import classify_from_text, subcategory_info
from app.core.geo import haversine_km, ring_sample_points
from app.models import RawPlace, SourceStatus
from app.providers.base import BaseProvider, ProviderResult, get_json_with_retry


class WikipediaProvider(BaseProvider):
    """Discovers nearby Wikipedia articles with coordinates, summaries, and QIDs."""

    name = "wikipedia"
    label = "Wikipedia"

    async def fetch(
        self,
        client: httpx.AsyncClient,
        lat: float,
        lon: float,
        radius_km: float,
        **options: Any,
    ) -> ProviderResult:
        t0 = time.perf_counter()
        headers = {"User-Agent": settings.user_agent}
        sample_points = ring_sample_points(lat, lon, radius_km)
        # Keep Wikimedia concurrency <= 3 per API guidelines
        sem = asyncio.Semaphore(3)

        async def _query_point(p_lat: float, p_lon: float, p_rad_m: int) -> dict[str, Any]:
            async with sem:
                params = {
                    "action": "query",
                    "generator": "geosearch",
                    "ggscoord": f"{p_lat:.6f}|{p_lon:.6f}",
                    "ggsradius": p_rad_m,
                    "ggslimit": 50,
                    "prop": "coordinates|pageimages|pageprops|extracts|info",
                    "piprop": "thumbnail",
                    "pithumbsize": 640,
                    "exintro": 1,
                    "explaintext": 1,
                    "exsentences": 3,
                    "inprop": "url",
                    "format": "json",
                }
                return await get_json_with_retry(
                    client,
                    settings.wikipedia_api_url,
                    params=params,
                    headers=headers,
                    timeout=10.0,
                    retries=1,
                )

        try:
            responses = await asyncio.gather(
                *[_query_point(p_lat, p_lon, p_rad_m) for p_lat, p_lon, p_rad_m in sample_points],
                return_exceptions=True,
            )
        except Exception as exc:
            return ProviderResult(
                places=[],
                status=SourceStatus(
                    name=self.name,
                    label=self.label,
                    status="error",
                    elapsed_ms=int((time.perf_counter() - t0) * 1000),
                    message=str(exc),
                ),
            )

        places: list[RawPlace] = []
        seen_pages: set[int] = set()
        errors = 0

        for resp in responses:
            if isinstance(resp, Exception):
                errors += 1
                continue
            pages = resp.get("query", {}).get("pages", {})
            for page_id_str, page in pages.items():
                page_id = int(page.get("pageid") or page_id_str)
                if page_id in seen_pages:
                    continue
                seen_pages.add(page_id)

                coords_list = page.get("coordinates") or []
                if not coords_list:
                    continue
                p_lat = float(coords_list[0]["lat"])
                p_lon = float(coords_list[0]["lon"])
                if haversine_km(lat, lon, p_lat, p_lon) > radius_km:
                    continue

                title = (page.get("title") or "").strip()
                extract = (page.get("extract") or "").strip()
                if not title:
                    continue

                subcat = classify_from_text(title, extract)
                qid = (page.get("pageprops") or {}).get("wikibase_item")
                # Keep if it matched an attraction keyword OR has a Wikidata item
                # (Wikidata enrichment will further verify/prune non-attractions)
                if subcat is None:
                    # Reject obvious noise patterns immediately
                    from app.core.categories import NOISE_TEXT_PATTERNS

                    combined_lower = f"{title} {extract}".lower()
                    if any(pat in combined_lower for pat in NOISE_TEXT_PATTERNS):
                        continue
                    if not qid:
                        continue
                    subcat = "unclassified_wp"

                main_cat, _ = subcategory_info(subcat)
                thumb = (page.get("thumbnail") or {}).get("source")
                full_url = page.get("fullurl") or (
                    f"https://en.wikipedia.org/wiki/{title.replace(' ', '_')}"
                )

                places.append(
                    RawPlace(
                        source="wikipedia",
                        source_id=str(page_id),
                        name=title,
                        lat=p_lat,
                        lon=p_lon,
                        category=main_cat,
                        subcategory=subcat,
                        description=extract,
                        short_description=extract[:200],
                        wikidata_id=qid,
                        wikipedia_url=full_url,
                        wikipedia_title=title,
                        thumb_url=thumb,
                        image_url=thumb,
                        source_url=full_url,
                    )
                )

        status_str = "ok" if places or errors < len(responses) else "error"
        return ProviderResult(
            places=places,
            status=SourceStatus(
                name=self.name,
                label=self.label,
                status=status_str,
                count=len(places),
                elapsed_ms=int((time.perf_counter() - t0) * 1000),
                message=f"Queried {len(sample_points)} region(s)",
            ),
        )
