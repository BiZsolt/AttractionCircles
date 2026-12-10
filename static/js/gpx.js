/** Client-side GPX parsing, 100 km route section splitting, and corridor sampling. */

const EARTH_RADIUS_KM = 6371.0088;

export function haversineKm(lat1, lon1, lat2, lon2) {
  const toRad = (deg) => (deg * Math.PI) / 180;
  const phi1 = toRad(lat1);
  const phi2 = toRad(lat2);
  const dphi = toRad(lat2 - lat1);
  const dlam = toRad(lon2 - lon1);
  const a =
    Math.sin(dphi / 2) ** 2 +
    Math.cos(phi1) * Math.cos(phi2) * Math.sin(dlam / 2) ** 2;
  return 2 * EARTH_RADIUS_KM * Math.asin(Math.min(1, Math.sqrt(a)));
}

/** Parse GPX XML text in memory; returns { name, points: [[lat, lon], ...] }. */
export function parseGpxText(xmlText) {
  const doc = new DOMParser().parseFromString(xmlText, "application/xml");
  const nameNode = doc.querySelector("trk > name, rte > name, metadata > name");
  const name = nameNode ? nameNode.textContent.trim() : "GPX Route";

  let nodes = [...doc.querySelectorAll("trkpt")];
  if (!nodes.length) {
    nodes = [...doc.querySelectorAll("rtept")];
  }
  if (!nodes.length) {
    nodes = [...doc.querySelectorAll("wpt")];
  }

  const points = [];
  for (const pt of nodes) {
    const lat = Number(pt.getAttribute("lat"));
    const lon = Number(pt.getAttribute("lon"));
    if (!Number.isFinite(lat) || !Number.isFinite(lon)) continue;
    // Skip exact duplicate consecutive vertices
    if (
      points.length &&
      Math.abs(points[points.length - 1][0] - lat) < 1e-6 &&
      Math.abs(points[points.length - 1][1] - lon) < 1e-6
    ) {
      continue;
    }
    points.push([lat, lon]);
  }
  return { name, points };
}

/** Split polyline points into fixed-length sections (default 100 km) with interpolated cuts. */
export function splitTrackIntoSections(points, sectionKm = 100) {
  if (!points || points.length < 2) return [];
  const sections = [];
  let currentPoints = [points[0]];
  let currentDist = 0;
  let totalStartKm = 0;

  for (let i = 1; i < points.length; i++) {
    let prev = points[i - 1];
    const next = points[i];
    let segLen = haversineKm(prev[0], prev[1], next[0], next[1]);

    while (currentDist + segLen >= sectionKm && segLen > 0) {
      const remaining = sectionKm - currentDist;
      const ratio = remaining / segLen;
      const cutLat = prev[0] + (next[0] - prev[0]) * ratio;
      const cutLon = prev[1] + (next[1] - prev[1]) * ratio;
      const cutPt = [cutLat, cutLon];

      currentPoints.push(cutPt);
      sections.push({
        index: sections.length,
        startKm: totalStartKm,
        endKm: totalStartKm + sectionKm,
        points: currentPoints,
      });

      totalStartKm += sectionKm;
      currentPoints = [cutPt];
      currentDist = 0;
      prev = cutPt;
      segLen = haversineKm(prev[0], prev[1], next[0], next[1]);
    }

    currentPoints.push(next);
    currentDist += segLen;
  }

  if (currentPoints.length >= 2 || !sections.length) {
    sections.push({
      index: sections.length,
      startKm: totalStartKm,
      endKm: totalStartKm + currentDist,
      points: currentPoints,
    });
  }

  return sections;
}

/** Pick overlapping circle centers along a section to guarantee full radius coverage. */
export function sampleCirclesAlongSection(sectionPoints, radiusKm) {
  if (!sectionPoints || !sectionPoints.length) return [];
  if (sectionPoints.length === 1) {
    return [{ lat: sectionPoints[0][0], lon: sectionPoints[0][1] }];
  }

  const spacingKm = Math.max(1.4, radiusKm * 1.45);
  const centers = [{ lat: sectionPoints[0][0], lon: sectionPoints[0][1] }];
  let accum = 0;

  for (let i = 1; i < sectionPoints.length; i++) {
    const prev = sectionPoints[i - 1];
    const curr = sectionPoints[i];
    accum += haversineKm(prev[0], prev[1], curr[0], curr[1]);
    if (accum >= spacingKm) {
      centers.push({ lat: curr[0], lon: curr[1] });
      accum = 0;
    }
  }

  const last = sectionPoints[sectionPoints.length - 1];
  const lastCenter = centers[centers.length - 1];
  if (haversineKm(lastCenter.lat, lastCenter.lon, last[0], last[1]) > radiusKm * 0.45) {
    centers.push({ lat: last[0], lon: last[1] });
  }
  return centers;
}

/** Approximate perpendicular distance in km from (lat, lon) to a polyline. */
export function distanceToPolylineKm(lat, lon, points) {
  if (!points || !points.length) return Infinity;
  const cosLat = Math.max(0.15, Math.cos((lat * Math.PI) / 180));
  const toXY = (pLat, pLon) => [
    (pLon - lon) * 111.32 * cosLat,
    (pLat - lat) * 110.574,
  ];

  let minSq = Infinity;
  for (let i = 0; i < points.length - 1; i++) {
    const [ax, ay] = toXY(points[i][0], points[i][1]);
    const [bx, by] = toXY(points[i + 1][0], points[i + 1][1]);
    const dx = bx - ax;
    const dy = by - ay;
    const lenSq = dx * dx + dy * dy;
    let t = 0;
    if (lenSq > 1e-12) {
      t = Math.max(0, Math.min(1, -(ax * dx + ay * dy) / lenSq));
    }
    const px = ax + t * dx;
    const py = ay + t * dy;
    const dSq = px * px + py * py;
    if (dSq < minSq) minSq = dSq;
  }
  return Math.sqrt(minSq);
}
