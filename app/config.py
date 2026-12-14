"""Application configuration and environment loading."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _load_dotenv(env_path: Path) -> None:
    """Load simple KEY=VALUE pairs from a local .env file if present."""
    if not env_path.is_file():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


_BASE_DIR = Path(__file__).resolve().parent.parent
_load_dotenv(_BASE_DIR / ".env")


@dataclass(frozen=True)
class Settings:
    """Runtime settings for external API clients, caching, and rate limits."""

    base_dir: Path = _BASE_DIR
    user_agent: str = field(
        default_factory=lambda: os.environ.get(
            "APP_USER_AGENT",
            "AttractionCircle/1.0 (https://example.org/attraction-circle; contact@example.org)",
        )
    )
    opentripmap_api_key: str = field(
        default_factory=lambda: os.environ.get("OPENTRIPMAP_API_KEY", "").strip()
    )
    overpass_endpoints: tuple[str, ...] = field(
        default_factory=lambda: tuple(
            ep.strip()
            for ep in os.environ.get("OVERPASS_ENDPOINTS", "").split(",")
            if ep.strip()
        )
    )
    qlever_osm_url: str = "https://qlever.dev/api/osm-planet"
    wikidata_sparql_url: str = "https://query.wikidata.org/sparql"
    wikidata_api_url: str = "https://www.wikidata.org/w/api.php"
    wikipedia_api_url: str = "https://en.wikipedia.org/w/api.php"
    commons_api_url: str = "https://commons.wikimedia.org/w/api.php"
    unesco_api_url: str = (
        "https://data.unesco.org/api/explore/v2.1/catalog/datasets/whc001/records"
    )
    inaturalist_api_url: str = "https://api.inaturalist.org/v1/observations"
    opentripmap_api_url: str = "https://api.opentripmap.com/0.1/en/places"
    photon_geocode_url: str = "https://photon.komoot.io/api/"
    open_meteo_geocode_url: str = "https://geocoding-api.open-meteo.com/v1/search"
    refuges_api_url: str = "https://www.refuges.info/api/bbox"
    cache_ttl_seconds: int = field(
        default_factory=lambda: int(os.environ.get("CACHE_TTL_SECONDS", "21600"))
    )
    sqlite_db_path: Path = field(
        default_factory=lambda: _BASE_DIR
        / os.environ.get("SQLITE_DB_PATH", "data/cache.db")
    )
    default_radius_km: float = 10.0
    max_radius_km: float = 50.0


settings = Settings()
