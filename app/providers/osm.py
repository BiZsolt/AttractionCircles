"""OpenStreetMap provider using QLever OSM Planet with configurable Overpass fallback."""

from __future__ import annotations

import math
import time
from typing import Any
from urllib.parse import quote

import httpx

from app.config import settings
from app.core.categories import classify_osm_tags, subcategory_info
from app.core.geo import haversine_km, parse_wkt_point
from app.models import RawPlace, SourceStatus
from app.providers.base import BaseProvider, ProviderResult, extract_qid, get_json_with_retry, safe_float

# Default fallback Overpass endpoints only used if custom Overpass endpoints are configured
# or if QLever is unreachable.
DEFAULT_OVERPASS_FALLBACKS: tuple[str, ...] = (
    "https://overpass-api.de/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
)


def _bbox_wkt(lat: float, lon: float, radius_km: float) -> str:
    """Compute a conservative WGS84 bounding-box WKT polygon around (lat, lon)."""
    dlat = min(85.0, radius_km / 111.0)
    cos_lat = max(0.15, math.cos(math.radians(lat)))
    dlon = min(179.0, radius_km / (111.0 * cos_lat))
    min_lat = max(-89.9, lat - dlat)
    max_lat = min(89.9, lat + dlat)
    min_lon = max(-179.9, lon - dlon)
    max_lon = min(179.9, lon + dlon)
    return (
        f"POLYGON(({min_lon:.5f} {min_lat:.5f}, {max_lon:.5f} {min_lat:.5f}, "
        f"{max_lon:.5f} {max_lat:.5f}, {min_lon:.5f} {max_lat:.5f}, "
        f"{min_lon:.5f} {min_lat:.5f}))"
    )


def _build_qlever_query(lat: float, lon: float, radius_km: float, limit: int = 300) -> str:
    """Build a spatially indexed QLever OSM Planet SPARQL query."""
    poly_wkt = _bbox_wkt(lat, lon, radius_km)
    return f"""PREFIX osmkey: <https://www.openstreetmap.org/wiki/Key:>
PREFIX geo: <http://www.opengis.net/ont/geosparql#>
PREFIX geof: <http://www.opengis.net/def/function/geosparql/>

SELECT ?osm ?name ?tourism ?historic ?natural ?amenity ?leisure ?man_made ?heritage ?sport ?wikidata ?wikipedia ?ele ?geom WHERE {{
  ?osm geo:hasGeometry/geo:asWKT ?geom .
  FILTER(geof:sfIntersects(?geom, "{poly_wkt}"^^geo:wktLiteral))
  ?osm osmkey:name ?name .
  {{
    ?osm osmkey:tourism ?tourism .
    VALUES ?tourism {{ "attraction" "viewpoint" "museum" "gallery" "artwork" "zoo" "aquarium" "theme_park" "alpine_hut" "wilderness_hut" "picnic_site" }}
  }} UNION {{
    ?osm osmkey:historic ?historic .
    FILTER(?historic NOT IN ("wayside_cross", "wayside_shrine", "milestone", "boundary_stone"))
  }} UNION {{
    ?osm osmkey:natural ?natural .
    VALUES ?natural {{ "waterfall" "cave_entrance" "spring" "hot_spring" "geyser" "cliff" "rock" "arch" "peak" "volcano" "glacier" "gorge" "canyon" "wetland" "valley" }}
  }} UNION {{
    ?osm osmkey:amenity ?amenity .
    VALUES ?amenity {{ "place_of_worship" "monastery" "fountain" "arts_centre" }}
  }} UNION {{
    ?osm osmkey:leisure ?leisure .
    VALUES ?leisure {{ "nature_reserve" "park" "garden" }}
  }} UNION {{
    ?osm osmkey:man_made ?man_made .
    VALUES ?man_made {{ "lighthouse" "observatory" "tower" "windmill" "watermill" }}
  }} UNION {{
    ?osm osmkey:heritage ?heritage .
  }} UNION {{
    ?osm osmkey:sport ?sport .
    VALUES ?sport {{ "climbing" }}
  }}
  OPTIONAL {{ ?osm osmkey:wikidata ?wikidata }}
  OPTIONAL {{ ?osm osmkey:wikipedia ?wikipedia }}
  OPTIONAL {{ ?osm osmkey:ele ?ele }}
}}
LIMIT {limit}"""


