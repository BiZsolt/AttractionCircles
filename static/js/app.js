/** Main application state, API calls, filtering, and event wiring. */

import { createMapController, escapeHtml } from "./map.js?v=8";
import { renderDetailPanel, renderResultsList, renderSourcesStatus } from "./ui.js?v=8";

const state = {
  lat: null,
  lon: null,
  radiusKm: 10,
  includeBiodiversity: false,
  activeCategory: "all",
  activeSubcategory: "all",
  sortBy: "score",
  topOnly: false,
  attractions: [],
  sources: [],
  selectedId: null,
  abortCtrl: null,
};

const el = {
  hudCollapsible: document.getElementById("hud-collapsible"),
  btnMobileControls: document.getElementById("btn-mobile-controls"),
  mobileRadiusTag: document.getElementById("mobile-radius-tag"),
  gotoForm: document.getElementById("goto-form"),
  gotoInput: document.getElementById("goto-input"),
  gotoSubmit: document.getElementById("goto-submit"),
  gotoDropdown: document.getElementById("goto-dropdown"),
  sidebar: document.getElementById("sidebar"),
  reopenBtn: document.getElementById("btn-reopen-sidebar"),
  reopenCount: document.getElementById("reopen-count"),
  loadingBar: document.getElementById("loading-bar"),
  resultsHeading: document.getElementById("results-heading"),
  resultsMeta: document.getElementById("results-meta"),
  resultsList: document.getElementById("results-list"),
  subcategoryFilter: document.getElementById("subcategory-filter"),
  sortSelect: document.getElementById("sort-select"),
  btnUnescoOnly: document.getElementById("btn-unesco-only"),
  detailPanel: document.getElementById("detail-panel"),
  detailContent: document.getElementById("detail-content"),
  btnBackDetail: document.getElementById("btn-back-detail"),
  btnCloseDetail: document.getElementById("btn-close-detail"),
  btnLocate: document.getElementById("btn-locate"),
  btnBioToggle: document.getElementById("btn-bio-toggle"),
  btnSources: document.getElementById("btn-sources"),
  sourcesModal: document.getElementById("sources-modal"),
  btnCloseSources: document.getElementById("btn-close-sources"),
  sourcesStatusList: document.getElementById("sources-status-list"),
  otmKeyInput: document.getElementById("otm-key-input"),
  btnSaveOtm: document.getElementById("btn-save-otm"),
};

const mapCtrl = createMapController("map", (lat, lon, opts) => {
  closeMobileControls();
  selectPoint(lat, lon, opts);
});

// Load saved optional OpenTripMap key
el.otmKeyInput.value = localStorage.getItem("otm_api_key") || "";

function isMobileViewport() {
  return window.matchMedia("(max-width: 820px)").matches;
}

function closeMobileControls() {
  el.hudCollapsible.classList.remove("open");
  el.btnMobileControls.classList.remove("active");
  el.btnMobileControls.setAttribute("aria-expanded", "false");
}

function selectPoint(lat, lon, { pan = true, fitBounds = false } = {}) {
  state.lat = lat;
  state.lon = lon;
  state.selectedId = null;

  el.sidebar.classList.remove("collapsed");
  el.reopenBtn.classList.add("hidden");
  renderDetailPanel(el.detailPanel, el.detailContent, null);

  mapCtrl.setSearchArea(lat, lon, state.radiusKm, { fitBounds: fitBounds || pan });
  fetchAttractions();
}

