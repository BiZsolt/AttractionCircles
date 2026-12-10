/** Map setup, base layers, radius circle visualization, and clustered markers. */

export const CATEGORY_COLORS = {
  nature: "#2dd4bf",
  history: "#e5a955",
  architecture_culture: "#7dd3fc",
  recreation: "#38bdf8",
};

const CATEGORY_GLYPHS = {
  nature: "⛰",
  history: "🏛",
  architecture_culture: "✦",
  recreation: "🥾",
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

  let centerMarker = null;
  let searchCircle = null;
  const markerById = new Map();
  let selectedId = null;

  map.on("click", (evt) => {
    const wrapped = evt.latlng.wrap();
    onLocationSelect(wrapped.lat, wrapped.lng, { pan: false });
  });

  function setSearchArea(lat, lon, radiusKm, { fitBounds = false } = {}) {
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

  function renderAttractions(attractions, onMarkerClick) {
    clusterGroup.clearLayers();
    markerById.clear();

    for (const attr of attractions) {
      const color = CATEGORY_COLORS[attr.category] || "#475569";
      const glyph = attr.is_unesco ? "★" : CATEGORY_GLYPHS[attr.category] || "•";
      const classes = [
        "custom-pin",
        attr.is_unesco ? "unesco-ring" : "",
        attr.id === selectedId ? "selected" : "",
      ]
        .filter(Boolean)
        .join(" ");

      const icon = L.divIcon({
        className: "",
        html: `<div class="${classes}" style="background:${color}">${glyph}</div>`,
        iconSize: [30, 30],
        iconAnchor: [15, 15],
      });

      const marker = L.marker([attr.lat, attr.lon], { icon });
      marker.bindTooltip(
        `<strong>${escapeHtml(attr.name)}</strong><br/>${escapeHtml(attr.subcategory_label)} &bull; ${attr.distance_km} km`,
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
    // Update marker icons to reflect selection
    for (const [id, entry] of markerById.entries()) {
      const color = CATEGORY_COLORS[entry.attr.category] || "#475569";
      const glyph = entry.attr.is_unesco
        ? "★"
        : CATEGORY_GLYPHS[entry.attr.category] || "•";
      const classes = [
        "custom-pin",
        entry.attr.is_unesco ? "unesco-ring" : "",
        id === selectedId ? "selected" : "",
      ]
        .filter(Boolean)
        .join(" ");

      entry.marker.setIcon(
        L.divIcon({
          className: "",
          html: `<div class="${classes}" style="background:${color}">${glyph}</div>`,
          iconSize: [30, 30],
          iconAnchor: [15, 15],
        })
      );
    }
  }

  return { setSearchArea, renderAttractions, highlightAttraction, map };
}

export function escapeHtml(str) {
  return String(str || "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}
