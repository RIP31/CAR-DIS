# Deployment (Vercel + Supabase)

CAR-DIS deploys as one Vercel project with two services (`vercel.json`):

- `/api/*` → FastAPI (`backend/app/main.py`, Python 3.12, `backend/.python-version`)
- everything else → the Vite/React build (`frontend/`)

Because both are served from the same origin, the session cookie works
without CORS and the browser never sees a token.

Nothing in this repository deploys automatically. Every step below is a
manual action for the project owner.

## 1. Before the first production deploy

| # | Action | Where |
|---|---|---|
| 1 | **Rotate the Supabase database password** (the old one is in git history; see `SECURITY.md`). | Supabase → Project Settings → Database → Reset database password |
| 2 | Back up the database. | Supabase → Database → Backups |
| 3 | Create a Redis database for rate limiting and copy its `rediss://` URL. | Upstash (or any Redis reachable from Vercel) |
| 4 | Create a Resend API key and verify the sending domain. | Resend dashboard |
| 5 | Create a **public** Storage bucket named `vehicle-images` (optional, for uploads). Restrict allowed MIME types to `image/jpeg, image/png, image/webp` and the size to 4 MB. | Supabase → Storage |
| 6 | Generate `JWT_SECRET_KEY` and `PII_ENCRYPTION_KEY` (commands in `ENVIRONMENT_VARIABLES.md`). Store both in a password manager: losing the PII key makes encrypted ID numbers unreadable. | your machine |
| 7 | Set the environment variables below for **Production** (and separately for Preview, with different secrets and ideally a separate database). | Vercel → Settings → Environment Variables |
| 8 | Run the database migration, PII encryption and admin bootstrap. | `DATABASE_MIGRATIONS.md` |
| 9 | Deploy, then run the smoke test below. | Vercel |

### Minimum production variables

```
APP_ENV=production
DATABASE_URL=<Supabase transaction pooler URL, port 6543>
JWT_SECRET_KEY=<random, 64+ chars>
PII_ENCRYPTION_KEY=<base64 32-byte key>
REDIS_URL=<rediss://...>
EMAIL_PROVIDER=resend
RESEND_API_KEY=<key>
EMAIL_FROM=CAR-DIS <no-reply@your-domain>
FRONTEND_BASE_URL=https://<your-domain>
CORS_ORIGINS=https://<your-domain>
```

Optional: `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `SENTRY_DSN`.
Leave `APP_DEBUG`, `DOCS_ENABLED`, `AUTO_CREATE_SCHEMA` unset.

If anything required is missing or unsafe, the API fails to start and the
Vercel function log lists every problem (values are never printed). This is
intentional: the app must not run with insecure defaults.

### Supabase connection strings

- **Runtime (`DATABASE_URL`)**: transaction pooler,
  `postgresql://postgres.<ref>:<password>@aws-0-<region>.pooler.supabase.com:6543/postgres`.
  The app detects port 6543, disables prepared statements (required by the
  pooler) and opens one connection per request (`DB_POOL_MODE=null`).
- **Migrations (`MIGRATION_DATABASE_URL`)**: session pooler (same host, port
  5432) or the direct connection. Used only from your shell.
- SSL: `sslmode=require` is added automatically for non-local hosts.

## 2. Smoke test after deploy

1. `GET https://<domain>/api/health` returns `{"status":"healthy"}`.
2. `https://<domain>/docs` and `/openapi.json` return 404.
   Deep links load the app: open `https://<domain>/login` and
   `https://<domain>/reset-password?token=x` directly (not by clicking) and
   refresh; both must render the page, not Vercel's `NOT_FOUND`. The
   frontend service's `rewrites` in `vercel.json` provide this fallback.
3. Response headers on `/` include `Content-Security-Policy`,
   `Strict-Transport-Security` and `X-Content-Type-Options: nosniff`.
4. Register a new account: you receive a verification email; the account is a
   normal customer.
5. Sign in: the browser stores `cardis_session` (HttpOnly, Secure) and
   `cardis_csrf` cookies; nothing is written to `localStorage`.
6. Reserve a vehicle: stock drops by one. Cancel it from My Reservations:
   stock returns.
7. As the admin: open a reservation, reveal identity documents (check the
   Vercel log for an `pii_identity_viewed` audit line), move it through a
   few stages, upload a vehicle image.
8. Sign in with a wrong password 11 times within a minute: the 11th attempt
   returns HTTP 429.

## 3. Rollback

- **Application**: Vercel → Deployments → promote the previous deployment.
  The new code is backward compatible with the migrated schema, but the
  *old* code is **not** compatible with schema `0003+` (numeric/date types,
  JSON timeline) or with encrypted identity fields. Roll the application
  back only together with the database (restore the backup), or roll
  forward with a fix.
- **Database**: restore the backup taken before migrating (preferred) or
  follow the downgrade notes in `DATABASE_MIGRATIONS.md`.

## 4. Operations

- **Logs**: JSON lines in the Vercel function log, each with a `request_id`
  that is also returned in the `X-Request-ID` response header.
- **Errors**: set `SENTRY_DSN` to receive exceptions (no request bodies,
  cookies or user data are sent).
- **Alerts worth setting up**: `rate_limit_backend_error` (Redis
  unreachable; limits fail open), `password_reset_email_failed` /
  `verification_email_failed`, HTTP 5xx rate.
- **Key rotation**: see `SECURITY.md`.

## 5. Known limitations

- The catalogue endpoint returns up to 500 vehicles per request and the
  catalogue page filters client-side. Beyond a few hundred vehicles, switch
  the page to server-side search (`/api/vehicles/search` already paginates).
- PostgreSQL-specific behaviour (row locks under real concurrency, JSONB,
  type conversions in migration `0003`) is exercised in CI against
  PostgreSQL 16; rehearse the production migration on a copy as described.
- Email delivery depends on Resend; failures are logged and the user sees
  the same neutral message.
