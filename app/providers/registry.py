"""Provider registry and discovery orchestration pipeline."""

from __future__ import annotations

import asyncio
from contextlib import nullcontext
import weakref
from typing import Any

import httpx

from app.cache import SQLiteCache
from app.config import settings
from app.core.categories import classify_from_text, classify_wikidata_qids, subcategory_info
from app.core.deduplicator import deduplicate_places
from app.core.geo import make_cache_key
from app.core.scoring import rank_and_filter_attractions
from app.models import Attraction, DiscoveryResponse, RawPlace, SourceStatus
from app.providers.base import BaseProvider
from app.providers.commons import CommonsEnricher
from app.providers.inaturalist import INaturalistProvider
from app.providers.osm import OpenStreetMapProvider
from app.providers.opentripmap import OpenTripMapProvider
from app.providers.refuges import RefugesInfoProvider
from app.providers.unesco import UnescoProvider
from app.providers.wikidata import WikidataProvider, _commons_filepath_url
from app.providers.wikipedia import WikipediaProvider


class DiscoveryService:
    """Coordinates parallel provider queries, Wikidata enrichment, deduplication, and caching."""

    def __init__(self, cache: SQLiteCache) -> None:
        self.cache = cache
        self.wikidata = WikidataProvider()
        self.commons = CommonsEnricher()
        self._sem_by_loop: weakref.WeakKeyDictionary[
            asyncio.AbstractEventLoop, asyncio.Semaphore
        ] = weakref.WeakKeyDictionary()
        self.providers: list[BaseProvider] = [
            OpenStreetMapProvider(),
            RefugesInfoProvider(),
            self.wikidata,
            WikipediaProvider(),
            UnescoProvider(cache),
            OpenTripMapProvider(),
            INaturalistProvider(),
        ]

    def _get_semaphore(self) -> asyncio.Semaphore:
        loop = asyncio.get_running_loop()
        sem = self._sem_by_loop.get(loop)
        if sem is None:
            sem = asyncio.Semaphore(3)
            self._sem_by_loop[loop] = sem
        return sem

    async def discover(
        self,
        lat: float,
        lon: float,
        radius_km: float,
        *,
        include_biodiversity: bool = False,
        include_shelters: bool = False,
        include_water: bool = False,
        include_bike_repair: bool = False,
        include_trails: bool = True,
        include_toilets: bool = False,
        include_pit_stops: bool = False,
        opentripmap_api_key: str | None = None,
        bypass_cache: bool = False,
        http_client: httpx.AsyncClient | None = None,
    ) -> DiscoveryResponse:
        """Run full multi-source attraction discovery around (lat, lon)."""
        cache_key = make_cache_key(
            lat,
            lon,
            radius_km,
            include_biodiversity,
            include_shelters,
            include_water,
            include_bike_repair,
            include_trails,
            include_toilets,
            include_pit_stops,
        )
        if not bypass_cache and not opentripmap_api_key:
            cached_payload = self.cache.get(cache_key)
            if cached_payload is not None:
                resp = DiscoveryResponse.model_validate(cached_payload)
                resp.cached = True
                return resp

        async with self._get_semaphore():
            client_ctx = (
                nullcontext(http_client)
                if http_client is not None
                else httpx.AsyncClient(
                    follow_redirects=True,
                    limits=httpx.Limits(max_connections=20, max_keepalive_connections=5),
                )
            )
            async with client_ctx as client:
                results = await asyncio.gather(
                    *[
                        provider.fetch(
                            client,
                            lat,
                            lon,
                            radius_km,
                            include_biodiversity=include_biodiversity,
                            include_shelters=include_shelters,
                            include_water=include_water,
                            include_bike_repair=include_bike_repair,
                            include_trails=include_trails,
                            include_toilets=include_toilets,
                            include_pit_stops=include_pit_stops,
                            opentripmap_api_key=opentripmap_api_key,
                        )
                        for provider in self.providers
                    ],
                    return_exceptions=True,
                )

                raw_places: list[RawPlace] = []
                statuses: list[SourceStatus] = []

                for provider, res in zip(self.providers, results):
                    if isinstance(res, Exception):
                        statuses.append(
                            SourceStatus(
                                name=provider.name,
                                label=provider.label,
                                status="error",
                                message=str(res),
                            )
                        )
                    else:
                        raw_places.extend(res.places)
                        if res.status:
                            statuses.append(res.status)

                # Batch-enrich any QIDs found in OSM/Wikipedia/OTM that weren't fetched by WikidataProvider
                await self._enrich_linked_wikidata(client, raw_places)

                # Drop Wikipedia entries that remained unclassified after Wikidata enrichment
                filtered_raw = [
                    p for p in raw_places if p.subcategory != "unclassified_wp"
                ]
                raw_places.clear()

                attractions: list[Attraction] = deduplicate_places(
                    filtered_raw, lat, lon, radius_km
                )
                filtered_raw.clear()
                attractions = rank_and_filter_attractions(attractions)

                # Enrich top attractions lacking photos using location-matched Wikimedia Commons
                commons_status = await self.commons.enrich(
                    client, attractions[:60], lat, lon, radius_km
                )
                statuses.append(commons_status)

        category_counts: dict[str, int] = {}
        for attr in attractions:
            category_counts[attr.category.value] = (
                category_counts.get(attr.category.value, 0) + 1
            )

        response = DiscoveryResponse(
            center_lat=lat,
            center_lon=lon,
            radius_km=radius_km,
            total_count=len(attractions),
            cached=False,
            attractions=attractions,
            sources=statuses,
            category_counts=category_counts,
        )

        primary_error = any(
            s.name in {"osm", "wikidata", "wikipedia", "unesco"} and s.status == "error"
            for s in statuses
        )
        if not opentripmap_api_key and attractions and not primary_error:
            self.cache.set(
                cache_key,
                response.model_dump(mode="json"),
                settings.cache_ttl_seconds,
            )
        return response

    async def _enrich_linked_wikidata(
        self, client: httpx.AsyncClient, raw_places: list[RawPlace]
    ) -> None:
        """Enrich OSM/Wikipedia places that carry a Wikidata QID using wbgetentities."""
        already_wd = {p.wikidata_id for p in raw_places if p.source == "wikidata" and p.wikidata_id}
        qids_needed = [
            p.wikidata_id
            for p in raw_places
            if p.wikidata_id and p.wikidata_id not in already_wd
        ]
        if not qids_needed:
            return

        try:
            entities = await self.wikidata.fetch_entities_batch(client, qids_needed[:150])
        except Exception:
            return

        for p in raw_places:
            if not p.wikidata_id or p.wikidata_id not in entities:
                continue
            info = self.wikidata.extract_entity_enrichment(entities[p.wikidata_id])
            p.sitelinks_count = max(p.sitelinks_count, info["sitelinks_count"])
            if not p.description and info["description"]:
                p.description = info["description"]
            if not p.short_description and info["description"]:
                p.short_description = info["description"]
            if not p.wikipedia_url and info["enwiki_url"]:
                p.wikipedia_url = info["enwiki_url"]
                p.wikipedia_title = info["enwiki_title"]
            if not p.thumb_url and info["image_name"]:
                p.thumb_url = _commons_filepath_url(info["image_name"], 640)
                p.image_url = _commons_filepath_url(info["image_name"], 1200)
            if not p.official_url and info["official_url"]:
                p.official_url = info["official_url"]
            if not p.elevation_m and info["elevation_m"] is not None:
                p.elevation_m = info["elevation_m"]
            if not p.inception and info["inception"]:
                p.inception = info["inception"]
            if info["is_unesco"]:
                p.is_unesco = True
                p.unesco_id = p.unesco_id or info["unesco_id"]
                p.heritage_status = p.heritage_status or "UNESCO World Heritage"

            if p.subcategory == "unclassified_wp":
                resolved = classify_wikidata_qids(info["p31_qids"])
                if resolved is None and info["is_unesco"]:
                    resolved = "unesco_heritage"
                if resolved is None:
                    resolved = classify_from_text(p.name, f"{info['description']} {p.description}")
                if resolved is not None:
                    p.subcategory = resolved
                    p.category, _ = subcategory_info(resolved)
