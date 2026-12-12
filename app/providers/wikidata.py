"""Wikidata SPARQL spatial discovery and wbgetentities batch enrichment."""

from __future__ import annotations

import asyncio
import time
from typing import Any
from urllib.parse import quote

import httpx

from app.config import settings
from app.core.categories import (
    classify_from_text,
    classify_wikidata_qids,
    subcategory_info,
)
from app.core.geo import parse_wkt_point
from app.models import RawPlace, SourceStatus
from app.providers.base import BaseProvider, ProviderResult, extract_qid, get_json_with_retry, safe_float

# Heritage designation QIDs that mark UNESCO or national heritage importance
UNESCO_HERITAGE_QIDS = {"Q9259", "Q43113623", "Q16617071"}


def _commons_filepath_url(filename: str, width: int = 800) -> str:
    """Build a direct Wikimedia Commons Special:FilePath thumbnail URL."""
    cleaned = filename.strip().replace(" ", "_")
    return f"https://commons.wikimedia.org/wiki/Special:FilePath/{quote(cleaned)}?width={width}"


class WikidataProvider(BaseProvider):
    """Discovers notable geotagged Wikidata entities and batch-enriches QIDs."""

    name = "wikidata"
    label = "Wikidata"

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
        min_sitelinks = 2 if radius_km >= 10 else 1

        sparql = f"""SELECT ?place ?coord ?dist ?sl WHERE {{
  SERVICE wikibase:around {{
    ?place wdt:P625 ?coord .
    bd:serviceParam wikibase:center "Point({lon:.6f} {lat:.6f})"^^geo:wktLiteral .
    bd:serviceParam wikibase:radius "{radius_km:.2f}" .
    bd:serviceParam wikibase:distance ?dist .
  }}
  ?place wikibase:sitelinks ?sl .
  FILTER(?sl >= {min_sitelinks})
}}
ORDER BY DESC(?sl)
LIMIT 80"""

        try:
            payload = await get_json_with_retry(
                client,
                settings.wikidata_sparql_url,
                data={"query": sparql},
                headers={**headers, "Accept": "application/sparql-results+json"},
                method="POST",
                timeout=12.0,
                retries=1,
            )
            bindings = payload.get("results", {}).get("bindings", [])
            qids: list[str] = []
            coords_by_qid: dict[str, tuple[float, float]] = {}
            sitelinks_by_qid: dict[str, int] = {}

            for row in bindings:
                qid = extract_qid(row.get("place", {}).get("value"))
                if not qid or qid in coords_by_qid:
                    continue
                coords = parse_wkt_point(row.get("coord", {}).get("value", ""))
                if not coords:
                    continue
                qids.append(qid)
                coords_by_qid[qid] = coords
                sitelinks_by_qid[qid] = int(
                    float(row.get("sl", {}).get("value") or 0)
                )

            entities = await self.fetch_entities_batch(client, qids)
            places: list[RawPlace] = []

            for qid in qids:
                ent = entities.get(qid)
                if not ent:
                    continue
                place = self._entity_to_raw_place(
                    qid,
                    ent,
                    coords_by_qid[qid],
                    sitelinks_by_qid.get(qid, 0),
                )
                if place is not None:
                    places.append(place)

            return ProviderResult(
                places=places,
                status=SourceStatus(
                    name=self.name,
                    label=self.label,
                    status="ok",
                    count=len(places),
                    elapsed_ms=int((time.perf_counter() - t0) * 1000),
                    message=f"Enriched {len(places)} notable entities",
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

    async def fetch_entities_batch(
        self, client: httpx.AsyncClient, qids: list[str]
    ) -> dict[str, dict[str, Any]]:
        """Fetch Wikidata entity records in batches of 50 via wbgetentities."""
        unique_qids = [q for q in dict.fromkeys(qids) if q and q.startswith("Q")]
        if not unique_qids:
            return {}

        headers = {"User-Agent": settings.user_agent}
        sem = asyncio.Semaphore(3)
        chunks = [unique_qids[i : i + 50] for i in range(0, len(unique_qids), 50)]

        async def _fetch_chunk(chunk: list[str]) -> dict[str, dict[str, Any]]:
            async with sem:
                raw = await get_json_with_retry(
                    client,
                    settings.wikidata_api_url,
                    params={
                        "action": "wbgetentities",
                        "ids": "|".join(chunk),
                        "props": "labels|descriptions|claims|sitelinks",
                        "languages": "en",
                        "format": "json",
                    },
                    headers=headers,
                    timeout=10.0,
                    retries=1,
                )
            # Strip bulky unused claims/sitelinks immediately to keep memory low
            compact: dict[str, dict[str, Any]] = {}
            for qid, ent in (raw.get("entities") or {}).items():
                claims = ent.get("claims") or {}
                kept_claims: dict[str, Any] = {}
                for prop in ("P31", "P1435"):
                    if prop in claims:
                        kept_claims[prop] = claims[prop]
                for prop in ("P18", "P856", "P757", "P2044", "P571"):
                    if claims.get(prop):
                        kept_claims[prop] = claims[prop][:1]
                sitelinks = ent.get("sitelinks") or {}
                kept_sitelinks = {"enwiki": sitelinks["enwiki"]} if "enwiki" in sitelinks else {}
                compact[qid] = {
                    "labels": {"en": (ent.get("labels") or {}).get("en") or {}},
                    "descriptions": {"en": (ent.get("descriptions") or {}).get("en") or {}},
                    "claims": kept_claims,
                    "sitelinks": kept_sitelinks,
                    "_sitelinks_count": len(sitelinks),
                }
            return compact

        results = await asyncio.gather(
            *[_fetch_chunk(c) for c in chunks], return_exceptions=True
        )
        merged: dict[str, dict[str, Any]] = {}
        for res in results:
            if isinstance(res, dict):
                merged.update(res)
        return merged

    @staticmethod
    def extract_entity_enrichment(entity: dict[str, Any]) -> dict[str, Any]:
        """Parse useful attraction fields from a wbgetentities entity dict."""
        labels = entity.get("labels", {})
        descs = entity.get("descriptions", {})
        claims = entity.get("claims", {})
        sitelinks = entity.get("sitelinks", {})

        label = (labels.get("en") or {}).get("value", "")
        description = (descs.get("en") or {}).get("value", "")

        p31_qids = [
            stmt["mainsnak"]["datavalue"]["value"]["id"]
            for stmt in claims.get("P31", [])
            if stmt.get("mainsnak", {}).get("datavalue", {}).get("type") == "wikibase-entityid"
        ]
        p1435_qids = [
            stmt["mainsnak"]["datavalue"]["value"]["id"]
            for stmt in claims.get("P1435", [])
            if stmt.get("mainsnak", {}).get("datavalue", {}).get("type") == "wikibase-entityid"
        ]

        image_name = None
        if claims.get("P18"):
            dv = claims["P18"][0].get("mainsnak", {}).get("datavalue", {})
            if dv.get("type") == "string":
                image_name = dv.get("value")

        official_url = None
        if claims.get("P856"):
            dv = claims["P856"][0].get("mainsnak", {}).get("datavalue", {})
            if dv.get("type") == "string":
                official_url = dv.get("value")

        unesco_id = None
        if claims.get("P757"):
            dv = claims["P757"][0].get("mainsnak", {}).get("datavalue", {})
            if dv.get("type") == "string":
                unesco_id = dv.get("value")

        elevation_m = None
        if claims.get("P2044"):
            dv = claims["P2044"][0].get("mainsnak", {}).get("datavalue", {})
            if dv.get("type") == "quantity":
                elevation_m = safe_float(dv.get("value", {}).get("amount"))

        inception = None
        if claims.get("P571"):
            dv = claims["P571"][0].get("mainsnak", {}).get("datavalue", {})
            if dv.get("type") == "time":
                raw_time = dv.get("value", {}).get("time", "")
                if len(raw_time) >= 5:
                    inception = raw_time[1:5].lstrip("0")

        enwiki_title = (sitelinks.get("enwiki") or {}).get("title")
        enwiki_url = (
            f"https://en.wikipedia.org/wiki/{quote(enwiki_title.replace(' ', '_'))}"
            if enwiki_title
            else None
        )

        is_unesco = bool(unesco_id) or any(
            q in UNESCO_HERITAGE_QIDS for q in (p31_qids + p1435_qids)
        )

        return {
            "label": label,
            "description": description,
            "p31_qids": p31_qids,
            "p1435_qids": p1435_qids,
            "image_name": image_name,
            "official_url": official_url,
            "unesco_id": unesco_id,
            "is_unesco": is_unesco,
            "elevation_m": elevation_m,
            "inception": inception,
            "enwiki_title": enwiki_title,
            "enwiki_url": enwiki_url,
            "sitelinks_count": int(entity.get("_sitelinks_count", len(sitelinks))),
        }

    def _entity_to_raw_place(
        self,
        qid: str,
        entity: dict[str, Any],
        coords: tuple[float, float],
        sitelinks_hint: int,
    ) -> RawPlace | None:
        info = self.extract_entity_enrichment(entity)
        name = info["label"]
        if not name:
            return None

        subcat = classify_wikidata_qids(info["p31_qids"])
        if subcat is None and info["is_unesco"]:
            subcat = "unesco_heritage"
        if subcat is None:
            subcat = classify_from_text(name, info["description"])
        if subcat is None:
            return None

        main_cat, _ = subcategory_info(subcat)
        thumb = _commons_filepath_url(info["image_name"], 700) if info["image_name"] else None
        full_img = _commons_filepath_url(info["image_name"], 1200) if info["image_name"] else None

        return RawPlace(
            source="wikidata",
            source_id=qid,
            name=name,
            lat=coords[0],
            lon=coords[1],
            category=main_cat,
            subcategory=subcat,
            description=info["description"],
            short_description=info["description"],
            wikidata_id=qid,
            wikipedia_url=info["enwiki_url"],
            wikipedia_title=info["enwiki_title"],
            image_url=full_img,
            thumb_url=thumb,
            official_url=info["official_url"],
            source_url=f"https://www.wikidata.org/wiki/{qid}",
            sitelinks_count=max(sitelinks_hint, info["sitelinks_count"]),
            is_unesco=info["is_unesco"],
            unesco_id=info["unesco_id"],
            elevation_m=info["elevation_m"],
            inception=info["inception"],
            heritage_status="UNESCO World Heritage" if info["is_unesco"] else None,
        )
