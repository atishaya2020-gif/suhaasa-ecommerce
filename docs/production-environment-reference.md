# Production Environment Reference

This document outlines the environment variables required to configure the SVAASA platform in production.

## Backend Environment Variables (Render)

| Name | Purpose | Required | Secret |
| :--- | :--- | :---: | :---: |
| `DJANGO_ENV` | Must be set to `production` | Yes | No |
| `DJANGO_SECRET_KEY` | Django secret key | Yes | Yes |
| `DJANGO_DEBUG` | Must be `False` in production | Yes | No |
| `DJANGO_ALLOWED_HOSTS` | Comma-separated list of allowed hosts | Yes | No |
| `CORS_ALLOWED_ORIGINS` | Comma-separated list of allowed CORS origins | Yes | No |
| `CSRF_TRUSTED_ORIGINS` | Comma-separated list of trusted CSRF origins | Yes | No |
| `DB_ENGINE` | Database engine (e.g., `postgresql`) | Yes | No |
| `DB_NAME` | Database name | Yes | No |
| `DB_USER` | Database user | Yes | No |
| `DB_PASSWORD` | Database password | Yes | Yes |
| `DB_HOST` | Database host | Yes | No |
| `DB_PORT` | Database port (e.g., `5432`) | Yes | No |
| `DB_SSLMODE` | SSL mode (e.g., `require`) | Yes | No |
| `CLOUDINARY_CLOUD_NAME` | Cloudinary cloud name | Yes | No |
| `CLOUDINARY_API_KEY` | Cloudinary API key | Yes | Yes |
| `CLOUDINARY_API_SECRET` | Cloudinary API secret | Yes | Yes |
| `RAZORPAY_KEY_ID` | Razorpay Key ID | Yes | No |
| `RAZORPAY_KEY_SECRET` | Razorpay Key Secret | Yes | Yes |
| `RAZORPAY_WEBHOOK_SECRET`| Razorpay Webhook Secret | Yes | Yes |

## Frontend Build Variables (Cloudflare Pages)

| Name | Purpose | Required | Secret |
| :--- | :--- | :---: | :---: |
| `VITE_API_BASE_URL` | Absolute HTTPS URL of the backend API | Yes | No |

## Neon PostgreSQL Settings
- Ensure `DB_SSLMODE` is set to `require` for Neon PostgreSQL.