async function fetchAttractions() {
  if (state.lat === null || state.lon === null) return;

  if (state.abortCtrl) {
    state.abortCtrl.abort();
  }
  state.abortCtrl = new AbortController();

  el.loadingBar.classList.remove("hidden");
  el.resultsMeta.textContent = `Searching within ${state.radiusKm} km of ${state.lat.toFixed(3)}, ${state.lon.toFixed(3)}…`;

  const params = new URLSearchParams({
    lat: state.lat.toFixed(6),
    lon: state.lon.toFixed(6),
    radius_km: String(state.radiusKm),
    include_biodiversity: String(state.includeBiodiversity),
  });

  const headers = {};
  const otmKey = (localStorage.getItem("otm_api_key") || "").trim();
  if (otmKey) {
    headers["X-OpenTripMap-Key"] = otmKey;
  }

  try {
    const res = await fetch(`/api/discover?${params}`, {
      signal: state.abortCtrl.signal,
      headers,
    });
    if (!res.ok) throw new Error(`API error (${res.status})`);
    const data = await res.json();

    state.attractions = data.attractions || [];
    state.sources = data.sources || [];
    updateCategoryCounts(data.category_counts || {}, state.attractions.length);
    populateSubcategorySelect(state.attractions);
    applyFiltersAndRender();
    renderSourcesStatus(el.sourcesStatusList, state.sources);

    const cacheNote = data.cached ? " (cached)" : "";
    el.resultsMeta.textContent = `${data.total_count} places within ${state.radiusKm} km${cacheNote}`;
    el.reopenCount.textContent = `${data.total_count} Places`;
  } catch (err) {
    if (err.name === "AbortError") return;
    el.resultsMeta.textContent = `Error: ${err.message}`;
  } finally {
    el.loadingBar.classList.add("hidden");
  }
}

function updateCategoryCounts(counts, total) {
  document.getElementById("cnt-all").textContent = String(total);
  for (const cat of ["nature", "history", "architecture_culture", "recreation"]) {
    const node = document.getElementById(`cnt-${cat}`);
    if (node) node.textContent = String(counts[cat] || 0);
  }
}

function populateSubcategorySelect(attractions) {
  const prev = state.activeSubcategory;
  const subMap = new Map();
  for (const a of attractions) {
    if (state.activeCategory === "all" || a.category === state.activeCategory) {
      subMap.set(a.subcategory, a.subcategory_label);
    }
  }
  const sorted = [...subMap.entries()].sort((a, b) => a[1].localeCompare(b[1]));
  el.subcategoryFilter.innerHTML =
    '<option value="all">All types</option>' +
    sorted
      .map(([k, label]) => `<option value="${k}">${label}</option>`)
      .join("");

  if (subMap.has(prev)) {
    el.subcategoryFilter.value = prev;
  } else {
    state.activeSubcategory = "all";
    el.subcategoryFilter.value = "all";
  }
}

function getFilteredAttractions() {
  let list = state.attractions.filter((a) => {
    if (state.activeCategory !== "all" && a.category !== state.activeCategory) {
      return false;
    }
    if (state.activeSubcategory !== "all" && a.subcategory !== state.activeSubcategory) {
      return false;
    }
    if (state.topOnly && !a.is_unesco && a.score < 32) {
      return false;
    }
    return true;
  });

  if (state.sortBy === "distance") {
    list = [...list].sort((a, b) => a.distance_km - b.distance_km || b.score - a.score);
  } else {
    list = [...list].sort((a, b) => b.score - a.score || a.distance_km - b.distance_km);
  }
  return list;
}

function applyFiltersAndRender() {
  const filtered = getFilteredAttractions();
  renderResultsList(el.resultsList, filtered, state.selectedId, handleSelectAttraction);
  mapCtrl.renderAttractions(filtered, handleSelectAttraction);
}

function handleSelectAttraction(attr) {
  state.selectedId = attr.id;
  closeMobileControls();
  mapCtrl.highlightAttraction(attr);
  renderDetailPanel(el.detailPanel, el.detailContent, attr);
  applyFiltersAndRender();
}

function closeDetailView({ restoreSidebar = false } = {}) {
  state.selectedId = null;
  mapCtrl.highlightAttraction(null);
  renderDetailPanel(el.detailPanel, el.detailContent, null);
  if (restoreSidebar && state.lat !== null) {
    el.sidebar.classList.remove("collapsed");
    el.reopenBtn.classList.add("hidden");
  }
  applyFiltersAndRender();
}

