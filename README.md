# Cloud Resource Manager

[![Live Demo](https://img.shields.io/badge/Live%20Demo-dashboard-brightgreen)](https://cloud-resource-manager-n2f4.onrender.com/dashboard/ui)
[![API Docs](https://img.shields.io/badge/API-Swagger%20docs-blue)](https://cloud-resource-manager-n2f4.onrender.com/docs)
[![CI](https://img.shields.io/github/actions/workflow/status/ad-kat/cloud-resource-manager/ci.yml?label=tests)](https://github.com/ad-kat/cloud-resource-manager/actions)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

> Cloud resource management and FinOps platform featuring automated lifecycle policies, Azure pricing integration, budget forecasting, audit logging, REST APIs and Prometheus observability.

**[Live demo](https://cloud-resource-manager-n2f4.onrender.com) · [API docs (Swagger)](https://cloud-resource-manager-n2f4.onrender.com/docs) · [Live pricing rates](https://cloud-resource-manager-n2f4.onrender.com/cost/rates)**

---

## What problem it solves

Companies lose thousands of dollars monthly on forgotten cloud resources — VMs nobody uses, databases nobody queries, buckets full of stale test data. This system tracks every resource's lifecycle, enforces TTL-based auto-stop policies, projects monthly costs by department, and fires alerts when budgets are breached. The same patterns underpin production FinOps tools like Kubecost and Infracost.

**Scope note:** This is a management plane simulation — it tracks and governs representations of cloud resources in a database. It does not call cloud provider APIs to actually provision or destroy infrastructure. The Azure integration is for real-time pricing data only (fetched from the public Azure Retail Pricing API, no account required).

---

## Key metrics

| Metric | Value |
|---|---|
| Azure pricing source | Azure Retail Pricing API (public, no auth required) |
| Pricing cache TTL | 6 hours with static fallback |
| TTL enforcement interval | Every 5 minutes (APScheduler background job) |
| Supported resource types | `vm`, `database`, `bucket`, `function` |
| REST endpoints | 17 |
| Auth mechanism | JWT Bearer (HS256), 1-hour expiry |

---

## Architecture

![Architecture diagram](architecture.svg)

---

## Resource lifecycle

![Resource lifecycle state machine](docs/lifecycle.svg)

Resources move through four states. All transitions are recorded in the append-only `events` audit table.

| Transition | Trigger |
|---|---|
| `provisioning → active` | Resource creation completes |
| `active → stopped` | `PATCH /resources/{id}/policy` or TTL expiry (APScheduler) |
| `stopped → active` | `PATCH /resources/{id}/policy` |
| `active / stopped → deprovisioned` | `DELETE /resources/{id}` |

---

## Tech stack

| Layer | Tool |
|---|---|
| Framework | FastAPI (Python 3.12) |
| Database | SQLite (Postgres supported via `DATABASE_URL`) |
| Background jobs | APScheduler |
| Cost forecasting | NumPy linear regression |
| Dashboard | Chart.js via CDN |
| Metrics | Prometheus via `prometheus-fastapi-instrumentator` |
| Containerisation | Docker + docker-compose |
| Deployment | Render (free tier) |

---

## Authentication

The API uses **JWT Bearer authentication** (HS256). Write endpoints (`POST`, `PATCH`, `DELETE` on `/resources`) require a valid token; read-only and cost/dashboard routes are public.

**Flow:**
1. Register a service account to get a `client_id` and `client_secret` (shown once)
2. Exchange credentials for a signed JWT (1-hour expiry)
3. Send the token as `Authorization: Bearer <token>` on write requests

```bash
BASE=https://cloud-resource-manager-n2f4.onrender.com

# 1. Register a service account
curl -sX POST "$BASE/auth/register?name=my-service" | python3 -m json.tool
# { "client_id": "sa_abc123", "client_secret": "...", "warning": "Save now." }

# 2. Exchange credentials for a JWT
curl -sX POST "$BASE/auth/token?client_id=sa_abc123&client_secret=YOUR_SECRET" | python3 -m json.tool
# { "access_token": "eyJ...", "token_type": "bearer", "expires_in": 3600 }

# 3. Call a write endpoint with the token
curl -sX POST "$BASE/resources/" \
  -H "Authorization: Bearer eyJ..." \
  -H "Content-Type: application/json" \
  -d '{"name":"my-vm","type":"vm","owner":"alice@example.com","policy_tags":{"env":"prod","cost-centre":"eng"}}'
```

For local dev, use the master credentials from `.env` (`MASTER_CLIENT_ID` / `MASTER_CLIENT_SECRET`) to skip registration and get a token immediately. Set `JWT_SECRET_KEY` to a long random string before deploying to production.

---

## Database schema

Four tables, all created by `init_db()` on startup:

| Table | Purpose | Key columns |
|---|---|---|
| `resources` | Resource inventory | `id`, `name`, `type`, `status`, `owner`, `policy_tags` (JSON), `cost_per_hr`, `ttl_hours` |
| `events` | Append-only audit log | `id`, `resource_id`, `action`, `actor`, `detail`, `occurred_at` |
| `budget_alerts` | Per-cost-centre spend limits | `cost_centre` (unique), `monthly_limit`, `alert_threshold` |
| `service_accounts` | JWT credential store | `id`, `name`, `secret_hash`, `is_active` |

SQLite is used by default; switch to Postgres by setting `DATABASE_URL` — no code changes required.

---

## API reference

| Method | Path | Description |
|---|---|---|
| `POST` | `/resources/` | Provision a new resource |
| `GET` | `/resources/` | List all resources (filter by `type`, `owner`, `status`) |
| `GET` | `/resources/{id}` | Get a specific resource |
| `PATCH` | `/resources/{id}/policy` | Update status or tags |
| `GET` | `/resources/{id}/events` | Full audit trail for one resource |
| `DELETE` | `/resources/{id}` | Deprovision a resource |
| `GET` | `/cost/rates` | Live Azure pricing rates (HTML + JSON) |
| `GET` | `/cost/estimate/{id}` | Accrued cost + projected monthly for one resource |
| `GET` | `/cost/by-cost-centre` | Chargeback report grouped by department |
| `POST` | `/cost/budgets` | Set monthly budget for a cost-centre |
| `GET` | `/cost/budgets/alerts` | Active budget threshold alerts |
| `GET` | `/cost/forecast` | 7/30/90-day cost projection (NumPy linear regression) |
| `GET` | `/dashboard/ui` | Live HTML dashboard with Chart.js |
| `GET` | `/dashboard/` | Dashboard JSON snapshot |
| `GET` | `/export/cost-report` | CSV cost report |
| `GET` | `/export/audit-log` | CSV full audit log |
| `GET` | `/metrics` | Prometheus metrics endpoint |

Full interactive documentation with request/response examples: **[/docs](https://cloud-resource-manager-n2f4.onrender.com/docs)**

---

## Running locally

**Prerequisites:** Docker and docker-compose (or Python 3.12+ with pip)

```bash
git clone https://github.com/ad-kat/cloud-resource-manager
cd cloud-resource-manager
cp .env.example .env
docker compose up --build
```

| URL | What you see |
|---|---|
| `http://localhost:8000/` | Home page |
| `http://localhost:8000/dashboard/ui` | Live dashboard |
| `http://localhost:8000/docs` | Interactive Swagger UI |
| `http://localhost:8000/cost/rates` | Live Azure pricing |

No Postgres or external services required — SQLite starts automatically.

**Without Docker:**

```bash
pip install -r requirements.txt
uvicorn app.main:app --reload
```

---

## Populating test data

The dashboard is empty on a clean install. Run these curl commands to create a realistic dataset:

```bash
BASE=https://cloud-resource-manager-n2f4.onrender.com
# For local: BASE=http://localhost:8000

# 1. Provision resources across teams and types
curl -s -X POST "$BASE/resources/" -H "Content-Type: application/json" -d \
  '{"name":"prod-api-vm","type":"vm","owner":"alice@example.com","region":"us-east-1","ttl_hours":720,"policy_tags":{"env":"prod","cost-centre":"eng-platform"}}' | python3 -m json.tool

curl -s -X POST "$BASE/resources/" -H "Content-Type: application/json" -d \
  '{"name":"ml-training-db","type":"database","owner":"bob@example.com","region":"eu-west-2","ttl_hours":48,"policy_tags":{"env":"staging","cost-centre":"data-science"}}' | python3 -m json.tool

curl -s -X POST "$BASE/resources/" -H "Content-Type: application/json" -d \
  '{"name":"log-archive-bucket","type":"bucket","owner":"carol@example.com","region":"ap-southeast-1","policy_tags":{"env":"prod","cost-centre":"finops"}}' | python3 -m json.tool

curl -s -X POST "$BASE/resources/" -H "Content-Type: application/json" -d \
  '{"name":"resize-function","type":"function","owner":"dave@example.com","region":"us-east-1","ttl_hours":2,"policy_tags":{"env":"dev","cost-centre":"ml-infra"}}' | python3 -m json.tool

curl -s -X POST "$BASE/resources/" -H "Content-Type: application/json" -d \
  '{"name":"staging-db","type":"database","owner":"alice@example.com","region":"us-east-1","policy_tags":{"env":"staging","cost-centre":"eng-platform"}}' | python3 -m json.tool

# 2. Set budgets per cost-centre
curl -s -X POST "$BASE/cost/budgets?cost_centre=eng-platform&monthly_limit=500&alert_threshold=0.8"
curl -s -X POST "$BASE/cost/budgets?cost_centre=data-science&monthly_limit=1000&alert_threshold=0.75"
curl -s -X POST "$BASE/cost/budgets?cost_centre=finops&monthly_limit=200&alert_threshold=0.9"

# 3. Stop one resource to show lifecycle transitions in the audit log
# Replace <id> with an actual resource id from step 1 output
# curl -s -X PATCH "$BASE/resources/<id>/policy" -H "Content-Type: application/json" -d '{"status":"stopped"}'
```

Then refresh `/dashboard/ui` — the charts and audit feed will populate.

---

## Running tests

```bash
pip install pytest httpx
pytest tests/ -v
```

The test suite uses a separate `test_resources.db` file; it drops and recreates tables before each test so runs are fully isolated.

---

## Load testing with Locust

```bash
pip install locust
locust -f tests/locustfile.py --host https://cloud-resource-manager-n2f4.onrender.com
```

Then open **http://localhost:8089**, set users (e.g. 20) and spawn rate (5/s), and click **Start swarming**.

For a headless 60-second run with CSV output:

```bash
mkdir -p results
locust -f tests/locustfile.py \
  --host https://cloud-resource-manager-n2f4.onrender.com \
  --headless -u 20 -r 5 --run-time 60s \
  --csv results/load_test
```

Results are written to `results/load_test_stats.csv` and `results/load_test_failures.csv`.

---

## Configuration

| Variable | Default | Description |
|---|---|---|
| `DATABASE_URL` | `sqlite:///./resources.db` | SQLite (default) or Postgres connection string |
| `MASTER_API_KEY` | `dev-master-key-change-me-please` | Bootstrap key — change this in production |
| `ALERT_WEBHOOK_URL` | _(unset)_ | Slack / Teams / Discord webhook for budget alerts |

Copy `.env.example` to `.env` and edit before running locally.

---

## Design decisions

**SQLite over Postgres by default** — eliminates external dependencies for local development and free-tier deployment. Postgres is fully supported by switching `DATABASE_URL`; nothing else changes. In production you would use managed Postgres or Aurora.

**Azure Retail Pricing API over AWS** — the Azure pricing API is completely public (no account, no API key, filtered JSON responses of a few KB). The AWS pricing JSON is 500 MB+, which crashes free-tier deployments and makes local development painful.

**APScheduler over a cron job** — runs inside the same process as the API server, keeping the deployment a single container with no external scheduler. The trade-off is that it ties TTL enforcement to API uptime; in a production system you would use a managed scheduler (AWS EventBridge, GCP Cloud Scheduler) for reliability.

**NumPy linear regression for forecasting** — `polyfit` on cumulative resource counts gives a growth rate without introducing a heavy ML dependency. It is a straight-line fit, which is accurate enough for 7–90-day projections on typical cloud environments but would underfit seasonal workloads.

**API key auth over OAuth2** — FinOps tooling is typically invoked by CI pipelines and curl, not browsers. API keys are simpler to issue, audit and rotate in that context. The keys are stored as SHA-256 hashes; rainbow-table attacks are impractical against random 256-bit secrets.

---

## Personal contribution

I designed and implemented the full backend: resource lifecycle state machine, TTL enforcement scheduler, Azure pricing integration, cost forecasting, budget alert system, audit logging, API key authentication, Prometheus instrumentation, Chart.js dashboard, and CSV export. The project uses FastAPI, SQLAlchemy, APScheduler, NumPy, and docker-compose as external dependencies.

---

## Limitations and future work

- **Management plane only** — does not provision real cloud infrastructure; extend with provider SDKs (Boto3, Azure SDK) to add that layer.
- **SQLite concurrency** — SQLite has write-lock contention under high concurrency; use Postgres in production.
- **APScheduler reliability** — TTL enforcement is tied to API uptime; a managed scheduler is more robust.
- **No RBAC** — the API key system has no role or scope concept; all valid keys have full access.
- **Forecasting accuracy** — linear regression works well for steady-state usage but underestimates cost spikes.

---

## License

[MIT](LICENSE) — free to use, modify and distribute with attribution.
