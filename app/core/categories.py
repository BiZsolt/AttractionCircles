"""Attraction category taxonomy, tag/QID classifiers, and anti-noise filtering."""

from __future__ import annotations

from app.models import MainCategory

SUBCATEGORY_META: dict[str, tuple[MainCategory, str]] = {
    # Nature
    "waterfall": (MainCategory.NATURE, "Waterfall"),
    "cave": (MainCategory.NATURE, "Cave"),
    "lake": (MainCategory.NATURE, "Lake"),
    "spring": (MainCategory.NATURE, "Spring"),
    "river_feature": (MainCategory.NATURE, "River & Gorge"),
    "geological_formation": (MainCategory.NATURE, "Geological Formation"),
    "cliff_rock": (MainCategory.NATURE, "Cliff & Rock Formation"),
    "viewpoint": (MainCategory.NATURE, "Viewpoint"),
    "mountain_peak": (MainCategory.NATURE, "Mountain & Peak"),
    "forest_area": (MainCategory.NATURE, "Forest & Natural Area"),
    "wetland": (MainCategory.NATURE, "Wetland"),
    "natural_monument": (MainCategory.NATURE, "Natural Monument"),
    "biodiversity": (MainCategory.NATURE, "Biodiversity Location"),
    # History & Archaeology
    "ruins": (MainCategory.HISTORY, "Ruins"),
    "castle_fortification": (MainCategory.HISTORY, "Castle & Fortification"),
    "archaeological_site": (MainCategory.HISTORY, "Archaeological Site"),
    "ancient_settlement": (MainCategory.HISTORY, "Ancient Settlement"),
    "historic_bridge": (MainCategory.HISTORY, "Historic Bridge"),
    "abandoned_railway": (MainCategory.HISTORY, "Abandoned Railway"),
    "industrial_heritage": (MainCategory.HISTORY, "Industrial Heritage"),
    "historic_monument": (MainCategory.HISTORY, "Historic Monument"),
    "battlefield": (MainCategory.HISTORY, "Battlefield Site"),
    "historic_cemetery": (MainCategory.HISTORY, "Historic Cemetery"),
    # Architecture & Culture
    "church_monastery": (MainCategory.ARCHITECTURE_CULTURE, "Church & Monastery"),
    "historic_building": (MainCategory.ARCHITECTURE_CULTURE, "Historic Building"),
    "traditional_village": (MainCategory.ARCHITECTURE_CULTURE, "Traditional Village"),
    "museum": (MainCategory.ARCHITECTURE_CULTURE, "Museum & Gallery"),
    "sculpture_monument": (MainCategory.ARCHITECTURE_CULTURE, "Sculpture & Monument"),
    "unesco_heritage": (MainCategory.ARCHITECTURE_CULTURE, "UNESCO World Heritage"),
    "cultural_landscape": (MainCategory.ARCHITECTURE_CULTURE, "Cultural Landscape"),
    "unusual_architecture": (MainCategory.ARCHITECTURE_CULTURE, "Notable Architecture"),
    # Outdoor Recreation
    "hiking_trail": (MainCategory.RECREATION, "Scenic Hiking Trail"),
    "mountain_hut": (MainCategory.RECREATION, "Mountain Hut"),
    "cycling_route": (MainCategory.RECREATION, "Cycling Route"),
    "climbing_area": (MainCategory.RECREATION, "Climbing Area"),
    "picnic_location": (MainCategory.RECREATION, "Scenic Picnic Spot"),
    "nature_trail": (MainCategory.RECREATION, "Nature Trail"),
    # Traveler Utilities (optional layers)
    "shelter_cabin": (MainCategory.UTILITIES, "Shelter & Remote Cabin"),
    "camp_site": (MainCategory.UTILITIES, "Free / Backcountry Camp"),
    "drinking_water": (MainCategory.UTILITIES, "Drinking Water"),
    "bike_repair": (MainCategory.UTILITIES, "Bike Repair & Shop"),
    "public_toilets": (MainCategory.UTILITIES, "Public Restroom"),
    "pit_stops": (MainCategory.UTILITIES, "Pit Stops (coffee, tea, bakery)"),
}

# Noise OSM tags that must never be promoted as tourist sights
NOISE_OSM_VALUES: dict[str, set[str]] = {
    "tourism": {
        "hotel",
        "motel",
        "hostel",
        "guest_house",
        "apartment",
        "chalet",
        "camp_site",
        "caravan_site",
        "information",
        "yes",
    },
    "highway": {"residential", "service", "footway", "path", "track", "bus_stop", "turning_circle"},
    "amenity": {
        "parking",
        "toilets",
        "bench",
        "waste_basket",
        "recycling",
        "atm",
        "bank",
        "pharmacy",
        "fast_food",
        "fuel",
        "supermarket",
        "post_box",
        "vending_machine",
    },
    "historic": {"boundary_stone", "milestone", "wayside_cross", "wayside_shrine"},
    "natural": {"tree", "scrub", "grassland", "heath", "bare_rock"},
}

