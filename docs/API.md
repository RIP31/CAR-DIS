# API reference

Base path: `/api`. JSON in and out. Interactive docs (`/docs`, `/redoc`,
`/openapi.json`) are available in development and disabled in production
unless `DOCS_ENABLED=true`.

## Conventions

**Authentication.** Browsers use the session cookie set by `POST /api/auth/login`;
every `POST`/`PUT`/`PATCH`/`DELETE` sent with that cookie must include the
`X-CSRF-Token` header with the value of the `cardis_csrf` cookie. Other
clients may send `Authorization: Bearer <access_token>` (from the login
response body) and need no CSRF header.

**Errors.** Every error has the same shape:

```json
{ "detail": "Vehicle out of stock", "code": "conflict" }
```

Validation errors (422) add a field list, without echoing the input:

```json
{ "detail": "quantity: Input should be less than or equal to 10", "code": "validation_error",
  "errors": [{ "field": "quantity", "message": "Input should be less than or equal to 10", "type": "less_than_equal" }] }
```

| Status | Meaning |
|---|---|
| 400 | Request understood but not acceptable (e.g. invalid/expired link, wrong current password, min price > max price). |
| 401 | Not signed in, or the session expired or was revoked. |
| 403 | Signed in but not allowed (wrong role, CSRF token missing, email not verified when required). |
| 404 | Not found (or not yours, for cancellations and notifications). |
| 409 | Conflict: out of stock, invalid status transition, duplicate email, last administrator. |
| 413 / 415 | Upload too large / not a JPEG, PNG or WebP image. |
| 422 | Validation error. |
| 429 | Rate limited; see `Retry-After`. |
| 503 | Database or a dependency temporarily unavailable; retry. |

**Pagination.** List endpoints accept `limit` and `offset` and still return a
JSON array; the total is in the `X-Total-Count` header (plus `X-Limit`,
`X-Offset`).

| Endpoint | Default limit | Max |
|---|---|---|
| `GET /api/vehicles`, `/api/vehicles/search` | 500 | 500 |
| `GET /api/purchases/my-purchases`, `GET /api/admin/purchases`, `GET /api/callbacks` | 100 | 200 |
| `GET /api/admin/users`, `GET /api/notifications` | 50 | 200 |

**Money and dates.** Prices are decimals with two places (sent as JSON
numbers). Dates are `YYYY-MM-DD`, times `HH:MM` (24h; `10:00 AM` is also
accepted on input), timestamps ISO 8601 UTC.

## Authentication — `/api/auth`

| Method & path | Auth | Description |
|---|---|---|
| `POST /register` | – | `{name, email, password}` → 201 user. Always creates a customer; sending a privileged `role` returns 403. Sends a verification email. Rate limited. |
| `POST /login` | – | `{email, password}` → `{access_token, token_type, expires_in}` and sets the session cookies. Rate limited per IP and per account. |
| `POST /logout` | – | 204, clears the session cookies. |
| `GET /me` | user | Current user (`id, name, email, role, email_verified, …`). |
| `POST /password/forgot` | – | `{email}` → 202 with a neutral message, whether or not the account exists. Rate limited. |
| `POST /password/reset` | – | `{token, new_password}` → 200. Signs out every session. |
| `POST /password/change` | user | `{current_password, new_password}` → 200. Signs out other sessions; keeps this one. |
| `POST /verify-email` | – | `{token}` → 200 user with `email_verified: true`. |
| `POST /verify-email/resend` | user | 202; sends a new link if the email is still unverified. |

## Users (admin) — `/api/admin/users`

| Method & path | Description |
|---|---|
| `GET ?search=&limit=&offset=` | List users (search on name/email). |
| `POST` | `{name, email, password, role}` → 201. Created already verified. |
| `PATCH /{user_id}/role` | `{role}`; revokes that user's sessions. Demoting the last admin → 409. |

## Vehicles — `/api/vehicles`

