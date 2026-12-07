# WanderInsight

**A Personalized Cultural Heritage Analytics and Information Management Platform**
CSIT327 – Information Management 2 · Section G7 · Proponent: Kieth Daryll Delos Reyes · Instructor: Frederick Revilleza Jr.

Full-stack Django 6 (server-rendered Django templates + Bootstrap 5 + Chart.js + Three.js) deployed over HTTPS on **Render** (Gunicorn + WhiteNoise) and backed by **PostgreSQL on Supabase**.

- **Live Deployment Link:** https://wander-insight.onrender.com/
- **GitHub Repository:** https://github.com/suagrtts/WanderInsight-DelosReyes-KiethDaryll-G7
- **Final SRS/SDD Document:** [`docs/WanderInsight-DelosReyes-KiethDaryll-G7-SRS.pdf`](docs/WanderInsight-DelosReyes-KiethDaryll-G7-SRS.pdf)

> **Note on Free-Tier Hosting:** Render's free web service spins down after periods of inactivity. If the site is sleeping, the first HTTPS request may take 30–60 seconds to wake up before loading normally.

---

## Project Development 4 – Production Deployment & Final SRS/SDD

### Deployment Steps Followed (Render + Supabase PostgreSQL)

1. **Hosted PostgreSQL Database (Supabase):**
   - Created a managed PostgreSQL 17 instance on Supabase (`ap-northeast-1`) and copied the Session Pooler connection URI (`postgresql://postgres.<ref>:<password>@aws-1-ap-northeast-1.pooler.supabase.com:5432/postgres`).
