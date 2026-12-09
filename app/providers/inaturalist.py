"""iNaturalist biodiversity hotspot provider (clustered wildlife observations)."""

from __future__ import annotations

import time
from typing import Any

import httpx

from app.config import settings
from app.core.geo import haversine_km
from app.models import MainCategory, RawPlace, SourceStatus
from app.providers.base import BaseProvider, ProviderResult, get_json_with_retry


class INaturalistProvider(BaseProvider):
    """Clusters research-grade iNaturalist observations into biodiversity locations."""

    name = "inaturalist"
    label = "iNaturalist Biodiversity"

    async def fetch(
        self,
        client: httpx.AsyncClient,
        lat: float,
        lon: float,
        radius_km: float,
        **options: Any,
    ) -> ProviderResult:
        t0 = time.perf_counter()
        if not options.get("include_biodiversity", False):
            return ProviderResult(
                places=[],
                status=SourceStatus(
                    name=self.name,
                    label=self.label,
                    status="disabled",
                    count=0,
                    elapsed_ms=0,
                    message="Toggle Biodiversity layer to include species hotspots",
                ),
            )

        headers = {"User-Agent": settings.user_agent}
        try:
            payload = await get_json_with_retry(
                client,
                settings.inaturalist_api_url,
                params={
                    "lat": f"{lat:.6f}",
                    "lng": f"{lon:.6f}",
                    "radius": f"{radius_km:.2f}",
                    "quality_grade": "research",
                    "photos": "true",
                    "per_page": 80,
                    "order_by": "votes",
                },
                headers=headers,
                timeout=10.0,
                retries=1,
            )
            results = payload.get("results", [])
            clusters = self._cluster_observations(results, radius_km)
            return ProviderResult(
                places=clusters,
                status=SourceStatus(
                    name=self.name,
                    label=self.label,
                    status="ok",
                    count=len(clusters),
                    elapsed_ms=int((time.perf_counter() - t0) * 1000),
                    message=f"Aggregated {len(results)} research-grade observations",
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

    @staticmethod
    def _cluster_observations(
        observations: list[dict[str, Any]], radius_km: float
    ) -> list[RawPlace]:
        """Group individual wildlife sightings into spatial biodiversity hotspots."""
        cluster_radius_km = max(0.4, min(2.5, radius_km * 0.12))
        buckets: list[dict[str, Any]] = []

        for obs in observations:
            geojson = obs.get("geojson") or {}
            coords = geojson.get("coordinates")
            if not coords or len(coords) < 2:
                continue
            o_lon, o_lat = float(coords[0]), float(coords[1])
            taxon = obs.get("taxon") or {}
            species = (
                taxon.get("preferred_common_name")
                or taxon.get("name")
                or obs.get("species_guess")
                or "Notable species"
            )
            photo_url = None
            if obs.get("photos"):
                raw_url = obs["photos"][0].get("url", "")
                photo_url = raw_url.replace("square.", "medium.") if raw_url else None

            placed = False
            for b in buckets:
                if haversine_km(o_lat, o_lon, b["lat"], b["lon"]) <= cluster_radius_km:
                    b["species"].add(species)
                    b["count"] += 1
                    if not b["photo"] and photo_url:
                        b["photo"] = photo_url
                    placed = True
                    break

            if not placed:
                buckets.append(
                    {
                        "id": str(obs.get("id")),
                        "lat": o_lat,
                        "lon": o_lon,
                        "place_guess": (obs.get("place_guess") or "").split(",")[0].strip(),
                        "species": {species},
                        "count": 1,
                        "photo": photo_url,
                        "url": obs.get("uri")
                        or f"https://www.inaturalist.org/observations/{obs.get('id')}",
                    }
                )

        places: list[RawPlace] = []
        # Keep top hotspots with at least 2 sightings or top 6 clusters
        buckets.sort(key=lambda b: (b["count"], len(b["species"])), reverse=True)
        for b in buckets[:8]:
            species_list = sorted(b["species"])[:5]
            area_hint = b["place_guess"] or "Natural Area"
            title = f"Biodiversity Hotspot: {area_hint}"
            desc = (
                f"{b['count']} research-grade wildlife observations nearby, including "
                + ", ".join(species_list)
                + "."
            )
            places.append(
                RawPlace(
                    source="inaturalist",
                    source_id=b["id"],
                    name=title,
                    lat=b["lat"],
                    lon=b["lon"],
                    category=MainCategory.NATURE,
                    subcategory="biodiversity",
                    description=desc,
                    short_description=", ".join(species_list[:3]),
                    thumb_url=b["photo"],
                    image_url=b["photo"],
                    source_url=b["url"],
                    raw_score_hint=min(18.0, 6.0 + b["count"] * 1.5),
                )
            )
        return places