| Method & path | Auth | Description |
|---|---|---|
| `GET` | – | Catalogue (paginated). |
| `GET /search` | – | Filters: `make`, `model`, `category`, `fuel_type`, `transmission`, `year`, `min_price`, `max_price` (min > max → 400). Text matching is literal (`%` and `_` are not wildcards). |
| `GET /{vehicle_id}` | – | One vehicle. |
| `POST` | admin | Create: `make, model, category, price (>0), quantity (0–100000), year, fuel_type, transmission, description, image_url (http/https)`. |
| `PUT /{vehicle_id}` | admin | Update (same fields). |
| `DELETE /{vehicle_id}` | admin | 204. |
| `POST /{vehicle_id}/restock?quantity=` | admin | Add 1–1000 units. |
| `POST /images` | admin | Multipart `file` (JPEG/PNG/WebP, ≤ 4 MB) → 201 `{url}` in Supabase Storage. 503 if storage is not configured. |

The old `POST /api/vehicles/{id}/purchase` endpoint was removed; use
`POST /api/purchases`.

## Reservations

| Method & path | Auth | Description |
|---|---|---|
| `POST /api/purchases` | user | Reserve: `vehicle_id`, `quantity` (1–10) and optional customer, address, identity and visit fields. Stock is reserved atomically; 409 if not enough stock. 403 if `REQUIRE_EMAIL_VERIFICATION` is on and the email is unverified. |
| `GET /api/purchases/my-purchases` | user | Own reservations (paginated). |
| `GET /api/purchases/{id}` | owner or admin | One reservation. |
| `POST /api/purchases/{id}/cancel` | owner | `{reason?}`. Allowed until payment is received (`can_cancel` in responses says whether it is). Returns stock. |
| `GET /api/admin/purchases?status=` | admin | All reservations, optional status filter (paginated). |
| `GET /api/admin/purchases/{id}` | admin | One reservation. |
| `PATCH /api/admin/purchases/{id}/status` | admin | `{status, dealer_notes?, expected_delivery_date?}`. Invalid transitions → 409. |
| `GET /api/admin/purchases/{id}/identity` | admin | Unmasked identity fields. Audit-logged. |

Responses mask `govt_id_number`, `driving_license_number` (`****1234`) and
`date_of_birth` (`1990-**-**`). `timeline` is a list of
`{status, timestamp, note, actor}`.

### Status workflow

`Reservation Submitted → Dealer Reviewing → Confirmed → Documents Verification
→ Finance Approval → Payment Pending → Payment Received → Ready for Delivery →
Delivered`, plus `Cancelled` and `Rejected`.

- From any active stage an admin may move a reservation to any other stage
  (including back a step, to correct mistakes), to `Cancelled` or to `Rejected`.
- Stock is held in every state except `Cancelled` and `Rejected`.
- `Delivered` is final. `Cancelled`/`Rejected` can be reopened by an admin
  (to `Reservation Submitted`, `Dealer Reviewing` or `Confirmed`) only if the
  stock is still available.
- Customers can cancel before `Payment Received`.
- Setting the current status again only updates notes.

## Wishlist — `/api/wishlist` (user)

| Method & path | Description |
|---|---|
| `GET` | Wishlisted vehicles. |
| `POST /{vehicle_id}` | Toggle; returns `{action: "added" | "removed"}`. 404 for unknown vehicles. |
| `GET /count` | `{count}`. |
| `GET /check/{vehicle_id}` | Whether the vehicle is wishlisted. |

## Callbacks — `/api/callbacks`

| Method & path | Auth | Description |
|---|---|---|
| `POST` | – | `{name, phone, preferred_time, message?, vehicle_id?}` → 201. Rate limited. |
| `GET` | admin | Requests (paginated). |

## Notifications (user)

| Method & path | Description |
|---|---|
| `GET /api/notifications` | Own notifications (paginated). |
| `POST /api/notifications/{id}/read` | Mark one as read (404 if not yours). |
| `POST /api/notifications/read-all` | 204. |

## Health

`GET /api/health` → `{"status": "healthy"}` (also `/health`).
