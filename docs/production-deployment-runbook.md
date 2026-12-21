# Production Deployment Runbook

This runbook describes the step-by-step procedure to deploy the SVAASA platform to production.

## 1. Pre-deployment Checklist
- Ensure all automated checks pass locally.
- Confirm all secrets are available for production setup.

## 2. Infrastructure Setup
1. **Neon PostgreSQL:**
   - Create project in the appropriate region.
   - Note connection details and verify SSL mode requirement (`require`).
2. **Cloudinary:**
   - Obtain Cloud Name, API Key, and Secret.
3. **Render:**
   - Configure a Web Service connecting to the repository.
   - Set Build Command: `pip install -r backend/requirements.txt`
   - Set Start Command: `gunicorn config.wsgi:application --bind 0.0.0.0:$PORT`
   - Add all backend environment variables.
4. **Cloudflare Pages:**
   - Connect the repository and set the root directory to `frontend`.
   - Build command: `npm run build`
   - Output directory: `dist`
   - Set `VITE_API_BASE_URL` to your production backend API URL.

## 3. Database Migration
- Run migrations on the Render backend service:
  ```bash
  python manage.py migrate
  ```

## 4. Post-Deployment Verification
- Perform smoke tests using `docs/production-smoke-test-checklist.md`.