2. **Production WSGI, Static Files, & Security Hardening (`deploy/render-setup` & `fix/pd4-*` & `deploy/production-security-headers`):**
   - Added `gunicorn>=23.0` and `whitenoise>=6.8` to `requirements.txt`.
   - Configured `WhiteNoiseMiddleware` with `CompressedStaticFilesStorage` and root-relative `STATIC_URL = "/static/"` in `wanderinsight/settings.py`.
   - Configured `DEBUG = False`, `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS` (auto-reading Render's `RENDER_EXTERNAL_HOSTNAME`), `SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")`, `USE_X_FORWARDED_HOST = True`, `SECURE_SSL_REDIRECT = True`, `SESSION_COOKIE_SECURE = True`, `CSRF_COOKIE_SECURE = True`, `CSRF_COOKIE_HTTPONLY = True`, `X_FRAME_OPTIONS = "DENY"`, `SECURE_CONTENT_TYPE_NOSNIFF = True`, `CSRF_FAILURE_VIEW`, and HSTS headers.
   - Created executable [`build.sh`](build.sh) (enforced LF line endings via `.gitattributes`) to run `pip install -r requirements.txt`, `python manage.py collectstatic --no-input`, and `python manage.py migrate`.
   - Resolved all PD3 live-audit issues (`ISS-01`–`ISS-12`), expanding the automated suite to **59 passing tests** (`0` issues on `DEBUG=False python manage.py check --deploy`).
3. **Render Web Service Provisioning:**
   - Connected the public GitHub repository (`main` branch) to a new **Render Web Service** (Python 3.12 runtime).
   - **Build Command:** `./build.sh`
   - **Start Command:** `gunicorn wanderinsight.wsgi:application`
   - **Environment Variables configured on Render (never committed to Git):**
     - `SECRET_KEY` — high-entropy production cryptographic secret key
     - `DEBUG` — `False`
     - `DATABASE_URL` — Supabase Session Pooler PostgreSQL URI
     - `ALLOWED_HOSTS` — `wander-insight.onrender.com`
     - `CSRF_TRUSTED_ORIGINS` — `https://wander-insight.onrender.com`
4. **Database Seeding & Live Verification:**
   - Verified all migrations applied to Supabase PostgreSQL and seeded Cebu heritage districts, categories, preservation tags, 6 landmarks (28 rotating Wikimedia Commons photos), 36 visitation logs, and 3 role test accounts via `python manage.py seed_heritage_data`.
   - Verified public HTTPS access in an incognito browser: landing page, static CSS/JS/photos, custom `404.html` on invalid URLs, login/logout across all 3 roles, full Heritage Site & Visitation Log CRUD, and RBAC ownership protection.

---

## Project Development 2 – Core Feature (Vertical Slice)

### Cultural Heritage Site Registry & Daily Visitation Logging (`heritage` app · SDD F-02 & F-03)

WanderInsight's core vertical slice enables heritage custodians to register Cebu's cultural landmarks, classify them across normalized geographic districts and heritage categories, attach conservation designations, and record validated daily visitor attendance with live SQL analytics across role-specific dashboards.

| Capability | Implementation |
|---|---|
| **Relational Schema (PostgreSQL / Supabase)** | `District` (`1:N`), `HeritageCategory` (`1:N`), `PreservationTag` (`M:N`), `HeritageSite` (`FK` to `District`, `HeritageCategory`, `accounts.User`), and `VisitationLog` (`FK` to `HeritageSite`, `accounts.User`) |
| **Full CRUD in UI** | Heritage Sites (`/heritage/sites/`, `/heritage/sites/new/`, `/heritage/sites/<slug>/`, `/edit/`, `/delete/`), Daily Visitation Logs (`/heritage/logs/`, `/heritage/logs/new/`, `/edit/`, `/delete/`), and Admin Taxonomy (`/heritage/taxonomy/`) |
| **Validation & Business Rules** | **BR-01** (`local + domestic + foreign == total_visitors`), **BR-04** (unique `(site, visit_date)` daily log), **BR-10** (Curator ownership isolation & Admin governance), Cebu GPS coordinate bounds (`9.3°N–11.6°N`, `123.2°E–124.7°E`), historical year (`1500–present`), and non-future log dates |
| **Role-Based Dashboards** | Live PostgreSQL `SUM()`, `AVG()`, `COUNT()`, and `TruncMonth()` aggregations powering interactive Chart.js visitation trend lines and demographic origin doughnuts on Administrator, Curator, and Viewer dashboards |

---

## Project Development 1 – Standard Account Features

| Requirement | Implementation |
|---|---|
| **Registration** | `/accounts/register/`: required fields, valid email, case-insensitive unique username & email, password confirmation, PBKDF2 hashing |
| **Login / Logout** | `/accounts/login/` (clear error on invalid credentials), `/accounts/logout/` (CSRF-protected `POST`) |
| **Role-Based Access Control** | `@login_required` + `@role_required` decorators for **Administrator**, **Curator**, and **Viewer** roles |
| **User Profile** | `/accounts/profile/`, `/accounts/profile/edit/`, and `/accounts/profile/password/` scoped strictly to `request.user` |

---

## Setup Instructions

```bash
git clone https://github.com/suagrtts/WanderInsight-DelosReyes-KiethDaryll-G7.git
cd WanderInsight-DelosReyes-KiethDaryll-G7
python -m venv venv
venv\Scripts\activate          # Windows (macOS/Linux: source venv/bin/activate)
pip install -r requirements.txt
copy .env.example .env         # Fill in SECRET_KEY and your Supabase PostgreSQL DATABASE_URL
python manage.py migrate
python manage.py seed_heritage_data   # Seeds Cebu districts, categories, landmarks, logs, and PD2 test accounts
python manage.py runserver
```

Open `http://127.0.0.1:8000/` in your browser.

### Environment Variables (`.env` locally or Render Environment tab; `.env` is excluded via `.gitignore`)

| Key | Description |
|---|---|
| `SECRET_KEY` | Django cryptographic secret key |
| `DEBUG` | `True` for local development, `False` in production |
| `ALLOWED_HOSTS` | Comma-separated hostnames (e.g., `127.0.0.1,localhost` locally; `wander-insight.onrender.com` on Render) |
| `CSRF_TRUSTED_ORIGINS` | Comma-separated HTTPS origins for CSRF verification (e.g., `https://wander-insight.onrender.com`) |
| `DATABASE_URL` | Supabase Session Pooler PostgreSQL URI (`postgresql://postgres.<ref>:<password>@aws-1-<region>.pooler.supabase.com:5432/postgres`) |

---

## Test Accounts (Live on Render & Seeded via `python manage.py seed_heritage_data`)

*Test credentials for academic evaluation only:*

| Role | Username | Email | Password |
|---|---|---|---|
| **Administrator** | `admin_pd2` | `admin.pd2@wanderinsight.ph` | `WanderAdmin#2026` |
| **Curator** | `curator_pd2` | `curator.pd2@wanderinsight.ph` | `WanderCurator#2026` |
| **Viewer** | `viewer_pd2` | `viewer.pd2@wanderinsight.ph` | `WanderViewer#2026` |

---

## Project Development 3 – Hardening of Core Features

WanderInsight's core feature (`heritage` app) and standard account features (`accounts` app) are hardened for reliability, security, and data integrity:

- **Validation & Error Handling:** Server-side validation on all forms (`HeritageSiteForm`, `VisitationLogForm`, `DistrictForm`, `HeritageCategoryForm`, `RegistrationForm`, `ProfileForm`), business rules (**BR-01**, **BR-04**, **BR-10**, Cebu GPS bounds, historical year bounds), `get_object_or_404` on all detail/mutation routes, and custom branded `404.html`, `403.html`, and standalone `500.html` error pages (no Django debug tracebacks when `DEBUG=False`).
- **Security & Access Control:** `@login_required` and `@role_required` enforced in every protected view, Curator record ownership isolation (`can_manage()`), unpublished draft non-leakage, CSRF tokens on all POST forms, POST-only deletes/updates/logout, Django ORM only (zero raw SQL or `|safe`), and `.env`-driven `SECRET_KEY` and `DEBUG`.
- **Data Integrity & Database:** PostgreSQL `UniqueConstraint` and `CheckConstraint` enforcement, explicit `on_delete` policies (`PROTECT` for reference taxonomy, `CASCADE` for owned records), `transaction.atomic()` wrapping all multi-step saves and deletes with graceful `IntegrityError` recovery, Post/Redirect/Get (PRG) duplicate-submission prevention, `select_related` / `prefetch_related` on list/detail pages, and explicit delete confirmation pages.

---

## Running Automated Tests

Ensure your virtual environment is activated and `.env` is configured (see Setup Instructions above), then run:

```bash
# Run the full test suite (59 tests: accounts + heritage + PD3 hardening + PD4 audit fixes)
python manage.py test

# Run with verbose per-test output
python manage.py test -v 2

# Run Django production deployment checklist
DEBUG=False python manage.py check --deploy
```

By default, `python manage.py test` runs against an isolated in-memory SQLite database for fast, repeatable execution without mutating production/Supabase data. To run tests against PostgreSQL instead, set `USE_POSTGRES_FOR_TESTS=True`.