def _build_overpass_query(lat: float, lon: float, radius_m: int) -> str:
    """Build an Overpass QL query for sightseeing-worthy OSM features."""
    return f"""[out:json][timeout:15];
(
  nwr(around:{radius_m},{lat:.6f},{lon:.6f})["tourism"~"^(attraction|viewpoint|museum|gallery|artwork|zoo|aquarium|theme_park|alpine_hut|wilderness_hut|picnic_site)$"]["name"];
  nwr(around:{radius_m},{lat:.6f},{lon:.6f})["historic"]["historic"!~"^(wayside_cross|wayside_shrine|milestone|boundary_stone)$"]["name"];
  nwr(around:{radius_m},{lat:.6f},{lon:.6f})["natural"~"^(waterfall|cave_entrance|spring|hot_spring|geyser|cliff|rock|arch|peak|volcano|glacier|gorge|canyon|wetland)$"]["name"];
  nwr(around:{radius_m},{lat:.6f},{lon:.6f})["amenity"~"^(place_of_worship|monastery|fountain|arts_centre)$"]["name"];
  nwr(around:{radius_m},{lat:.6f},{lon:.6f})["leisure"~"^(nature_reserve|park|garden)$"]["name"];
  nwr(around:{radius_m},{lat:.6f},{lon:.6f})["man_made"~"^(lighthouse|observatory|tower|windmill|watermill)$"]["name"];
  nwr(around:{radius_m},{lat:.6f},{lon:.6f})["heritage"]["name"];
);
out center 300;"""


def _wikipedia_tag_to_url(wp_tag: str | None) -> tuple[str | None, str | None]:
    """Convert an OSM wikipedia tag ('en:Buda Castle') to (url, title)."""
    if not wp_tag:
        return None, None
    if wp_tag.startswith("http"):
        return wp_tag, None
    if ":" in wp_tag:
        lang, _, title = wp_tag.partition(":")
        slug = quote(title.replace(" ", "_"))
        return f"https://{lang.strip()}.wikipedia.org/wiki/{slug}", title.strip()
    return None, wp_tag


def _osm_uri_to_id_and_url(osm_uri: str) -> tuple[str, str]:
    """Extract 'node/123' and 'https://www.openstreetmap.org/node/123' from a QLever URI."""
    cleaned = osm_uri.strip()
    parts = cleaned.rstrip("/").split("/")
    if len(parts) >= 2:
        short_id = f"{parts[-2]}/{parts[-1]}"
        return short_id, f"https://www.openstreetmap.org/{short_id}"
    return cleaned, cleaned