# OSM tag -> subcategory mapping table evaluated in priority order
OSM_TAG_RULES: list[tuple[str, dict[str, str]]] = [
    (
        "natural",
        {
            "waterfall": "waterfall",
            "cave_entrance": "cave",
            "water": "lake",
            "spring": "spring",
            "hot_spring": "spring",
            "geyser": "spring",
            "gorge": "river_feature",
            "canyon": "river_feature",
            "valley": "geological_formation",
            "volcano": "geological_formation",
            "glacier": "geological_formation",
            "arch": "cliff_rock",
            "cliff": "cliff_rock",
            "rock": "cliff_rock",
            "stone": "cliff_rock",
            "peak": "mountain_peak",
            "saddle": "mountain_peak",
            "ridge": "mountain_peak",
            "wetland": "wetland",
            "wood": "forest_area",
        },
    ),
    (
        "waterway",
        {
            "waterfall": "waterfall",
            "rapids": "river_feature",
        },
    ),
    (
        "geological",
        {
            "outcrop": "geological_formation",
            "moraine": "geological_formation",
            "palaeontological_site": "geological_formation",
            "volcanic_caldera_rim": "geological_formation",
        },
    ),
    (
        "historic",
        {
            "ruins": "ruins",
            "castle": "castle_fortification",
            "fort": "castle_fortification",
            "fortress": "castle_fortification",
            "city_gate": "castle_fortification",
            "citywalls": "castle_fortification",
            "bunker": "castle_fortification",
            "archaeological_site": "archaeological_site",
            "megalith": "archaeological_site",
            "tumulus": "archaeological_site",
            "roman_road": "ancient_settlement",
            "bridge": "historic_bridge",
            "aqueduct": "historic_bridge",
            "railway": "abandoned_railway",
            "locomotive": "abandoned_railway",
            "mine": "industrial_heritage",
            "mine_shaft": "industrial_heritage",
            "industrial": "industrial_heritage",
            "windmill": "industrial_heritage",
            "watermill": "industrial_heritage",
            "monument": "historic_monument",
            "memorial": "historic_monument",
            "battlefield": "battlefield",
            "cemetery": "historic_cemetery",
            "church": "church_monastery",
            "monastery": "church_monastery",
            "abbey": "church_monastery",
            "manor": "historic_building",
            "palace": "historic_building",
            "building": "historic_building",
            "heritage": "historic_building",
            "tower": "historic_building",
        },
    ),
    (
        "tourism",
        {
            "viewpoint": "viewpoint",
            "museum": "museum",
            "gallery": "museum",
            "artwork": "sculpture_monument",
            "alpine_hut": "mountain_hut",
            "wilderness_hut": "mountain_hut",
            "picnic_site": "picnic_location",
            "attraction": "historic_building",
            "theme_park": "unusual_architecture",
            "zoo": "biodiversity",
            "aquarium": "biodiversity",
        },
    ),
    (
        "amenity",
        {
            "place_of_worship": "church_monastery",
            "monastery": "church_monastery",
            "fountain": "sculpture_monument",
            "arts_centre": "museum",
            "theatre": "historic_building",
        },
    ),
    (
        "leisure",
        {
            "nature_reserve": "forest_area",
            "park": "cultural_landscape",
            "garden": "cultural_landscape",
            "picnic_table": "picnic_location",
        },
    ),
    (
        "man_made",
        {
            "lighthouse": "unusual_architecture",
            "observatory": "unusual_architecture",
            "tower": "unusual_architecture",
            "windmill": "industrial_heritage",
            "watermill": "industrial_heritage",
            "bridge": "historic_bridge",
        },
    ),
    (
        "route",
        {
            "hiking": "hiking_trail",
            "foot": "hiking_trail",
            "bicycle": "cycling_route",
            "mtb": "cycling_route",
        },
    ),
    (
        "sport",
        {
            "climbing": "climbing_area",
        },
    ),
]

