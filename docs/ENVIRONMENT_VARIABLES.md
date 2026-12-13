# Environment variables

All configuration is read by `backend/app/core/settings.py` and validated at
startup. In production the API **refuses to start** when a required value is
missing or unsafe, and lists every problem in the error. Nothing below is
needed by the frontend build: the browser talks to the API on the same origin.

Never commit real values. `backend/.env.example` contains placeholders only.
On Vercel, set these under **Project → Settings → Environment Variables**
(Production and, separately, Preview).

## Core

| Variable | Required in production | Default | Notes |
|---|---|---|---|
| `APP_ENV` | yes | `production` on Vercel, otherwise `development` | `development`, `test` or `production`. `development` is refused on Vercel. |
| `APP_DEBUG` | – | `false` | Must be `false` in production. |
| `APP_NAME` | – | `Car Dealership Inventory System API` | |
| `LOG_LEVEL` | – | `INFO` | |
| `LOG_JSON` | – | `true` in production | One JSON object per line; secrets, emails and long numbers are redacted. |
| `SENTRY_DSN` | – | empty | Optional error monitoring. Sent with `send_default_pii=False`. |
| `DOCS_ENABLED` | – | `false` in production | Enables `/docs`, `/redoc` and `/openapi.json`. |

## Database

| Variable | Required in production | Default | Notes |
|---|---|---|---|
| `DATABASE_URL` | yes | local SQLite file | PostgreSQL only in production. On Vercel use the Supabase **transaction pooler** (port 6543). `postgres://` URLs are accepted. `sslmode=require` is added for non-local hosts. |
| `MIGRATION_DATABASE_URL` | for migrations | falls back to `DATABASE_URL` | Used only by Alembic. Use the Supabase session pooler or direct connection (port 5432). |
| `DB_POOL_MODE` | – | `null` on Vercel/production, else `queue` | `null` opens one connection per request (right for serverless + pooler). |
| `DB_CONNECT_TIMEOUT` | – | `10` | Seconds. |
| `DB_STATEMENT_TIMEOUT_MS` | – | `15000` | Applied on direct connections (not through the transaction pooler). |
| `AUTO_CREATE_SCHEMA` | – | `false` | Development convenience only; refused in production. Use Alembic. |

## Authentication and sessions

| Variable | Required in production | Default | Notes |
|---|---|---|---|
| `JWT_SECRET_KEY` | yes | random per process in dev/test | At least 32 characters; sample and `<placeholder>` values are rejected. Generate: `python -c "import secrets;print(secrets.token_urlsafe(64))"`. Changing it signs everyone out. |
| `JWT_ALGORITHM` | – | `HS256` | `HS256`, `HS384` or `HS512`. |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | – | `30` | Also the session cookie lifetime. |
| `COOKIE_SECURE` | – | `true` in production | Must be `true` in production. |
| `COOKIE_SAMESITE` | – | `lax` | `lax`, `strict` or `none`. |
| `COOKIE_DOMAIN` | – | unset (host-only) | Leave unset unless the API is served from a sibling subdomain. |
| `CORS_ORIGINS` | recommended | localhost:3000 in development, none in production | Comma separated. `*` is refused. Not needed when the frontend and API share an origin (the default Vercel setup). |
| `FRONTEND_BASE_URL` | yes | `http://localhost:3000` | Used in email links. Must be `https://` in production. |
| `REQUIRE_EMAIL_VERIFICATION` | – | `true` in production | Blocks reservations from unverified accounts. |
| `PASSWORD_RESET_TOKEN_MINUTES` | – | `30` | |
| `EMAIL_VERIFICATION_TOKEN_HOURS` | – | `48` | |

## Personal data encryption

| Variable | Required in production | Default | Notes |
|---|---|---|---|
| `PII_ENCRYPTION_KEY` | yes | ephemeral in dev/test | Base64 32-byte key for AES-256-GCM. Generate: `python -c "import secrets,base64;print(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())"`. **Losing it makes encrypted ID numbers unreadable**: store a copy in a password manager. |
| `PII_ENCRYPTION_OLD_KEYS` | – | empty | Comma separated retired keys, still accepted for decryption during rotation. |

## Rate limiting

| Variable | Required in production | Default | Notes |
|---|---|---|---|
| `RATE_LIMIT_ENABLED` | – | `true` (except tests) | |
| `REDIS_URL` | yes (when enabled) | empty | Shared store, e.g. Upstash `rediss://…`. In-memory limits do not work on serverless, so production refuses to start without it. |
| `RATE_LIMIT_BACKEND` | – | `redis` if `REDIS_URL` set, else `memory` | |
| `TRUST_PROXY_HEADERS` | – | `true` on Vercel | Use `X-Real-IP`/`X-Forwarded-For` for the client address. Only enable behind a proxy you control. |
| `RATE_LIMIT_LOGIN` | – | `10/minute` | Per IP and per account. |
| `RATE_LIMIT_REGISTER` | – | `5/minute` | |
| `RATE_LIMIT_PASSWORD_RESET` | – | `5/15minute` | Forgot/reset/verify endpoints. |
| `RATE_LIMIT_CALLBACK` | – | `5/minute` | Public callback form. |

If Redis becomes unreachable the limiter **fails open** (requests are allowed
and `rate_limit_backend_error` is logged) so an outage of the cache does not
take the site down. Alert on that log line.

## Email

| Variable | Required in production | Default | Notes |
|---|---|---|---|
| `EMAIL_PROVIDER` | yes (`resend`) | `resend` if `RESEND_API_KEY` set, else `outbox` | `outbox` keeps mail in memory (development/tests only). |
| `RESEND_API_KEY` | yes | empty | Server-side only. |
| `EMAIL_FROM` | recommended | `CAR-DIS <no-reply@localhost>` | Must be a sender on a domain verified in Resend. |

## Image storage (Supabase Storage)

| Variable | Required in production | Default | Notes |
|---|---|---|---|
| `SUPABASE_URL` | for uploads | empty | `https://<project-ref>.supabase.co`. Without it, uploads return 503 and image URLs can still be pasted. |
| `SUPABASE_SERVICE_ROLE_KEY` | for uploads | empty | **Server-side only.** Never expose it to the browser or prefix it with `VITE_`. |
| `SUPABASE_STORAGE_BUCKET` | – | `vehicle-images` | Must be a public bucket. |
| `MAX_IMAGE_BYTES` | – | `4194304` (4 MiB) | Vercel caps request bodies at 4.5 MB. |

## CI

The GitHub Actions workflow needs **no secrets**: tests generate throwaway
JWT and encryption keys, and PostgreSQL runs as a disposable service
container. Do not add production credentials to repository secrets for CI.