class OpenStreetMapProvider(BaseProvider):
    """Fetches geographic sightseeing features from OpenStreetMap (QLever + Overpass)."""

    name = "osm"
    label = "OpenStreetMap"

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

        # Use configured private/custom Overpass endpoints first if provided
        if settings.overpass_endpoints:
            places, err = await self._try_overpass_endpoints(
                client, settings.overpass_endpoints, lat, lon, radius_km, headers
            )
            if places is not None:
                return ProviderResult(
                    places=places,
                    status=SourceStatus(
                        name=self.name,
                        label=self.label,
                        status="ok",
                        count=len(places),
                        elapsed_ms=int((time.perf_counter() - t0) * 1000),
                        message="Served via configured Overpass API",
                    ),
                )

        # Primary production-friendly global OSM endpoint: QLever OSM Planet
        try:
            places = await self._fetch_qlever(client, lat, lon, radius_km, headers)
            return ProviderResult(
                places=places,
                status=SourceStatus(
                    name=self.name,
                    label=self.label,
                    status="ok",
                    count=len(places),
                    elapsed_ms=int((time.perf_counter() - t0) * 1000),
                    message="Served via QLever OSM Planet",
                ),
            )
        except Exception as qlever_exc:
            # Last-resort fallback to public Overpass mirrors if QLever fails
            places, ov_err = await self._try_overpass_endpoints(
                client, DEFAULT_OVERPASS_FALLBACKS, lat, lon, radius_km, headers
            )
            if places is not None:
                return ProviderResult(
                    places=places,
                    status=SourceStatus(
                        name=self.name,
                        label=self.label,
                        status="ok",
                        count=len(places),
                        elapsed_ms=int((time.perf_counter() - t0) * 1000),
                        message="Served via Overpass fallback",
                    ),
                )
            return ProviderResult(
                places=[],
                status=SourceStatus(
                    name=self.name,
                    label=self.label,
                    status="error",
                    count=0,
                    elapsed_ms=int((time.perf_counter() - t0) * 1000),
                    message=f"QLever & Overpass unavailable ({qlever_exc}; {ov_err})",
                ),
            )

    async def _fetch_qlever(
        self,
        client: httpx.AsyncClient,
        lat: float,
        lon: float,
        radius_km: float,
        headers: dict[str, str],
    ) -> list[RawPlace]:
        query = _build_qlever_query(lat, lon, radius_km)
        payload = await get_json_with_retry(
            client,
            settings.qlever_osm_url,
            data={"query": query},
            headers={**headers, "Accept": "application/sparql-results+json"},
            method="POST",
            timeout=14.0,
            retries=1,
        )
        bindings = payload.get("results", {}).get("bindings", [])
        seen_osm_ids: set[str] = set()
        places: list[RawPlace] = []

        for row in bindings:
            osm_uri = row.get("osm", {}).get("value", "")
            short_id, osm_url = _osm_uri_to_id_and_url(osm_uri)
            if not short_id or short_id in seen_osm_ids:
                continue

            name = row.get("name", {}).get("value", "").strip()
            if not name:
                continue

            coords = parse_wkt_point(row.get("geom", {}).get("value", ""))
            if not coords:
                continue
            p_lat, p_lon = coords
            if haversine_km(lat, lon, p_lat, p_lon) > radius_km + 0.5:
                continue

            tags: dict[str, str] = {}
            for key in (
                "tourism",
                "historic",
                "natural",
                "amenity",
                "leisure",
                "man_made",
                "heritage",
                "sport",
                "route",
            ):
                if key in row:
                    tags[key] = row[key]["value"]

            subcat = classify_osm_tags(tags)
            if not subcat:
                continue

            seen_osm_ids.add(short_id)
            main_cat, _ = subcategory_info(subcat)
            wp_url, wp_title = _wikipedia_tag_to_url(
                row.get("wikipedia", {}).get("value")
            )
            qid = extract_qid(row.get("wikidata", {}).get("value"))

            commons_val = row.get("commons", {}).get("value")
            if commons_val:
                tags["wikimedia_commons"] = commons_val

            places.append(
                RawPlace(
                    source="osm",
                    source_id=short_id,
                    name=name,
                    lat=p_lat,
                    lon=p_lon,
                    category=main_cat,
                    subcategory=subcat,
                    description=row.get("desc", {}).get("value", ""),
                    wikidata_id=qid,
                    wikipedia_url=wp_url,
                    wikipedia_title=wp_title,
                    official_url=row.get("website", {}).get("value"),
                    source_url=osm_url,
                    elevation_m=safe_float(row.get("ele", {}).get("value")),
                    heritage_status=tags.get("heritage"),
                    is_unesco=(subcat == "unesco_heritage"),
                    tags=tags,
                )
            )
        return places

    async def _try_overpass_endpoints(
        self,
        client: httpx.AsyncClient,
        endpoints: tuple[str, ...],
        lat: float,
        lon: float,
        radius_km: float,
        headers: dict[str, str],
    ) -> tuple[list[RawPlace] | None, str]:
        radius_m = int(min(50000, max(500, radius_km * 1000)))
        query = _build_overpass_query(lat, lon, radius_m)
        last_err = "no endpoints"
        for ep in endpoints:
            try:
                payload = await get_json_with_retry(
                    client,
                    ep,
                    data={"data": query},
                    headers=headers,
                    method="POST",
                    timeout=14.0,
                    retries=0,
                )
                return self._parse_overpass_elements(payload), ""
            except Exception as exc:
                last_err = str(exc) or type(exc).__name__
        return None, last_err

    @staticmethod
    def _parse_overpass_elements(payload: dict[str, Any]) -> list[RawPlace]:
        places: list[RawPlace] = []
        for elem in payload.get("elements", []):
            tags = elem.get("tags") or {}
            name = (tags.get("name") or "").strip()
            if not name:
                continue
            p_lat = elem.get("lat") or (elem.get("center") or {}).get("lat")
            p_lon = elem.get("lon") or (elem.get("center") or {}).get("lon")
            if p_lat is None or p_lon is None:
                continue
            subcat = classify_osm_tags(tags)
            if not subcat:
                continue
            main_cat, _ = subcategory_info(subcat)
            elem_type = elem.get("type", "node")
            elem_id = elem.get("id")
            short_id = f"{elem_type}/{elem_id}"
            wp_url, wp_title = _wikipedia_tag_to_url(tags.get("wikipedia"))
            places.append(
                RawPlace(
                    source="osm",
                    source_id=short_id,
                    name=name,
                    lat=float(p_lat),
                    lon=float(p_lon),
                    category=main_cat,
                    subcategory=subcat,
                    description=tags.get("description", ""),
                    wikidata_id=extract_qid(tags.get("wikidata")),
                    wikipedia_url=wp_url,
                    wikipedia_title=wp_title,
                    official_url=tags.get("website") or tags.get("contact:website"),
                    source_url=f"https://www.openstreetmap.org/{short_id}",
                    elevation_m=safe_float(tags.get("ele")),
                    heritage_status=tags.get("heritage"),
                    is_unesco=(subcat == "unesco_heritage"),
                    tags={
                        k: str(v)
                        for k, v in tags.items()
                        if k
                        in {
                            "tourism",
                            "historic",
                            "natural",
                            "amenity",
                            "leisure",
                            "man_made",
                            "heritage",
                            "sport",
                            "route",
                            "wikimedia_commons",
                        }
                    },
                )
            )
        return places