# Wikidata P31 (instance of) QID -> subcategory mapping
WIKIDATA_QID_SUBCATEGORY: dict[str, str] = {
    # Nature
    "Q34038": "waterfall",
    "Q35509": "cave",
    "Q23397": "lake",
    "Q124714": "spring",
    "Q177380": "spring",
    "Q4022": "river_feature",
    "Q150784": "river_feature",
    "Q107679": "cliff_rock",
    "Q631305": "cliff_rock",
    "Q8502": "mountain_peak",
    "Q46831": "mountain_peak",
    "Q6017969": "viewpoint",
    "Q4421": "forest_area",
    "Q46169": "forest_area",
    "Q473972": "forest_area",
    "Q170321": "wetland",
    "Q23790": "natural_monument",
    "Q179049": "forest_area",
    # History & Archaeology
    "Q109607": "ruins",
    "Q23413": "castle_fortification",
    "Q57821": "castle_fortification",
    "Q1785071": "castle_fortification",
    "Q839954": "archaeological_site",
    "Q486972": "ancient_settlement",
    "Q12280": "historic_bridge",
    "Q1055465": "historic_bridge",
    "Q131681": "industrial_heritage",
    "Q820477": "industrial_heritage",
    "Q4989906": "historic_monument",
    "Q5003624": "historic_monument",
    "Q4895508": "battlefield",
    "Q39614": "historic_cemetery",
    # Architecture & Culture
    "Q16970": "church_monastery",
    "Q2977": "church_monastery",
    "Q44613": "church_monastery",
    "Q160742": "church_monastery",
    "Q34627": "church_monastery",
    "Q33506": "museum",
    "Q207694": "museum",
    "Q860861": "sculpture_monument",
    "Q179700": "sculpture_monument",
    "Q9259": "unesco_heritage",
    "Q41176": "historic_building",
    "Q16560": "historic_building",
    "Q751876": "historic_building",
    "Q24354": "historic_building",
    "Q532": "traditional_village",
    "Q22698": "cultural_landscape",
    "Q22746": "cultural_landscape",
    "Q39715": "unusual_architecture",
    "Q12518": "unusual_architecture",
    "Q570116": "unusual_architecture",
    # Recreation
    "Q2143825": "hiking_trail",
    "Q182676": "mountain_hut",
}

# Keyword rules for Wikipedia titles/extracts and fallback text classification
TEXT_KEYWORD_RULES: list[tuple[tuple[str, ...], str]] = [
    (("waterfall", "cascades", "falls"), "waterfall"),
    (("cave", "cavern", "grotto"), "cave"),
    (("hot spring", "thermal spring", "mineral spring", "geyser"), "spring"),
    (("gorge", "canyon", "ravine"), "river_feature"),
    (("cliff", "crag", "rock formation", "sandstone"), "cliff_rock"),
    (("viewpoint", "overlook", "lookout", "observation tower", "panorama"), "viewpoint"),
    (("mountain", "peak", "summit", "volcano"), "mountain_peak"),
    (("lake", "lagoon", "reservoir", "tarn"), "lake"),
    (("wetland", "marsh", "bog", "swamp"), "wetland"),
    (("national park", "nature reserve", "forest", "biosphere"), "forest_area"),
    (("castle", "fortress", "citadel", "fortification", "bastion", "keep"), "castle_fortification"),
    (("ruin", "ruins"), "ruins"),
    (("archaeological", "excavation", "roman", "neolithic", "megalith", "tumulus"), "archaeological_site"),
    (("battlefield", "battle of "), "battlefield"),
    (("cemetery", "necropolis", "mausoleum"), "historic_cemetery"),
    (("abandoned railway", "disused railway", "former railway"), "abandoned_railway"),
    (("industrial heritage", "historic mine", "smelter", "mill", "viaduct"), "industrial_heritage"),
    (("bridge", "aqueduct"), "historic_bridge"),
    (("church", "cathedral", "basilica", "chapel", "monastery", "abbey", "synagogue", "mosque", "temple"), "church_monastery"),
    (("museum", "gallery", "exhibition"), "museum"),
    (("statue", "sculpture", "fountain"), "sculpture_monument"),
    (("memorial", "monument", "obelisk"), "historic_monument"),
    (("palace", "manor", "mansion", "villa", "town hall", "opera house", "theatre", "parliament"), "historic_building"),
    (("botanical garden", "arboretum", "historic park", "garden"), "cultural_landscape"),
    (("lighthouse", "observatory", "tower", "pavilion"), "unusual_architecture"),
    (("hiking trail", "long-distance trail", "footpath"), "hiking_trail"),
    (("mountain hut", "alpine hut", "refuge"), "mountain_hut"),
    (("climbing", "crag"), "climbing_area"),
    (("village", "old town", "historic centre", "historic center"), "traditional_village"),
]

