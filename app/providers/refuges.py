"""Refuges.info provider for mountain huts, unstaffed shelters, bivouacs, and water points."""

from __future__ import annotations

import math
import time
from typing import Any

import httpx

from app.config import settings
from app.core.geo import haversine_km
from app.models import MainCategory, RawPlace, SourceStatus
from app.providers.base import BaseProvider, ProviderResult, get_json_with_retry, safe_float

# Refuges.info point type IDs mapped to Attraction Circle subcategories
_REFUGES_TYPE_MAP: dict[int, tuple[MainCategory, str, str]] = {
    7: (MainCategory.UTILITIES, "shelter_cabin", "Unstaffed Cabin"),
    29: (MainCategory.UTILITIES, "shelter_cabin", "Natural Shelter"),
    10: (MainCategory.RECREATION, "mountain_hut", "Mountain Refuge"),
    23: (MainCategory.UTILITIES, "drinking_water", "Water Point"),
}

_UNUSABLE_STATES = ("ferm", "détruit", "detruit", "tari", "inutilisable", "démoli", "demoli")


def _bbox_param(lat: float, lon: float, radius_km: float) -> str:
    """Build Refuges.info 'west,south,east,north' bbox query string around (lat, lon)."""
    dlat = min(85.0, radius_km / 111.0)
    cos_lat = max(0.15, math.cos(math.radians(lat)))
    dlon = min(179.0, radius_km / (111.0 * cos_lat))
    west = max(-179.9, lon - dlon)
    south = max(-89.9, lat - dlat)
    east = min(179.9, lon + dlon)
    north = min(89.9, lat + dlat)
    return f"{west:.5f},{south:.5f},{east:.5f},{north:.5f}"


def _is_yes(info_comp: dict[str, Any], key: str) -> bool:
    entry = info_comp.get(key)
    val = str(entry.get("valeur") if isinstance(entry, dict) else entry or "").strip().lower()
    return val in {"oui", "yes", "1", "true"}


def _is_no(info_comp: dict[str, Any], key: str) -> bool:
    entry = info_comp.get(key)
    val = str(entry.get("valeur") if isinstance(entry, dict) else entry or "").strip().lower()
    return val in {"non", "no", "0", "false"}


class RefugesInfoProvider(BaseProvider):
    """Fetches curated mountain huts, bivouac cabins, and water sources from Refuges.info."""

    name = "refuges"
    label = "Refuges.info"

    async def fetch(
        self,
        client: httpx.AsyncClient,
        lat: float,
        lon: float,
        radius_km: float,
        **options: Any,
    ) -> ProviderResult:
        t0 = time.perf_counter()
        include_shelters = bool(options.get("include_shelters", False))
        include_water = bool(options.get("include_water", False))

        # Always include staffed mountain huts (10, in default Recreation layer);
        # include cabins/shelters (7, 29) and water points (23) when enabled.
        type_ids = ["10"]
        if include_shelters:
            type_ids.extend(["7", "29"])
        if include_water:
            type_ids.append("23")

        headers = {"User-Agent": settings.user_agent}
        try:
            payload = await get_json_with_retry(
                client,
                settings.refuges_api_url,
                params={
                    "bbox": _bbox_param(lat, lon, radius_km),
                    "type_points": ",".join(type_ids),
                    "nb_points": 250,
                },
                headers=headers,
                timeout=8.0,
                retries=0,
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

        places: list[RawPlace] = []
        seen_ids: set[str] = set()

        for feat in payload.get("features") or []:
            coords = (feat.get("geometry") or {}).get("coordinates") or []
            if len(coords) < 2:
                continue
            p_lon, p_lat = float(coords[0]), float(coords[1])
            if haversine_km(lat, lon, p_lat, p_lon) > radius_km + 0.35:
                continue

            props = feat.get("properties") or {}
            etat_val = str(((props.get("etat") or {}).get("valeur")) or "").strip().lower()
            if etat_val and any(bad in etat_val for bad in _UNUSABLE_STATES):
                continue

            type_obj = props.get("type") or {}
            try:
                type_id = int(type_obj.get("id"))
            except (TypeError, ValueError):
                continue
            mapped = _REFUGES_TYPE_MAP.get(type_id)
            if not mapped:
                continue
            main_cat, subcat, type_en = mapped

            pid = str(props.get("id") or feat.get("id") or "")
            if not pid or pid in seen_ids:
                continue
            seen_ids.add(pid)

            name = str(props.get("nom") or "").strip() or type_en
            elevation_m = safe_float((props.get("coord") or {}).get("alt"))
            lien = str(props.get("lien") or "").strip() or f"https://www.refuges.info/point/{pid}"

            info_comp = props.get("info_comp") or {}
            cap_val = (props.get("places") or {}).get("valeur")
            try:
                capacity = int(cap_val) if cap_val is not None else 0
            except (TypeError, ValueError):
                capacity = 0

            has_stove = _is_yes(info_comp, "poele")
            has_fireplace = _is_yes(info_comp, "cheminee")
            has_blankets = _is_yes(info_comp, "couvertures")
            missing_wall = _is_yes(info_comp, "manque_un_mur")
            water_yes = _is_yes(info_comp, "eau")
            water_no = _is_no(info_comp, "eau")

            tags: dict[str, str] = {"refuges_type": str(type_obj.get("valeur") or type_en)}
            summary_parts: list[str] = [type_en]

            if capacity > 0:
                tags["capacity"] = str(capacity)
                summary_parts.append(f"Capacity: {capacity}")
            if has_stove:
                tags["stove"] = "yes"
                tags["fireplace"] = "yes"
                summary_parts.append("Stove: yes")
            elif has_fireplace:
                tags["fireplace"] = "yes"
                summary_parts.append("Fireplace: yes")
            if has_blankets:
                tags["blankets"] = "yes"
                summary_parts.append("Blankets: yes")
            if water_yes:
                tags["drinking_water"] = "yes"
                summary_parts.append("Water <100m: yes")
            elif water_no:
                tags["drinking_water"] = "no"
            if missing_wall:
                tags["open_shelter"] = "yes"
                summary_parts.append("Open-sided shelter")

            desc = " · ".join(summary_parts)
            places.append(
                RawPlace(
                    source="refuges",
                    source_id=pid,
                    name=name,
                    lat=p_lat,
                    lon=p_lon,
                    category=main_cat,
                    subcategory=subcat,
                    description=desc,
                    short_description=desc,
                    source_url=lien,
                    elevation_m=elevation_m,
                    tags=tags,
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
                message="Huts, shelters & water points (CC BY-SA 2.0)",
            ),
        )