// Mobile Controls Toggle
el.btnMobileControls.addEventListener("click", () => {
  const isOpen = el.hudCollapsible.classList.toggle("open");
  el.btnMobileControls.classList.toggle("active", isOpen);
  el.btnMobileControls.setAttribute("aria-expanded", String(isOpen));
});

function parseCoordinatesInput(text) {
  const match = String(text || "").match(
    /^\s*([+-]?\d+(?:\.\d+)?)\s*°?\s*([NSns])?\s*[,;\s]+\s*([+-]?\d+(?:\.\d+)?)\s*°?\s*([EWew])?\s*$/
  );
  if (!match) return null;
  let lat = Number(match[1]);
  const latHemi = (match[2] || "").toUpperCase();
  let lon = Number(match[3]);
  const lonHemi = (match[4] || "").toUpperCase();
  if (latHemi === "S") lat = -Math.abs(lat);
  else if (latHemi === "N") lat = Math.abs(lat);
  if (lonHemi === "W") lon = -Math.abs(lon);
  else if (lonHemi === "E") lon = Math.abs(lon);
  if (!Number.isFinite(lat) || !Number.isFinite(lon)) return null;
  if (lat < -90 || lat > 90 || lon < -180 || lon > 180) return null;
  return { lat, lon };
}

function hideGotoDropdown() {
  el.gotoDropdown.classList.add("hidden");
  el.gotoDropdown.innerHTML = "";
}

function showGotoResults(results) {
  if (!results.length) {
    el.gotoDropdown.innerHTML = '<div class="goto-empty">No matching place found. Try "City, Country" or "lat, lon".</div>';
    el.gotoDropdown.classList.remove("hidden");
    return;
  }
  el.gotoDropdown.innerHTML = results
    .map(
      (r, idx) => `
      <button type="button" class="goto-option" data-idx="${idx}" role="option">
        <strong>${escapeHtml(r.name)}</strong>
        <span>${escapeHtml(r.subtitle || `${r.lat.toFixed(4)}, ${r.lon.toFixed(4)}`)}</span>
      </button>`
    )
    .join("");
  el.gotoDropdown.classList.remove("hidden");

  el.gotoDropdown.querySelectorAll(".goto-option").forEach((btn) => {
    btn.addEventListener("click", () => {
      const chosen = results[Number(btn.dataset.idx)];
      if (!chosen) return;
      el.gotoInput.value = chosen.subtitle ? `${chosen.name}, ${chosen.subtitle}` : chosen.name;
      hideGotoDropdown();
      closeMobileControls();
      selectPoint(chosen.lat, chosen.lon, { fitBounds: true });
    });
  });
}

el.gotoForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  const query = el.gotoInput.value.trim();
  if (!query) return;

  const direct = parseCoordinatesInput(query);
  if (direct) {
    hideGotoDropdown();
    closeMobileControls();
    selectPoint(direct.lat, direct.lon, { fitBounds: true });
    return;
  }

  el.gotoSubmit.disabled = true;
  el.gotoSubmit.textContent = "…";
  try {
    const res = await fetch(`/api/geocode?q=${encodeURIComponent(query)}`);
    if (!res.ok) throw new Error(`Geocode failed (${res.status})`);
    const data = await res.json();
    const results = data.results || [];
    if (!results.length) {
      showGotoResults([]);
      return;
    }
    const top = results[0];
    closeMobileControls();
    hideGotoDropdown();
    selectPoint(top.lat, top.lon, { fitBounds: true });
  } catch (err) {
    el.gotoDropdown.innerHTML = `<div class="goto-empty">${escapeHtml(err.message)}</div>`;
    el.gotoDropdown.classList.remove("hidden");
  } finally {
    el.gotoSubmit.disabled = false;
    el.gotoSubmit.textContent = "Go";
  }
});

document.addEventListener("click", (e) => {
  if (!el.gotoForm.contains(e.target)) {
    hideGotoDropdown();
  }
});

