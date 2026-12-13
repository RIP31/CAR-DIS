# CAR-DIS — Premium Dealership Marketplace & Fleet Manager

CAR-DIS (Car Dealership Inventory System) is a state-of-the-art, full-stack automotive marketplace and fleet management web application. It combines a visually stunning, responsive React user interface with a robust, highly secured FastAPI transactional database backend.

---

## 🚀 Key Features

### 1. Showroom Catalog & Visual Navigation
- **16 Premium Popular Brands**: Fast-filtering shortcuts featuring official vector branding logos from CDN. Hover actions trigger custom brand-color highlights.
- **Symmetrical Category Browsing**: A balanced 3x3 layout mapping 9 primary vehicle segments (SUV, Sedan, Coupe, Sports, Convertible, Luxury, Electric, Hatchback, Pickup) with dynamic stock quantities.
- **Advanced Sidebar Filters**: Search and query by brand make, model name, vehicle variant, year, price ranges, fuel type, transmission system, and stock availability.
- **Specification View Modes**: Toggle smoothly between interactive grid cards and detailed list cards.

### 2. Vehicle Specs, Finance & Leads
- **Comparison Panel**: Context-persistent wishlist allowing side-by-side spec sheet comparisons of vehicles.
- **Single-Column EMI Calculator**: Computes monthly installment values based on dynamically adjusted loan terms, interest rates, and down payments.
- **Lead Submission Form**: Request callbacks for specific models, registering leads directly in the admin registry.

### 3. Purchases, Invoicing & Timeline Tracking
- **Inventory Reservation System**: Row locks plus an atomic conditional stock update, so concurrent reservations can never oversell.
- **Client Reservation Portal**: "My Reservations" shows an 11-stage timeline (`Reservation Submitted` ➔ `Dealer Reviewing` ➔ `Confirmed` ➔ `Documents Verification` ➔ `Finance Approval` ➔ `Payment Pending` ➔ `Payment Received` ➔ `Ready for Delivery` ➔ `Delivered`, plus `Cancelled`/`Rejected`). Customers can cancel until payment is received; stock is returned automatically.
- **Print-Optimized E-Invoices**: Invoice layouts with exact (cent-accurate) totals, printable directly to PDF; cancelled reservations are marked void.

### Accounts & Security
- Email verification, password reset and password change; sessions in HttpOnly cookies with CSRF protection.
- Government ID numbers and dates of birth encrypted at rest and masked in the UI; admin reveal is audit-logged.
- Rate limiting, security headers, validated inputs and consistent error messages. See [docs/SECURITY.md](docs/SECURITY.md).

### 4. Admin Fleet Control Panel
- **Global Sales Dashboard**: Interactive stats panel tracking total sales volume, count, and active orders.
- **Inventory CRUD Panel**: Complete management dashboard allowing administrators to list new vehicles, edit specifications, upload images, modify stock levels, or remove listings.
- **Reservation Panel**: Paginated, filterable reservation pipeline with workflow validation, dealer notes and delivery dates.

---

## 🛠️ Technology Stack

### Frontend
- **Framework**: React 19, TypeScript
- **Styling**: Tailwind CSS v4 (Vanilla CSS variables model)
- **Routing**: React Router v7
- **Icons**: Lucide React
- **HTTP Client**: Axios

### Backend
- **Framework**: FastAPI (Python 3.12+)
- **Database**: PostgreSQL (Supabase) + SQLAlchemy 2.0 ORM; SQLite for local development
- **Migration**: Alembic (the only way the schema changes)
- **Validation**: Pydantic v2
- **Auth & crypto**: PyJWT, bcrypt, AES-256-GCM (`cryptography`)
- **Infrastructure**: Vercel (serverless), Upstash Redis (rate limits), Resend (email), Supabase Storage (images)
- **Testing**: Pytest (+ coverage), Vitest + React Testing Library, GitHub Actions

---

## ⚡ Quick Start

### 1. Backend Setup
1. Navigate to the `backend/` directory:
   ```bash
   cd backend
   ```
2. Set up virtual environment and activate it:
   ```bash
   python -m venv .venv
   # Windows:
   .venv\Scripts\activate
   # macOS/Linux:
   source .venv/bin/activate
   ```
3. Install dependencies (development tools included):
   ```bash
   pip install -r requirements-dev.txt
   ```
4. Set up environment variables (the example uses a local SQLite database and placeholders only):
   ```bash
   copy .env.example .env
   # Generate JWT_SECRET_KEY and PII_ENCRYPTION_KEY with the commands in the file
   ```
5. Create the schema:
   ```bash
   python -m alembic upgrade head
   ```
6. Create an administrator (public sign-up only creates customers):
   ```bash
   python -m app.scripts.create_admin --email you@example.com --name "Admin"
   ```
7. Run the dev server (in development, verification and reset emails are kept in memory, not sent):
   ```bash
   python -m uvicorn app.main:app --reload --port 8000
   ```

### 2. Frontend Setup
1. Navigate to the `frontend/` directory:
   ```bash
   cd ../frontend
   ```
2. Install Node packages:
   ```bash
   npm install
   ```
3. Launch the Vite dev server (proxies `/api` to port 8000):
   ```bash
   npm run dev
   ```
4. Access the web interface at `http://localhost:3000`.

---

## 🧪 Verification & Testing

Verify system stability and run local tests using the following commands:

### Backend Tests
```bash
cd backend
python -m pytest                     # with coverage (see pytest.ini)
python -m alembic check              # models and migrations agree
python -m pip_audit -r requirements.txt
```
Set `DATABASE_URL` / `TEST_MIGRATION_DATABASE_URL` to PostgreSQL databases to run the same suite against PostgreSQL (CI does this).

### Frontend Tests, Lint, Typecheck & Build
```bash
cd frontend
npm run lint
npm run typecheck
npm run test            # or npm run test:coverage
npm run build
npm audit
```

CI (`.github/workflows/ci.yml`) runs all of the above on every push and pull request.

---

## 🚢 Deployment & Operations

- [Deployment guide (Vercel + Supabase)](docs/DEPLOYMENT.md): production checklist, smoke test, rollback
- [Environment variables](docs/ENVIRONMENT_VARIABLES.md)
- [Database migrations](docs/DATABASE_MIGRATIONS.md): including the one-time migration of the existing database
- [Security](docs/SECURITY.md): security model, **required credential rotation**, key rotation
- [API reference](docs/API.md)

---

## 📸 Screenshot Gallery

Below is a gallery of the premium CAR-DIS interface screenshots (assets organized under `assets/screenshots/`):

  ![Interactive Showroom](assets/screenshots/image1.png)
  ![Dealership List Card View](assets/screenshots/image3.png)
  ![Filters Sidebar](assets/screenshots/image4.png)
  ![Vehicle Details](assets/screenshots/image8.png)
  ![Checkout Wizard](assets/screenshots/image10.png)
  ![E-Invoice PDF](assets/screenshots/image16.png)
  ![Admin Dashboard](assets/screenshots/image17.png)

---

## 🤖 AI Development
Developed with assistance from the **Antigravity** (Google DeepMind) AI coding assistant.
