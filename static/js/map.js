/** Map setup, base layers, radius circle visualization, GPX route sections, and clustered markers. */

import { formatDistance, t, translateSubcategory } from "./i18n.js?v=21";

export const CATEGORY_COLORS = {
  nature: "#2dd4bf",
  history: "#e5a955",
  architecture_culture: "#7dd3fc",
  recreation: "#38bdf8",
  utilities: "#f59e0b",
};

const CATEGORY_GLYPHS = {
  nature: "⛰",
  history: "🏛",
  architecture_culture: "✦",
  recreation: "🥾",
  utilities: "⛺",
};

const SUBCAT_GLYPHS = {
  drinking_water: "💧",
  bike_repair: "🔧",
  camp_site: "⛺",
  shelter_cabin: "🛖",
  public_toilets: "🚻",
  pit_stops: "☕",
};

export function createMapController(containerId, onLocationSelect) {
  const osmStandard = L.tileLayer(
    "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
    {
      attribution: "&copy; OpenStreetMap contributors",
      maxZoom: 19,
    }
  );

  const openTopo = L.tileLayer(
    "https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png",
    {
      attribution: "Map data &copy; OpenStreetMap contributors, SRTM | Style &copy; OpenTopoMap",
      maxZoom: 17,
    }
  );

  const esriTopo = L.tileLayer(
    "https://server.arcgisonline.com/ArcGIS/rest/services/World_Topo_Map/MapServer/tile/{z}/{y}/{x}",
    {
      attribution: "Tiles &copy; Esri",
      maxZoom: 18,
    }
  );

  const satellite = L.tileLayer(
    "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
    {
      attribution: "Tiles &copy; Esri",
      maxZoom: 18,
    }
  );

  const map = L.map(containerId, {
    center: [30, 12],
    zoom: 3,
    minZoom: 2,
    worldCopyJump: true,
    zoomControl: false,
    layers: [esriTopo],
  });

  L.control.zoom({ position: "bottomright" }).addTo(map);
  L.control
    .layers(
      {
        "World Topo": esriTopo,
        "Topo / Trail": openTopo,
        "OpenStreetMap": osmStandard,
        "Satellite": satellite,
      },
      null,
      { position: "topright" }
    )
    .addTo(map);

  const clusterGroup = L.markerClusterGroup({
    maxClusterRadius: 42,
    spiderfyOnMaxZoom: true,
    showCoverageOnHover: false,
    disableClusteringAtZoom: 15,
  });
  map.addLayer(clusterGroup);

  const gpxLayerGroup = L.layerGroup().addTo(map);
  const trailOverlayGroup = L.layerGroup().addTo(map);

  let centerMarker = null;
  let searchCircle = null;
  const markerById = new Map();
  let selectedId = null;

  map.on("click", (evt) => {
    const wrapped = evt.latlng.wrap();
    onLocationSelect(wrapped.lat, wrapped.lng, { pan: false });
  });

  function clearSearchArea() {
    if (centerMarker) {
      map.removeLayer(centerMarker);
      centerMarker = null;
    }
    if (searchCircle) {
      map.removeLayer(searchCircle);
      searchCircle = null;
    }
  }

  function clearGpxLayers() {
    gpxLayerGroup.clearLayers();
  }

  function clearTrailOverlay() {
    trailOverlayGroup.clearLayers();
  }

  function renderTrailOverlay(lines, color = "#38bdf8") {
    trailOverlayGroup.clearLayers();
    if (!lines || !lines.length) return;
    const bounds = L.latLngBounds([]);
    for (const seg of lines) {
      if (seg.length < 2) continue;
      const glow = L.polyline(seg, {
        color,
        weight: 10,
        opacity: 0.22,
        interactive: false,
      });
      const line = L.polyline(seg, {
        color,
        weight: 4,
        opacity: 0.95,
      });
      trailOverlayGroup.addLayer(glow);
      trailOverlayGroup.addLayer(line);
      bounds.extend(line.getBounds());
    }
    if (bounds.isValid()) {
      map.fitBounds(bounds, { padding: [70, 70], maxZoom: 14 });
    }
  }

  function setSearchArea(lat, lon, radiusKm, { fitBounds = false } = {}) {
    clearGpxLayers();
    const latlng = L.latLng(lat, lon);
    const radiusMeters = radiusKm * 1000;

    if (!centerMarker) {
      centerMarker = L.marker(latlng, {
        draggable: true,
        icon: L.divIcon({
          className: "",
          html: '<div class="center-pin" title="Drag to move center"></div>',
          iconSize: [18, 18],
          iconAnchor: [9, 9],
        }),
      }).addTo(map);

      centerMarker.on("dragend", () => {
        const pos = centerMarker.getLatLng().wrap();
        onLocationSelect(pos.lat, pos.lng, { pan: false });
      });
    } else {
      centerMarker.setLatLng(latlng);
    }

    if (!searchCircle) {
      searchCircle = L.circle(latlng, {
        radius: radiusMeters,
        color: "#0f766e",
        weight: 2.5,
        opacity: 0.9,
        fillColor: "#2dd4bf",
        fillOpacity: 0.12,
        interactive: false,
      }).addTo(map);
    } else {
      searchCircle.setLatLng(latlng);
      searchCircle.setRadius(radiusMeters);
    }

    if (fitBounds && searchCircle) {
      map.fitBounds(searchCircle.getBounds(), {
        padding: [65, 65],
        maxZoom: 14,
      });
    }
  }

  function renderGpxSections(sections, activeIndex, onSectionSelect, { lang = "en", units = "metric", fitAll = false } = {}) {
    clearSearchArea();
    gpxLayerGroup.clearLayers();
    if (!sections || !sections.length) return;

    const allBounds = L.latLngBounds([]);
    let activeBounds = null;

    // Draw inactive sections first, then active section on top
    sections.forEach((sec, idx) => {
      if (idx === activeIndex) return;
      const line = L.polyline(sec.points, {
        color: "#a88d65",
        weight: 4,
        opacity: 0.72,
        dashArray: "7 6",
      });
      const startTxt = formatDistance(sec.startKm, units);
      const endTxt = formatDistance(sec.endKm, units);
      line.bindTooltip(
        `${t(lang, "sectionLabel")} ${idx + 1} (${startTxt}–${endTxt})`,
        { sticky: true }
      );
      line.on("click", (e) => {
        L.DomEvent.stopPropagation(e);
        onSectionSelect(idx);
      });
      gpxLayerGroup.addLayer(line);
      allBounds.extend(line.getBounds());
    });

    const activeSec = sections[activeIndex];
    if (activeSec) {
      const glowLine = L.polyline(activeSec.points, {
        color: "#2dd4bf",
        weight: 16,
        opacity: 0.18,
        interactive: false,
      });
      const activeLine = L.polyline(activeSec.points, {
        color: "#5cf2e4",
        weight: 5,
        opacity: 0.95,
      });
      const startTxt = formatDistance(activeSec.startKm, units);
      const endTxt = formatDistance(activeSec.endKm, units);
      activeLine.bindTooltip(
        `${t(lang, "sectionLabel")} ${activeIndex + 1} (${startTxt}–${endTxt})`,
        { sticky: true }
      );
      gpxLayerGroup.addLayer(glowLine);
      gpxLayerGroup.addLayer(activeLine);
      activeBounds = activeLine.getBounds();
      allBounds.extend(activeBounds);
    }

    if (fitAll && allBounds.isValid()) {
      map.fitBounds(allBounds, { padding: [70, 70], maxZoom: 13 });
    } else if (activeBounds && activeBounds.isValid()) {
      map.fitBounds(activeBounds, { padding: [75, 75], maxZoom: 13 });
    }
  }

  function _iconFor(attr) {
    const color = CATEGORY_COLORS[attr.category] || "#475569";
    const glyph = attr.is_unesco
      ? "★"
      : SUBCAT_GLYPHS[attr.subcategory] || CATEGORY_GLYPHS[attr.category] || "•";
    const classes = [
      "custom-pin",
      attr.is_unesco ? "unesco-ring" : "",
      attr.id === selectedId ? "selected" : "",
    ]
      .filter(Boolean)
      .join(" ");

    return L.divIcon({
      className: "",
      html: `<div class="${classes}" style="background:${color}">${glyph}</div>`,
      iconSize: [30, 30],
      iconAnchor: [15, 15],
    });
  }

  function renderAttractions(attractions, onMarkerClick, { lang = "en", units = "metric" } = {}) {
    clusterGroup.clearLayers();
    markerById.clear();

    for (const attr of attractions) {
      const marker = L.marker([attr.lat, attr.lon], { icon: _iconFor(attr) });
      const subLabel = translateSubcategory(lang, attr.subcategory, attr.subcategory_label);
      const distText = formatDistance(attr.distance_km, units);
      marker.bindTooltip(
        `<strong>${escapeHtml(attr.name)}</strong><br/>${escapeHtml(subLabel)} &bull; ${distText}`,
        { direction: "top", offset: [0, -12] }
      );
      marker.on("click", (e) => {
        L.DomEvent.stopPropagation(e);
        onMarkerClick(attr);
      });

      markerById.set(attr.id, { marker, attr });
      clusterGroup.addLayer(marker);
    }
  }

  function highlightAttraction(attr) {
    selectedId = attr ? attr.id : null;
    if (attr) {
      map.panTo([attr.lat, attr.lon], { animate: true });
    }
    for (const entry of markerById.values()) {
      entry.marker.setIcon(_iconFor(entry.attr));
    }
  }

  return {
    setSearchArea,
    clearSearchArea,
    renderGpxSections,
    clearGpxLayers,
    renderTrailOverlay,
    clearTrailOverlay,
    renderAttractions,
    highlightAttraction,
    map,
  };
}

export function escapeHtml(str) {
  return String(str || "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}
