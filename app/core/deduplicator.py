"""Cross-source deduplication by Wikidata QID, Wikipedia link, and spatial+name match."""

from __future__ import annotations

import hashlib
import re
import unicodedata
from difflib import SequenceMatcher

from app.core.categories import subcategory_info
from app.core.geo import haversine_km
from app.models import Attraction, RawPlace

_NON_ALNUM_RE = re.compile(r"[^a-z0-9\s]+")

# Higher value wins when choosing the most descriptive subcategory during merge
_SUBCATEGORY_SPECIFICITY: dict[str, int] = {
    "waterfall": 10,
    "cave": 10,
    "castle_fortification": 10,
    "ruins": 10,
    "archaeological_site": 10,
    "viewpoint": 9,
    "mountain_peak": 9,
    "church_monastery": 9,
    "museum": 9,
    "historic_bridge": 9,
    "spring": 9,
    "cliff_rock": 9,
    "geological_formation": 9,
    "abandoned_railway": 9,
    "industrial_heritage": 9,
    "battlefield": 9,
    "historic_cemetery": 8,
    "sculpture_monument": 8,
    "historic_monument": 8,
    "unusual_architecture": 8,
    "unesco_heritage": 7,
    "historic_building": 5,
    "cultural_landscape": 4,
}


def normalize_name(name: str) -> str:
    """Normalize an attraction name for accent-insensitive fuzzy matching."""
    decomposed = unicodedata.normalize("NFKD", name)
    ascii_str = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    cleaned = _NON_ALNUM_RE.sub(" ", ascii_str.lower())
    tokens = [
        t
        for t in cleaned.split()
        if t not in {"the", "of", "and", "in", "at", "de", "la", "le", "der", "die", "das"}
    ]
    return " ".join(tokens)


def _names_match(norm_a: str, norm_b: str) -> bool:
    if not norm_a or not norm_b:
        return False
    if norm_a == norm_b:
        return True
    if len(norm_a) >= 5 and len(norm_b) >= 5 and (norm_a in norm_b or norm_b in norm_a):
        return True
    if SequenceMatcher(None, norm_a, norm_b).ratio() >= 0.80:
        return True
    toks_a, toks_b = set(norm_a.split()), set(norm_b.split())
    if toks_a and toks_b:
        overlap = len(toks_a & toks_b) / min(len(toks_a), len(toks_b))
        if overlap >= 0.75 and min(len(toks_a), len(toks_b)) >= 2:
            return True
    return False


def _pick_better_coords(places: list[RawPlace]) -> tuple[float, float]:
    """Prefer OSM or Wikidata coordinates over generalized Wikipedia/UNESCO centroids."""
    priority = {"osm": 0, "wikidata": 1, "opentripmap": 2, "wikipedia": 3, "unesco": 4, "inaturalist": 5}
    best = min(places, key=lambda p: priority.get(p.source, 9))
    return best.lat, best.lon