// Radius buttons — update circle & re-query immediately without re-clicking map
document.getElementById("radius-pills").addEventListener("click", (e) => {
  const btn = e.target.closest(".radius-btn");
  if (!btn) return;
  const r = Number(btn.dataset.radius);
  if (!r || r === state.radiusKm) return;

  state.radiusKm = r;
  el.mobileRadiusTag.textContent = `${r} km`;
  document.querySelectorAll(".radius-btn").forEach((b) => b.classList.remove("active"));
  btn.classList.add("active");

  if (isMobileViewport()) {
    closeMobileControls();
  }

  if (state.lat !== null && state.lon !== null) {
    mapCtrl.setSearchArea(state.lat, state.lon, state.radiusKm, { fitBounds: true });
    fetchAttractions();
  }
});

// Category filter chips
document.getElementById("category-filters").addEventListener("click", (e) => {
  const chip = e.target.closest(".cat-chip");
  if (!chip) return;
  state.activeCategory = chip.dataset.cat;
  document.querySelectorAll(".cat-chip").forEach((c) => c.classList.remove("active"));
  chip.classList.add("active");
  populateSubcategorySelect(state.attractions);
  applyFiltersAndRender();
});

el.subcategoryFilter.addEventListener("change", () => {
  state.activeSubcategory = el.subcategoryFilter.value;
  applyFiltersAndRender();
});

el.sortSelect.addEventListener("change", () => {
  state.sortBy = el.sortSelect.value;
  applyFiltersAndRender();
});

el.btnUnescoOnly.addEventListener("click", () => {
  state.topOnly = !state.topOnly;
  el.btnUnescoOnly.classList.toggle("active", state.topOnly);
  applyFiltersAndRender();
});

// Sidebar collapse / reopen
document.getElementById("btn-toggle-sidebar").addEventListener("click", () => {
  el.sidebar.classList.add("collapsed");
  el.reopenBtn.classList.remove("hidden");
});

el.reopenBtn.addEventListener("click", () => {
  closeMobileControls();
  el.sidebar.classList.remove("collapsed");
  el.reopenBtn.classList.add("hidden");
});

el.btnBackDetail.addEventListener("click", () => {
  closeDetailView({ restoreSidebar: true });
});

el.btnCloseDetail.addEventListener("click", () => {
  closeDetailView({ restoreSidebar: false });
});

// Geolocation "Near Me"
el.btnLocate.addEventListener("click", () => {
  closeMobileControls();
  if (!navigator.geolocation) {
    alert("Geolocation is not supported by your browser.");
    return;
  }
  navigator.geolocation.getCurrentPosition(
    (pos) => {
      selectPoint(pos.coords.latitude, pos.coords.longitude, { fitBounds: true });
    },
    (err) => {
      alert(`Could not determine your location: ${err.message}`);
    },
    { enableHighAccuracy: true, timeout: 8000 }
  );
});

// Biodiversity toggle
el.btnBioToggle.addEventListener("click", () => {
  state.includeBiodiversity = !state.includeBiodiversity;
  el.btnBioToggle.classList.toggle("active", state.includeBiodiversity);
  el.btnBioToggle.setAttribute("aria-checked", String(state.includeBiodiversity));
  if (state.lat !== null && state.lon !== null) {
    fetchAttractions();
  }
});

// Sources modal
el.btnSources.addEventListener("click", () => {
  closeMobileControls();
  renderSourcesStatus(el.sourcesStatusList, state.sources);
  el.sourcesModal.classList.remove("hidden");
});

el.btnCloseSources.addEventListener("click", () => {
  el.sourcesModal.classList.add("hidden");
});

el.sourcesModal.addEventListener("click", (e) => {
  if (e.target === el.sourcesModal) {
    el.sourcesModal.classList.add("hidden");
  }
});

el.btnSaveOtm.addEventListener("click", () => {
  const val = el.otmKeyInput.value.trim();
  if (val) {
    localStorage.setItem("otm_api_key", val);
  } else {
    localStorage.removeItem("otm_api_key");
  }
  el.sourcesModal.classList.add("hidden");
  if (state.lat !== null && state.lon !== null) {
    fetchAttractions();
  }
});
