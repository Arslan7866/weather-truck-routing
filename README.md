# Weather-Aware Truck Routing

A full-stack web app that helps a truck dispatcher choose the safest of three routes based on weather along the way, the load weight and the travel time.

**Live app:** [https://weather-truck-routing-liard.vercel.app](https://weather-truck-routing-liard.vercel.app)

- **Backend:** Django 6 + Django REST Framework. Geocoding, routing, weather sampling, risk classification and route recommendation.
- **Frontend:** React 19 + Vite + Leaflet. Route cards, colour-coded checkpoints and a canvas weather heatmap with a 0-48 hour forecast slider.
- **Deployment:** Vercel serves the built React app as static files and runs `/api/...` as a Django serverless function. The Docker deployment runs one web service where Django serves both the API and the React app through WhiteNoise.

## Features

- Origin and destination as city/state, street address, ZIP code or `lat, lon`, with quick corridor presets (Chicago to Denver, Seattle to Salt Lake City, Buffalo to Boston).
- Departure date and time, defaulting to now.
- Load weight in lb with a slider, a numeric field and 20,000 / 35,000 / 45,000 lb presets.
- Weather sampling interval of 10, 25 or 50 miles (default 25).
- Three distinct road routes. When the routing service returns fewer than three alternatives, extra routes are built through waypoints offset to either side of the corridor, and near-duplicate routes are removed.
- Checkpoints every N miles along each route, including the origin and destination, each with an ETA and the forecast for that ETA.
- Risk level per checkpoint (Low, Moderate, High, Severe, No Travel) with the reasons, including load-weight escalations.
- Route summary: miles in each risk level, average risk score, maximum risk, distance, drive time and arrival time.
- Recommended route with a plain-English explanation.
- Interactive map with all three routes, clickable to focus, and checkpoint markers coloured by risk. Popups show mile, ETA (local and UTC), wind, gusts, rain, snow, temperature, risk and the reasons.
- Corridor weather heatmap with a +0h to +48h slider, play/pause, and Composite risk / Wind / Rain / Snow modes. All 49 hourly slices are loaded with the plan, so scrubbing only redraws the canvas and makes no network requests.

## Architecture

    frontend/                 React app (Vite)
      src/App.jsx             State, API calls, layout
      src/TripForm.jsx        Trip inputs and presets
      src/RouteCards.jsx      Route summaries and recommendation
      src/CheckpointTable.jsx Checkpoint table for the active route
      src/MapView.jsx         Leaflet map, routes, checkpoints
      src/HeatmapLayer.jsx    Canvas heatmap overlay
      src/ForecastBar.jsx     0-48 h slider, play, layer modes, legend
    config/                   Django project (settings, URLs, WSGI)
    routing/
      views.py                /api/plan/, /api/geocode/, /api/health/
      services/geocoder.py    Offline US city/ZIP gazetteer + Nominatim fallback
      services/routes.py      OSRM routes, waypoint alternatives, deduplication, truck time
      services/geometry.py    Distances, interpolation, checkpoint placement
      services/weather.py     Open-Meteo batch forecasts with caching
      services/risk.py        Risk thresholds and load rules
      services/planner.py     Checkpoints, ETAs, summaries, ranking, heatmap
      tests.py                Unit and integration tests
    data/                     Gzipped US cities and ZIP code gazetteer

### Request flow

1. `POST /api/plan/` validates the inputs and geocodes origin and destination. "City, ST" and ZIP codes resolve locally from the bundled gazetteer; street addresses fall back to OpenStreetMap Nominatim (cached, with an identifying User-Agent).
2. Routes come from the public OSRM API (`alternatives=3&overview=full&geometries=geojson&steps=false`). If fewer than three distinct routes come back, the backend routes through waypoints placed perpendicular to the corridor at the midpoint and at 35% and 65% of the way, on both sides, at about 15% of the trip length (then a wider ring if needed). Two routes are treated as duplicates when at least 85% of sampled points on each lie within 3 miles of the other. Detours longer than 1.6 times the shortest route are skipped.
3. Checkpoints are interpolated along each route polyline every 10, 25 or 50 miles. Each checkpoint's ETA is `departure + route duration x (checkpoint mile / total miles)`.
4. Hourly forecasts are fetched from Open-Meteo in batches of up to 60 coordinates per request (`wind_speed_unit=mph`, `precipitation_unit=inch`, `timezone=UTC`) and cached in memory for 30 minutes. The hourly slot that contains the ETA is used.
5. Each checkpoint is classified with the risk and load rules below, miles are attributed to risk levels, and the routes are ranked.
6. For the heatmap, about 40-50 points are spread along the three routes and 49 hourly slices (departure hour to +48 h) are returned for each.

### Truck travel time

OSRM uses a car profile. To keep ETAs realistic for a loaded truck, each route's duration is scaled so that its average speed does not exceed 55 mph: `duration = max(OSRM duration, distance / 55 mph)`. Routes that OSRM already estimates slower than 55 mph keep the OSRM duration. The original OSRM duration is also returned as `osrm_duration_hours`.

### Units

Open-Meteo returns `rain` and `snowfall` in inches when `precipitation_unit=inch` (confirmed from the `hourly_units` field of the live response) and wind in mph. Hourly precipitation values are the accumulation over one hour, so they are used directly as in/hr.

## Risk rules

| Condition | Low | Moderate | High | Severe | No Travel |
| --- | --- | --- | --- | --- | --- |
| Wind | < 25 mph | 25-34 mph | 35-44 mph | 45-54 mph | >= 55 mph |
| Rain | < 0.10 in/hr | 0.10-0.25 in/hr | > 0.25-0.50 in/hr | > 0.50-1.00 in/hr | > 1.00 in/hr |
| Snow | < 0.5 in/hr | 0.5-1.0 in/hr | > 1.0-2.0 in/hr | > 2.0-3.0 in/hr | > 3.0 in/hr |

Scores: Low = 1, Moderate = 2, High = 3, Severe = 4, No Travel = 5.

The base checkpoint risk is the highest of the wind, rain and snow risks.

### Load rules

- Wind >= 55 mph: No Travel for any load.
- Wind 45-54 mph and load over 30,000 lb: No Travel.
- Wind 35-44 mph and load over 40,000 lb: Severe (never lower than the base risk).

Each checkpoint returns `load_escalated` and `risk_reasons` so the UI can explain why it was escalated. Sustained wind is used for the thresholds; gusts are shown for context only.

### Miles per risk level

Each checkpoint represents the stretch of road halfway to its neighbours. The length of that stretch is added to the miles of the checkpoint's risk level. The average risk score is the mile-weighted average of checkpoint scores.

## Route recommendation

Routes are ranked by:

1. Fewest Severe / No Travel miles. No Travel is worse than Severe, so No Travel miles are compared first and Severe miles second.
2. Fewest High miles.
3. Lowest average risk score.
4. Shortest travel time.

The top route is marked `recommended: true` and gets a `recommendation_reason` that says which rule separated it from each of the other routes.

## API

### `POST /api/plan/`

    {
      "origin": "Chicago, IL",
      "destination": "Denver, CO",
      "departure_time": "2026-12-27T14:00:00Z",
      "load_weight_lbs": 35000,
      "interval_miles": 25
    }

`departure_time` is optional (defaults to now) and accepts ISO 8601 with or without an offset. `interval_miles` is optional (default 25) and must be 10, 25 or 50.

Response (shortened):

    {
      "origin": {"query": "Chicago, IL", "name": "Chicago, IL", "lat": 41.85003, "lng": -87.65005},
      "destination": {"query": "Denver, CO", "name": "Denver, CO", "lat": 39.73915, "lng": -104.9847},
      "departure_time": "2026-12-27T14:00:00Z",
      "load_weight_lbs": 35000,
      "interval_miles": 25,
      "routes": [
        {
          "id": 1,
          "name": "Route A",
          "rank": 1,
          "recommended": true,
          "recommendation_reason": "Route A is recommended because ...",
          "total_miles": 1004.8,
          "duration_hours": 18.27,
          "arrival_time": "2026-12-28T08:16:00Z",
          "geometry": [[41.85, -87.65], "..."],
          "summary": {
            "low_miles": 1004.8, "moderate_miles": 0, "high_miles": 0,
            "severe_miles": 0, "no_travel_miles": 0,
            "average_risk_score": 1.0, "max_risk": "Low"
          },
          "checkpoints": [
            {
              "mile": 0, "lat": 41.85, "lng": -87.65,
              "eta": "2026-12-27T14:00:00Z",
              "wind_mph": 8.1, "wind_gust_mph": 15.0,
              "rain_in_hr": 0.0, "snow_in_hr": 0.0,
              "risk": "Low", "risk_score": 1,
              "load_escalated": false,
              "risk_reasons": ["Wind, rain and snow are all within Low limits"]
            }
          ]
        }
      ],
      "recommended_route_id": 1,
      "heatmap": {
        "hours": ["2026-12-27T14:00:00Z", "... 49 entries ..."],
        "points": [{"lat": 41.9, "lng": -88.9, "wind": [], "rain": [], "snow": [], "risk": []}]
      },
      "warnings": []
    }

Routes are returned in ranked order. Validation errors return HTTP 400 with an `errors` object keyed by field. Upstream routing or weather failures return HTTP 502.

### `GET /api/geocode/?q=Chicago, IL`

Returns the resolved name and coordinates.

### `GET /api/health/`

Returns `{"status": "ok"}`.

## Run locally

Requirements: Python 3.11+ and Node.js 20+.

    # Backend
    python -m venv .venv
    source .venv/bin/activate        # Windows: .venv\Scripts\activate
    pip install -r requirements.txt

    # Frontend
    cd frontend
    npm install
    npm run build
    cd ..

    # Serve API + frontend from Django
    python manage.py runserver

Open http://127.0.0.1:8000/.

For frontend development with hot reload, run `python manage.py runserver` and, in another terminal, `cd frontend && npm run dev`. The Vite dev server proxies `/api` to Django.

Production server:

    gunicorn config.wsgi:application --bind 0.0.0.0:8000

## Tests

    python manage.py test
    RUN_LIVE_TESTS=1 python manage.py test    # also calls OSRM and Open-Meteo

The tests cover every wind, rain and snow threshold boundary, every load rule (including loads at and below the thresholds), the four recommendation tie-breakers, checkpoint spacing at 10/25/50 miles, ETA calculation, mile attribution, API validation, a mocked end-to-end plan and an optional live integration test.

## Deployment

### Vercel

The live app is deployed as a single Vercel project. `vercel.json` builds the React frontend, serves `frontend/dist` statically and routes `/api/...` to the Django WSGI application in `api/index.py`.

    npx vercel --prod

### Other hosts

The app can also run as a single service on Render, Railway, Koyeb or any Docker host.

- **Render:** `render.yaml` is included. Create a Blueprint from the repository, or set the build command to `pip install -r requirements.txt && cd frontend && npm ci && npm run build && cd .. && python manage.py collectstatic --noinput` and the start command to `gunicorn config.wsgi:application --bind 0.0.0.0:$PORT`.
- **Railway / Koyeb:** the `Dockerfile` builds the frontend and runs gunicorn. `Procfile` is also included for buildpack deploys (build the frontend first).

Environment variables: `DJANGO_SECRET_KEY`, `DJANGO_DEBUG` (set `0` in production), `DJANGO_ALLOWED_HOSTS` (default `*`).

## Data sources

- Routing: OSRM public demo server (router.project-osrm.org)
- Weather: Open-Meteo forecast API
- Geocoding: bundled US cities and ZIP codes, OpenStreetMap Nominatim fallback
- Map tiles: OpenStreetMap
