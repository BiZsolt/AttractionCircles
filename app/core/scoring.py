"""Sightseeing value scoring and low-value noise pruning."""

from __future__ import annotations

import math

from app.models import Attraction

_HIGH_VALUE_SUBCATEGORIES: set[str] = {
    "waterfall",
    "cave",
    "castle_fortification",
    "ruins",
    "archaeological_site",
    "viewpoint",
    "mountain_peak",
    "church_monastery",
    "museum",
    "historic_bridge",
    "spring",
    "cliff_rock",
    "geological_formation",
    "unesco_heritage",
    "natural_monument",
    "battlefield",
    "abandoned_railway",
    "industrial_heritage",
    "unusual_architecture",
}


def compute_attraction_score(attr: Attraction) -> float:
    """Compute a 0-100 sightseeing notability score from multi-source signals."""
    score = 0.0

    if attr.is_unesco:
        score += 36.0

    if attr.sitelinks_count > 0:
        score += min(28.0, math.log1p(attr.sitelinks_count) * 7.0)

    if attr.wikipedia_url:
        score += 14.0

    if len(attr.sources) > 1:
        score += min(12.0, (len(attr.sources) - 1) * 5.0)

    if attr.subcategory in _HIGH_VALUE_SUBCATEGORIES:
        score += 12.0
    else:
        score += 6.0

    if attr.thumb_url:
        score += 5.0

    if attr.description:
        score += 4.0

    if attr.elevation_m is not None or attr.inception or attr.heritage_status:
        score += 3.0

    # Mild boost for biodiversity hotspots so they remain visible when toggled on
    if attr.subcategory == "biodiversity" and "inaturalist" in attr.sources:
        score += 14.0

    # Utility layers (only returned when explicitly toggled on by the user)
    if attr.subcategory == "shelter_cabin":
        score += 22.0
    elif attr.subcategory == "mountain_hut":
        score += 18.0
    elif attr.subcategory == "camp_site":
        score += 20.0
    elif attr.subcategory in {"drinking_water", "bike_repair"}:
        score += 16.0
    elif attr.subcategory in {"public_toilets", "pit_stops"}:
        score += 14.0
    elif attr.subcategory in {"hiking_trail", "cycling_route", "nature_trail"} and attr.tags.get("osmc_symbol"):
        score += 8.0

    return round(min(100.0, score), 1)


def rank_and_filter_attractions(
    attractions: list[Attraction], *, max_results: int = 180
) -> list[Attraction]:
    """Score, filter out low-value clutter, and sort by sightseeing relevance."""
    scored: list[Attraction] = []
    for attr in attractions:
        attr.score = compute_attraction_score(attr)
        # Drop completely unremarkable parks/picnic tables if they lack any context
        is_generic = attr.subcategory in {"cultural_landscape", "picnic_location", "historic_building"}
        lacks_signals = (
            not attr.wikidata_id
            and not attr.wikipedia_url
            and not attr.description
            and not attr.thumb_url
            and not attr.heritage_status
        )
        if is_generic and lacks_signals and attr.score < 10.0:
            continue
        scored.append(attr)

    scored.sort(key=lambda a: (-a.score, a.distance_km, a.name))
    return scored[:max_results]
