/** Sidebar list, attraction detail drawer, directions links, and sources modal. */

import { CATEGORY_COLORS, escapeHtml } from "./map.js?v=15";
import { formatDistance, formatElevation, t, translateSubcategory } from "./i18n.js?v=15";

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
  { lang = "en", units = "metric", isRouteMode = false } = {}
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

  contentEl.innerHTML = `
    ${heroHtml}
    <div class="detail-body">
      <div class="place-badges">
        <span class="badge badge-${attr.category}">${escapeHtml(subLabel)}</span>
        ${attr.is_unesco ? '<span class="badge badge-unesco">UNESCO World Heritage</span>' : ""}
        ${attr.sources.map((s) => `<span class="badge">${escapeHtml(s.toUpperCase())}</span>`).join("")}
      </div>
      <h2 class="detail-title">${escapeHtml(attr.name)}</h2>
      <div class="detail-facts">${facts.join("")}</div>
      <p class="detail-desc">${escapeHtml(attr.description || attr.short_description || t(lang, "noDescFallback"))}</p>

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