def _merge_group(group: list[RawPlace], center_lat: float, center_lon: float) -> Attraction:
    """Merge a deduplicated list of RawPlace records into a single Attraction."""
    # Prefer Wikidata/Wikipedia/UNESCO canonical English title if available
    name_priority = {"unesco": 0, "wikidata": 1, "wikipedia": 2, "opentripmap": 3, "osm": 4, "inaturalist": 5}
    best_name_rec = min(group, key=lambda p: (name_priority.get(p.source, 9), -len(p.name)))
    name = best_name_rec.name

    lat, lon = _pick_better_coords(group)
    distance_km = round(haversine_km(center_lat, center_lon, lat, lon), 2)

    # Choose most specific subcategory
    best_subcat_rec = max(
        group, key=lambda p: _SUBCATEGORY_SPECIFICITY.get(p.subcategory, 6)
    )
    subcat = best_subcat_rec.subcategory
    main_cat, subcat_label = subcategory_info(subcat)

    # Pick richest description
    descs = [p.description.strip() for p in group if p.description.strip()]
    description = max(descs, key=len) if descs else ""
    short_descs = [p.short_description.strip() for p in group if p.short_description.strip()]
    short_description = (
        short_descs[0] if short_descs else (description[:180] if description else "")
    )

    sources = list(dict.fromkeys(p.source for p in group))
    wikidata_id = next((p.wikidata_id for p in group if p.wikidata_id), None)
    wikipedia_url = next((p.wikipedia_url for p in group if p.wikipedia_url), None)

    # Prefer higher-res / Wikipedia / Wikidata images
    thumb_url = next((p.thumb_url for p in group if p.thumb_url), None)
    image_url = next((p.image_url for p in group if p.image_url), thumb_url)
    official_url = next((p.official_url for p in group if p.official_url), None)
    osm_url = next((p.source_url for p in group if p.source == "osm" and p.source_url), None)
    wikidata_url = (
        f"https://www.wikidata.org/wiki/{wikidata_id}" if wikidata_id else None
    )

    is_unesco = any(p.is_unesco for p in group)
    unesco_id = next((p.unesco_id for p in group if p.unesco_id), None)
    elevation_m = next((p.elevation_m for p in group if p.elevation_m is not None), None)
    inception = next((p.inception for p in group if p.inception), None)
    heritage_status = next((p.heritage_status for p in group if p.heritage_status), None)
    sitelinks_count = max((p.sitelinks_count for p in group), default=0)

    merged_tags: dict[str, str] = {}
    for p in group:
        merged_tags.update(p.tags)

    stable_seed = wikidata_id or f"{name.lower()}:{lat:.4f}:{lon:.4f}"
    attr_id = hashlib.sha1(stable_seed.encode("utf-8")).hexdigest()[:12]

    return Attraction(
        id=attr_id,
        name=name,
        lat=lat,
        lon=lon,
        distance_km=distance_km,
        category=main_cat,
        subcategory=subcat,
        subcategory_label=subcat_label,
        score=0.0,
        description=description,
        short_description=short_description,
        sources=sources,
        wikidata_id=wikidata_id,
        wikipedia_url=wikipedia_url,
        image_url=image_url,
        thumb_url=thumb_url,
        image_attribution=next((p.image_attribution for p in group if p.image_attribution), None),
        image_license=next((p.image_license for p in group if p.image_license), None),
        official_url=official_url,
        osm_url=osm_url,
        wikidata_url=wikidata_url,
        is_unesco=is_unesco,
        unesco_id=unesco_id,
        elevation_m=elevation_m,
        inception=inception,
        heritage_status=heritage_status,
        sitelinks_count=sitelinks_count,
        tags=merged_tags,
    )


def deduplicate_places(
    raw_places: list[RawPlace],
    center_lat: float,
    center_lon: float,
    radius_km: float,
) -> list[Attraction]:
    """Deduplicate raw provider records into unified Attraction objects within radius_km."""
    groups: list[list[RawPlace]] = []
    qid_index: dict[str, int] = {}
    wp_index: dict[str, int] = {}
    norm_names: list[str] = []

    for place in raw_places:
        if haversine_km(center_lat, center_lon, place.lat, place.lon) > radius_km + 0.5:
            continue

        target_idx: int | None = None
        if place.wikidata_id and place.wikidata_id in qid_index:
            target_idx = qid_index[place.wikidata_id]

        wp_key = (
            (place.wikipedia_title or place.wikipedia_url or "").strip().lower()
        )
        if target_idx is None and wp_key and wp_key in wp_index:
            target_idx = wp_index[wp_key]

        norm_n = normalize_name(place.name)
        if target_idx is None and norm_n:
            spatial_threshold_km = 1.2 if (place.is_unesco or place.subcategory in {"forest_area", "lake", "mountain_peak"}) else 0.28
            for idx, existing_group in enumerate(groups):
                rep = existing_group[0]
                if (
                    haversine_km(place.lat, place.lon, rep.lat, rep.lon) <= spatial_threshold_km
                    and _names_match(norm_n, norm_names[idx])
                ):
                    target_idx = idx
                    break

        if target_idx is None:
            target_idx = len(groups)
            groups.append([place])
            norm_names.append(norm_n)
        else:
            groups[target_idx].append(place)

        if place.wikidata_id:
            qid_index.setdefault(place.wikidata_id, target_idx)
        if wp_key:
            wp_index.setdefault(wp_key, target_idx)

    return [_merge_group(g, center_lat, center_lon) for g in groups]
