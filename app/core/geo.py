"""Geographic distance, WKT parsing, and spatial grid utilities."""

from __future__ import annotations

import math
import re

EARTH_RADIUS_KM = 6371.0088

_WKT_PAIR_RE = re.compile(r"(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)")
_COORD_INPUT_RE = re.compile(
    r"^\s*([+-]?\d+(?:\.\d+)?)\s*°?\s*([NSns])?\s*[,;\s]+\s*([+-]?\d+(?:\.\d+)?)\s*°?\s*([EWew])?\s*$"
)


def parse_coordinates_text(text: str) -> tuple[float, float] | None:
    """Parse 'lat, lon' or 'lat° N, lon° E' text into validated (lat, lon) coordinates."""
    if not text:
        return None
    match = _COORD_INPUT_RE.match(text)
    if not match:
        return None
    lat = float(match.group(1))
    lat_hemi = (match.group(2) or "").upper()
    lon = float(match.group(3))
    lon_hemi = (match.group(4) or "").upper()

    if lat_hemi == "S":
        lat = -abs(lat)
    elif lat_hemi == "N":
        lat = abs(lat)
    if lon_hemi == "W":
        lon = -abs(lon)
    elif lon_hemi == "E":
        lon = abs(lon)

    if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
        return None
    return lat, lon


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Calculate great-circle distance in kilometers between two WGS84 points."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)

    a = (
        math.sin(dphi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    )
    return 2.0 * EARTH_RADIUS_KM * math.asin(min(1.0, math.sqrt(a)))


def parse_wkt_point(wkt: str) -> tuple[float, float] | None:
    """Extract a representative (lat, lon) coordinate from a WKT geometry string.

    GeoSPARQL WKT uses (lon lat) ordering. For polygons or linestrings, returns
    the arithmetic centroid of parsed vertices.
    """
    if not wkt:
        return None
    matches = _WKT_PAIR_RE.findall(wkt)
    if not matches:
        return None
    if wkt.upper().startswith("POINT"):
        lon_s, lat_s = matches[0]
        return float(lat_s), float(lon_s)

    # Average unique-ish vertices for a fast centroid approximation
    sample = matches[:-1] if len(matches) > 2 and matches[0] == matches[-1] else matches
    lon_avg = sum(float(m[0]) for m in sample) / len(sample)
    lat_avg = sum(float(m[1]) for m in sample) / len(sample)
    return lat_avg, lon_avg


def offset_point(lat: float, lon: float, distance_km: float, bearing_deg: float) -> tuple[float, float]:
    """Compute a destination point given start coordinates, distance in km, and bearing."""
    ang_dist = distance_km / EARTH_RADIUS_KM
    bearing = math.radians(bearing_deg)
    lat1 = math.radians(lat)
    lon1 = math.radians(lon)

    lat2 = math.asin(
        math.sin(lat1) * math.cos(ang_dist)
        + math.cos(lat1) * math.sin(ang_dist) * math.cos(bearing)
    )
    lon2 = lon1 + math.atan2(
        math.sin(bearing) * math.sin(ang_dist) * math.cos(lat1),
        math.cos(ang_dist) - math.sin(lat1) * math.sin(lat2),
    )
    return math.degrees(lat2), ((math.degrees(lon2) + 540.0) % 360.0) - 180.0


def ring_sample_points(lat: float, lon: float, radius_km: float) -> list[tuple[float, float, int]]:
    """Return center + ring sub-search points (lat, lon, subradius_m) for APIs capped at 10km."""
    if radius_km <= 10.0:
        return [(lat, lon, int(min(10000, max(500, radius_km * 1000))))]
    if radius_km <= 22.0:
        ring_dist = radius_km * 0.55
        points = [(lat, lon, 10000)]
        for bearing in (0, 60, 120, 180, 240, 300):
            p_lat, p_lon = offset_point(lat, lon, ring_dist, bearing)
            points.append((p_lat, p_lon, 10000))
        return points
    # Up to 50 km: center + 6 inner ring + 6 outer ring points
    points = [(lat, lon, 10000)]
    for bearing in (0, 60, 120, 180, 240, 300):
        p_lat, p_lon = offset_point(lat, lon, radius_km * 0.42, bearing)
        points.append((p_lat, p_lon, 10000))
    for bearing in (30, 90, 150, 210, 270, 330):
        p_lat, p_lon = offset_point(lat, lon, radius_km * 0.78, bearing)
        points.append((p_lat, p_lon, 10000))
    return points


def _extract_downsampled_line(block: str, max_points_per_line: int) -> list[list[float]]:
    """Stream coordinate pairs from a WKT linestring block without allocating full coordinate lists."""
    est_pts = block.count(",") + 1
    step = max(1, est_pts // max_points_per_line)
    pts: list[list[float]] = []
    last_pt: list[float] | None = None
    count = 0
    for match in _WKT_PAIR_RE.finditer(block):
        lon_s, lat_s = match.group(1), match.group(2)
        pt = [float(lat_s), float(lon_s)]
        if count % step == 0:
            pts.append(pt)
        last_pt = pt
        count += 1
    if count < 2:
        return []
    if last_pt is not None and pts[-1] != last_pt:
        pts.append(last_pt)
    return pts


def parse_wkt_lines(wkt: str, *, max_points_per_line: int = 1200) -> list[list[list[float]]]:
    """Parse LINESTRING / MULTILINESTRING / GEOMETRYCOLLECTION WKT into [[lat, lon], ...] segments."""
    if not wkt:
        return []
    segments: list[list[list[float]]] = []
    for m in re.finditer(r"LINESTRING\s*\(([^()]+)\)", wkt, flags=re.IGNORECASE):
        pts = _extract_downsampled_line(m.group(1), max_points_per_line)
        if pts:
            segments.append(pts)
    if not segments:
        # Fallback for MULTILINESTRING inner coordinate groups
        for m in re.finditer(r"\((-?\d[^()]+)\)", wkt):
            pts = _extract_downsampled_line(m.group(1), max_points_per_line)
            if pts:
                segments.append(pts)
    return segments


def make_cache_key(
    lat: float,
    lon: float,
    radius_km: float,
    include_biodiversity: bool,
    include_shelters: bool = False,
    include_water: bool = False,
    include_bike_repair: bool = False,
    include_trails: bool = True,
    include_toilets: bool = False,
    include_pit_stops: bool = False,
) -> str:
    """Create a grid-snapped cache key (~100m cell) to boost cache hits on nearby clicks."""
    snap_lat = round(lat, 3)
    snap_lon = round(lon, 3)
    snap_r = round(radius_km, 1)
    return (
        f"discover:v3:{snap_lat}:{snap_lon}:{snap_r}"
        f":bio={int(include_biodiversity)}"
        f":sh={int(include_shelters)}"
        f":wt={int(include_water)}"
        f":bk={int(include_bike_repair)}"
        f":tr={int(include_trails)}"
        f":wc={int(include_toilets)}"
        f":ps={int(include_pit_stops)}"
    )
