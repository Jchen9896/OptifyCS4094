# OptifyCS4094

Portfolio optimization for retail investors (CS 4094).

## For agents

Before writing or changing code, read the project steering docs in [`steering_docs/`](steering_docs/).

- **Coding style (required):** [`steering_docs/coding-style.md`](steering_docs/coding-style.md) — follow these conventions for all feature work unless a deviation is explicitly justified.
- Architecture: [`steering_docs/architecture.md`](steering_docs/architecture.md)
- API notes: [`steering_docs/api.md`](steering_docs/api.md)
- Decisions: [`steering_docs/decisions/`](steering_docs/decisions/)

Agents must not edit `steering_docs/coding-style.md` itself.

## Stack

| Service | Development setup | URL |
| --- | --- | --- |
| PostgreSQL | Docker Compose container + named volume | localhost:5432 |
| Redis | Docker Compose container, memory only (optional cache) | localhost:6379 |
| FastAPI | Docker Compose container, connected to PostgreSQL and Redis | http://localhost:8000 |
| React + Vite | Run locally with `npm run dev` | http://localhost:5173 |

Vite proxies `/api` to FastAPI. After Compose and Vite are running, http://localhost:5173 shows a setup page that reports whether the API and PostgreSQL are reachable.

## Prerequisites

- Node.js 18+
- Docker Desktop, running before Compose

A local Python venv is optional (tests / host-side scripts). Day-to-day API work uses the Compose `api` service.

## Run locally

**1. Copy environment variables** (from the repo root)

```bash
cp .env.example .env
```

On PowerShell: `Copy-Item .env.example .env`.

Fill in the three Clerk values in the root `.env`:

- `VITE_CLERK_PUBLISHABLE_KEY` is the publishable key from Clerk API Keys.
- `CLERK_ISSUER` is the Frontend API URL from Clerk Domains.
- `CLERK_JWT_KEY` is the full PEM public key from API Keys → Show JWT public key → PEM Public Key. Put the multiline key between single quotes.

In the Clerk development dashboard, enable email/password with email verification and Google sign-in. Under Configure → Sessions → Customize session token, set the claims JSON to `{ "email": "{{user.primary_email_address}}", "name": "{{user.full_name}}", "picture": "{{user.image_url}}" }` and save. Community treats `name` and `picture` as optional. Missing or invalid names display as `Member`; pictures use only the configured Clerk image hosts. The Clerk secret key is not used. Teammates can use the same three public values in their own ignored root `.env`.

To use optional usernames, open Clerk → User & authentication → Username. Enable username sign-in and allow users to change their username. Keep email/password and Google enabled, and do not require a username at sign-up. In Optify, users can add a username in Settings. Existing users can continue to sign in with email or Google. Username sign-in requires a password on that Clerk account.

For the Assistant (Decision 013), also set `GEMINI_API_KEY` in `.env`.

**2. Start PostgreSQL, Redis, and FastAPI**

```bash
docker compose up -d --build
docker compose exec api alembic upgrade head
docker compose exec api python -m app.chat.ingest
```

This starts `optify-db` (pgvector Postgres), `optify-redis`, `optify-api`, and `optify-worker`. Database files persist in the `optify_pgdata` volume. Redis caches Yahoo Finance and Gemini results in memory only (Decision 015). If Redis stops, the API calls those services directly. The ingest command embeds Learn articles into `knowledge_chunks` (re-run after article changes).

The worker embeds Community posts and replies so the Assistant can search them (Decision 017). Writes queue a job in `community_embedding_jobs`; the worker picks it up within a few seconds. Migration `20261130_0009` queues all existing posts and replies, so no backfill command is needed. Without `GEMINI_API_KEY` the worker idles and jobs wait; restart it after setting the key (`docker compose restart worker`). Jobs that fail 8 times stay in the table with `last_error`.

If `CREATE EXTENSION vector` fails on an old volume created with plain `postgres:16`, recreate the DB volume once (`docker compose down -v` wipes local DB data) and run upgrade + ingest again.

- Health check: http://localhost:8000/api/health (`cache` shows `reachable`, `unreachable`, or `disabled`)
- Docs: http://localhost:8000/docs

Compose mounts `backend/app` into the API container and runs uvicorn with `--reload`, so edits under `backend/app/` (routes, services, schemas, models) reload automatically. New route modules still need to be registered in `backend/app/api/router.py` with `include_router(...)`.

Rebuild the API image only when dependencies or the Dockerfile change:

```bash
docker compose up -d --build api
```

**3. Start the frontend** (from `frontend/`)

```bash
npm install
npm run dev
```

Open http://localhost:5173. The setup page should show **API reachable** and **Database reachable**.

### Optional: full-stack demo container

When you want the frontend in Compose too (demos / deployment-style run):

```bash
docker compose --profile demo up -d --build
```

Then open http://localhost:8080. Day-to-day UI work should still use Vite on the host for faster hot reload. Both paths read the same root `.env`.

### Optional: connect Charles Schwab (HTTPS callback)

Schwab sends the browser back to `PUBLIC_API_BASE_URL/api/brokerage-credentials/schwab/callback` after you approve access. Schwab accepts only HTTPS for this address, but the API container speaks plain HTTP. Without an HTTPS front, the browser shows `ERR_SSL_PROTOCOL_ERROR` and the app does not save the tokens.

The `schwab` Compose profile adds a small Caddy proxy that answers on HTTPS and forwards to the API. It takes host port 8000, so the plain API moves to port 8001.

