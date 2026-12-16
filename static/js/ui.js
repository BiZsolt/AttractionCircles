/** Sidebar list, attraction detail drawer, directions links, and sources modal. */

import { CATEGORY_COLORS, escapeHtml } from "./map.js?v=21";
import { formatDistance, formatElevation, t, translateSubcategory } from "./i18n.js?v=21";

const SOURCE_SHORT_LABELS = {
  osm: "OSM",
  refuges: "Refuges.info",
  wikidata: "Wikidata",
  wikipedia: "Wikipedia",
  unesco: "UNESCO",
  commons: "Commons",
  inaturalist: "iNaturalist",
  opentripmap: "OpenTripMap",
};

const SOURCE_FULL_LABELS = {
  osm: "OpenStreetMap",
  refuges: "Refuges.info",
  wikidata: "Wikidata",
  wikipedia: "Wikipedia",
  unesco: "UNESCO World Heritage",
  commons: "Wikimedia Commons",
  inaturalist: "iNaturalist",
  opentripmap: "OpenTripMap",
};

function formatSourceShort(src) {
  const key = String(src || "").toLowerCase();
  return SOURCE_SHORT_LABELS[key] || key.toUpperCase();
}

function formatSourceFull(src) {
  const key = String(src || "").toLowerCase();
  return SOURCE_FULL_LABELS[key] || formatSourceShort(src);
}

const BLAZE_COLORS = {
  red: "#ef4444",
  blue: "#3b82f6",
  green: "#22c55e",
  yellow: "#eab308",
  orange: "#f97316",
  black: "#1e293b",
  white: "#f8fafc",
  purple: "#a855f7",
  brown: "#92400e",
};

function renderTrailBlazeBadge(osmcSymbol, lang) {
  if (!osmcSymbol) return "";
  const parts = String(osmcSymbol).split(":");
  const fgColor = BLAZE_COLORS[(parts[0] || "").toLowerCase()] || "#38bdf8";
  const bgColor = BLAZE_COLORS[(parts[1] || "white").toLowerCase()] || "#f8fafc";
  const shapeRaw = (parts[2] || "bar").toLowerCase();
  const shapeLabel = shapeRaw.replace(/_/g, " ");

  let shapeSvg = `<rect x="2" y="5" width="16" height="4" fill="${fgColor}" />`;
  if (shapeRaw.includes("stripe") || shapeRaw.includes("vertical")) {
    shapeSvg = `<rect x="8" y="2" width="4" height="10" fill="${fgColor}" />`;
  } else if (shapeRaw.includes("dot") || shapeRaw.includes("circle")) {
    shapeSvg = `<circle cx="10" cy="7" r="3.8" fill="${fgColor}" />`;
  } else if (shapeRaw.includes("cross")) {
    shapeSvg = `<path d="M8 2h4v3h5v4h-5v3H8V9H3V5h5z" fill="${fgColor}" />`;
  } else if (shapeRaw.includes("triangle")) {
    shapeSvg = `<polygon points="10,2 16,12 4,12" fill="${fgColor}" />`;
  } else if (shapeRaw.includes("rectangle") || shapeRaw.includes("frame")) {
    shapeSvg = `<rect x="4" y="3" width="12" height="8" fill="none" stroke="${fgColor}" stroke-width="2" />`;
  } else if (shapeRaw.includes("L") || shapeRaw.includes("turn")) {
    shapeSvg = `<path d="M5 3h4v6h6v3H5z" fill="${fgColor}" />`;
  }

  return `<span class="badge badge-blaze" title="${escapeHtml(t(lang, "blazeLabel"))}: ${escapeHtml(osmcSymbol)}">
    <svg class="blaze-svg" viewBox="0 0 20 14" width="18" height="12" aria-hidden="true">
      <rect x="0.5" y="0.5" width="19" height="13" rx="2" fill="${bgColor}" stroke="#64748b" stroke-width="1" />
      ${shapeSvg}
    </svg>
    <span>${escapeHtml(shapeLabel)}</span>
  </span>`;
}

const CAT_KEY_TO_I18N = {
  nature: "catNature",
  history: "catHistory",
  architecture_culture: "catCulture",
  recreation: "catRecreation",
  utilities: "catUtilities",
};

