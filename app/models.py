"""Pydantic and domain models for attractions, sources, and discovery responses."""

from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class MainCategory(str, Enum):
    """Top-level attraction categories."""

    NATURE = "nature"
    HISTORY = "history"
    ARCHITECTURE_CULTURE = "architecture_culture"
    RECREATION = "recreation"
    UTILITIES = "utilities"


class RawPlace(BaseModel):
    """Normalized intermediate attraction record emitted by a data provider."""

    source: str
    source_id: str
    name: str
    lat: float
    lon: float
    category: MainCategory
    subcategory: str
    description: str = ""
    short_description: str = ""
    wikidata_id: str | None = None
    wikipedia_url: str | None = None
    wikipedia_title: str | None = None
    image_url: str | None = None
    thumb_url: str | None = None
    image_attribution: str | None = None
    image_license: str | None = None
    official_url: str | None = None
    source_url: str | None = None
    tags: dict[str, str] = Field(default_factory=dict)
    sitelinks_count: int = 0
    is_unesco: bool = False
    unesco_id: str | None = None
    elevation_m: float | None = None
    inception: str | None = None
    heritage_status: str | None = None
    raw_score_hint: float = 0.0


class Attraction(BaseModel):
    """Deduplicated, scored attraction returned to the client."""

    id: str
    name: str
    lat: float
    lon: float
    distance_km: float
    category: MainCategory
    subcategory: str
    subcategory_label: str
    score: float
    description: str = ""
    short_description: str = ""
    sources: list[str] = Field(default_factory=list)
    wikidata_id: str | None = None
    wikipedia_url: str | None = None
    image_url: str | None = None
    thumb_url: str | None = None
    image_attribution: str | None = None
    image_license: str | None = None
    official_url: str | None = None
    osm_url: str | None = None
    refuges_url: str | None = None
    wikidata_url: str | None = None
    is_unesco: bool = False
    unesco_id: str | None = None
    elevation_m: float | None = None
    inception: str | None = None
    heritage_status: str | None = None
    sitelinks_count: int = 0
    tags: dict[str, Any] = Field(default_factory=dict)


class SourceStatus(BaseModel):
    """Execution status of an individual data provider for a discovery request."""

    name: str
    label: str
    status: str  # "ok" | "cached" | "disabled" | "key_required" | "error"
    count: int = 0
    elapsed_ms: int = 0
    message: str = ""


class DiscoveryResponse(BaseModel):
    """Response payload for /api/discover."""

    center_lat: float
    center_lon: float
    radius_km: float
    total_count: int
    cached: bool = False
    attractions: list[Attraction]
    sources: list[SourceStatus]
    category_counts: dict[str, int]


class GeocodeResult(BaseModel):
    """Single resolved location from coordinate parsing or place-name search."""

    name: str
    subtitle: str = ""
    lat: float
    lon: float
    source: str


class GeocodeResponse(BaseModel):
    """Response payload for /api/geocode."""

    query: str
    results: list[GeocodeResult]
