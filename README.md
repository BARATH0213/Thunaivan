# THUNAIVAN (துணைவன்) – Three-Portal Global Helping Platform

> **“Small Acts of Help. A World of Difference.”**
> **“சிறிய உதவிகள், உலகில் பெரிய மாற்றத்தை உருவாக்கும்!”**

THUNAIVAN is a full-stack Django platform built with free and open-source tools, organized into **one Django codebase with three isolated portals across two deployment environments**:

1. **User Portal (`/`)** — Public & authenticated member platform (Registration + Email OTP, Requests, Offers, Nearby Help `5 KM -> 7 KM -> 10 KM`, Private Messaging, Notifications, Reviews, Community Impact, Safety & Emergency Centre).
2. **Admin Portal (`/admin-portal/`)** — Staff-protected Operations, Trust & Safety, Moderation, Category, Nearby Help, Community Impact, Activity Logs, and System Settings portal sharing the production backend & database.
3. **UAT Portal (`ENVIRONMENT=uat`)** — Isolated staging deployment with its own database, separate secret key, optional tester access gate (`UAT_ACCESS_GATE_ENABLED=True`), visible **TESTING / STAGING** banner, and dedicated `seed_uat_data` synthetic accounts.

---

## Local Development Setup

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
.\venv\Scripts\python.exe manage.py migrate
.\venv\Scripts\python.exe manage.py createsuperuser
.\venv\Scripts\python.exe manage.py runserver
```

- **User Portal**: `http://127.0.0.1:8000/`
- **Admin Portal**: `http://127.0.0.1:8000/admin-portal/`
- Run automated tests:
  ```powershell
  .\venv\Scripts\python.exe manage.py test -v 2
  ```

---

## Environment Separation & Brevo SMTP Preparation

- Configure `.env` from `.env.example` (Production/Local) or `.env.uat.example` (UAT Staging). Never commit `.env` or secrets to GitHub.
- **Email Service (`core/email_service.py`)**:
  - Local dev uses `EMAIL_PROVIDER=console` (prints emails safely to console; no Brevo credentials needed).
  - UAT prefixes email subjects with `[UAT TEST]` to isolate test notifications.
  - To enable **Brevo SMTP** later, set in Render environment variables:
    - `EMAIL_PROVIDER=brevo`
    - `BREVO_SMTP_HOST=smtp-relay.brevo.com`
    - `BREVO_SMTP_PORT=587`
    - `BREVO_SMTP_LOGIN=<your-brevo-smtp-login>`
    - `BREVO_SMTP_KEY=<your-brevo-smtp-key>`
    - `DEFAULT_FROM_EMAIL=THUNAIVAN <your-verified-sender>`

---

## Render Deployment (Production & UAT)

`render.yaml` defines two separate Render web services from the same repository:

1. **`thunaivan-production`** (`ENVIRONMENT=production`, `DEBUG=False`) connected to your **Production Neon PostgreSQL** `DATABASE_URL`:
   - User Portal: `https://<your-production-domain>/`
   - Admin Portal: `https://<your-production-domain>/admin-portal/`
2. **`thunaivan-uat`** (`ENVIRONMENT=uat`, `DEBUG=False`, `UAT_ACCESS_GATE_ENABLED=True`) connected to a **separate UAT Neon PostgreSQL** `DATABASE_URL`:
   - UAT Portal: `https://<your-uat-domain>/`
   - After first deploy on UAT, seed isolated test accounts (`uat_admin`, `uat_seeker`, `uat_helper`):
     ```bash
     python manage.py seed_uat_data
     ```
     (`seed_uat_data` refuses to run if `ENVIRONMENT=production`.)
