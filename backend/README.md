# SUHAASA Backend — Milestone 1

This is the first backend foundation for the approved SUHAASA V15 frontend.

## Stack
- Django
- Django REST Framework
- PostgreSQL-ready configuration
- SQLite default for the first local setup
- Django Admin
- CORS support

## Current scope
- Category model
- Product model
- Product variants / inventory
- Product images
- Admin registration
- Health endpoint
- Product/category read APIs
- Demo seed command

## Local setup (PowerShell)

```powershell
cd backend
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
python manage.py makemigrations
python manage.py migrate
python manage.py seed_demo_products
python manage.py createsuperuser
python manage.py runserver
```

API:
- http://127.0.0.1:8000/api/health/
- http://127.0.0.1:8000/api/products/
- http://127.0.0.1:8000/api/products/categories/
- http://127.0.0.1:8000/admin/

## PostgreSQL and production runtime

SQLite remains the local default. PostgreSQL is configured through `DB_ENGINE=postgresql` and the `DB_*` variables in `.env`; production validates the required database name, user, host, port, SSL mode, and connection timeout. The PostgreSQL driver and Gunicorn are pinned in `requirements.txt`.

For production runtime details, including the Gunicorn command, liveness/readiness endpoints, `collectstatic`, and persistent media requirements, see `../docs/production-runtime.md`.

Do not commit `.env`.
