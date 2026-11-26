# Optical Clinic Patient Record and Frame Inventory System

A Django web application for a local optical clinic to store digital patient eye exam records, manage single-branch eyeglass frame stock with order-level reservation locking, track custom eyeglasses through the lens laboratory, send automated pickup alerts, and monitor customer down payments, balances, and unclaimed orders.

## Group Members
- Ariong, Ali
- Bigcas, Paul Sander
- Dela Cruz, Kurt Ahron
- Monares, Carl Dave
- Virayo, Charo

## Core Features
- **Digital Eye Grade Records**: Searchable patient profiles and optometry prescriptions (OD/OS Sphere, Cylinder, Axis, Add, PD, lens recommendations, and clinical notes).
- **Frame Stock Inventory**: Tracks `Available` vs `Reserved (Locked)` frame counts, atomically locks 1 unit upon order creation to prevent double-promising, releases stock if cancelled, finalizes on claim, and surfaces low-stock alerts.
- **Lens Lab Order Tracker**: Monitors `In Progress` → `Ready to Claim` → `Claimed` with a public online customer lookup by receipt number (`/` or `/track/`).
- **Automated Pickup Alerts**: Automatically dispatches Email (via Django Mailers) and SMS (via configurable gateway webhook or demo log) whenever an order reaches `Ready to Claim`, storing a full notification log.
- **Payment & Balance Tracker**: Records down payments, partial payments, and final settlements, calculates remaining balances, and flags unclaimed eyeglasses waiting past the configured threshold (default: 7 days).

## Setup & Running Locally

```powershell
# 1. Create and activate virtual environment (or use existing .venv)
uv venv .venv --python 3.12
.\.venv\Scripts\activate

# 2. Install dependencies
uv pip install -r requirements.txt

# 3. Apply database migrations
python manage.py migrate

# 4. Load sample clinic data & demo accounts
python manage.py seed_clinic

# 5. Start the development server
python manage.py runserver
```

### Demo Credentials (after `seed_clinic`)
- **Admin / Optometrist**: `admin` / `clinic1234`
- **Clinic Staff**: `staff` / `clinic1234`

### Important URLs
- `/` — Public Customer Receipt Number Order Tracker
- `/accounts/login/` — Staff & Optometrist Login
- `/dashboard/` — Clinic Overview Dashboard
- `/patients/` — Patient Profiles & Digital Eye Grade Records
- `/inventory/` — Frame Stock Inventory & Low-Stock Alerts
- `/orders/` — Lens Lab Orders & Payment Tracker
- `/notifications/` — Automated Pickup Alerts Log

## Running Tests

```powershell
.\.venv\Scripts\python.exe manage.py test
```
