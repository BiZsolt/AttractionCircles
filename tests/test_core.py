"""Unit tests for spatial math, category classification, deduplication, and scoring."""

from app.core.categories import (
    classify_from_text,
    classify_osm_tags,
    classify_wikidata_qids,
)
from app.core.deduplicator import deduplicate_places, normalize_name
from app.core.geo import (
    haversine_km,
    parse_coordinates_text,
    parse_wkt_lines,
    parse_wkt_point,
    ring_sample_points,
)
from app.core.scoring import rank_and_filter_attractions
from app.models import MainCategory, RawPlace


def test_geo_helpers():
    dist = haversine_km(47.4979, 19.0402, 47.5071, 19.0457)
    assert 0.8 < dist < 1.3

    pt = parse_wkt_point("POINT(19.0402 47.4979)")
    assert pt == (47.4979, 19.0402)

    poly = parse_wkt_point("POLYGON((19.0 47.0, 19.2 47.0, 19.2 47.2, 19.0 47.2, 19.0 47.0))")
    assert poly is not None
    assert abs(poly[0] - 47.1) < 1e-6
    assert abs(poly[1] - 19.1) < 1e-6

    assert len(ring_sample_points(47.5, 19.0, 10.0)) == 1
    assert len(ring_sample_points(47.5, 19.0, 20.0)) == 7
    assert len(ring_sample_points(47.5, 19.0, 50.0)) == 13

    assert parse_coordinates_text("47.4979, 19.0402") == (47.4979, 19.0402)
    assert parse_coordinates_text("46.5472° N, 7.9821° E") == (46.5472, 7.9821)
    assert parse_coordinates_text("13.1631 S 72.5450 W") == (-13.1631, -72.5450)
    assert parse_coordinates_text("95.0, 19.0") is None
    assert parse_coordinates_text("Hallstatt") is None

    lines = parse_wkt_lines(
        "GEOMETRYCOLLECTION(LINESTRING(18.8 47.7, 18.9 47.8, 19.0 47.85))"
    )
    assert len(lines) == 1
    assert lines[0][0] == [47.7, 18.8]
    assert lines[0][-1] == [47.85, 19.0]


def test_osm_classification_and_noise_rejection():
    assert classify_osm_tags({"natural": "waterfall"}) == "waterfall"
    assert classify_osm_tags({"historic": "castle"}) == "castle_fortification"
    assert classify_osm_tags({"tourism": "viewpoint"}) == "viewpoint"
    assert classify_osm_tags({"amenity": "place_of_worship"}) == "church_monastery"
    assert classify_osm_tags({"route": "hiking"}) == "hiking_trail"

    # Noise objects must be rejected
    assert classify_osm_tags({"tourism": "apartment"}) is None
    assert classify_osm_tags({"tourism": "hotel"}) is None
    assert classify_osm_tags({"amenity": "parking"}) is None
    assert classify_osm_tags({"amenity": "supermarket"}) is None
    assert classify_osm_tags({"highway": "bus_stop"}) is None
    assert classify_osm_tags({"historic": "milestone"}) is None

    # Optional utility layers only classify when explicitly enabled
    assert classify_osm_tags({"amenity": "shelter", "shelter_type": "basic_hut"}) is None
    assert (
        classify_osm_tags(
            {"amenity": "shelter", "shelter_type": "basic_hut"},
            include_shelters=True,
        )
        == "shelter_cabin"
    )
    assert classify_osm_tags({"amenity": "shelter", "shelter_type": "public_transport"}, include_shelters=True) is None
    assert classify_osm_tags({"amenity": "drinking_water"}, include_water=True) == "drinking_water"
    assert classify_osm_tags({"amenity": "bicycle_repair_station"}, include_bike_repair=True) == "bike_repair"


def test_wikidata_and_text_classification():
    assert classify_wikidata_qids(["Q23413"]) == "castle_fortification"
    assert classify_wikidata_qids(["Q34038"]) == "waterfall"
    assert classify_from_text("Ruins of Visegrád Citadel", "medieval fortress") == "castle_fortification"
    assert classify_from_text("Line 4 Bus Stop", "public transit stop") is None


def test_deduplication_merges_by_qid_and_spatial_name():
    assert normalize_name("The Buda Castle!") == "buda castle"

    raw = [
        RawPlace(
            source="osm",
            source_id="way/1",
            name="Buda Castle",
            lat=47.4961,
            lon=19.0396,
            category=MainCategory.HISTORY,
            subcategory="castle_fortification",
            wikidata_id="Q190362",
            source_url="https://www.openstreetmap.org/way/1",
        ),
        RawPlace(
            source="wikipedia",
            source_id="99",
            name="Buda Castle",
            lat=47.4962,
            lon=19.0397,
            category=MainCategory.HISTORY,
            subcategory="castle_fortification",
            description="Buda Castle is the historical castle and palace complex.",
            wikidata_id="Q190362",
            wikipedia_url="https://en.wikipedia.org/wiki/Buda_Castle",
            thumb_url="https://upload.wikimedia.org/thumb.jpg",
        ),
        RawPlace(
            source="unesco",
            source_id="400",
            name="Buda Castle Quarter",
            lat=47.4960,
            lon=19.0395,
            category=MainCategory.ARCHITECTURE_CULTURE,
            subcategory="unesco_heritage",
            is_unesco=True,
            unesco_id="400",
        ),
    ]

    merged = deduplicate_places(raw, 47.4979, 19.0402, 10.0)
    assert len(merged) == 1
    item = merged[0]
    assert set(item.sources) == {"osm", "wikipedia", "unesco"}
    assert item.is_unesco is True
    assert item.wikipedia_url == "https://en.wikipedia.org/wiki/Buda_Castle"
    assert item.subcategory == "castle_fortification"

    ranked = rank_and_filter_attractions(merged)
    assert len(ranked) == 1
    assert ranked[0].score >= 60.0


