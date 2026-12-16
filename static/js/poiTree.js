/** Unified hierarchical POI Type tree definition, state helpers, and renderer. */

import { t, translateSubcategory } from "./i18n.js?v=21";

export const POI_TREE = [
  {
    id: "nature",
    labelKey: "catNature",
    colorVar: "var(--nature)",
    defaultChecked: true,
    children: [
      "waterfall",
      "cave",
      "lake",
      "spring",
      "river_feature",
      "geological_formation",
      "cliff_rock",
      "viewpoint",
      "mountain_peak",
      "forest_area",
      "wetland",
      "natural_monument",
      "biodiversity",
    ],
  },
  {
    id: "history",
    labelKey: "catHistory",
    colorVar: "var(--history)",
    defaultChecked: true,
    children: [
      "ruins",
      "castle_fortification",
      "archaeological_site",
      "ancient_settlement",
      "historic_bridge",
      "abandoned_railway",
      "industrial_heritage",
      "historic_monument",
      "battlefield",
      "historic_cemetery",
    ],
  },
  {
    id: "architecture_culture",
    labelKey: "catCulture",
    colorVar: "var(--culture)",
    defaultChecked: true,
    children: [
      "unesco_heritage",
      "church_monastery",
      "historic_building",
      "traditional_village",
      "museum",
      "sculpture_monument",
      "cultural_landscape",
      "unusual_architecture",
    ],
  },
  {
    id: "recreation",
    labelKey: "catRecreation",
    colorVar: "var(--recreation)",
    defaultChecked: true,
    children: [
      "hiking_trail",
      "mountain_hut",
      "cycling_route",
      "climbing_area",
      "picnic_location",
      "nature_trail",
    ],
  },
  {
    id: "extras",
    labelKey: "catExtras",
    colorVar: "var(--utilities)",
    defaultChecked: false,
    isExtraBranch: true,
    children: [
      "shelter_cabin",
      "camp_site",
      "drinking_water",
      "bike_repair",
      "public_toilets",
      "pit_stops",
    ],
  },
];

const EXTRA_SUBCATS = new Set([
  "shelter_cabin",
  "camp_site",
  "drinking_water",
  "bike_repair",
  "public_toilets",
  "pit_stops",
  "biodiversity",
]);

export function getDefaultSightseeingSet() {
  const set = new Set();
  for (const branch of POI_TREE) {
    if (branch.defaultChecked) {
      for (const child of branch.children) {
        if (!EXTRA_SUBCATS.has(child)) {
          set.add(child);
        }
      }
    }
  }
  return set;
}

export function getAllPoiTypesSet() {
  const set = new Set();
  for (const branch of POI_TREE) {
    for (const child of branch.children) {
      set.add(child);
    }
  }
  return set;
}

export function getBackendFlagsFromSelection(selectedSet) {
  return {
    includeShelters: selectedSet.has("shelter_cabin") || selectedSet.has("camp_site"),
    includeWater: selectedSet.has("drinking_water"),
    includeBikeRepair: selectedSet.has("bike_repair"),
    includeToilets: selectedSet.has("public_toilets"),
    includePitStops: selectedSet.has("pit_stops"),
    includeBiodiversity: selectedSet.has("biodiversity"),
    includeTrails:
      selectedSet.has("hiking_trail") ||
      selectedSet.has("cycling_route") ||
      selectedSet.has("nature_trail"),
  };
}

export function getTreeSummaryText(selectedSet, lang) {
  const sights = getDefaultSightseeingSet();
  const all = getAllPoiTypesSet();
  if (selectedSet.size === 0) {
    return t(lang, "poiSummaryNone");
  }
  if (selectedSet.size === all.size) {
    return t(lang, "poiSummaryEverything");
  }
  if (selectedSet.size === sights.size && [...sights].every((k) => selectedSet.has(k))) {
    return t(lang, "poiSummaryAll");
  }
  return t(lang, "poiSummarySelected", { n: selectedSet.size });
}

