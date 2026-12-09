"""Wikimedia Commons image search and metadata enrichment."""

from __future__ import annotations

import re
import time
from typing import Any

import httpx

from app.config import settings
from app.core.geo import haversine_km
from app.models import Attraction, SourceStatus
from app.providers.base import get_json_with_retry

_HTML_TAG_RE = re.compile(r"<[^>]+>")


def _strip_html(raw: str) -> str:
    return _HTML_TAG_RE.sub("", raw or "").strip()


def _name_tokens(text: str) -> set[str]:
    return {
        tok
        for tok in re.findall(r"[a-z0-9]+", text.lower())
        if len(tok) >= 3 and tok not in {"file", "jpg", "jpeg", "png", "the", "and"}
    }


class CommonsEnricher:
    """Attaches location-verified Wikimedia Commons photos and licenses to attractions."""

    name = "commons"
    label = "Wikimedia Commons"

    async def enrich(
        self,
        client: httpx.AsyncClient,
        attractions: list[Attraction],
        lat: float,
        lon: float,
        radius_km: float,
    ) -> SourceStatus:
        """Fetch nearby geotagged Commons images and match them to attractions lacking photos."""
        t0 = time.perf_counter()
        missing = [a for a in attractions if not a.thumb_url]
        if not missing:
            return SourceStatus(
                name=self.name,
                label=self.label,
                status="ok",
                count=0,
                elapsed_ms=0,
                message="All top attractions already had images",
            )

        headers = {"User-Agent": settings.user_agent}
        search_rad_m = int(min(10000, max(1000, radius_km * 1000)))
        try:
            payload = await get_json_with_retry(
                client,
                settings.commons_api_url,
                params={
                    "action": "query",
                    "generator": "geosearch",
                    "ggscoord": f"{lat:.6f}|{lon:.6f}",
                    "ggsradius": search_rad_m,
                    "ggsnamespace": 6,
                    "ggslimit": 50,
                    "prop": "coordinates|imageinfo",
                    "iiprop": "url|extmetadata",
                    "iiurlwidth": 640,
                    "format": "json",
                },
                headers=headers,
                timeout=10.0,
                retries=1,
            )
        except Exception as exc:
            return SourceStatus(
                name=self.name,
                label=self.label,
                status="error",
                count=0,
                elapsed_ms=int((time.perf_counter() - t0) * 1000),
                message=str(exc),
            )

        candidates: list[dict[str, Any]] = []
        for page in payload.get("query", {}).get("pages", {}).values():
            coords = (page.get("coordinates") or [None])[0]
            info = (page.get("imageinfo") or [None])[0]
            if not coords or not info:
                continue
            thumb = info.get("thumburl") or info.get("url")
            if not thumb or thumb.lower().endswith((".svg", ".pdf", ".ogg", ".webm")):
                continue
            meta = info.get("extmetadata") or {}
            candidates.append(
                {
                    "title": page.get("title", ""),
                    "tokens": _name_tokens(page.get("title", "")),
                    "lat": float(coords["lat"]),
                    "lon": float(coords["lon"]),
                    "thumb": thumb,
                    "url": info.get("url") or thumb,
                    "artist": _strip_html((meta.get("Artist") or {}).get("value", "")),
                    "license": _strip_html(
                        (meta.get("LicenseShortName") or {}).get("value", "")
                    ),
                }
            )

        matched_count = 0
        for attr in missing:
            attr_tokens = _name_tokens(attr.name)
            best: dict[str, Any] | None = None
            best_score = 0.0
            for cand in candidates:
                dist_m = haversine_km(attr.lat, attr.lon, cand["lat"], cand["lon"]) * 1000.0
                if dist_m > 180.0:
                    continue
                overlap = len(attr_tokens & cand["tokens"])
                # Require either strong proximity (<45m) or token overlap within 180m
                if overlap == 0 and dist_m > 45.0:
                    continue
                score = overlap * 10.0 + max(0.0, (180.0 - dist_m) / 40.0)
                if score > best_score:
                    best_score = score
                    best = cand
            if best:
                attr.thumb_url = best["thumb"]
                attr.image_url = best["url"]
                attr.image_attribution = best["artist"] or None
                attr.image_license = best["license"] or None
                if "commons" not in attr.sources:
                    attr.sources.append("commons")
                matched_count += 1

        return SourceStatus(
            name=self.name,
            label=self.label,
            status="ok",
            count=matched_count,
            elapsed_ms=int((time.perf_counter() - t0) * 1000),
            message=f"Matched {matched_count} location photo(s)",
        )
