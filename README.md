# Cloud Resource Manager

[![Live Demo](https://img.shields.io/badge/Live%20Demo-dashboard-brightgreen)](https://cloud-resource-manager-n2f4.onrender.com/dashboard/ui)
[![API Docs](https://img.shields.io/badge/API-Swagger%20docs-blue)](https://cloud-resource-manager-n2f4.onrender.com/docs)
[![CI](https://img.shields.io/github/actions/workflow/status/ad-kat/cloud-resource-manager/ci.yml?label=tests)](https://github.com/ad-kat/cloud-resource-manager/actions)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

> A cloud resource management and FinOps platform with automated lifecycle policies, Azure pricing integration, budget forecasting, audit logging, REST APIs, and Prometheus observability.

**[Live demo](https://cloud-resource-manager-n2f4.onrender.com) · [API docs (Swagger)](https://cloud-resource-manager-n2f4.onrender.com/docs) · [Live pricing rates](https://cloud-resource-manager-n2f4.onrender.com/cost/rates)**

![Demo: JWT auth, creating resources, live dashboard update](docs/demo.gif)

---

## What problem it solves

Cloud environments often accumulate resources that nobody is using anymore. A forgotten VM, an idle database, or a bucket full of old test data can quietly keep adding to the monthly bill.

This project helps track those resources from creation to deprovisioning. It can automatically stop resources when their TTL expires, estimate monthly spending by department, and alert teams when a budget threshold is crossed. The overall design follows patterns used by production FinOps tools such as Kubecost and Infracost.

**Scope note:** This is a management plane simulation. It tracks and manages representations of cloud resources stored in a database rather than directly provisioning or destroying infrastructure through cloud provider APIs. Azure is integrated only for real-time pricing data through the public Azure Retail Pricing API, which does not require an account.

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

A resource moves through four lifecycle states. Every transition is recorded in the append-only `events` audit table, which keeps the full history available for inspection.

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

The API uses **JWT Bearer authentication** with HS256. Write operations such as `POST`, `PATCH`, and `DELETE` on `/resources` require a valid token. Read-only routes and cost and dashboard endpoints remain public.

**Flow:**
1. Register a service account and receive a `client_id` and `client_secret`. The secret is shown only once.
2. Exchange those credentials for a signed JWT with a 1-hour expiry.
3. Include the token as `Authorization: Bearer <token>` when calling protected endpoints.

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

For local development, the master credentials in `.env` (`MASTER_CLIENT_ID` / `MASTER_CLIENT_SECRET`) can be used to skip registration and request a token directly. Before deploying to production, set `JWT_SECRET_KEY` to a long, randomly generated value.

---

## Database schema

The application uses four tables, all created by `init_db()` during startup:

| Table | Purpose | Key columns |
|---|---|---|
| `resources` | Resource inventory | `id`, `name`, `type`, `status`, `owner`, `policy_tags` (JSON), `cost_per_hr`, `ttl_hours` |
| `events` | Append-only audit log | `id`, `resource_id`, `action`, `actor`, `detail`, `occurred_at` |
| `budget_alerts` | Per-cost-centre spend limits | `cost_centre` (unique), `monthly_limit`, `alert_threshold` |
| `service_accounts` | JWT credential store | `id`, `name`, `secret_hash`, `is_active` |

SQLite is used by default. To switch to Postgres, set `DATABASE_URL`. No application code changes are required.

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

Full interactive documentation, including request and response examples, is available at **[/docs](https://cloud-resource-manager-n2f4.onrender.com/docs)**.

---

## Running locally

**Prerequisites:** Docker and docker-compose, or Python 3.12+ with pip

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

You do not need Postgres or any external service to get started. SQLite starts automatically.

**Without Docker:**

```bash
pip install -r requirements.txt
uvicorn app.main:app --reload
```

---

## Populating test data

A clean installation starts with an empty dashboard. There are two ways to populate it:

- **Automatic:** Set `SEED_DEMO_DATA=true`. When the application starts with an empty database, it creates 7 demo resources, their audit events, and 3 budgets. The data is backdated across 12 days so that the forecasting feature has a visible trend. The live demo uses this option because the hosting environment has an ephemeral disk.
- **Manual:** Run the seed script against an active instance. The script authenticates using the master credentials and creates resources through the API.

```bash
./scripts/seed_demo.sh                    # http://localhost:8000
./scripts/seed_demo.sh https://your-host  # another instance
```

---

## Running tests

```bash
docker compose run --rm --user root -v "$(pwd)/tests:/app/tests" api pytest tests/ -v
```

You can also run the tests locally inside a virtual environment with `pip install -r requirements.txt && pytest tests/ -v`. The test suite uses a separate `test_resources.db` database and recreates its tables before every test.

---

## Load testing with Locust

```bash
pip install locust
locust -f tests/locustfile.py --host https://cloud-resource-manager-n2f4.onrender.com
```

Open **http://localhost:8089**, choose the number of users, such as 20, set a spawn rate, such as 5 users per second, and click **Start swarming**.

For a headless 60-second run with CSV output:

```bash
mkdir -p results
locust -f tests/locustfile.py \
  --host https://cloud-resource-manager-n2f4.onrender.com \
  --headless -u 20 -r 5 --run-time 60s \
  --csv results/load_test
```

The results are written to `results/load_test_stats.csv` and `results/load_test_failures.csv`.

---

## Configuration

| Variable | Default | Description |
|---|---|---|
| `DATABASE_URL` | `sqlite:///./resources.db` | SQLite (default) or Postgres connection string |
| `JWT_SECRET_KEY` | `dev-secret-change-me-in-production` | Signs JWTs. Set a long random value in production |
| `MASTER_CLIENT_ID` / `MASTER_CLIENT_SECRET` | `admin` / `dev-master-secret-change-me` | Bootstrap credentials for `/auth/token`. Change in production |
| `SEED_DEMO_DATA` | `false` | Load demo data on startup when the database is empty |
| `ALERT_WEBHOOK_URL` | _(unset)_ | Slack / Teams / Discord webhook for budget alerts |

Copy `.env.example` to `.env` and update the values before running the application locally.

---

## Design decisions

**SQLite over Postgres by default**

SQLite keeps local development and free-tier deployment simple because it does not require an external database service. Postgres is still fully supported by changing `DATABASE_URL`, with no other code changes required. For a production deployment, a managed Postgres service or Aurora would be a more appropriate choice.

**Azure Retail Pricing API over AWS**

The Azure Retail Pricing API is public and does not require an account or API key. It also returns small, filtered JSON responses. By comparison, the AWS pricing JSON can exceed 500 MB, which is difficult to work with on free-tier hosting and unnecessarily heavy for local development.

**APScheduler over a cron job**

APScheduler runs inside the same process as the API server, which keeps the entire application deployable as a single container without requiring a separate scheduler. The downside is that TTL enforcement depends on the API remaining online. In a larger production system, this work would be better handled by a managed scheduler such as AWS EventBridge or GCP Cloud Scheduler.

**NumPy linear regression for forecasting**

The forecasting layer uses `polyfit` on cumulative resource counts to estimate a growth rate without pulling in a large machine learning dependency. A straight-line fit is sufficient for basic 7, 30, and 90-day projections in relatively steady cloud environments. It would be less accurate for workloads with strong seasonal patterns or sudden spikes.

**API key auth over OAuth2**

FinOps tooling is often used through CI pipelines, scripts, and command-line tools rather than browser-based user sessions. API keys are straightforward to issue, audit, and rotate for that type of workflow. Keys are stored as SHA-256 hashes rather than plaintext, and randomly generated 256-bit secrets make rainbow-table attacks impractical.

---

## Personal contribution

I designed and built the backend end to end, including the resource lifecycle state machine, TTL enforcement scheduler, Azure pricing integration, cost forecasting, budget alerts, audit logging, API key authentication, Prometheus instrumentation, Chart.js dashboard, and CSV exports.

The project uses FastAPI, SQLAlchemy, APScheduler, NumPy, and docker-compose as its main external dependencies.

---

## Limitations and future work

- **Management plane only:** The system does not provision real cloud infrastructure. Provider SDKs such as Boto3 or the Azure SDK could be added to support actual resource creation and deletion.
- **SQLite concurrency:** SQLite can experience write-lock contention under high concurrency. A production deployment should use Postgres.
- **APScheduler reliability:** TTL enforcement currently depends on the API process being available. A managed scheduler would provide better reliability.
- **No RBAC:** Any valid JWT currently receives full write access. Roles and permission scopes have not yet been implemented.
- **Open registration:** `POST /auth/register` is unauthenticated, which means anyone can currently obtain a token. A production version should place registration behind the master credentials or another administrative control.
- **Ephemeral demo data:** The free-tier host does not provide persistent disk storage, so the live demo recreates its seed data after every restart using `SEED_DEMO_DATA`.
- **Forecasting accuracy:** Linear regression works reasonably well for steady resource growth but can underestimate sudden cost spikes.

---

## License

[MIT](LICENSE) - free to use, modify and distribute with attribution.