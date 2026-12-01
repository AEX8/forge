# Forge

A self-hosted, OpenAI-compatible LLM gateway. Run your own private Llama model with the same developer experience as a commercial LLM API, but with authentication, rate limiting, usage metering, prompt risk detection, and observability built in.

## Why

Companies using commercial LLM APIs give up three things: control over where their data goes, predictable costs at scale, and visibility into what's actually happening with every request. Forge puts a self-hosted model behind an API that looks and behaves like OpenAI's or Anthropic's, so you get the same integration experience without any of that trade-off.

## Architecture (short version)

```
Client -> Forge Gateway (FastAPI) -> Inference backend (Ollama / vLLM) -> Llama
              │
              ├── API key auth
              ├── Redis rate limiting
              ├── Prompt-risk detection
              ├── Usage metering
              └── Prometheus metrics -> Grafana
```


## Local development

```bash
cp .env.example .env
docker compose up --build
```

Create a test client and API key:

```bash
python -m scripts.create_client "Test Client"
```

Then:

```bash
curl http://localhost:8000/v1/chat/completions \
  -H "Authorization: Bearer YOUR_KEY_HERE" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "llama3.2:1b",
    "messages": [{"role": "user", "content": "Explain Kubernetes in one sentence"}]
  }'
```

## Observability

`docker compose up` also starts Prometheus, Grafana, and exporters for Redis and Postgres.

| What | Where |
|---|---|
| Gateway metrics (raw) | http://localhost:8000/metrics |
| Prometheus targets | http://localhost:9090/targets |
| Grafana | http://localhost:3000 (first login `admin` / `admin`, then set a new password) |

The **Forge Gateway** dashboard (Dashboards → Forge) is provisioned from `docker/grafana/provisioning/`, so it is ready on first start with no clicking around. It shows:

- **Gateway:** requests per second, 5xx error rate, chat latency p50/p95, requests by route and status
- **LLM:** inference duration (streaming vs not), time to first token for streams, tokens per minute in and out
- **Policy:** prompt risk by level, rate limited (429) requests
- **Infrastructure:** Redis and Postgres up/down, Redis memory and commands per second, Postgres connections by state

Gateway metrics are defined in `app/core/metrics.py`:

| Metric | Type | Labels |
|---|---|---|
| `forge_http_requests_total` | counter | method, route, status |
| `forge_http_request_duration_seconds` | histogram | method, route |
| `forge_inference_duration_seconds` | histogram | model, stream |
| `forge_time_to_first_token_seconds` | histogram | model |
| `forge_tokens_total` | counter | model, direction (`in` / `out`) |
| `forge_prompt_risk_total` | counter | level |
| `forge_rate_limited_total` | counter | |

A few design choices worth knowing:

- **Route labels use the path template**, never the raw URL, and unknown paths are grouped as `unmatched`, so random 404s can't create unbounded label values.
- **Latency buckets go up to 120s**, because CPU inference takes 15 to 70s and the default buckets stop at 10s.
- **Request duration covers the whole stream.** The middleware is plain ASGI rather than `BaseHTTPMiddleware`, which would stop the clock when headers are sent.
- **Model labels are only recorded on success**, so a typo in a client's `model` field can't add new time series.

## Running tests

```bash
docker compose up -d postgres redis
pytest -v
```

Tests run against a separate `forge_test` database and Redis db 1, so they never touch dev data. A fresh Postgres volume creates `forge_test` automatically. On an existing volume, create it once:

```bash
docker compose exec postgres createdb -U forge forge_test
```

## Known limitations

- **Ollama runs CPU-only inside Docker on Apple Silicon.** Docker Desktop's Linux VM doesn't get Metal GPU passthrough, so containerized inference is noticeably slower than running Ollama natively. This is a known, accepted tradeoff for local development; production targets GPU-backed infrastructure.
- **Auth dependency holds a database connection for the full request lifetime**, including the slow inference call. Under high concurrency this can exhaust the connection pool; current mitigation is a larger pool size, a proper fix would release the session before the inference call.
- **Prompt-risk detection is heuristic**, not a trained classifier. It catches known patterns, not novel phrasing. Framed as "risk detection and policy enforcement," not a guarantee against injection.
- **One API key per client assumed** in the current auth flow. The schema supports multiple keys per client, but the code path doesn't yet.
- **`/metrics` has no authentication.** That is the usual setup when Prometheus scrapes over a private network, but in production it should not be reachable on the public port.
- **Ollama does not expose Prometheus metrics**, so inference is measured from the gateway side (duration, time to first token, tokens). GPU and model level metrics will come with vLLM, which has its own metrics endpoint.
- **Grafana uses the default `admin` login** for local development. Set a real admin password before running it anywhere shared.

## Tech stack

FastAPI · PostgreSQL · SQLAlchemy · Alembic · Redis · Ollama / vLLM · Docker · Prometheus · Grafana · Kubernetes (planned) · Terraform (planned) · React (planned)

## License

MIT
