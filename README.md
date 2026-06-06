

# Weather API Proxy Service

I need you to create a small backend service that proxies requests to a weather API with reliability features.

This project is for a take home assignment for a Senior SRE position which should not last more than 90mins.

And it should have the best practices in terms of observability and operational excellense.

Do not make it over complicated.
And please remind me if I miss anything

## Endpoints  it should have
- GET /weather/<location> which should be adjusted according to remote weather API. Please check how it works https://openweathermap.org/api. Use the free version of the API. Use the API Key given at .env file
- GET /health
- GET /ready

## Features
- No authentication needed, this is going to be a simple backend service where we can assume that user is already authenticated
- Listen for user requests and returns weather by getting from remote API
- Validate users inputs, do not trust the input provided by URL parameters etc
- Handle remote API failures gracefully. Use cache, proper timeout and retries and with a circuit breaker if possible
- Cache the responses in redis 
- Decide a proper cache invalidation strategy by looking at remote API
-
- Use a postgresql db where you log the responses you get either from remote api or cache with the relevant informations of the requests. Get approval from me when you decide the fields you want to store
- Use environment variables as much as possible. There will be no hardcoded values

## Observability
- Add request id to each incoming requests
- Expose prometheus metrics at /metrics
- Include these metrics
  - Request counts, duration, latency etc
  - Cache metrics like hits, miss, ratio etc
  - Remote api success and failures
- Have a structured logging in the entire application. It should be in json format where we can easily ship and parse the logs

## Unit tests
- Simple unit tests are needed. Especially for the 3rd party API's availability. Mock it and put simple tests 

## Operation Excellence
- Create a secure dockerfile (Non-root user etc)
- Create a docker compose where we have redis and postgresql

## Running locally

Create `.env` with:

```bash
OPEN_WEATHER_API_KEY=your-key
```

The app builds Redis and Postgres connection URLs internally from component
environment variables such as `REDIS_HOST`, `DB_HOST`, `DB_USER`,
`DB_PASSWORD`, and `DB_NAME`. Docker Compose supplies sensible defaults for
Redis and Postgres.
`LOG_LEVEL` controls application logging and defaults to `INFO`; use values
such as `DEBUG`, `INFO`, or `ERROR`.

Start the full stack:

```bash
docker compose up --build
```

Useful endpoints:

- `GET http://localhost:8000/weather/Istanbul`
- `GET http://localhost:8000/health`
- `GET http://localhost:8000/ready`
- `GET http://localhost:8000/metrics`
- Prometheus: `http://localhost:9090`
- Grafana: `http://localhost:3000` (`admin` / `admin`)

## Development

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m pytest
```

The service uses Redis for a 10-minute fresh cache and a 1-hour stale cache.
Request logging to Postgres is best-effort and runs after the response is sent.
Readiness only fails when the app cannot serve core traffic, such as a missing
OpenWeather API key. Redis and Postgres failures are reported as degraded in
`/ready` and logged at `ERROR`, but the app remains ready because it can still
serve traffic.
Generic HTTP request count and duration metrics are provided by
`prometheus-fastapi-instrumentator`; cache and remote-provider metrics are
custom service metrics.
Prometheus scrapes the app's `/metrics` endpoint, and Grafana provisions the
`Weather API Operational Dashboard` from JSON at startup.