1. In the root `.env`, set `API_PORT=8001`. Keep `PUBLIC_API_BASE_URL=https://127.0.0.1:8000` and `FRONTEND_APP_URL=http://127.0.0.1:5173`.
2. Start the stack with the profile:

   ```bash
   docker compose --profile schwab up -d
   ```

3. Start Vite with the proxy pointed at the plain API and bound to `127.0.0.1`, because Schwab returns you to `http://127.0.0.1:5173/settings`. On PowerShell:

   ```powershell
   $env:API_PROXY_TARGET = "http://127.0.0.1:8001"
   npm run dev -- --host 127.0.0.1
   ```

4. In the Schwab Developer Portal, register `https://127.0.0.1:8000/api/brokerage-credentials/schwab/callback` as the callback URL of your app. Settings shows this address.
5. In Settings, save your App Key and App Secret, then select **Authorize**. After you approve access, the browser warns that the certificate is not trusted. This is expected, because Caddy makes the certificate on your computer. Select **Advanced**, then continue to `127.0.0.1`. Do this quickly, because the Schwab authorization code expires soon. The app then returns you to Settings.

The proxy keeps its certificate authority in the `schwab_caddy_data` volume. Do not remove this volume if you trust the certificate in your system. Orders sent through Trade are real orders (see Decision 018).

### Optional: host Python venv

You do **not** need a host venv to run the API. Compose builds the API image and installs Python dependencies inside the `optify-api` container.

Create a local venv only if you want to run pytest or host-side scripts (`scripts/check_db.py`) on your machine:

```bash
cd backend
python -m venv .venv
.venv\Scripts\activate
pip install -e .
pytest
```

Confirm the DB from the repo root:

```bash
backend\.venv\Scripts\python scripts\check_db.py
```

## Configuration

| Variable | Purpose | Default |
| --- | --- | --- |
| `POSTGRES_USER` / `POSTGRES_PASSWORD` / `POSTGRES_DB` | Database credentials | `optify` |
| `DATABASE_URL` | Host-side SQLAlchemy URL (`localhost`) | `postgresql+psycopg2://optify:optify@localhost:5432/optify` |
| `CORS_ORIGINS` | Allowed browser origins | `http://localhost:5173,http://127.0.0.1:5173,http://localhost:8080,http://127.0.0.1:8080` |
| `API_PORT` | Published FastAPI port | `8000` |
| `FRONTEND_PORT` | Published demo frontend port | `8080` |
| `REDIS_URL` | Host-side Redis URL. Empty disables the cache | empty |
| `REDIS_PORT` / `REDIS_MAXMEMORY` | Published Redis port and memory limit | `6379` / `256mb` |
| `CACHE_*_TTL_SECONDS` | Cache time to live for ticker data, search, ticker not found, and embeddings | `3600`, `600`, `60`, `86400` |

Inside Compose, the API uses hostnames `db` and `redis` instead of `localhost`. Commit `.env.example` only. Keep `.env` local.

## Import brokerage holdings

In **Portfolio manager**, select **Charles Schwab** or **Interactive Brokers**, then click **Import CSV**. Review the draft before you save it. To try Interactive Brokers without an account, use the [fictional sample CSV](frontend/src/features/portfolio/fixtures/ibkr-positions-example.csv). It loads AAPL and MSFT at 60% and 40%, with an initial portfolio value of $850.

For your own Interactive Brokers report, open **Performance & Reports → Flex Queries** in Client Portal. Create an **Activity Flex Query** with only **Open Positions**. Select one account, a period that gives one report date, and **CSV**. Include column headers. Turn off head and trailer records and section codes and line descriptors. Use **Summary** as the level of detail and keep the default date format.

Select **Account ID**, **Report Date**, **Level of Detail**, **Asset Class**, **Currency**, **Side**, **Symbol**, **Quantity**, and **Position Value**. Include **Description** for asset names and **Cost Basis Money** for the initial value. If any imported row lacks a positive cost basis, the importer uses the total market value. It reports skipped positions and imports only long stock and ETF holdings in USD. See the [Interactive Brokers reporting guide](https://www.ibkrguides.com/reportingreference/reportguide/open%20positionsfq.htm).

## Save and load portfolios

Each signed-in user can choose Light or Dark in Settings. Clerk saves this display preference for that account. New accounts start in Light mode.

The setup page has Save, Find, and Load controls. Sign-in creates a local user account when that account first uses a saved portfolio.
Save creates a new portfolio; a name must be unique for that user. Load restores
the saved allocation, quantities, dates, prices, and analysis settings. Load
prices before saving a portfolio with assets. An empty portfolio can also be saved.

To run analysis, add at least two assets, load their historical prices, set weights to 100%, and use a positive initial value. With two assets, set the maximum weight to at least 50%.

Create new portfolio clears the setup form. It does not delete saved portfolios.
Portfolios saved without setup inputs are still readable through the API.

Run the frontend portfolio client tests with Node.js 22.18 or newer:

```bash
cd frontend
node --test tests/portfolio/portfolioApi.test.ts
```

## Tests

Backend tests live in `backend/tests/` (`unit/`, `integration/`, `fixtures/`). Frontend tests live in `frontend/tests/`, grouped by feature.

Use the optional host venv above, then from `backend/`:

```bash
pytest
```

Test modules are placeholders until calculation, market data, and portfolio behavior is implemented.
