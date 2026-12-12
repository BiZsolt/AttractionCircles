"""API endpoint tests using FastAPI TestClient with mocked providers."""

from fastapi.testclient import TestClient

from app.cache import SQLiteCache
from app.main import app, discovery_service
from app.models import MainCategory, RawPlace, SourceStatus
from app.providers.base import ProviderResult


def test_health_and_categories():
    client = TestClient(app)
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.json() == {"status": "ok"}

    js_res = client.get("/static/js/app.js")
    assert js_res.status_code == 200
    assert "javascript" in js_res.headers.get("content-type", "")

    fav_res = client.get("/favicon.ico")
    assert fav_res.status_code == 200
    assert len(fav_res.content) > 100

    geo_coord = client.get("/api/geocode?q=47.4979,%2019.0402")
    assert geo_coord.status_code == 200
    assert geo_coord.json()["results"][0]["lat"] == 47.4979
    assert geo_coord.json()["results"][0]["lon"] == 19.0402

    cats = client.get("/api/categories")
    assert cats.status_code == 200
    data = cats.json()
    assert set(data.keys()) == {
        "nature",
        "history",
        "architecture_culture",
        "recreation",
        "utilities",
    }
    assert any(s["key"] == "waterfall" for s in data["nature"]["subcategories"])


def test_discover_validation_bounds():
    client = TestClient(app)
    assert client.get("/api/discover?lat=95&lon=19&radius_km=10").status_code == 422
    assert client.get("/api/discover?lat=47&lon=19&radius_km=100").status_code == 422
    assert client.get("/api/osm/trail-geometry?osm_id=bad").status_code == 422


def test_trail_geometry_mocked(monkeypatch, tmp_path):
    import app.main as main_mod

    monkeypatch.setattr(main_mod, "cache", SQLiteCache(tmp_path / "trail_cache.db"))

    async def fake_wkt(client, osm_id):
        return "LINESTRING(18.8 47.7, 18.9 47.75)"

    monkeypatch.setattr(main_mod, "fetch_trail_wkt", fake_wkt)
    client = TestClient(app)
    res = client.get("/api/osm/trail-geometry?osm_id=relation/102416")
    assert res.status_code == 200
    body = res.json()
    assert body["osm_id"] == "relation/102416"
    assert body["point_count"] == 2
    assert body["lines"][0][0] == [47.7, 18.8]


def test_discover_pipeline_mocked(monkeypatch, tmp_path):
    monkeypatch.setattr(discovery_service, "cache", SQLiteCache(tmp_path / "test_cache.db"))

    async def fake_fetch(client, lat, lon, radius_km, **opts):
        return ProviderResult(
            places=[
                RawPlace(
                    source="osm",
                    source_id="node/10",
                    name="Széchenyi Chain Bridge",
                    lat=47.4990,
                    lon=19.0437,
                    category=MainCategory.HISTORY,
                    subcategory="historic_bridge",
                    wikidata_id="Q185602",
                    sitelinks_count=45,
                    description="Iconic 19th-century suspension bridge across the Danube.",
                )
            ],
            status=SourceStatus(name="osm", label="OpenStreetMap", status="ok", count=1),
        )

    async def empty_fetch(client, lat, lon, radius_km, **opts):
        return ProviderResult(
            places=[],
            status=SourceStatus(name="mock", label="Mock", status="ok", count=0),
        )

    async def fake_enrich(client, attractions, lat, lon, radius_km):
        return SourceStatus(name="commons", label="Wikimedia Commons", status="ok", count=0)

    async def fake_batch(qids_or_client, qids=None):
        return {}

    monkeypatch.setattr(discovery_service.providers[0], "fetch", fake_fetch)
    for prov in discovery_service.providers[1:]:
        monkeypatch.setattr(prov, "fetch", empty_fetch)
    monkeypatch.setattr(discovery_service.commons, "enrich", fake_enrich)
    monkeypatch.setattr(discovery_service.wikidata, "fetch_entities_batch", fake_batch)

    client = TestClient(app)
    res = client.get(
        "/api/discover?lat=47.4979&lon=19.0402&radius_km=10&include_shelters=true&include_water=true&include_bike_repair=true&bypass_cache=true"
    )
    assert res.status_code == 200
    body = res.json()
    assert body["total_count"] == 1
    assert body["attractions"][0]["name"] == "Széchenyi Chain Bridge"
    assert body["attractions"][0]["category"] == "history"
    assert body["attractions"][0]["score"] > 30
