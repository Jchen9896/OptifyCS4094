# Decision 020 - Production deploy on one server

## Context

The app runs on one AWS EC2 instance (Amazon Linux 2023) with Docker. A public domain name comes from DuckDNS. Schwab needs an HTTPS callback on that name. The development Compose file uses `--reload`, source mounts, and published database and Redis ports. Those settings are not safe on a public server.

## Decision

- `compose.prod.yaml` runs the stack in production mode. It uses the API command without `--reload` and no source mounts.
- Only Caddy publishes ports (80 and 443). Postgres, Redis, the API, and the frontend container are reachable only inside the Docker network.
- `deploy/prod/Caddyfile` takes the domain from `DOMAIN`. Caddy gets and renews the HTTPS certificate. It sends all traffic to the frontend container. The frontend nginx forwards `/api/` to the API.
- Secrets and settings come only from the `.env` file on the server. Required values use `${VAR:?...}`, so Compose stops with a clear message when one is missing. No default password is used.
- The `.env` file is not in git. The server creates it by hand.

## Required values in the server `.env`

- `DOMAIN`, for example `optify-name.duckdns.org`
- `PUBLIC_API_BASE_URL`, `FRONTEND_APP_URL`, `CORS_ORIGINS`: all `https://` with the same domain (no trailing slash)
- `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`
- `CREDENTIALS_FERNET_KEY`: keep a copy outside the server
- `CLERK_ISSUER`, `CLERK_JWT_KEY`, `VITE_CLERK_PUBLISHABLE_KEY` (Clerk production instance)
- `GEMINI_API_KEY`

## Consequences

- Schwab callback: `https://<domain>/api/brokerage-credentials/schwab/callback`. Register this exact URL in the Schwab developer app.
- Clerk must allow the same domain on the production instance.
- Changing `VITE_CLERK_PUBLISHABLE_KEY` needs a rebuild of the frontend image (`--build`).
- The database lives in the `optify_pgdata` volume. Back it up before any change that removes volumes.
- The Caddy setup does not yet cover a second server or a managed database.
