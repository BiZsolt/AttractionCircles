/** Sidebar list, attraction detail drawer, directions links, and sources modal. */

import { CATEGORY_COLORS, escapeHtml } from "./map.js";

const CATEGORY_LABELS = {
  nature: "Nature",
  history: "History & Archaeology",
  architecture_culture: "Architecture & Culture",
  recreation: "Outdoor Recreation",
};

export function renderResultsList(container, attractions, selectedId, onSelect) {
  container.innerHTML = "";
  if (!attractions.length) {
    container.innerHTML =
      '<div class="empty-state">No attractions matched the current filters in this circle. Try increasing the radius or switching categories.</div>';
    return;
  }

  const frag = document.createDocumentFragment();
  for (const attr of attractions) {
    const card = document.createElement("article");
    card.className = `place-card${attr.id === selectedId ? " selected" : ""}`;
    card.tabIndex = 0;

    const color = CATEGORY_COLORS[attr.category] || "#475569";
    const thumbHtml = attr.thumb_url
      ? `<img class="place-thumb" src="${escapeHtml(attr.thumb_url)}" alt="${escapeHtml(attr.name)}" loading="lazy" />`
      : `<div class="place-thumb-placeholder" style="background:${color}">${escapeHtml(attr.name.slice(0, 1).toUpperCase())}</div>`;

    const unescoBadge = attr.is_unesco
      ? '<span class="badge badge-unesco">UNESCO</span>'
      : "";

    const desc = attr.short_description || attr.description || "";

    card.innerHTML = `
      ${thumbHtml}
      <div class="place-info">
        <div class="place-top">
          <h3 class="place-name">${escapeHtml(attr.name)}</h3>
          <span class="place-dist">${attr.distance_km} km</span>
        </div>
        <div class="place-badges">
          <span class="badge badge-${attr.category}">${escapeHtml(attr.subcategory_label)}</span>
          ${unescoBadge}
        </div>
        ${desc ? `<p class="place-desc">${escapeHtml(desc)}</p>` : ""}
      </div>
    `;

    card.addEventListener("click", () => onSelect(attr));
    card.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        onSelect(attr);
      }
    });
    frag.appendChild(card);
  }
  container.appendChild(frag);
}