# Titles/descriptions indicating an item is NOT a physical sightseeing attraction
NOISE_TEXT_PATTERNS: tuple[str, ...] = (
    "bus stop",
    "tram stop",
    "metro station",
    "subway station",
    "railway station",
    "train station",
    "road junction",
    "intersection",
    "roundabout",
    "shopping mall",
    "supermarket",
    "parking garage",
    "apartment building",
    "office building",
    "high school",
    "elementary school",
    "hospital",
    "medical center",
    "electoral district",
    "postal code",
    "municipality in",
    "district of",
    "2020 ",
    "2021 ",
    "2022 ",
    "2023 ",
    "2024 ",
    "2025 ",
    "murder of",
    "election",
)


def subcategory_info(subcategory: str) -> tuple[MainCategory, str]:
    """Return (MainCategory, human label) for a subcategory key."""
    return SUBCATEGORY_META.get(
        subcategory,
        (MainCategory.ARCHITECTURE_CULTURE, "Point of Interest"),
    )


def classify_osm_tags(
    tags: dict[str, str],
    *,
    include_shelters: bool = False,
    include_water: bool = False,
    include_bike_repair: bool = False,
    include_toilets: bool = False,
    include_pit_stops: bool = False,
) -> str | None:
    """Classify an OSM feature into a subcategory, or return None if noisy/uninteresting."""
    # Optional traveler utility layers (evaluated before noise filter when explicitly enabled)
    if include_shelters:
        shelter_type = (tags.get("shelter_type") or "").lower()
        if tags.get("tourism") == "wilderness_hut":
            return "shelter_cabin"
        if tags.get("amenity") == "shelter" and shelter_type not in {
            "public_transport",
            "bus_stop",
            "bicycle_parking",
            "shopping_trolley",
        }:
            return "shelter_cabin"
        if tags.get("tourism") == "camp_site" and (
            tags.get("backcountry") == "yes"
            or tags.get("fee") == "no"
            or shelter_type in {"basic_hut", "lean_to"}
        ):
            return "camp_site"

    if include_water:
        if tags.get("amenity") == "drinking_water" or tags.get("man_made") == "water_tap":
            return "drinking_water"
        if tags.get("natural") == "spring" and tags.get("drinking_water") == "yes":
            return "drinking_water"

    if include_bike_repair:
        if tags.get("amenity") == "bicycle_repair_station" or tags.get("shop") == "bicycle":
            return "bike_repair"

    if include_toilets:
        access_val = (tags.get("access") or "").lower()
        if tags.get("amenity") == "toilets" and access_val not in {
            "private",
            "customers",
            "no",
            "staff",
        }:
            return "public_toilets"

    if include_pit_stops:
        if tags.get("amenity") in {"cafe", "teahouse"} or tags.get("shop") in {
            "bakery",
            "tea",
            "coffee",
        }:
            return "pit_stops"

    for key, blocked_values in NOISE_OSM_VALUES.items():
        val = tags.get(key)
        if val and val in blocked_values:
            # Allow buildings/sites if they carry explicit heritage/wikidata significance
            if key == "historic" and tags.get("wikidata"):
                continue
            return None

    # Special case: water=lake/lagoon/reservoir only when named & meaningful
    if tags.get("natural") == "water" and tags.get("water") not in {
        "lake",
        "lagoon",
        "oxbow",
        "reservoir",
        None,
    }:
        return None

    # Check UNESCO / heritage overrides first
    if tags.get("heritage") in {"1", "2"} and tags.get("heritage:operator", "").lower().startswith("whc"):
        return "unesco_heritage"

    # Evaluate tag rules in priority order
    for key, value_map in OSM_TAG_RULES:
        val = tags.get(key)
        if val and val in value_map:
            sub = value_map[val]
            # Refine historic bridges / monuments / trails from secondary tags
            if tags.get("trail_visibility") or tags.get("information") == "trailhead":
                return "nature_trail"
            return sub

    if tags.get("heritage"):
        return "historic_building"
    return None


def classify_wikidata_qids(qids: list[str]) -> str | None:
    """Map a list of Wikidata P31 QIDs to the best matching subcategory."""
    for qid in qids:
        if qid in WIKIDATA_QID_SUBCATEGORY:
            return WIKIDATA_QID_SUBCATEGORY[qid]
    return None


def classify_from_text(title: str, description: str = "") -> str | None:
    """Infer attraction subcategory from title/description text, or None if likely noise."""
    combined = f"{title} {description}".lower()
    if any(pat in combined for pat in NOISE_TEXT_PATTERNS):
        return None
    for keywords, subcat in TEXT_KEYWORD_RULES:
        if any(kw in combined for kw in keywords):
            return subcat
    return None
