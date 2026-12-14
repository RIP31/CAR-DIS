# Database migrations

The schema is managed **only** by Alembic (`backend/alembic/versions`). The
API never creates or alters tables in production (`AUTO_CREATE_SCHEMA` is
refused there).

| Revision | What it does |
|---|---|
| `0001_initial` | The schema exactly as the original application created it with `create_all`. |
| `0002_auth_and_pii` | `users.token_version` and `users.email_verified` (existing users are marked verified), index on `users.role`, wider identity columns for ciphertext. |
| `0003_data_integrity` | Clamps negative stock to 0; converts money to `NUMERIC`, visit/delivery dates to `DATE`, visit time to `TIME`, the timeline to JSON (`JSONB` on PostgreSQL); `description` to `TEXT`; CHECK constraints (stock ≥ 0, price > 0, quantity > 0); indexes for status, dates and notifications. Values that cannot be parsed become NULL and the original text is kept as a timeline note. |
| `0004_user_tokens` | Table for hashed, single-use password reset and email verification tokens. |
| `0005_purchase_status_length` | Narrows `purchases.status` to VARCHAR(22) on databases created before Alembic (refuses if any value is longer). |

`0001`–`0004` have working downgrades; `0005` only narrows a column and its
downgrade is a no-op. `0002` and `0003` downgrades refuse to run if
data would be truncated (ciphertext longer than 100 characters, descriptions
over 1000, timelines over 4000) instead of silently losing it.

## Connection used for migrations

Alembic reads `MIGRATION_DATABASE_URL`, falling back to `DATABASE_URL`. With
Supabase, run migrations through the **session pooler or direct connection
(port 5432)**, not the transaction pooler (6543): DDL and long transactions
need a session.

```powershell
cd backend
$env:APP_ENV = "production"   # or development for a local database
$env:MIGRATION_DATABASE_URL = "<session-pooler-url>"   # paste from Supabase; do not save it in a file
python -m alembic current
```

`APP_ENV=production` makes the settings check run too, so the other required
production variables must also be set in that shell, or use `APP_ENV=development`
with only `MIGRATION_DATABASE_URL` set (the URL decides which database is migrated).

## First migration of the existing production database

### Why a plain `stamp` does not work

The live database records revision **`2b43032d289b`**, which is not in this
repository. It comes from an earlier prototype (`tempbackend/`, git-ignored,
10–11 July 2026) whose migration sources were deleted:

`c0719dbe1983` (empty) → `a1b2c3d4e5f6` (users) → `b2c3d4e5f607` (vehicles)
→ `2b43032d289b` (vehicle year/fuel_type/transmission/description/image_url,
unique `ix_users_email`)

The other four tables were then created by the old `create_all()` at app
start-up, and the reservation columns were added to `purchases` afterwards.
The resulting schema matches `0001_initial` exactly (column for column, plus
harmless extra DEFAULTs and `purchases.status` as VARCHAR(50), which `0005`
aligns). So the right move is to tell Alembic the database is at
`0001_initial`. Alembic refuses `stamp` while the current revision is unknown
(`Can't locate revision identified by '2b43032d289b'`); `stamp --purge`
replaces the version row and touches nothing else.

This sequence was rehearsed on a restore of the production backup
(PostgreSQL 17, Supabase image): `upgrade head` and `alembic check` clean, all
rows kept, `encrypt_pii` verified by decrypting every value, and the new app
served every legacy row.

### Steps (once, in order, during a quiet period)

1. **Rotate the database password** (see `SECURITY.md`) and use the new one below.
2. **Back up**: Supabase → Database → Backups, or
   `supabase db dump` (roles, schema, data). Keep it off the repository.
3. **Rehearse on a restore of that backup**, never on production. With Docker:
   start `public.ecr.aws/supabase/postgres:17.x` bound to `127.0.0.1`, restore
   with `psql -U supabase_admin --single-transaction -v ON_ERROR_STOP=1
   -f roles.sql -f schema.sql -c "SET session_replication_role = replica" -f data.sql`,
   point `MIGRATION_DATABASE_URL`/`DATABASE_URL` at it and run steps 5–8 there.
4. **Stop writes**: pause the old deployment (or accept that it breaks after
   step 6: old code cannot read the migrated schema).
5. **Read-only checks on production** (session pooler, port 5432):
   ```powershell
   python -m alembic heads      # 0005_purchase_status_length
   ```
   and in the Supabase SQL editor: `select version_num from alembic_version;`
   must return exactly one row, `2b43032d289b`. If it returns anything else,
   stop: the schema is not the one this runbook was tested against.
6. **Re-base and upgrade** (writes):
   ```powershell
   python -m alembic stamp --purge 0001_initial
   python -m alembic upgrade head
   python -m alembic check      # must print: No new upgrade operations detected.
   ```
   Values that cannot be parsed as dates/times become NULL, with the original
   text kept in the reservation timeline ("N/A" and empty become NULL).
7. **Encrypt identity documents** (idempotent; needs the production
   `PII_ENCRYPTION_KEY`, the same value you put in Vercel):
   ```powershell
   python -m app.scripts.encrypt_pii --dry-run
   python -m app.scripts.encrypt_pii
   ```
8. **Administrator**: create yours, then review the existing `ADMIN` accounts
   (the old sign-up let anyone choose that role):
   ```powershell
   python -m app.scripts.create_admin --email owner@your-domain.com --name "Owner"
   ```
   ```sql
   select email, created_at from users where role = 'ADMIN' order by created_at;
   -- demote anything you do not recognise:
   update users set role = 'USER', token_version = token_version + 1 where email = '<unknown>';
   ```
9. Deploy the new application version (see `DEPLOYMENT.md`).

**Rollback** before step 9: restore the backup taken in step 2. After step 6
the old code no longer works with the schema, so roll forward instead of
redeploying it.

Steps 5–8 are never run automatically by CI or by the deployed app.

## Everyday workflow

```powershell
cd backend
# after changing a model:
python -m alembic revision --autogenerate -m "describe the change"
# review the generated file by hand, then:
python -m alembic upgrade head
python -m alembic check   # fails if models and migrations still differ
```

Rules:

- Review every autogenerated migration; autogenerate misses data moves and renames.
- Prefer additive, backward-compatible steps (add column → backfill → switch code → drop later).
- Never edit a migration that has run in production; add a new one.
- Keep downgrades working, and make them refuse rather than truncate data.

## Rollback

```powershell
python -m alembic downgrade -1          # one step
python -m alembic downgrade 0003_data_integrity
```

Downgrading past `0002` re-exposes plaintext columns only if you also run
the old application; encrypted values remain ciphertext. Prefer restoring
the backup taken in step 1 over downgrading a production database.

## Validation in CI

`.github/workflows/ci.yml` runs on PostgreSQL 16 for every push and pull request:
`alembic upgrade head`, `alembic check` (model drift), `alembic downgrade base`,
`alembic upgrade head`, plus the migration tests in
`backend/app/tests/test_migrations.py`, which also check that legacy rows
survive the type conversions.