def test_qlever_utility_query_binds_classifying_variables():
    from app.providers.osm import _build_qlever_utility_query

    q_shelter = _build_qlever_utility_query(
        46.9753, 17.5083, 10.0, include_shelters=True, include_water=False, include_bike_repair=False
    )
    assert "osmkey:amenity ?amenity" in q_shelter
    assert '"shelter"' in q_shelter
    assert "osmkey:tourism ?tourism" in q_shelter

    q_all = _build_qlever_utility_query(
        46.9753, 17.5083, 10.0, include_shelters=True, include_water=True, include_bike_repair=True
    )
    assert "osmkey:amenity ?amenity" in q_all
    assert "osmkey:man_made ?man_made" in q_all
    assert "osmkey:natural ?natural" in q_all
    assert "osmkey:shop ?shop" in q_all


def test_parse_wkt_lines_streaming_downsample_and_wikidata_compact():
    from app.providers.wikidata import WikidataProvider

    coords = ", ".join(f"{18.0 + i * 0.001:.4f} {47.0 + i * 0.001:.4f}" for i in range(100))
    lines = parse_wkt_lines(f"LINESTRING({coords})", max_points_per_line=10)
    assert len(lines) == 1
    assert len(lines[0]) <= 12
    assert lines[0][0] == [47.0, 18.0]
    assert lines[0][-1] == [47.099, 18.099]

    info = WikidataProvider.extract_entity_enrichment(
        {
            "labels": {"en": {"value": "Test Peak"}},
            "descriptions": {"en": {"value": "Mountain in Bakony"}},
            "claims": {},
            "sitelinks": {"enwiki": {"title": "Test Peak"}},
            "_sitelinks_count": 14,
        }
    )
    assert info["sitelinks_count"] == 14
    assert info["enwiki_title"] == "Test Peak"


def test_osm_refuges_deduplication_and_provenance():
    raw = [
        RawPlace(
            source="osm",
            source_id="node/100",
            name="Backcountry Shelter",
            lat=45.94110,
            lon=6.80640,
            category=MainCategory.UTILITIES,
            subcategory="shelter_cabin",
            source_url="https://www.openstreetmap.org/node/100",
        ),
        RawPlace(
            source="refuges",
            source_id="7479",
            name="Le Vieux Chéppy",
            lat=45.94125,
            lon=6.80655,
            category=MainCategory.UTILITIES,
            subcategory="shelter_cabin",
            description="Unstaffed Cabin · Capacity: 4 · Water <100m: yes",
            short_description="Unstaffed Cabin · Capacity: 4 · Water <100m: yes",
            source_url="https://www.refuges.info/point/7479",
            elevation_m=1448.0,
        ),
        RawPlace(
            source="osm",
            source_id="node/200",
            name="Cabane de Tour Rouge",
            lat=45.90445,
            lon=6.92459,
            category=MainCategory.UTILITIES,
            subcategory="shelter_cabin",
            source_url="https://www.openstreetmap.org/node/200",
        ),
        RawPlace(
            source="refuges",
            source_id="378",
            name="Bivouac de la Tour-Rouge",
            lat=45.90520,
            lon=6.92510,
            category=MainCategory.UTILITIES,
            subcategory="shelter_cabin",
            description="Unstaffed Cabin · Capacity: 8 · Blankets: yes",
            source_url="https://www.refuges.info/point/378",
            elevation_m=2822.0,
        ),
    ]

    merged = deduplicate_places(raw, 45.92, 6.86, 15.0)
    assert len(merged) == 2

    cheppy = next(a for a in merged if "Chéppy" in a.name)
    assert set(cheppy.sources) == {"osm", "refuges"}
    assert cheppy.osm_url == "https://www.openstreetmap.org/node/100"
    assert cheppy.refuges_url == "https://www.refuges.info/point/7479"

    tour = next(a for a in merged if "Tour" in a.name)
    assert set(tour.sources) == {"osm", "refuges"}
    assert tour.refuges_url == "https://www.refuges.info/point/378"


