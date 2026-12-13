# CAR-DIS backend

FastAPI + SQLAlchemy 2.0 + Alembic, deployed as a Vercel Python function.
Full documentation lives in [`../docs`](../docs):

- [API reference](../docs/API.md)
- [Environment variables](../docs/ENVIRONMENT_VARIABLES.md)
- [Database migrations](../docs/DATABASE_MIGRATIONS.md)
- [Deployment](../docs/DEPLOYMENT.md)
- [Security](../docs/SECURITY.md)

## Local setup

```powershell
python -m venv .venv
.venv\Scripts\activate            # macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt
copy .env.example .env            # placeholders only; generate the keys it describes
python -m alembic upgrade head
python -m app.scripts.create_admin --email you@example.com --name "Admin"
python -m uvicorn app.main:app --reload --port 8000
```

Interactive docs: http://localhost:8000/docs (development only).

## Layout

```
app/
  api/            HTTP routes (thin: validation, auth, status codes)
  core/           settings, database, security, crypto, rate limiting,
                  sessions/CSRF, logging, middleware, error handlers
  domain/         reservation state machine
  models/         SQLAlchemy models
  repositories/   queries
  schemas/        Pydantic request/response models
  services/       business logic (inventory, reservations, accounts, email, storage)
  scripts/        create_admin, encrypt_pii (run manually)
  tests/          pytest suite
alembic/          migrations (the only way the schema changes)
```

## Tests

```powershell
python -m pytest                    # SQLite, with coverage
python -m alembic check             # model/migration drift
python -m pip_audit -r requirements.txt
```

To run against PostgreSQL, set `DATABASE_URL` and `TEST_MIGRATION_DATABASE_URL`
to two empty PostgreSQL databases first.

## Dependencies

`requirements.txt` holds the pinned production dependencies installed by
Vercel; `requirements-dev.txt` adds test and audit tools. Update both
together and run the full test suite.