export function renderPoiTree({
  container,
  selectedSet,
  expandedBranches,
  attractions,
  lang,
  onToggleBranch,
  onToggleChild,
  onToggleExpand,
}) {
  const subCounts = new Map();
  for (const a of attractions) {
    subCounts.set(a.subcategory, (subCounts.get(a.subcategory) || 0) + 1);
  }

  container.innerHTML = "";
  const frag = document.createDocumentFragment();

  for (const branch of POI_TREE) {
    const checkedCount = branch.children.filter((c) => selectedSet.has(c)).length;
    const allChecked = checkedCount === branch.children.length;
    const someChecked = checkedCount > 0 && !allChecked;
    const isExpanded = expandedBranches.has(branch.id);
    const branchTotal = branch.children.reduce((acc, c) => acc + (subCounts.get(c) || 0), 0);

    const branchEl = document.createElement("div");
    branchEl.className = `tree-branch${isExpanded ? " expanded" : ""}`;

    const parentRow = document.createElement("div");
    parentRow.className = "tree-parent-row";

    const expandBtn = document.createElement("button");
    expandBtn.type = "button";
    expandBtn.className = "tree-expand-btn";
    expandBtn.setAttribute("aria-expanded", String(isExpanded));
    expandBtn.setAttribute("aria-label", `Expand ${t(lang, branch.labelKey)}`);
    expandBtn.textContent = isExpanded ? "▾" : "▸";
    expandBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      onToggleExpand(branch.id);
    });

    const parentLabel = document.createElement("label");
    parentLabel.className = "tree-check-label";

    const parentCb = document.createElement("input");
    parentCb.type = "checkbox";
    parentCb.className = "tree-checkbox";
    parentCb.checked = allChecked;
    parentCb.indeterminate = someChecked;
    parentCb.addEventListener("change", () => {
      onToggleBranch(branch, parentCb.checked);
    });

    const swatch = document.createElement("span");
    swatch.className = "tree-swatch";
    swatch.style.background = branch.colorVar;

    const titleSpan = document.createElement("span");
    titleSpan.className = "tree-branch-title";
    titleSpan.textContent = t(lang, branch.labelKey);

    const countSpan = document.createElement("span");
    countSpan.className = "tree-count";
    countSpan.textContent = String(branchTotal);

    parentLabel.append(parentCb, swatch, titleSpan);
    if (branch.isExtraBranch) {
      const tag = document.createElement("span");
      tag.className = "tree-extra-tag";
      tag.textContent = t(lang, "liveBadge");
      parentLabel.appendChild(tag);
    }
    parentLabel.appendChild(countSpan);

    parentRow.append(expandBtn, parentLabel);
    branchEl.appendChild(parentRow);

    if (isExpanded) {
      const childrenWrap = document.createElement("div");
      childrenWrap.className = "tree-children";

      for (const childKey of branch.children) {
        const childLabel = document.createElement("label");
        childLabel.className = "tree-item";

        const cb = document.createElement("input");
        cb.type = "checkbox";
        cb.className = "tree-checkbox";
        cb.checked = selectedSet.has(childKey);
        cb.addEventListener("change", () => {
          onToggleChild(childKey, cb.checked);
        });

        const text = document.createElement("span");
        text.className = "tree-item-label";
        text.textContent = translateSubcategory(lang, childKey, childKey);

        const cnt = document.createElement("span");
        cnt.className = "tree-count";
        cnt.textContent = String(subCounts.get(childKey) || 0);

        childLabel.append(cb, text);
        if (childKey === "biodiversity") {
          const tag = document.createElement("span");
          tag.className = "tree-extra-tag";
          tag.textContent = t(lang, "liveBadge");
          childLabel.appendChild(tag);
        }
        childLabel.appendChild(cnt);
        childrenWrap.appendChild(childLabel);
      }

      branchEl.appendChild(childrenWrap);
    }

    frag.appendChild(branchEl);
  }

  container.appendChild(frag);
}