def test_refuges_provider_parses_and_skips_unusable(monkeypatch):
    import asyncio
    import httpx
    from app.providers.refuges import RefugesInfoProvider

    sample_geojson = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "id": 7479,
                "geometry": {"type": "Point", "coordinates": [6.80641, 45.9411]},
                "properties": {
                    "id": 7479,
                    "nom": "Le Vieux Chéppy",
                    "type": {"id": 7, "valeur": "cabane non gardée"},
                    "coord": {"alt": 1448},
                    "etat": {"valeur": ""},
                    "places": {"valeur": 4},
                    "lien": "https://www.refuges.info/point/7479",
                    "info_comp": {
                        "eau": {"valeur": "Oui"},
                        "poele": {"valeur": "Oui"},
                        "cheminee": {"valeur": "Non"},
                        "couvertures": {"valeur": "Non"},
                        "manque_un_mur": {"valeur": "Non"},
                    },
                },
            },
            {
                "type": "Feature",
                "id": 9999,
                "geometry": {"type": "Point", "coordinates": [6.81, 45.942]},
                "properties": {
                    "id": 9999,
                    "nom": "Cabane Détruite",
                    "type": {"id": 7, "valeur": "cabane non gardée"},
                    "coord": {"alt": 1500},
                    "etat": {"valeur": "Détruite"},
                    "places": {"valeur": 0},
                    "lien": "https://www.refuges.info/point/9999",
                    "info_comp": {},
                },
            },
        ],
    }

    async def fake_get_json(*args, **kwargs):
        return sample_geojson

    monkeypatch.setattr("app.providers.refuges.get_json_with_retry", fake_get_json)

    async def run():
        async with httpx.AsyncClient() as client:
            return await RefugesInfoProvider().fetch(
                client, 45.94, 6.80, 5.0, include_shelters=True, include_water=True
            )

    res = asyncio.run(run())
    assert res.status is not None and res.status.status == "ok"
    assert len(res.places) == 1
    p = res.places[0]
    assert p.source == "refuges"
    assert p.subcategory == "shelter_cabin"
    assert p.elevation_m == 1448.0
    assert "Capacity: 4" in p.description
    assert "Stove: yes" in p.description
    assert "Water <100m: yes" in p.description


def test_wilderness_hut_keeps_shelter_cabin_and_mountain_hut_scores_above_cutoff():
    raw = [
        RawPlace(
            source="osm",
            source_id="node/1843185010",
            name="Bivak pod Skuto na Malih podih",
            lat=46.3588,
            lon=14.5679,
            category=MainCategory.UTILITIES,
            subcategory="shelter_cabin",
            source_url="https://www.openstreetmap.org/node/1843185010",
        ),
        RawPlace(
            source="refuges",
            source_id="6705",
            name="Bivak pod Skuto",
            lat=46.35885,
            lon=14.56795,
            category=MainCategory.UTILITIES,
            subcategory="shelter_cabin",
            description="Unstaffed Cabin · Capacity: 9 · Blankets: yes",
            source_url="https://www.refuges.info/point/6705",
        ),
    ]
    merged = deduplicate_places(raw, 46.35885, 14.56795, 10.0)
    assert len(merged) == 1
    assert merged[0].subcategory == "shelter_cabin"
    ranked = rank_and_filter_attractions(merged)
    assert ranked[0].score >= 35.0

    hut = RawPlace(
        source="osm",
        source_id="node/1",
        name="Zoissova koča",
        lat=46.344,
        lon=14.547,
        category=MainCategory.RECREATION,
        subcategory="mountain_hut",
    )
    ranked_hut = rank_and_filter_attractions(deduplicate_places([hut], 46.344, 14.547, 10.0))
    assert ranked_hut[0].score >= 24.0


def test_public_toilets_and_pit_stops_classification_and_queries():
    from app.providers.osm import _build_qlever_pit_stops_query, _build_qlever_utility_query

    assert classify_osm_tags({"amenity": "toilets"}) is None
    assert classify_osm_tags({"amenity": "toilets"}, include_toilets=True) == "public_toilets"
    assert classify_osm_tags({"amenity": "toilets", "access": "customers"}, include_toilets=True) is None
    assert classify_osm_tags({"amenity": "toilets", "access": "private"}, include_toilets=True) is None

    assert classify_osm_tags({"amenity": "cafe"}) is None
    assert classify_osm_tags({"amenity": "cafe"}, include_pit_stops=True) == "pit_stops"
    assert classify_osm_tags({"shop": "bakery"}, include_pit_stops=True) == "pit_stops"
    assert classify_osm_tags({"shop": "tea"}, include_pit_stops=True) == "pit_stops"

    q_wc = _build_qlever_utility_query(
        47.5, 19.0, 5.0, include_shelters=False, include_water=False, include_bike_repair=False, include_toilets=True
    )
    assert '"toilets"' in q_wc
    assert "osmkey:amenity ?amenity" in q_wc

    q_ps = _build_qlever_pit_stops_query(47.5, 19.0, 5.0)
    assert '"cafe"' in q_ps
    assert '"bakery"' in q_ps
    assert "opening_hours" in q_ps
    assert "phone" in q_ps
    assert "website" in q_ps
