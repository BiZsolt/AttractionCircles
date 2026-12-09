# Attraction Circle

**Spontaneous map-based discovery of natural, historical, cultural, and outdoor recreational places worth visiting anywhere on Earth.**

Click anywhere on the global map, pick a radius (`1 km`, `5 km`, `10 km` default, `20 km`, `50 km`), and Attraction Circle reveals waterfalls, caves, viewpoints, peaks, castles, ruins, archaeological sites, historic bridges, churches, museums, UNESCO World Heritage sites, trails, and biodiversity hotspots — with photos, descriptions, notability ranking, and one-click navigation.

## Architecture

- **Backend (`app/`)**: FastAPI + `httpx` async multi-source aggregator with SQLite TTL caching (`app/cache.py`).
- **Frontend (`static/`)**: Full-viewport Leaflet map with clustered category markers, visual search circle, terrain/satellite/clean base layers, category & subcategory filters, and a rich attraction detail drawer with Google Maps / OpenStreetMap / Apple Maps / `geo:` navigation links.
- **Anti-Noise & Deduplication (`app/core/`)**:
  - `categories.py`: Maps OSM tags, Wikidata `P31` classes, Wikipedia text, and OpenTripMap kinds into 4 main categories and 37 subcategories while rejecting mundane map objects (bus stops, apartments, road junctions, supermarkets, milestones, etc.).
  - `deduplicator.py`: Merges duplicate places across sources using shared Wikidata QIDs, Wikipedia titles/URLs, and spatial + normalized name similarity.
  - `scoring.py`: Ranks places by sightseeing value (UNESCO status, Wikidata sitelinks count, Wikipedia presence, multi-source corroboration, category significance, photos, and metadata).

## Investigated Data Sources, Rate Limits & Licensing

| Source | Endpoint / Access | Auth Required | Rate Limits & Policy | License |
| --- | --- | --- | --- | --- |
| **OpenStreetMap** | **QLever OSM Planet** (`qlever.dev/api/osm-planet`) primary + configurable **Overpass API** (`OVERPASS_ENDPOINTS`) | No | Public Overpass instances throttle/block production traffic; QLever handles global spatial queries in ~0.7–1.6s and custom/self-hosted Overpass endpoints are supported via env config | ODbL |
| **Wikidata** | `query.wikidata.org/sparql` (`wikibase:around` + `wikibase:sitelinks`) & `wbgetentities` batch API | No | Descriptive `User-Agent` required; <= 5 concurrent SPARQL queries; 60s cumulative query time/min | CC0 |
| **Wikipedia** | `en.wikipedia.org/w/api.php` (`generator=geosearch`) with ring sampling > 10 km | No | Descriptive `User-Agent` required; ~200 req/min; concurrency capped at <= 3 | CC BY-SA 4.0 |
| **Wikimedia Commons** | `commons.wikimedia.org/w/api.php` (`geosearch` + `imageinfo` `extmetadata`) + `Special:FilePath` | No | Same Wikimedia `User-Agent` and concurrency rules; includes artist & license attribution | CC BY-SA / Public Domain |
| **UNESCO World Heritage** | `data.unesco.org` (`whc001` dataset, ~1,273 sites cached locally for 7 days) | No | Cached locally in SQLite after first fetch for sub-millisecond radius matching | CC BY-SA 4.0 |
| **OpenTripMap** | `api.opentripmap.com/0.1/en/places/radius` | **Yes** (`OPENTRIPMAP_API_KEY`) | Free non-commercial tier: 5,000 req/day, 10 req/s; optional via `.env` or UI Sources modal | ODbL / CC BY-SA |
| **iNaturalist** | `api.inaturalist.org/v1/observations` (toggleable Biodiversity layer) | No (read-only) | Recommended <= 1 req/s; clusters research-grade wildlife observations into hotspots | CC BY / CC0 (per obs) |

## Quick Start

```powershell
# 1. Create and activate virtual environment (or use existing .venv)
.\.venv\Scripts\Activate.ps1

# 2. Install dependencies
pip install -r requirements.txt

# 3. Optional configuration
copy .env.example .env

# 4. Run tests
pytest -v

# 5. Start the web server
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000` in your browser.
