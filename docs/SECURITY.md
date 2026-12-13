# Security

This document describes the security model of CAR-DIS, the incident that
must be closed before going live, and how to rotate secrets.

## 1. Open incident: database password in git history

The Supabase connection string, **including its password**, was committed in
`backend/.env.example` in commit `303284c` ("Switch backend from SQLite to
PostgreSQL (Supabase)", 2026-07-11). The file now contains placeholders only,
but the old value remains in the repository history and in any clone or
fork. **Treat that password as compromised.**

Required actions (manual, owner only):

1. **Rotate the password now**: Supabase → Project Settings → Database →
   *Reset database password*. Update `DATABASE_URL` in Vercel and in your
   local `backend/.env`. Rotation is what actually closes the exposure;
   rewriting history does not, because the value may already be copied.
2. **Review access**: Supabase → Logs → Postgres for connections you do not
   recognise since 2026-07-11. If in doubt, also rotate the project's API
   keys (Project Settings → API).
3. **Optionally purge it from history** (destructive, rewrites every commit
   hash, requires a force push, so it was *not* done by the hardening work):
   ```powershell
   pip install git-filter-repo
   # replacements.txt contains one line:  <the-old-password>==>REDACTED
   git filter-repo --replace-text replacements.txt
   git push --force --all; git push --force --tags
   ```
   Delete `replacements.txt` afterwards. Everyone must re-clone. GitHub may
   still serve the old commit through cached views or pull-request refs; ask
   GitHub Support to purge them. If the repository is public, consider it
   indexed already: rotation (step 1) is what matters.

## 2. Security model

### Authentication and sessions
- Passwords: bcrypt (cost 12), at least 8 characters with a letter and a
  digit, at most 72 bytes. Login takes the same time for unknown accounts.
- Browser sessions use an **HttpOnly, Secure, SameSite=Lax** cookie
  (`cardis_session`, path `/api`) holding a short-lived JWT (30 minutes by
  default). JavaScript never sees the token.
- **CSRF**: state-changing cookie requests must echo the `cardis_csrf` cookie
  in the `X-CSRF-Token` header (double-submit). Bearer-token API clients are
  not affected.
- Tokens carry a version number. Changing a user's role, resetting or
  changing the password increments it and immediately revokes every
  existing session of that user.
- Authorization always uses the role stored in the database, never the role
  claimed in the token.
- Password reset and email verification use single-use random tokens; only
  their SHA-256 hash is stored, they expire (30 minutes / 48 hours) and only
  the newest link is valid. The forgot-password response never reveals
  whether an account exists.

### Authorization
- Public registration always creates a customer. Administrators are created
  with `python -m app.scripts.create_admin` or by another administrator
  (`POST /api/admin/users`, `PATCH /api/admin/users/{id}/role`). The last
  administrator cannot be demoted.
- Customers can only read and cancel their own reservations (reading
  another customer's returns 403, cancelling it returns 404). Every admin
  endpoint requires the admin role (403 otherwise).
- The React route guards are for navigation only; the API enforces every rule.

### Personal data
- Government ID numbers, driving licence numbers and dates of birth are
  encrypted at rest with AES-256-GCM (`PII_ENCRYPTION_KEY`), and masked in
  every API response (`****1234`, `1990-**-**`).
- Unmasked values are available only to administrators through
  `GET /api/admin/purchases/{id}/identity`; every access is written to the
  audit log (`pii_identity_viewed`, with the admin id and reservation id).
- Logs redact tokens, passwords, emails, long digit sequences and database
  URLs. Sentry, if enabled, is configured not to send personal data. The
  frontend never logs request bodies or headers.

### Abuse protection
- Rate limits (Redis-backed, shared across serverless instances): login per
  IP and per account, registration, password reset/verification and the
  public callback form. Responses use HTTP 429 with `Retry-After`.
- Request validation rejects unknown enum values, out-of-range numbers,
  overlong strings and malformed dates; errors never echo the submitted input.
- Image uploads (admin only) are checked by their file signature (JPEG, PNG,
  WebP), limited to 4 MB and stored under random names.

### Transport and browser hardening
- HSTS (2 years, includeSubDomains), `Content-Security-Policy` (no inline
  scripts, no framing), `X-Content-Type-Options: nosniff`,
  `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy`,
  `X-Frame-Options: DENY`, `Cross-Origin-Opener-Policy: same-origin`.
  The API sets them itself; `vercel.json` sets them for the frontend.
- Personal API responses are `Cache-Control: no-store`.
- Interactive API docs are disabled in production.
- CORS allows only configured origins (never `*`).

### Data integrity
- Stock changes use row locks plus a conditional update, so concurrent
  reservations cannot oversell. Database CHECK constraints forbid negative
  stock and non-positive prices.
- Reservation status changes follow an explicit state machine; cancelling or
  rejecting returns stock exactly once.

### Supply chain
- Python and npm dependencies are pinned (`requirements.txt`,
  `package-lock.json`); development tools are kept out of production.
- CI runs `pip-audit` and `npm audit` on every push and pull request;
  Dependabot proposes weekly updates.

## 3. Secret rotation

| Secret | How to rotate | Effect |
|---|---|---|
| `JWT_SECRET_KEY` | Set a new random value in Vercel and redeploy. | Everyone is signed out. |
| `PII_ENCRYPTION_KEY` | Move the current key to `PII_ENCRYPTION_OLD_KEYS`, set a new key, redeploy, then run `python -m app.scripts.encrypt_pii` to re-encrypt. Remove the old key only after the script reports 0 rows to update. | None for users. |
| Database password | Reset in Supabase, update `DATABASE_URL` (and your local `.env`), redeploy. | Brief connection errors during the switch. |
| `RESEND_API_KEY`, `SUPABASE_SERVICE_ROLE_KEY`, Redis token | Create a new key in the provider, update Vercel, redeploy, revoke the old key. | None. |

## 4. Reporting a vulnerability

Please report security issues privately to the repository owner rather than
opening a public issue.
