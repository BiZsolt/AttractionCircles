/** Main application state, API calls, GPX corridor scanning, unified POI tree, i18n, and event wiring. */

import {
  distanceToPolylineKm,
  parseGpxText,
  sampleCirclesAlongSection,
  splitTrackIntoSections,
} from "./gpx.js?v=20";
import {
  RADIUS_PRESETS,
  countryCodeToLang,
  detectInitialLanguage,
  formatDistance,
  t,
} from "./i18n.js?v=20";
import { createMapController, escapeHtml } from "./map.js?v=20";
import {
  getAllPoiTypesSet,
  getBackendFlagsFromSelection,
  getDefaultSightseeingSet,
  getTreeSummaryText,
  renderPoiTree,
} from "./poiTree.js?v=20";
import { renderDetailPanel, renderResultsList, renderSourcesStatus } from "./ui.js?v=20";

function loadInitialPoiSelection() {
  try {
    const raw = localStorage.getItem("ac_poi_types");
    if (raw) {
      const parsed = JSON.parse(raw);
      if (Array.isArray(parsed)) {
        const all = getAllPoiTypesSet();
        return new Set(parsed.filter((k) => all.has(k)));
      }
    }
  } catch {
    // fall back to default sightseeing set
  }
  return getDefaultSightseeingSet();
}

const state = {
  lat: null,
  lon: null,
  radiusIdx: 2,
  radiusKm: 10,
  units: localStorage.getItem("ac_units") === "imperial" ? "imperial" : "metric",
  lang: detectInitialLanguage(),
  selectedPoiTypes: loadInitialPoiSelection(),
  expandedBranches: new Set(["extras"]),
  backendFlags: {
    includeShelters: false,
    includeWater: false,
    includeBikeRepair: false,
    includeBiodiversity: false,
    includeTrails: true,
  },
  sortBy: "score",
  topOnly: false,
  attractions: [],
  sources: [],
  selectedId: null,
  activeTrailOsmId: null,
  abortCtrl: null,
  refetchTimer: null,
  // GPX Route mode state
  gpxTrack: null,
  gpxSections: [],
  activeSectionIdx: 0,
  gpxCancelled: false,
};

state.radiusKm = RADIUS_PRESETS[state.units][state.radiusIdx].km;
state.backendFlags = getBackendFlagsFromSelection(state.selectedPoiTypes);

const el = {
  hudCollapsible: document.getElementById("hud-collapsible"),
  btnMobileControls: document.getElementById("btn-mobile-controls"),
  mobileRadiusTag: document.getElementById("mobile-radius-tag"),
  gotoForm: document.getElementById("goto-form"),
  gotoInput: document.getElementById("goto-input"),
  gotoSubmit: document.getElementById("goto-submit"),
  gotoDropdown: document.getElementById("goto-dropdown"),
  btnLocate: document.getElementById("btn-locate"),
  btnGpxRoute: document.getElementById("btn-gpx-route"),
  gpxFileInput: document.getElementById("gpx-file-input"),
  btnSettings: document.getElementById("btn-settings"),
  settingsPanel: document.getElementById("settings-panel"),
  btnCloseSettings: document.getElementById("btn-close-settings"),
  unitMetric: document.getElementById("unit-metric"),
  unitImperial: document.getElementById("unit-imperial"),
  langSelect: document.getElementById("lang-select"),
  btnSources: document.getElementById("btn-sources"),
  btnKofiTop: document.getElementById("btn-kofi-top"),
  sidebar: document.getElementById("sidebar"),
  btnExpandSidebar: document.getElementById("btn-expand-sidebar"),
  reopenBtn: document.getElementById("btn-reopen-sidebar"),
  reopenCount: document.getElementById("reopen-count"),
  gpxSectionsBar: document.getElementById("gpx-sections-bar"),
  gpxRouteName: document.getElementById("gpx-route-name"),
  gpxSectionPills: document.getElementById("gpx-section-pills"),
  btnClearGpx: document.getElementById("btn-clear-gpx"),
  poiTreeWrap: document.getElementById("poi-tree-wrap"),
  btnPoiTree: document.getElementById("btn-poi-tree"),
  poiTreeSummary: document.getElementById("poi-tree-summary"),
  poiTreeDropdown: document.getElementById("poi-tree-dropdown"),
  poiTreeList: document.getElementById("poi-tree-list"),
  btnTreeSights: document.getElementById("btn-tree-sights"),
  btnTreeAll: document.getElementById("btn-tree-all"),
  btnTreeClear: document.getElementById("btn-tree-clear"),
  loadingBar: document.getElementById("loading-bar"),
  loadingText: document.getElementById("loading-text"),
  btnCancelScan: document.getElementById("btn-cancel-scan"),
  resultsMeta: document.getElementById("results-meta"),
  resultsList: document.getElementById("results-list"),
  sortSelect: document.getElementById("sort-select"),
  btnUnescoOnly: document.getElementById("btn-unesco-only"),
  detailPanel: document.getElementById("detail-panel"),
  detailContent: document.getElementById("detail-content"),
  btnBackDetail: document.getElementById("btn-back-detail"),
  btnCloseDetail: document.getElementById("btn-close-detail"),
  sourcesModal: document.getElementById("sources-modal"),
  btnCloseSources: document.getElementById("btn-close-sources"),
  sourcesStatusList: document.getElementById("sources-status-list"),
  otmKeyInput: document.getElementById("otm-key-input"),
  btnSaveOtm: document.getElementById("btn-save-otm"),
  btnAddOsm: document.getElementById("btn-add-osm"),
  osmAddModal: document.getElementById("osm-add-modal"),
  btnCloseOsmModal: document.getElementById("btn-close-osm-modal"),
  osmModalCoords: document.getElementById("osm-modal-coords"),
  osmEditorLink: document.getElementById("osm-editor-link"),
};

