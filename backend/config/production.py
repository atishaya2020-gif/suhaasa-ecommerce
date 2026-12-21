"""Validation helpers for deployment-sensitive Django configuration."""

from urllib.parse import urlparse


DEVELOPMENT_SECRET = "dev-only-change-me"
SUPPORTED_DATABASE_ENGINES = {"sqlite", "postgresql"}
SUPPORTED_DEPLOYMENT_ENVS = {"development", "demo", "production"}
SUPPORTED_POSTGRES_SSLMODES = {"disable", "allow", "prefer", "require", "verify-ca", "verify-full"}


def resolve_deployment_environment(value):
    """Return an explicitly configured deployment environment.

    Development remains supported, but an omitted or blank environment is not
    treated as development because that can silently weaken a deployment.
    """
    environment = str(value or "").strip().lower()
    if not environment:
        raise ValueError("DJANGO_ENV must be explicitly configured.")
    if environment not in SUPPORTED_DEPLOYMENT_ENVS:
        raise ValueError("DJANGO_ENV must be development, demo, or production.")
    return environment


def parse_positive_float(value, *, name, default=None, maximum=60.0):
    if value in (None, "") and default is not None:
        return float(default)
    try:
        parsed = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be a finite positive number.") from exc
    if parsed <= 0 or parsed != parsed or parsed == float("inf") or parsed > maximum:
        raise ValueError(f"{name} must be a finite positive number no greater than {maximum}.")
    return parsed


def parse_positive_int(value, *, name, default=None):
    if value in (None, "") and default is not None:
        return default
    try:
        parsed = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be a positive integer.") from exc
    if parsed <= 0:
        raise ValueError(f"{name} must be a positive integer.")
    return parsed


def parse_non_negative_int(value, *, name, default=None):
    if value in (None, "") and default is not None:
        return default
    try:
        parsed = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be a non-negative integer.") from exc
    if parsed < 0:
        raise ValueError(f"{name} must be a non-negative integer.")
    return parsed


def parse_bool(value, *, name):
    normalized = str(value).strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    raise ValueError(f"{name} must be true or false.")


def parse_samesite(value):
    if value is None:
        return "Lax"
    normalized = value.strip().lower()
    if normalized == "none":
        return None
    if normalized in {"lax", "strict"}:
        return normalized.capitalize()
    raise ValueError("SAMESITE must be Lax, Strict, or None.")


def require_origins(value, *, name):
    origins = [item.strip() for item in str(value or "").split(",") if item.strip()]
    if not origins:
        raise ValueError(f"{name} must be explicitly configured in production.")
    if any(origin == "*" for origin in origins):
        raise ValueError(f"{name} cannot contain a wildcard in production.")
    for origin in origins:
        parsed = urlparse(origin)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError(f"{name} contains an invalid origin.")
    return origins


def validate_cloudinary_configuration(*, cloud_name, api_key, api_secret):
    if not str(cloud_name or "").strip():
        raise ValueError("CLOUDINARY_CLOUD_NAME must be explicitly configured.")
    if not str(api_key or "").strip():
        raise ValueError("CLOUDINARY_API_KEY must be explicitly configured.")
    if not str(api_secret or "").strip():
        raise ValueError("CLOUDINARY_API_SECRET must be explicitly configured.")


def validate_production_environment(*, secret_key, debug, allowed_hosts,
                                    cors_origins, csrf_origins, db_engine,
                                    secure_cookies, ssl_redirect=False,
                                    trusted_proxy_ssl=False, db_name="",
                                    db_user="", db_password="", db_host="",
                                    db_port="5432", db_sslmode="require",
                                    db_connect_timeout=10, use_cloudinary=False,
                                    cloud_name="", api_key="",
                                    api_secret=""):
    secret = str(secret_key or "").strip()
    if not secret or secret == DEVELOPMENT_SECRET or secret.startswith("django-insecure-") or len(secret) < 50 or len(set(secret)) < 5:
        raise ValueError("DJANGO_SECRET_KEY must be at least 50 characters long, contain at least 5 unique characters, and not be a default or insecure placeholder.")
    if debug:
        raise ValueError("DJANGO_DEBUG must be false in production.")
    hosts = [host.strip() for host in str(allowed_hosts or "").split(",") if host.strip()]
    if not hosts or "*" in hosts:
        raise ValueError("DJANGO_ALLOWED_HOSTS must be explicitly configured in production.")
    cors = require_origins(cors_origins, name="CORS_ALLOWED_ORIGINS")
    csrf = require_origins(csrf_origins, name="CSRF_TRUSTED_ORIGINS")
    if db_engine not in SUPPORTED_DATABASE_ENGINES:
        raise ValueError("DB_ENGINE must be sqlite or postgresql.")
    if db_engine == "sqlite":
        raise ValueError("DB_ENGINE=sqlite is not supported in production; use PostgreSQL.")
    if db_engine == "postgresql":
        if not str(db_name or "").strip():
            raise ValueError("DB_NAME must be explicitly configured for PostgreSQL.")
        if not str(db_user or "").strip():
            raise ValueError("DB_USER must be explicitly configured for PostgreSQL.")
        if not str(db_password or "").strip():
            raise ValueError("DB_PASSWORD must be explicitly configured for PostgreSQL.")
        if not str(db_host or "").strip():
            raise ValueError("DB_HOST must be explicitly configured for PostgreSQL.")
        try:
            port = int(db_port)
        except (TypeError, ValueError) as exc:
            raise ValueError("DB_PORT must be a valid TCP port.") from exc
        if not 1 <= port <= 65535:
            raise ValueError("DB_PORT must be a valid TCP port.")
        if db_sslmode not in SUPPORTED_POSTGRES_SSLMODES:
            raise ValueError("DB_SSLMODE is not supported by PostgreSQL.")
        parse_positive_int(db_connect_timeout, name="DB_CONNECT_TIMEOUT")
    if use_cloudinary:
        validate_cloudinary_configuration(
            cloud_name=cloud_name,
            api_key=api_key,
            api_secret=api_secret,
        )
    if not secure_cookies:
        raise ValueError("DJANGO_SECURE_COOKIES must be true in production.")
    if ssl_redirect and not trusted_proxy_ssl:
        raise ValueError(
            "DJANGO_SECURE_SSL_REDIRECT requires explicit trusted proxy SSL configuration."
        )
    return {
        "allowed_hosts": hosts,
        "cors_origins": cors,
        "csrf_origins": csrf,
    }