export function renderResultsList(
  container,
  attractions,
  selectedId,
  onSelect,
  { lang = "en", units = "metric" } = {}
) {
  container.innerHTML = "";
  if (!attractions.length) {
    container.innerHTML = `<div class="empty-state">${escapeHtml(t(lang, "emptyState"))}</div>`;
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

    const subLabel = translateSubcategory(lang, attr.subcategory, attr.subcategory_label);
    const distLabel = formatDistance(attr.distance_km, units);
    const desc = attr.short_description || attr.description || "";
    const blazeBadge = renderTrailBlazeBadge(attr.tags && attr.tags.osmc_symbol, lang);
    const sourceBadges = (attr.sources || [])
      .map((s) => `<span class="badge badge-source" title="${escapeHtml(t(lang, "sourcesLabel"))}: ${escapeHtml(formatSourceFull(s))}">${escapeHtml(formatSourceShort(s))}</span>`)
      .join("");

    card.innerHTML = `
      ${thumbHtml}
      <div class="place-info">
        <div class="place-top">
          <h3 class="place-name">${escapeHtml(attr.name)}</h3>
          <span class="place-dist">${distLabel}</span>
        </div>
        <div class="place-badges">
          <span class="badge badge-${attr.category}">${escapeHtml(subLabel)}</span>
          ${unescoBadge}
          ${blazeBadge}
          ${sourceBadges}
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

export function renderDetailPanel(
  panelEl,
  contentEl,
  attr,
  { lang = "en", units = "metric", isRouteMode = false, activeTrailOsmId = null, onToggleTrail = null } = {}
) {
  if (!attr) {
    panelEl.classList.add("hidden");
    return;
  }

  const color = CATEGORY_COLORS[attr.category] || "#475569";
  const subLabel = translateSubcategory(lang, attr.subcategory, attr.subcategory_label);
  const heroHtml = attr.image_url || attr.thumb_url
    ? `<img class="detail-hero" src="${escapeHtml(attr.image_url || attr.thumb_url)}" alt="${escapeHtml(attr.name)}" />`
    : `<div class="detail-hero-fallback" style="background:${color}">${escapeHtml(subLabel)}</div>`;

  const distKey = isRouteMode ? "offRouteLabel" : "distanceLabel";
  const catLabel = t(lang, CAT_KEY_TO_I18N[attr.category] || "catCulture");
  const facts = [
    `<span><strong>${escapeHtml(t(lang, distKey))}:</strong> ${formatDistance(attr.distance_km, units)}</span>`,
    `<span><strong>${escapeHtml(t(lang, "categoryLabel"))}:</strong> ${escapeHtml(catLabel)}</span>`,
    `<span><strong>${escapeHtml(t(lang, "scoreLabel"))}:</strong> ${Math.round(attr.score)}/100</span>`,
  ];
  if (attr.elevation_m !== null && attr.elevation_m !== undefined) {
    facts.push(`<span><strong>${escapeHtml(t(lang, "elevationLabel"))}:</strong> ${formatElevation(attr.elevation_m, units)}</span>`);
  }
  if (attr.inception) {
    facts.push(`<span><strong>${escapeHtml(t(lang, "originLabel"))}:</strong> ${escapeHtml(attr.inception)}</span>`);
  }
  if (attr.heritage_status) {
    facts.push(`<span><strong>${escapeHtml(t(lang, "statusLabel"))}:</strong> ${escapeHtml(attr.heritage_status)}</span>`);
  }
  const sourcesText = (attr.sources || []).map(formatSourceFull).join(" · ");
  if (sourcesText) {
    facts.push(`<span><strong>${escapeHtml(t(lang, "sourcesLabel"))}:</strong> ${escapeHtml(sourcesText)}</span>`);
  }
  if (attr.tags && attr.tags.opening_hours) {
    facts.push(`<span><strong>${escapeHtml(t(lang, "openingHoursLabel"))}:</strong> ${escapeHtml(attr.tags.opening_hours)}</span>`);
  }
  if (attr.tags && attr.tags.phone) {
    const rawPhone = String(attr.tags.phone).trim();
    const telHref = `tel:${rawPhone.replace(/[^+\d]/g, "")}`;
    facts.push(`<span><strong>${escapeHtml(t(lang, "phoneLabel"))}:</strong> <a class="detail-phone-link" href="${escapeHtml(telHref)}">${escapeHtml(rawPhone)}</a></span>`);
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
    extLinks.push(`<a class="ext-link" href="${escapeHtml(attr.wikipedia_url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(t(lang, "wikipedia"))}</a>`);
  }
  if (attr.wikidata_url) {
    extLinks.push(`<a class="ext-link" href="${escapeHtml(attr.wikidata_url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(t(lang, "wikidata"))}</a>`);
  }
  if (attr.osm_url) {
    extLinks.push(`<a class="ext-link" href="${escapeHtml(attr.osm_url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(t(lang, "openStreetMap"))}</a>`);
  }
  if (attr.refuges_url) {
    extLinks.push(`<a class="ext-link" href="${escapeHtml(attr.refuges_url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(t(lang, "refugesInfo"))}</a>`);
  }
  if (attr.official_url) {
    extLinks.push(`<a class="ext-link" href="${escapeHtml(attr.official_url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(t(lang, "officialSite"))}</a>`);
  }

  const contextParts = [attr.subcategory_label];
  if (attr.heritage_status) contextParts.push(attr.heritage_status);
  if (attr.elevation_m !== null && attr.elevation_m !== undefined) {
    contextParts.push(`elevation ${Math.round(attr.elevation_m)} m`);
  }
  if (attr.inception) contextParts.push(`origin ${attr.inception}`);
  const aiPrompt = `Tell me about "${attr.name}" (${contextParts.join(", ")}) near coordinates ${lat}, ${lon}. Briefly explain its history or natural significance, why it is worth visiting, and any practical tips for travelers.`;
  const encodedPrompt = encodeURIComponent(aiPrompt);
  const perplexityUrl = `https://www.perplexity.ai/search?q=${encodedPrompt}`;
  const claudeUrl = `https://claude.ai/new?q=${encodedPrompt}`;

  const attributionHtml =
    attr.image_attribution || attr.image_license
      ? `<p class="img-credit">Photo: ${escapeHtml(attr.image_attribution || "Wikimedia Commons")}${attr.image_license ? ` (${escapeHtml(attr.image_license)})` : ""}</p>`
      : "";
  const refugesCreditHtml = (attr.sources || []).includes("refuges")
    ? '<p class="img-credit">Shelter/hut data: © Les contributeurs de Refuges.info (CC BY-SA 2.0)</p>'
    : "";

  const isTrail = Boolean(attr.tags && attr.tags.is_trail === "1" && attr.tags.osm_id);
  const trailBlazeHtml = renderTrailBlazeBadge(attr.tags && attr.tags.osmc_symbol, lang);
  const isTrailShown = isTrail && activeTrailOsmId === attr.tags.osm_id;
  const trailHtml = isTrail
    ? `<div class="trail-box">
        <h3>${escapeHtml(t(lang, "trailSectionTitle"))}</h3>
        <p class="trail-notice">${escapeHtml(t(lang, "trailCenterNotice"))}</p>
        <button type="button" class="hud-btn trail-dl-btn${isTrailShown ? " active" : ""}" id="btn-load-trail">
          ${escapeHtml(t(lang, isTrailShown ? "trailHideBtn" : "trailDownloadBtn"))}
        </button>
        <p class="trail-warn" id="trail-status-msg">${escapeHtml(t(lang, "trailDownloadWarn"))}</p>
      </div>`
    : "";

  const warningKey =
    attr.subcategory === "shelter_cabin"
      ? "shelterWarning"
      : attr.subcategory === "pit_stops"
        ? "pitStopWarning"
        : null;
  const shelterWarningHtml = warningKey
    ? `<div class="shelter-warning" role="note">
        <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">
          <path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"></path>
          <line x1="12" y1="9" x2="12" y2="13"></line>
          <line x1="12" y1="17" x2="12.01" y2="17"></line>
        </svg>
        <span>${escapeHtml(t(lang, warningKey))}</span>
      </div>`
    : "";

  contentEl.innerHTML = `
    ${heroHtml}
    <div class="detail-body">
      <div class="place-badges">
        <span class="badge badge-${attr.category}">${escapeHtml(subLabel)}</span>
        ${attr.is_unesco ? '<span class="badge badge-unesco">UNESCO World Heritage</span>' : ""}
        ${trailBlazeHtml}
        ${(attr.sources || []).map((s) => `<span class="badge badge-source">${escapeHtml(formatSourceFull(s))}</span>`).join("")}
      </div>
      <h2 class="detail-title">${escapeHtml(attr.name)}</h2>
      <div class="detail-facts">${facts.join("")}</div>
      <p class="detail-desc">${escapeHtml(attr.description || attr.short_description || t(lang, "noDescFallback"))}</p>
      ${shelterWarningHtml}
      ${trailHtml}

      <div class="nav-section">
        <h3>${escapeHtml(t(lang, "navigateTitle"))}</h3>
        <div class="nav-grid">
          <a class="nav-btn primary" href="${googleMapsUrl}" target="_blank" rel="noopener noreferrer">${escapeHtml(t(lang, "googleMaps"))}</a>
          <a class="nav-btn" href="${osmDirectionsUrl}" target="_blank" rel="noopener noreferrer">${escapeHtml(t(lang, "osmDirections"))}</a>
          <a class="nav-btn" href="${appleMapsUrl}" target="_blank" rel="noopener noreferrer">${escapeHtml(t(lang, "appleMaps"))}</a>
          <a class="nav-btn" href="${geoUri}">${escapeHtml(t(lang, "deviceMaps"))}</a>
        </div>
      </div>

      ${
        extLinks.length
          ? `<div class="links-section"><h3>${escapeHtml(t(lang, "learnMoreTitle"))}</h3><div class="ext-links">${extLinks.join("")}</div></div>`
          : ""
      }

      <div class="links-section ai-section">
        <h3>${escapeHtml(t(lang, "askAiTitle"))}</h3>
        <div class="ai-actions">
          <a class="ext-link ai-link" href="${perplexityUrl}" target="_blank" rel="noopener noreferrer">${escapeHtml(t(lang, "askPerplexity"))}</a>
          <a class="ext-link ai-link" href="${claudeUrl}" target="_blank" rel="noopener noreferrer">${escapeHtml(t(lang, "askClaude"))}</a>
          <button type="button" class="ext-link ai-copy-btn" id="btn-copy-ai-prompt">${escapeHtml(t(lang, "copyAiPrompt"))}</button>
        </div>
        <p class="ai-hint">${escapeHtml(t(lang, "aiHint"))}</p>
      </div>

      ${attributionHtml}
      ${refugesCreditHtml}
    </div>
  `;

  const copyBtn = contentEl.querySelector("#btn-copy-ai-prompt");
  if (copyBtn) {
    copyBtn.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(aiPrompt);
        copyBtn.textContent = t(lang, "promptCopied");
        copyBtn.classList.add("copied");
        setTimeout(() => {
          copyBtn.textContent = t(lang, "copyAiPrompt");
          copyBtn.classList.remove("copied");
        }, 2000);
      } catch {
        window.prompt("Copy this AI prompt:", aiPrompt);
      }
    });
  }

  const trailBtn = contentEl.querySelector("#btn-load-trail");
  if (trailBtn && onToggleTrail && isTrail) {
    trailBtn.addEventListener("click", () => {
      onToggleTrail(attr.tags.osm_id, trailBtn, contentEl.querySelector("#trail-status-msg"));
    });
  }

  panelEl.scrollTop = 0;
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
          <div style="font-size:0.73rem;color:#a8c2ca">${escapeHtml(s.message || "")}${s.elapsed_ms ? ` &bull; ${s.elapsed_ms} ms` : ""}</div>
        </div>
        <div style="display:flex;align-items:center;gap:8px">
          <span style="font-weight:700">${s.count}</span>
          <span class="source-pill ${escapeHtml(s.status)}">${escapeHtml(s.status)}</span>
        </div>
      </div>`
    )
    .join("");
}