const mapCtrl = createMapController("map", (lat, lon, opts) => {
  closeMobileControls();
  closeSettingsPanel();
  closePoiTree();
  clearGpxState({ keepResults: false });
  selectPoint(lat, lon, opts);
});

el.otmKeyInput.value = localStorage.getItem("otm_api_key") || "";

function isMobileViewport() {
  return window.matchMedia("(max-width: 820px)").matches;
}

function closeMobileControls() {
  el.hudCollapsible.classList.remove("open");
  el.btnMobileControls.classList.remove("active");
  el.btnMobileControls.setAttribute("aria-expanded", "false");
}

function closeSettingsPanel() {
  el.settingsPanel.classList.add("hidden");
  el.btnSettings.classList.remove("active");
  el.btnSettings.setAttribute("aria-expanded", "false");
}

function closePoiTree() {
  el.poiTreeDropdown.classList.add("hidden");
  el.btnPoiTree.classList.remove("open");
  el.btnPoiTree.setAttribute("aria-expanded", "false");
}

function syncSettingsUI() {
  el.unitMetric.classList.toggle("active", state.units === "metric");
  el.unitImperial.classList.toggle("active", state.units === "imperial");
  el.langSelect.value = state.lang;

  const presets = RADIUS_PRESETS[state.units];
  state.radiusKm = presets[state.radiusIdx].km;
  document.querySelectorAll(".radius-btn").forEach((btn) => {
    const idx = Number(btn.dataset.idx);
    btn.textContent = presets[idx].label;
    btn.classList.toggle("active", idx === state.radiusIdx);
  });
  el.mobileRadiusTag.textContent = presets[state.radiusIdx].label;
}

function refreshPoiTreeUI() {
  el.poiTreeSummary.textContent = getTreeSummaryText(state.selectedPoiTypes, state.lang);
  renderPoiTree({
    container: el.poiTreeList,
    selectedSet: state.selectedPoiTypes,
    expandedBranches: state.expandedBranches,
    attractions: state.attractions,
    lang: state.lang,
    onToggleBranch: (branch, checked) => {
      for (const child of branch.children) {
        if (checked) state.selectedPoiTypes.add(child);
        else state.selectedPoiTypes.delete(child);
      }
      handlePoiSelectionChanged();
    },
    onToggleChild: (childKey, checked) => {
      if (checked) state.selectedPoiTypes.add(childKey);
      else state.selectedPoiTypes.delete(childKey);
      handlePoiSelectionChanged();
    },
    onToggleExpand: (branchId) => {
      if (state.expandedBranches.has(branchId)) {
        state.expandedBranches.delete(branchId);
      } else {
        state.expandedBranches.add(branchId);
      }
      refreshPoiTreeUI();
    },
  });
}

