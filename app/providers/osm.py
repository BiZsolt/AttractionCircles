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

SELECT ?osm ?name ?tourism ?historic ?natural ?amenity ?leisure ?man_made ?heritage ?sport ?wikidata ?wikipedia ?ele (geof:centroid(?geom) AS ?pt) WHERE {{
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


def _build_overpass_query(
    lat: float,
    lon: float,
    radius_m: int,
    *,
    include_shelters: bool = False,
    include_water: bool = False,
    include_bike_repair: bool = False,
    include_toilets: bool = False,
    include_pit_stops: bool = False,
) -> str:
    """Build an Overpass QL query for sightseeing-worthy OSM features and optional utilities."""
    extra_clauses: list[str] = []
    if include_shelters:
        extra_clauses.append(f'  nwr(around:{radius_m},{lat:.6f},{lon:.6f})["amenity"="shelter"];')
        extra_clauses.append(f'  nwr(around:{radius_m},{lat:.6f},{lon:.6f})["tourism"~"^(wilderness_hut|camp_site)$"];')
    if include_water:
        extra_clauses.append(f'  nwr(around:{radius_m},{lat:.6f},{lon:.6f})["amenity"="drinking_water"];')
        extra_clauses.append(f'  nwr(around:{radius_m},{lat:.6f},{lon:.6f})["man_made"="water_tap"];')
    if include_bike_repair:
        extra_clauses.append(f'  nwr(around:{radius_m},{lat:.6f},{lon:.6f})["amenity"="bicycle_repair_station"];')
        extra_clauses.append(f'  nwr(around:{radius_m},{lat:.6f},{lon:.6f})["shop"="bicycle"];')
    if include_toilets:
        extra_clauses.append(f'  nwr(around:{radius_m},{lat:.6f},{lon:.6f})["amenity"="toilets"]["access"!~"^(private|customers|no|staff)$"];')
    if include_pit_stops:
        extra_clauses.append(f'  nwr(around:{radius_m},{lat:.6f},{lon:.6f})["amenity"~"^(cafe|teahouse)$"]["name"];')
        extra_clauses.append(f'  nwr(around:{radius_m},{lat:.6f},{lon:.6f})["shop"~"^(bakery|tea|coffee)$"]["name"];')
    extra = ("\n" + "\n".join(extra_clauses)) if extra_clauses else ""
    return f"""[out:json][timeout:15];
(
  nwr(around:{radius_m},{lat:.6f},{lon:.6f})["tourism"~"^(attraction|viewpoint|museum|gallery|artwork|zoo|aquarium|theme_park|alpine_hut|wilderness_hut|picnic_site)$"]["name"];
  nwr(around:{radius_m},{lat:.6f},{lon:.6f})["historic"]["historic"!~"^(wayside_cross|wayside_shrine|milestone|boundary_stone)$"]["name"];
  nwr(around:{radius_m},{lat:.6f},{lon:.6f})["natural"~"^(waterfall|cave_entrance|spring|hot_spring|geyser|cliff|rock|arch|peak|volcano|glacier|gorge|canyon|wetland)$"]["name"];
  nwr(around:{radius_m},{lat:.6f},{lon:.6f})["amenity"~"^(place_of_worship|monastery|fountain|arts_centre)$"]["name"];
  nwr(around:{radius_m},{lat:.6f},{lon:.6f})["leisure"~"^(nature_reserve|park|garden)$"]["name"];
  nwr(around:{radius_m},{lat:.6f},{lon:.6f})["man_made"~"^(lighthouse|observatory|tower|windmill|watermill)$"]["name"];
  nwr(around:{radius_m},{lat:.6f},{lon:.6f})["heritage"]["name"];{extra}
);
out center 350;"""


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


def _build_qlever_utility_query(
    lat: float,
    lon: float,
    radius_km: float,
    *,
    include_shelters: bool,
    include_water: bool,
    include_bike_repair: bool,
    include_toilets: bool = False,
    limit: int = 200,
) -> str:
    """Build a QLever query for optional shelter, drinking water, bike repair, and restroom POIs."""
    poly_wkt = _bbox_wkt(lat, lon, radius_km)
    unions: list[str] = []
    amenity_values: list[str] = []
    # Bind queried key variables in SELECT so _fetch_qlever_utilities receives the classifying tags.
    if include_shelters:
        amenity_values.append('"shelter"')
        unions.append('{ ?osm osmkey:tourism ?tourism . VALUES ?tourism { "wilderness_hut" "camp_site" } }')
    if include_water:
        amenity_values.append('"drinking_water"')
        unions.append('{ ?osm osmkey:man_made ?man_made . VALUES ?man_made { "water_tap" } }')
        unions.append('{ ?osm osmkey:natural ?natural . VALUES ?natural { "spring" } . ?osm osmkey:drinking_water "yes" }')
    if include_bike_repair:
        amenity_values.append('"bicycle_repair_station"')
        unions.append('{ ?osm osmkey:shop ?shop . VALUES ?shop { "bicycle" } }')
    if include_toilets:
        amenity_values.append('"toilets"')
    if amenity_values:
        unions.insert(0, f'{{ ?osm osmkey:amenity ?amenity . VALUES ?amenity {{ {" ".join(amenity_values)} }} }}')
    union_block = " UNION ".join(unions)
    return f"""PREFIX osmkey: <https://www.openstreetmap.org/wiki/Key:>
PREFIX geo: <http://www.opengis.net/ont/geosparql#>
PREFIX geof: <http://www.opengis.net/def/function/geosparql/>

SELECT ?osm ?name ?tourism ?amenity ?shelter_type ?man_made ?shop ?natural ?drinking_water ?backcountry ?fee ?capacity ?fireplace ?access ?wheelchair ?opening_hours ?ele (geof:centroid(?geom) AS ?pt) WHERE {{
  ?osm geo:hasGeometry/geo:asWKT ?geom .
  FILTER(geof:sfIntersects(?geom, "{poly_wkt}"^^geo:wktLiteral))
  {union_block}
  OPTIONAL {{ ?osm osmkey:name ?name }}
  OPTIONAL {{ ?osm osmkey:shelter_type ?shelter_type }}
  OPTIONAL {{ ?osm osmkey:drinking_water ?drinking_water }}
  OPTIONAL {{ ?osm osmkey:backcountry ?backcountry }}
  OPTIONAL {{ ?osm osmkey:fee ?fee }}
  OPTIONAL {{ ?osm osmkey:capacity ?capacity }}
  OPTIONAL {{ ?osm osmkey:fireplace ?fireplace }}
  OPTIONAL {{ ?osm osmkey:access ?access }}
  OPTIONAL {{ ?osm osmkey:wheelchair ?wheelchair }}
  OPTIONAL {{ ?osm osmkey:opening_hours ?opening_hours }}
  OPTIONAL {{ ?osm osmkey:ele ?ele }}
}}
LIMIT {limit}"""


def _build_qlever_pit_stops_query(lat: float, lon: float, radius_km: float, limit: int = 80) -> str:
    """Build a dedicated QLever query for cafés, teahouses, and bakeries so they never starve utility layers."""
    poly_wkt = _bbox_wkt(lat, lon, radius_km)
    return f"""PREFIX osmkey: <https://www.openstreetmap.org/wiki/Key:>
PREFIX geo: <http://www.opengis.net/ont/geosparql#>
PREFIX geof: <http://www.opengis.net/def/function/geosparql/>

SELECT ?osm ?name ?amenity ?shop ?opening_hours ?website ?contact_website ?phone ?contact_phone ?cuisine ?outdoor_seating (geof:centroid(?geom) AS ?pt) WHERE {{
  ?osm geo:hasGeometry/geo:asWKT ?geom .
  FILTER(geof:sfIntersects(?geom, "{poly_wkt}"^^geo:wktLiteral))
  ?osm osmkey:name ?name .
  {{
    ?osm osmkey:amenity ?amenity .
    VALUES ?amenity {{ "cafe" "teahouse" }}
  }} UNION {{
    ?osm osmkey:shop ?shop .
    VALUES ?shop {{ "bakery" "tea" "coffee" }}
  }}
  OPTIONAL {{ ?osm osmkey:opening_hours ?opening_hours }}
  OPTIONAL {{ ?osm osmkey:website ?website }}
  OPTIONAL {{ ?osm <https://www.openstreetmap.org/wiki/Key:contact:website> ?contact_website }}
  OPTIONAL {{ ?osm osmkey:phone ?phone }}
  OPTIONAL {{ ?osm <https://www.openstreetmap.org/wiki/Key:contact:phone> ?contact_phone }}
  OPTIONAL {{ ?osm osmkey:cuisine ?cuisine }}
  OPTIONAL {{ ?osm osmkey:outdoor_seating ?outdoor_seating }}
}}
LIMIT {limit}"""


def _normalize_website_url(raw: str | None) -> str | None:
    if not raw:
        return None
    cleaned = raw.strip()
    if not cleaned:
        return None
    if cleaned.startswith(("http://", "https://")):
        return cleaned
    return f"https://{cleaned}"


def _build_qlever_trails_query(lat: float, lon: float, radius_km: float, limit: int = 80) -> str:
    """Build a lightweight QLever query for local/regional marked hiking and cycling trails."""
    poly_wkt = _bbox_wkt(lat, lon, radius_km)
    return f"""PREFIX osmkey: <https://www.openstreetmap.org/wiki/Key:>
PREFIX geo: <http://www.opengis.net/ont/geosparql#>
PREFIX geof: <http://www.opengis.net/def/function/geosparql/>

SELECT DISTINCT ?osm ?name ?route ?osmc ?network ?sac ?distTag (geof:centroid(?geom) AS ?pt) WHERE {{
  ?osm geo:hasGeometry/geo:asWKT ?geom .
  FILTER(geof:sfIntersects(?geom, "{poly_wkt}"^^geo:wktLiteral))
  ?osm osmkey:route ?route .
  VALUES ?route {{ "hiking" "foot" "bicycle" "mtb" }}
  ?osm osmkey:name ?name .
  OPTIONAL {{ ?osm osmkey:network ?network }}
  FILTER(!BOUND(?network) || ?network IN ("lwn", "rwn", "lcn", "rcn"))
  OPTIONAL {{ ?osm <https://www.openstreetmap.org/wiki/Key:osmc:symbol> ?osmc }}
  OPTIONAL {{ ?osm osmkey:sac_scale ?sac }}
  OPTIONAL {{ ?osm osmkey:distance ?distTag }}
}}
LIMIT {limit}"""


async def fetch_trail_wkt(client: httpx.AsyncClient, osm_id: str) -> str:
    """Fetch the full WKT geometry of a single OSM trail relation/way from QLever."""
    uri = f"https://www.openstreetmap.org/{osm_id.strip('/')}"
    query = f"""PREFIX geo: <http://www.opengis.net/ont/geosparql#>
SELECT ?geom WHERE {{
  <{uri}> geo:hasGeometry/geo:asWKT ?geom .
}}
LIMIT 1"""
    payload = await get_json_with_retry(
        client,
        settings.qlever_osm_url,
        data={"query": query},
        headers={"User-Agent": settings.user_agent, "Accept": "application/sparql-results+json"},
        method="POST",
        timeout=20.0,
        retries=0,
    )
    bindings = payload.get("results", {}).get("bindings", [])
    if not bindings:
        return ""
    return bindings[0].get("geom", {}).get("value", "")


def _format_trail_description(tags: dict[str, str]) -> str:
    """Build a concise summary for a marked local/regional trail."""
    net_map = {
        "lwn": "Local hiking trail",
        "rwn": "Regional hiking trail",
        "lcn": "Local cycling route",
        "rcn": "Regional cycling route",
    }
    parts: list[str] = []
    net = tags.get("trail_network", "").lower()
    if net in net_map:
        parts.append(net_map[net])
    if tags.get("trail_distance"):
        parts.append(f"Length: {tags['trail_distance']}")
    if tags.get("sac_scale"):
        parts.append(f"Grade: {tags['sac_scale'].replace('_', ' ')}")
    return " · ".join(parts)


def _fallback_utility_name(subcat: str, tags: dict[str, str]) -> str:
    """Generate a clear display name when an OSM shelter/water/repair node is unnamed."""
    if subcat == "shelter_cabin":
        if tags.get("tourism") == "wilderness_hut":
            return "Wilderness Cabin"
        st = (tags.get("shelter_type") or "").replace("_", " ").strip().title()
        return f"{st} (Shelter)" if st else "Backcountry Shelter"
    if subcat == "camp_site":
        return "Free / Backcountry Camp"
    if subcat == "drinking_water":
        return "Natural Spring (Potable)" if tags.get("natural") == "spring" else "Drinking Water"
    if subcat == "bike_repair":
        return "Public Bike Repair Station" if tags.get("amenity") == "bicycle_repair_station" else "Bicycle Shop"
    if subcat == "public_toilets":
        return "Public Restroom"
    if subcat == "pit_stops":
        return "Bakery" if tags.get("shop") == "bakery" else "Café / Bakery"
    return "Traveler Utility"


def _format_utility_description(tags: dict[str, str]) -> str:
    """Summarize mapped OSM shelter/water/bike/restroom/pit-stop metadata concisely."""
    parts: list[str] = []
    if tags.get("shelter_type"):
        parts.append(f"Type: {tags['shelter_type'].replace('_', ' ')}")
    if tags.get("shop") == "bakery":
        parts.append("Bakery")
    elif tags.get("amenity") == "teahouse" or tags.get("shop") == "tea":
        parts.append("Teahouse")
    elif tags.get("amenity") == "cafe":
        parts.append("Café")
    if tags.get("cuisine"):
        parts.append(tags["cuisine"].replace(";", ", ").replace("_", " "))
    if tags.get("opening_hours"):
        parts.append(f"Hours: {tags['opening_hours']}")
    if tags.get("capacity"):
        parts.append(f"Capacity: {tags['capacity']}")
    if tags.get("fireplace"):
        parts.append(f"Fireplace: {tags['fireplace']}")
    if tags.get("fee"):
        parts.append(f"Fee: {tags['fee']}")
    if tags.get("wheelchair"):
        parts.append(f"Wheelchair: {tags['wheelchair']}")
    if tags.get("outdoor_seating") == "yes":
        parts.append("Outdoor seating")
    if tags.get("backcountry") == "yes":
        parts.append("Backcountry")
    if tags.get("drinking_water"):
        parts.append(f"Drinking water: {tags['drinking_water']}")
    return " · ".join(parts)


def _osm_uri_to_id_and_url(osm_uri: str, lat: float | None = None, lon: float | None = None) -> tuple[str, str | None]:
    """Extract 'node/123' and OSM URL from a QLever URI, avoiding empty-ID collisions."""
    cleaned = osm_uri.strip().rstrip("/")
    parts = cleaned.split("/")
    if len(parts) >= 2 and parts[-1].isdigit():
        short_id = f"{parts[-2]}/{parts[-1]}"
        return short_id, f"https://www.openstreetmap.org/{short_id}"
    if lat is not None and lon is not None:
        return f"pt/{lat:.6f},{lon:.6f}", None
    return cleaned, None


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

        include_shelters = bool(options.get("include_shelters", False))
        include_water = bool(options.get("include_water", False))
        include_bike_repair = bool(options.get("include_bike_repair", False))
        include_trails = bool(options.get("include_trails", True))
        include_toilets = bool(options.get("include_toilets", False))
        include_pit_stops = bool(options.get("include_pit_stops", False))
        has_utilities = include_shelters or include_water or include_bike_repair or include_toilets

        # Use configured private/custom Overpass endpoints first if provided
        if settings.overpass_endpoints:
            places, err = await self._try_overpass_endpoints(
                client,
                settings.overpass_endpoints,
                lat,
                lon,
                radius_km,
                headers,
                include_shelters=include_shelters,
                include_water=include_water,
                include_bike_repair=include_bike_repair,
                include_toilets=include_toilets,
                include_pit_stops=include_pit_stops,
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
            places = await self._fetch_qlever(
                client, lat, lon, radius_km, headers, include_shelters=include_shelters
            )
            seen_ids = {p.source_id for p in places}
            if has_utilities:
                util_places = await self._fetch_qlever_utilities(
                    client,
                    lat,
                    lon,
                    radius_km,
                    headers,
                    include_shelters=include_shelters,
                    include_water=include_water,
                    include_bike_repair=include_bike_repair,
                    include_toilets=include_toilets,
                )
                for u in util_places:
                    if u.source_id not in seen_ids:
                        seen_ids.add(u.source_id)
                        places.append(u)
            if include_pit_stops:
                try:
                    pit_places = await self._fetch_qlever_pit_stops(
                        client, lat, lon, radius_km, headers
                    )
                    for ps in pit_places:
                        if ps.source_id not in seen_ids:
                            seen_ids.add(ps.source_id)
                            places.append(ps)
                except Exception:
                    pass
            if include_trails:
                try:
                    trail_places = await self._fetch_qlever_trails(
                        client, lat, lon, radius_km, headers
                    )
                    for tr in trail_places:
                        if tr.source_id not in seen_ids:
                            seen_ids.add(tr.source_id)
                            places.append(tr)
                except Exception:
                    pass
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
                client,
                DEFAULT_OVERPASS_FALLBACKS,
                lat,
                lon,
                radius_km,
                headers,
                include_shelters=include_shelters,
                include_water=include_water,
                include_bike_repair=include_bike_repair,
                include_toilets=include_toilets,
                include_pit_stops=include_pit_stops,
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
        *,
        include_shelters: bool = False,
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
            coords = parse_wkt_point((row.get("pt") or row.get("geom") or {}).get("value", ""))
            if not coords:
                continue
            p_lat, p_lon = coords
            if haversine_km(lat, lon, p_lat, p_lon) > radius_km + 0.5:
                continue

            osm_uri = row.get("osm", {}).get("value", "")
            short_id, osm_url = _osm_uri_to_id_and_url(osm_uri, p_lat, p_lon)
            if not short_id or short_id in seen_osm_ids:
                continue

            name = row.get("name", {}).get("value", "").strip()
            if not name:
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

            subcat = classify_osm_tags(tags, include_shelters=include_shelters)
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

    async def _fetch_qlever_trails(
        self,
        client: httpx.AsyncClient,
        lat: float,
        lon: float,
        radius_km: float,
        headers: dict[str, str],
    ) -> list[RawPlace]:
        query = _build_qlever_trails_query(lat, lon, radius_km)
        payload = await get_json_with_retry(
            client,
            settings.qlever_osm_url,
            data={"query": query},
            headers={**headers, "Accept": "application/sparql-results+json"},
            method="POST",
            timeout=10.0,
            retries=0,
        )
        bindings = payload.get("results", {}).get("bindings", [])
        seen_trails: set[str] = set()
        places: list[RawPlace] = []

        for row in bindings:
            coords = parse_wkt_point(row.get("pt", {}).get("value", ""))
            if not coords:
                continue
            p_lat, p_lon = coords
            # Only include trails whose centroid falls within the search circle
            if haversine_km(lat, lon, p_lat, p_lon) > radius_km:
                continue

            osm_uri = row.get("osm", {}).get("value", "")
            short_id, osm_url = _osm_uri_to_id_and_url(osm_uri, p_lat, p_lon)
            name = row.get("name", {}).get("value", "").strip()
            if not short_id or not name:
                continue
            dedup_key = f"{short_id}:{name}"
            if dedup_key in seen_trails:
                continue
            seen_trails.add(dedup_key)

            route_val = row.get("route", {}).get("value", "hiking")
            subcat = classify_osm_tags({"route": route_val})
            if not subcat:
                continue
            main_cat, _ = subcategory_info(subcat)

            tags: dict[str, str] = {
                "route": route_val,
                "is_trail": "1",
                "osm_id": short_id,
            }
            if row.get("osmc", {}).get("value"):
                tags["osmc_symbol"] = row["osmc"]["value"]
            if row.get("network", {}).get("value"):
                tags["trail_network"] = row["network"]["value"]
            if row.get("distTag", {}).get("value"):
                tags["trail_distance"] = row["distTag"]["value"]
            if row.get("sac", {}).get("value"):
                tags["sac_scale"] = row["sac"]["value"]

            desc = _format_trail_description(tags)
            places.append(
                RawPlace(
                    source="osm",
                    source_id=short_id,
                    name=name,
                    lat=p_lat,
                    lon=p_lon,
                    category=main_cat,
                    subcategory=subcat,
                    description=desc,
                    short_description=desc,
                    source_url=osm_url,
                    tags=tags,
                )
            )
        return places

    async def _fetch_qlever_utilities(
        self,
        client: httpx.AsyncClient,
        lat: float,
        lon: float,
        radius_km: float,
        headers: dict[str, str],
        *,
        include_shelters: bool,
        include_water: bool,
        include_bike_repair: bool,
        include_toilets: bool = False,
    ) -> list[RawPlace]:
        query = _build_qlever_utility_query(
            lat,
            lon,
            radius_km,
            include_shelters=include_shelters,
            include_water=include_water,
            include_bike_repair=include_bike_repair,
            include_toilets=include_toilets,
        )
        payload = await get_json_with_retry(
            client,
            settings.qlever_osm_url,
            data={"query": query},
            headers={**headers, "Accept": "application/sparql-results+json"},
            method="POST",
            timeout=12.0,
            retries=1,
        )
        bindings = payload.get("results", {}).get("bindings", [])
        seen_ids: set[str] = set()
        places: list[RawPlace] = []

        for row in bindings:
            coords = parse_wkt_point((row.get("pt") or row.get("geom") or {}).get("value", ""))
            if not coords:
                continue
            p_lat, p_lon = coords
            if haversine_km(lat, lon, p_lat, p_lon) > radius_km + 0.5:
                continue

            osm_uri = row.get("osm", {}).get("value", "")
            short_id, osm_url = _osm_uri_to_id_and_url(osm_uri, p_lat, p_lon)
            if not short_id or short_id in seen_ids:
                continue

            tags: dict[str, str] = {}
            for key in (
                "tourism",
                "amenity",
                "shelter_type",
                "man_made",
                "shop",
                "natural",
                "drinking_water",
                "backcountry",
                "fee",
                "capacity",
                "fireplace",
                "access",
                "wheelchair",
                "opening_hours",
            ):
                if key in row:
                    tags[key] = row[key]["value"]

            subcat = classify_osm_tags(
                tags,
                include_shelters=include_shelters,
                include_water=include_water,
                include_bike_repair=include_bike_repair,
                include_toilets=include_toilets,
            )
            if not subcat:
                continue

            seen_ids.add(short_id)
            main_cat, _ = subcategory_info(subcat)
            raw_name = row.get("name", {}).get("value", "").strip()
            name = raw_name or _fallback_utility_name(subcat, tags)
            desc = _format_utility_description(tags)

            places.append(
                RawPlace(
                    source="osm",
                    source_id=short_id,
                    name=name,
                    lat=p_lat,
                    lon=p_lon,
                    category=main_cat,
                    subcategory=subcat,
                    description=desc,
                    short_description=desc,
                    source_url=osm_url,
                    elevation_m=safe_float(row.get("ele", {}).get("value")),
                    tags=tags,
                )
            )
        return places

    async def _fetch_qlever_pit_stops(
        self,
        client: httpx.AsyncClient,
        lat: float,
        lon: float,
        radius_km: float,
        headers: dict[str, str],
    ) -> list[RawPlace]:
        query = _build_qlever_pit_stops_query(lat, lon, radius_km)
        payload = await get_json_with_retry(
            client,
            settings.qlever_osm_url,
            data={"query": query},
            headers={**headers, "Accept": "application/sparql-results+json"},
            method="POST",
            timeout=10.0,
            retries=0,
        )
        bindings = payload.get("results", {}).get("bindings", [])
        seen_ids: set[str] = set()
        places: list[RawPlace] = []

        for row in bindings:
            coords = parse_wkt_point((row.get("pt") or row.get("geom") or {}).get("value", ""))
            if not coords:
                continue
            p_lat, p_lon = coords
            if haversine_km(lat, lon, p_lat, p_lon) > radius_km + 0.5:
                continue

            osm_uri = row.get("osm", {}).get("value", "")
            short_id, osm_url = _osm_uri_to_id_and_url(osm_uri, p_lat, p_lon)
            if not short_id or short_id in seen_ids:
                continue

            name = row.get("name", {}).get("value", "").strip()
            if not name:
                continue

            tags: dict[str, str] = {}
            for key in ("amenity", "shop", "opening_hours", "cuisine", "outdoor_seating"):
                if key in row and row[key].get("value"):
                    tags[key] = row[key]["value"]

            phone = (
                row.get("phone", {}).get("value")
                or row.get("contact_phone", {}).get("value")
                or ""
            ).strip()
            if phone:
                tags["phone"] = phone

            website = _normalize_website_url(
                row.get("website", {}).get("value")
                or row.get("contact_website", {}).get("value")
            )

            subcat = classify_osm_tags(tags, include_pit_stops=True)
            if not subcat:
                continue

            seen_ids.add(short_id)
            main_cat, _ = subcategory_info(subcat)
            desc = _format_utility_description(tags)
            places.append(
                RawPlace(
                    source="osm",
                    source_id=short_id,
                    name=name,
                    lat=p_lat,
                    lon=p_lon,
                    category=main_cat,
                    subcategory=subcat,
                    description=desc,
                    short_description=desc,
                    official_url=website,
                    source_url=osm_url,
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
        *,
        include_shelters: bool = False,
        include_water: bool = False,
        include_bike_repair: bool = False,
        include_toilets: bool = False,
        include_pit_stops: bool = False,
    ) -> tuple[list[RawPlace] | None, str]:
        radius_m = int(min(50000, max(500, radius_km * 1000)))
        query = _build_overpass_query(
            lat,
            lon,
            radius_m,
            include_shelters=include_shelters,
            include_water=include_water,
            include_bike_repair=include_bike_repair,
            include_toilets=include_toilets,
            include_pit_stops=include_pit_stops,
        )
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
                return (
                    self._parse_overpass_elements(
                        payload,
                        include_shelters=include_shelters,
                        include_water=include_water,
                        include_bike_repair=include_bike_repair,
                        include_toilets=include_toilets,
                        include_pit_stops=include_pit_stops,
                    ),
                    "",
                )
            except Exception as exc:
                last_err = str(exc) or type(exc).__name__
        return None, last_err

    @staticmethod
    def _parse_overpass_elements(
        payload: dict[str, Any],
        *,
        include_shelters: bool = False,
        include_water: bool = False,
        include_bike_repair: bool = False,
        include_toilets: bool = False,
        include_pit_stops: bool = False,
    ) -> list[RawPlace]:
        places: list[RawPlace] = []
        for elem in payload.get("elements", []):
            tags = elem.get("tags") or {}
            p_lat = elem.get("lat") or (elem.get("center") or {}).get("lat")
            p_lon = elem.get("lon") or (elem.get("center") or {}).get("lon")
            if p_lat is None or p_lon is None:
                continue
            subcat = classify_osm_tags(
                tags,
                include_shelters=include_shelters,
                include_water=include_water,
                include_bike_repair=include_bike_repair,
                include_toilets=include_toilets,
                include_pit_stops=include_pit_stops,
            )
            if not subcat:
                continue
            name = (tags.get("name") or "").strip()
            if not name:
                if subcat in {"shelter_cabin", "camp_site", "drinking_water", "bike_repair", "public_toilets"}:
                    name = _fallback_utility_name(subcat, tags)
                else:
                    continue
            main_cat, _ = subcategory_info(subcat)
            elem_type = elem.get("type", "node")
            elem_id = elem.get("id")
            short_id = f"{elem_type}/{elem_id}"
            wp_url, wp_title = _wikipedia_tag_to_url(tags.get("wikipedia"))
            kept_tags = {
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
                    "shop",
                    "opening_hours",
                    "cuisine",
                    "outdoor_seating",
                    "fee",
                    "wheelchair",
                    "access",
                    "wikimedia_commons",
                }
            }
            phone = (tags.get("phone") or tags.get("contact:phone") or "").strip()
            if phone:
                kept_tags["phone"] = phone
            places.append(
                RawPlace(
                    source="osm",
                    source_id=short_id,
                    name=name,
                    lat=float(p_lat),
                    lon=float(p_lon),
                    category=main_cat,
                    subcategory=subcat,
                    description=tags.get("description") or _format_utility_description(tags),
                    wikidata_id=extract_qid(tags.get("wikidata")),
                    wikipedia_url=wp_url,
                    wikipedia_title=wp_title,
                    official_url=_normalize_website_url(tags.get("website") or tags.get("contact:website")),
                    source_url=f"https://www.openstreetmap.org/{short_id}",
                    elevation_m=safe_float(tags.get("ele")),
                    heritage_status=tags.get("heritage"),
                    is_unesco=(subcat == "unesco_heritage"),
                    tags=kept_tags,
                )
            )
        return places
