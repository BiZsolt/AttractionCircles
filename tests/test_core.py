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