function handlePoiSelectionChanged() {
  localStorage.setItem("ac_poi_types", JSON.stringify([...state.selectedPoiTypes]));
  const nextFlags = getBackendFlagsFromSelection(state.selectedPoiTypes);
  const needsRefetch =
    nextFlags.includeShelters !== state.backendFlags.includeShelters ||
    nextFlags.includeWater !== state.backendFlags.includeWater ||
    nextFlags.includeBikeRepair !== state.backendFlags.includeBikeRepair ||
    nextFlags.includeBiodiversity !== state.backendFlags.includeBiodiversity ||
    nextFlags.includeTrails !== state.backendFlags.includeTrails;

  state.backendFlags = nextFlags;
  refreshPoiTreeUI();
  applyFiltersAndRender();

  if (needsRefetch && (state.gpxTrack || (state.lat !== null && state.lon !== null))) {
    clearTimeout(state.refetchTimer);
    state.refetchTimer = setTimeout(() => {
      refreshActiveQuery();
    }, 180);
  }
}

function applyTranslations() {
  document.documentElement.lang = state.lang;
  document.getElementById("brand-sub").textContent = t(state.lang, "brandSub");
  el.gotoInput.placeholder = t(state.lang, "gotoPlaceholder");
  el.gotoSubmit.textContent = t(state.lang, "go");
  el.btnKofiTop.title = t(state.lang, "buyCoffeeFull");
  el.btnUnescoOnly.title = t(state.lang, "topToggleTitle");
  el.otmKeyInput.placeholder = t(state.lang, "otmPlaceholder");

  document.querySelectorAll("[data-i18n]").forEach((node) => {
    const key = node.getAttribute("data-i18n");
    if (key) node.textContent = t(state.lang, key);
  });

  syncSettingsUI();
  refreshPoiTreeUI();
  if (state.gpxSections.length) {
    renderGpxSectionPills();
  }
  applyFiltersAndRender();
  if (state.selectedId) {
    const sel = state.attractions.find((a) => a.id === state.selectedId);
    if (sel) {
      renderDetailPanel(el.detailPanel, el.detailContent, sel, {
        lang: state.lang,
        units: state.units,
        isRouteMode: Boolean(state.gpxTrack),
        activeTrailOsmId: state.activeTrailOsmId,
        onToggleTrail: handleToggleTrail,
      });
    }
  }
  updateStatusSummary();
}

function updateStatusSummary(cached = false) {
  const visibleCount = getFilteredAttractions().length;
  if (state.gpxTrack && state.gpxSections.length) {
    const sec = state.gpxSections[state.activeSectionIdx];
    const startTxt = formatDistance(sec.startKm, state.units);
    const endTxt = formatDistance(sec.endKm, state.units);
    el.resultsMeta.textContent = t(state.lang, "placesAlongSection", {
      count: visibleCount,
      idx: state.activeSectionIdx + 1,
      start: startTxt,
      end: endTxt,
    });
    el.reopenCount.textContent = `${visibleCount} ${t(state.lang, "placesLabel")}`;
    return;
  }
  if (state.lat === null) {
    el.resultsMeta.textContent = t(state.lang, "clickToExplore");
    return;
  }
  const radLabel = RADIUS_PRESETS[state.units][state.radiusIdx].label;
  const base = t(state.lang, "placesWithin", {
    count: visibleCount,
    radius: radLabel,
  });
  el.resultsMeta.textContent = cached ? `${base} (${t(state.lang, "cachedTag")})` : base;
  el.reopenCount.textContent = `${visibleCount} ${t(state.lang, "placesLabel")}`;
}

function buildDiscoverParams(lat, lon, radiusKm) {
  return new URLSearchParams({
    lat: lat.toFixed(6),
    lon: lon.toFixed(6),
    radius_km: String(radiusKm),
    include_biodiversity: String(state.backendFlags.includeBiodiversity),
    include_shelters: String(state.backendFlags.includeShelters),
    include_water: String(state.backendFlags.includeWater),
    include_bike_repair: String(state.backendFlags.includeBikeRepair),
    include_trails: String(state.backendFlags.includeTrails),
    include_toilets: String(state.backendFlags.includeToilets),
    include_pit_stops: String(state.backendFlags.includePitStops),
  });
}