export function renderDetailPanel(panelEl, contentEl, attr) {
  if (!attr) {
    panelEl.classList.add("hidden");
    return;
  }

  const color = CATEGORY_COLORS[attr.category] || "#475569";
  const heroHtml = attr.image_url || attr.thumb_url
    ? `<img class="detail-hero" src="${escapeHtml(attr.image_url || attr.thumb_url)}" alt="${escapeHtml(attr.name)}" />`
    : `<div class="detail-hero-fallback" style="background:${color}">${escapeHtml(attr.subcategory_label)}</div>`;

  const facts = [
    `<span><strong>Distance:</strong> ${attr.distance_km} km</span>`,
    `<span><strong>Category:</strong> ${escapeHtml(CATEGORY_LABELS[attr.category] || attr.category)}</span>`,
    `<span><strong>Score:</strong> ${Math.round(attr.score)}/100</span>`,
  ];
  if (attr.elevation_m !== null && attr.elevation_m !== undefined) {
    facts.push(`<span><strong>Elevation:</strong> ${Math.round(attr.elevation_m)} m</span>`);
  }
  if (attr.inception) {
    facts.push(`<span><strong>Origin:</strong> ${escapeHtml(attr.inception)}</span>`);
  }
  if (attr.heritage_status) {
    facts.push(`<span><strong>Status:</strong> ${escapeHtml(attr.heritage_status)}</span>`);
  }

  const lat = attr.lat.toFixed(6);
  const lon = attr.lon.toFixed(6);
  const qName = encodeURIComponent(attr.name);

  const googleMapsUrl = `https://www.google.com/maps/dir/?api=1&destination=${lat},${lon}`;
  const osmDirectionsUrl = `https://www.openstreetmap.org/directions?to=${lat}%2C${lon}`;
  const appleMapsUrl = `https://maps.apple.com/?daddr=${lat},${lon}&q=${qName}`;
  const geoUri = `geo:${lat},${lon}?q=${lat},${lon}(${qName})`;

  const extLinks = [];
  if (attr.wikipedia_url) {
    extLinks.push(`<a class="ext-link" href="${escapeHtml(attr.wikipedia_url)}" target="_blank" rel="noopener">Wikipedia</a>`);
  }
  if (attr.wikidata_url) {
    extLinks.push(`<a class="ext-link" href="${escapeHtml(attr.wikidata_url)}" target="_blank" rel="noopener">Wikidata</a>`);
  }
  if (attr.osm_url) {
    extLinks.push(`<a class="ext-link" href="${escapeHtml(attr.osm_url)}" target="_blank" rel="noopener">OpenStreetMap</a>`);
  }
  if (attr.official_url) {
    extLinks.push(`<a class="ext-link" href="${escapeHtml(attr.official_url)}" target="_blank" rel="noopener">Official Site</a>`);
  }

  const attributionHtml =
    attr.image_attribution || attr.image_license
      ? `<p class="img-credit">Photo: ${escapeHtml(attr.image_attribution || "Wikimedia Commons")}${attr.image_license ? ` (${escapeHtml(attr.image_license)})` : ""}</p>`
      : "";

  contentEl.innerHTML = `
    ${heroHtml}
    <div class="detail-body">
      <div class="place-badges">
        <span class="badge badge-${attr.category}">${escapeHtml(attr.subcategory_label)}</span>
        ${attr.is_unesco ? '<span class="badge badge-unesco">UNESCO World Heritage</span>' : ""}
        ${attr.sources.map((s) => `<span class="badge">${escapeHtml(s.toUpperCase())}</span>`).join("")}
      </div>
      <h2 class="detail-title">${escapeHtml(attr.name)}</h2>
      <div class="detail-facts">${facts.join("")}</div>
      <p class="detail-desc">${escapeHtml(attr.description || attr.short_description || "Discovered from open geographic records. Open Wikipedia or OpenStreetMap links below for more context.")}</p>

      <div class="nav-section">
        <h3>Navigate / Directions</h3>
        <div class="nav-grid">
          <a class="nav-btn primary" href="${googleMapsUrl}" target="_blank" rel="noopener">Google Maps</a>
          <a class="nav-btn" href="${osmDirectionsUrl}" target="_blank" rel="noopener">OSM Directions</a>
          <a class="nav-btn" href="${appleMapsUrl}" target="_blank" rel="noopener">Apple Maps</a>
          <a class="nav-btn" href="${geoUri}">Device Maps App</a>
        </div>
      </div>

      ${
        extLinks.length
          ? `<div class="links-section"><h3>Learn More</h3><div class="ext-links">${extLinks.join("")}</div></div>`
          : ""
      }
      ${attributionHtml}
    </div>
  `;

  panelEl.classList.remove("hidden");
}

export function renderSourcesStatus(container, sources) {
  if (!sources || !sources.length) {
    container.innerHTML =
      '<div class="source-row"><span>Click anywhere on the map to run live queries across all configured providers.</span></div>';
    return;
  }

  container.innerHTML = sources
    .map(
      (s) => `
      <div class="source-row">
        <div>
          <strong>${escapeHtml(s.label)}</strong>
          <div style="font-size:0.73rem;color:#64748b">${escapeHtml(s.message || "")}${s.elapsed_ms ? ` &bull; ${s.elapsed_ms} ms` : ""}</div>
        </div>
        <div style="display:flex;align-items:center;gap:8px">
          <span style="font-weight:700">${s.count}</span>
          <span class="source-pill ${escapeHtml(s.status)}">${escapeHtml(s.status)}</span>
        </div>
      </div>`
    )
    .join("");
}