function getDiscoverHeaders() {
  const headers = {};
  const otmKey = (localStorage.getItem("otm_api_key") || "").trim();
  if (otmKey) headers["X-OpenTripMap-Key"] = otmKey;
  return headers;
}

function getActiveScanSourcesLabel() {
  const names = ["OpenStreetMap", "Refuges.info", "Wikidata", "Wikipedia", "UNESCO"];
  if (state.backendFlags.includeBiodiversity) names.push("iNaturalist");
  if ((localStorage.getItem("otm_api_key") || "").trim()) names.push("OpenTripMap");
  return names.join(", ");
}

function selectPoint(lat, lon, { pan = true, fitBounds = false } = {}) {
  state.lat = lat;
  state.lon = lon;
  state.selectedId = null;
  state.activeTrailOsmId = null;
  mapCtrl.clearTrailOverlay();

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
  const ctrl = new AbortController();
  state.abortCtrl = ctrl;

  el.loadingText.textContent = t(state.lang, "scanningSources", {
    sources: getActiveScanSourcesLabel(),
  });
  el.btnCancelScan.classList.add("hidden");
  el.loadingBar.classList.remove("hidden");
  el.sidebar.scrollTop = 0;

  try {
    const params = buildDiscoverParams(state.lat, state.lon, state.radiusKm);
    const res = await fetch(`/api/discover?${params}`, {
      signal: ctrl.signal,
      headers: getDiscoverHeaders(),
    });
    if (!res.ok) throw new Error(`API error (${res.status})`);
    const data = await res.json();
    if (state.abortCtrl !== ctrl) return;

    state.attractions = data.attractions || [];
    state.sources = data.sources || [];
    refreshPoiTreeUI();
    applyFiltersAndRender();
    renderSourcesStatus(el.sourcesStatusList, state.sources);
    updateStatusSummary(Boolean(data.cached));
  } catch (err) {
    if (err.name === "AbortError" || state.abortCtrl !== ctrl) return;
    el.resultsMeta.textContent = `Error: ${err.message}`;
  } finally {
    if (state.abortCtrl === ctrl) {
      el.loadingBar.classList.add("hidden");
    }
  }
}

function refreshActiveQuery() {
  if (state.gpxTrack) {
    selectGpxSection(state.activeSectionIdx, { fitAll: false });
  } else if (state.lat !== null && state.lon !== null) {
    fetchAttractions();
  }
}

// --- GPX Route Corridor Mode ---

function clearGpxState({ keepResults = false } = {}) {
  state.gpxCancelled = true;
  if (state.abortCtrl) state.abortCtrl.abort();
  state.gpxTrack = null;
  state.gpxSections = [];
  state.activeSectionIdx = 0;
  el.gpxSectionsBar.classList.add("hidden");
  el.btnGpxRoute.classList.remove("active");
  mapCtrl.clearGpxLayers();
  if (!keepResults) {
    state.attractions = [];
    refreshPoiTreeUI();
    applyFiltersAndRender();
  }
}

function getSectionKmForRadius() {
  return state.radiusKm < 3 ? 20 : 100;
}

function renderGpxSectionPills() {
  el.gpxSectionPills.innerHTML = state.gpxSections
    .map((sec, idx) => {
      const startTxt = formatDistance(sec.startKm, state.units);
      const endTxt = formatDistance(sec.endKm, state.units);
      return `<button type="button" class="gpx-sec-btn${idx === state.activeSectionIdx ? " active" : ""}" data-sec="${idx}">#${idx + 1}: ${startTxt}–${endTxt}</button>`;
    })
    .join("");
}

function activateGpxTrack(fitAll = false) {
  if (!state.gpxTrack) return;
  const secKm = getSectionKmForRadius();
  state.gpxSections = splitTrackIntoSections(state.gpxTrack.points, secKm);
  if (state.activeSectionIdx >= state.gpxSections.length) {
    state.activeSectionIdx = 0;
  }
  const totalKm = state.gpxSections.length
    ? state.gpxSections[state.gpxSections.length - 1].endKm
    : 0;
  el.gpxRouteName.textContent = `${state.gpxTrack.name} (${formatDistance(totalKm, state.units)})`;
  el.gpxSectionsBar.classList.remove("hidden");
  el.btnGpxRoute.classList.add("active");
  el.sidebar.classList.remove("collapsed");
  el.reopenBtn.classList.add("hidden");
  renderGpxSectionPills();
  selectGpxSection(state.activeSectionIdx, { fitAll });
}

async function selectGpxSection(idx, { fitAll = false } = {}) {
  if (!state.gpxSections.length) return;
  state.activeSectionIdx = idx;
  state.selectedId = null;
  state.activeTrailOsmId = null;
  mapCtrl.clearTrailOverlay();
  renderDetailPanel(el.detailPanel, el.detailContent, null);
  renderGpxSectionPills();

  mapCtrl.renderGpxSections(
    state.gpxSections,
    idx,
    (clickedIdx) => selectGpxSection(clickedIdx),
    { lang: state.lang, units: state.units, fitAll }
  );

  const section = state.gpxSections[idx];
  const circles = sampleCirclesAlongSection(section.points, state.radiusKm);
  if (state.abortCtrl) state.abortCtrl.abort();
  const ctrl = new AbortController();
  state.abortCtrl = ctrl;
  state.gpxCancelled = false;

  el.btnCancelScan.classList.remove("hidden");
  el.loadingBar.classList.remove("hidden");
  el.sidebar.scrollTop = 0;

  const mergedById = new Map();
  const sourcesMap = new Map();
  let completed = 0;

  const queue = [...circles];
  const worker = async () => {
    while (queue.length && !state.gpxCancelled) {
      const center = queue.shift();
      el.loadingText.textContent = t(state.lang, "scanningSegmentSources", {
        i: Math.min(circles.length, completed + 1),
        n: circles.length,
        sources: getActiveScanSourcesLabel(),
      });
      const params = buildDiscoverParams(center.lat, center.lon, state.radiusKm);
      const res = await fetch(`/api/discover?${params}`, {
        signal: ctrl.signal,
        headers: getDiscoverHeaders(),
      });
      completed += 1;
      if (!res.ok) continue;
      const data = await res.json();
      for (const s of data.sources || []) {
        const prev = sourcesMap.get(s.name);
        sourcesMap.set(s.name, {
          ...s,
          count: (prev ? prev.count : 0) + (s.count || 0),
        });
      }
      for (const attr of data.attractions || []) {
        const offRoute = distanceToPolylineKm(attr.lat, attr.lon, section.points);
        if (offRoute <= state.radiusKm + 0.35) {
          const roundedOff = Math.round(offRoute * 100) / 100;
          const prevAttr = mergedById.get(attr.id);
          if (!prevAttr || roundedOff < prevAttr.distance_km) {
            mergedById.set(attr.id, { ...attr, distance_km: roundedOff });
          }
        }
      }
    }
  };

  try {
    await Promise.all([worker(), worker()]);
    const allAttractions = [...mergedById.values()].sort(
      (a, b) => b.score - a.score || a.distance_km - b.distance_km
    );
    state.attractions = allAttractions.slice(0, 220);
    state.sources = [...sourcesMap.values()];
    refreshPoiTreeUI();
    applyFiltersAndRender();
    renderSourcesStatus(el.sourcesStatusList, state.sources);
    updateStatusSummary(false);
  } catch (err) {
    if (err.name !== "AbortError" && state.abortCtrl === ctrl) {
      el.resultsMeta.textContent = `Error: ${err.message}`;
    }
  } finally {
    if (state.abortCtrl === ctrl) {
      el.loadingBar.classList.add("hidden");
      el.btnCancelScan.classList.add("hidden");
    }
  }
}

// --- Filtering & Rendering ---

function getFilteredAttractions() {
  let list = state.attractions.filter((a) => {
    if (!state.selectedPoiTypes.has(a.subcategory)) {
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
  renderResultsList(el.resultsList, filtered, state.selectedId, handleSelectAttraction, {
    lang: state.lang,
    units: state.units,
  });
  mapCtrl.renderAttractions(filtered, handleSelectAttraction, {
    lang: state.lang,
    units: state.units,
  });
  updateStatusSummary(false);
}

async function handleToggleTrail(osmId, btnEl, statusEl) {
  if (state.activeTrailOsmId === osmId) {
    state.activeTrailOsmId = null;
    mapCtrl.clearTrailOverlay();
    btnEl.textContent = t(state.lang, "trailDownloadBtn");
    btnEl.classList.remove("active");
    if (statusEl) statusEl.textContent = t(state.lang, "trailDownloadWarn");
    return;
  }

  btnEl.disabled = true;
  if (statusEl) statusEl.textContent = t(state.lang, "trailLoading");
  try {
    const res = await fetch(`/api/osm/trail-geometry?osm_id=${encodeURIComponent(osmId)}`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    if (!data.lines || !data.lines.length) {
      if (statusEl) statusEl.textContent = t(state.lang, "trailUnavailable");
      return;
    }
    state.activeTrailOsmId = osmId;
    mapCtrl.renderTrailOverlay(data.lines);
    btnEl.textContent = t(state.lang, "trailHideBtn");
    btnEl.classList.add("active");
    if (statusEl) {
      statusEl.textContent = t(state.lang, "trailLoaded", { pts: data.point_count || 0 });
    }
  } catch (err) {
    if (statusEl) statusEl.textContent = `${t(state.lang, "trailUnavailable")} (${err.message})`;
  } finally {
    btnEl.disabled = false;
  }
}

function handleSelectAttraction(attr) {
  state.selectedId = attr.id;
  closeMobileControls();
  closeSettingsPanel();
  closePoiTree();
  mapCtrl.highlightAttraction(attr);
  renderDetailPanel(el.detailPanel, el.detailContent, attr, {
    lang: state.lang,
    units: state.units,
    isRouteMode: Boolean(state.gpxTrack),
    activeTrailOsmId: state.activeTrailOsmId,
    onToggleTrail: handleToggleTrail,
  });
  applyFiltersAndRender();
}

function closeDetailView({ restoreSidebar = false } = {}) {
  state.selectedId = null;
  mapCtrl.highlightAttraction(null);
  renderDetailPanel(el.detailPanel, el.detailContent, null);
  if (restoreSidebar && (state.lat !== null || state.gpxTrack)) {
    el.sidebar.classList.remove("collapsed");
    el.reopenBtn.classList.add("hidden");
  }
  applyFiltersAndRender();
}

// --- Event Listeners ---

el.btnMobileControls.addEventListener("click", () => {
  closeSettingsPanel();
  closePoiTree();
  const isOpen = el.hudCollapsible.classList.toggle("open");
  el.btnMobileControls.classList.toggle("active", isOpen);
  el.btnMobileControls.setAttribute("aria-expanded", String(isOpen));
});

el.btnSettings.addEventListener("click", (e) => {
  e.stopPropagation();
  closePoiTree();
  const willOpen = el.settingsPanel.classList.contains("hidden");
  if (willOpen) {
    el.settingsPanel.classList.remove("hidden");
    el.btnSettings.classList.add("active");
    el.btnSettings.setAttribute("aria-expanded", "true");
    closeMobileControls();
  } else {
    closeSettingsPanel();
  }
});

el.btnCloseSettings.addEventListener("click", closeSettingsPanel);

el.btnPoiTree.addEventListener("click", (e) => {
  e.stopPropagation();
  const willOpen = el.poiTreeDropdown.classList.contains("hidden");
  if (willOpen) {
    refreshPoiTreeUI();
    el.poiTreeDropdown.classList.remove("hidden");
    el.btnPoiTree.classList.add("open");
    el.btnPoiTree.setAttribute("aria-expanded", "true");
  } else {
    closePoiTree();
  }
});

el.btnTreeSights.addEventListener("click", () => {
  state.selectedPoiTypes = getDefaultSightseeingSet();
  handlePoiSelectionChanged();
});

el.btnTreeAll.addEventListener("click", () => {
  state.selectedPoiTypes = getAllPoiTypesSet();
  handlePoiSelectionChanged();
});

el.btnTreeClear.addEventListener("click", () => {
  state.selectedPoiTypes = new Set();
  handlePoiSelectionChanged();
});

document.addEventListener("click", (e) => {
  if (!el.gotoForm.contains(e.target)) {
    hideGotoDropdown();
  }
  if (
    !el.settingsPanel.classList.contains("hidden") &&
    !el.settingsPanel.contains(e.target) &&
    !el.btnSettings.contains(e.target)
  ) {
    closeSettingsPanel();
  }
  if (
    !el.poiTreeDropdown.classList.contains("hidden") &&
    !el.poiTreeWrap.contains(e.target)
  ) {
    closePoiTree();
  }
});

// Place or Coordinates search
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

el.gotoForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  const query = el.gotoInput.value.trim();
  if (!query) return;

  const direct = parseCoordinatesInput(query);
  if (direct) {
    hideGotoDropdown();
    closeMobileControls();
    closeSettingsPanel();
    closePoiTree();
    clearGpxState({ keepResults: false });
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
      el.gotoDropdown.innerHTML = `<div class="goto-empty">${escapeHtml(t(state.lang, "noPlaceFound"))}</div>`;
      el.gotoDropdown.classList.remove("hidden");
      return;
    }
    const top = results[0];
    closeMobileControls();
    closeSettingsPanel();
    closePoiTree();
    hideGotoDropdown();
    clearGpxState({ keepResults: false });
    selectPoint(top.lat, top.lon, { fitBounds: true });
  } catch (err) {
    el.gotoDropdown.innerHTML = `<div class="goto-empty">${escapeHtml(err.message)}</div>`;
    el.gotoDropdown.classList.remove("hidden");
  } finally {
    el.gotoSubmit.disabled = false;
    el.gotoSubmit.textContent = t(state.lang, "go");
  }
});

// Radius buttons
document.getElementById("radius-pills").addEventListener("click", (e) => {
  const btn = e.target.closest(".radius-btn");
  if (!btn) return;
  const idx = Number(btn.dataset.idx);
  if (idx === state.radiusIdx) return;

  state.radiusIdx = idx;
  syncSettingsUI();
  if (isMobileViewport()) closeMobileControls();

  if (state.gpxTrack) {
    activateGpxTrack(false);
  } else if (state.lat !== null && state.lon !== null) {
    mapCtrl.setSearchArea(state.lat, state.lon, state.radiusKm, { fitBounds: true });
    fetchAttractions();
  }
});

// GPX Route file picker & sections
el.btnGpxRoute.addEventListener("click", () => {
  closeMobileControls();
  closeSettingsPanel();
  el.gpxFileInput.click();
});

el.gpxFileInput.addEventListener("change", async () => {
  const file = el.gpxFileInput.files && el.gpxFileInput.files[0];
  el.gpxFileInput.value = "";
  if (!file) return;

  const text = await file.text();
  const parsed = parseGpxText(text);
  if (!parsed.points || parsed.points.length < 2) {
    alert(t(state.lang, "invalidGpx"));
    return;
  }

  state.lat = null;
  state.lon = null;
  state.gpxTrack = {
    name: parsed.name || file.name.replace(/\.gpx$/i, ""),
    points: parsed.points,
  };
  state.activeSectionIdx = 0;
  activateGpxTrack(true);
});

el.gpxSectionPills.addEventListener("click", (e) => {
  const btn = e.target.closest(".gpx-sec-btn");
  if (!btn) return;
  const idx = Number(btn.dataset.sec);
  if (Number.isFinite(idx)) {
    selectGpxSection(idx, { fitAll: false });
  }
});

el.btnClearGpx.addEventListener("click", () => {
  clearGpxState({ keepResults: false });
  updateStatusSummary();
});

el.btnCancelScan.addEventListener("click", () => {
  state.gpxCancelled = true;
  if (state.abortCtrl) state.abortCtrl.abort();
});

// Units switcher
function setUnitSystem(unit) {
  if (unit === state.units) return;
  state.units = unit;
  localStorage.setItem("ac_units", unit);
  syncSettingsUI();
  if (state.gpxSections.length) renderGpxSectionPills();
  applyFiltersAndRender();
  if (state.selectedId) {
    const sel = state.attractions.find((a) => a.id === state.selectedId);
    if (sel) {
      renderDetailPanel(el.detailPanel, el.detailContent, sel, {
        lang: state.lang,
        units: state.units,
        isRouteMode: Boolean(state.gpxTrack),
        activeTrailOsmId: state.activeTrailOsmId,
        onToggleTrail: handleToggleTrail,
      });
    }
  }
  updateStatusSummary();
  if (state.gpxTrack) {
    selectGpxSection(state.activeSectionIdx, { fitAll: false });
  } else if (state.lat !== null && state.lon !== null) {
    mapCtrl.setSearchArea(state.lat, state.lon, state.radiusKm, { fitBounds: true });
    fetchAttractions();
  }
}

el.unitMetric.addEventListener("click", () => setUnitSystem("metric"));
el.unitImperial.addEventListener("click", () => setUnitSystem("imperial"));

// Language switcher
el.langSelect.addEventListener("change", () => {
  state.lang = el.langSelect.value;
  localStorage.setItem("ac_lang", state.lang);
  localStorage.setItem("ac_lang_manual", "1");
  applyTranslations();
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

if (el.btnExpandSidebar) {
  el.btnExpandSidebar.addEventListener("click", () => {
    const expanded = el.sidebar.classList.toggle("expanded");
    el.btnExpandSidebar.setAttribute("aria-expanded", String(expanded));
  });
}

document.getElementById("btn-toggle-sidebar").addEventListener("click", () => {
  closePoiTree();
  el.sidebar.classList.remove("expanded");
  if (el.btnExpandSidebar) el.btnExpandSidebar.setAttribute("aria-expanded", "false");
  el.sidebar.classList.add("collapsed");
  el.reopenBtn.classList.remove("hidden");
});

el.reopenBtn.addEventListener("click", () => {
  closeMobileControls();
  closeSettingsPanel();
  el.sidebar.classList.remove("collapsed");
  el.reopenBtn.classList.add("hidden");
});

el.btnBackDetail.addEventListener("click", () => closeDetailView({ restoreSidebar: true }));
el.btnCloseDetail.addEventListener("click", () => closeDetailView({ restoreSidebar: false }));

// Geolocation "Near Me"
el.btnLocate.addEventListener("click", () => {
  closeMobileControls();
  closeSettingsPanel();
  closePoiTree();
  if (!navigator.geolocation) {
    alert("Geolocation is not supported by your browser.");
    return;
  }
  navigator.geolocation.getCurrentPosition(
    async (pos) => {
      const { latitude, longitude } = pos.coords;
      clearGpxState({ keepResults: false });
      if (!localStorage.getItem("ac_lang_manual")) {
        try {
          const r = await fetch(
            `/api/reverse-country?lat=${latitude.toFixed(4)}&lon=${longitude.toFixed(4)}`
          );
          if (r.ok) {
            const data = await r.json();
            const detected = countryCodeToLang(data.country_code);
            if (detected !== state.lang) {
              state.lang = detected;
              localStorage.setItem("ac_lang", detected);
              applyTranslations();
            }
          }
        } catch {
          // ignore reverse lookup failures
        }
      }
      selectPoint(latitude, longitude, { fitBounds: true });
    },
    (err) => {
      alert(`Could not determine your location: ${err.message}`);
    },
    { enableHighAccuracy: true, timeout: 8000 }
  );
});

// Sources modal
el.btnSources.addEventListener("click", () => {
  closeSettingsPanel();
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
  if (val) localStorage.setItem("otm_api_key", val);
  else localStorage.removeItem("otm_api_key");
  el.sourcesModal.classList.add("hidden");
  refreshActiveQuery();
});

// Add missing place on OpenStreetMap modal
el.btnAddOsm.addEventListener("click", () => {
  closeSettingsPanel();
  closeMobileControls();
  const center =
    state.lat !== null && state.lon !== null
      ? { lat: state.lat, lon: state.lon }
      : mapCtrl.map.getCenter();
  const latStr = Number(center.lat).toFixed(5);
  const lonStr = Number(center.lng !== undefined ? center.lng : center.lon).toFixed(5);
  el.osmModalCoords.textContent = `Target coordinates: ${latStr}, ${lonStr}`;
  el.osmEditorLink.href = `https://www.openstreetmap.org/edit?lat=${latStr}&lon=${lonStr}#map=17/${latStr}/${lonStr}`;
  el.osmAddModal.classList.remove("hidden");
});

el.btnCloseOsmModal.addEventListener("click", () => {
  el.osmAddModal.classList.add("hidden");
});

el.osmAddModal.addEventListener("click", (e) => {
  if (e.target === el.osmAddModal) {
    el.osmAddModal.classList.add("hidden");
  }
});

// Initialize localized UI on startup
applyTranslations();
