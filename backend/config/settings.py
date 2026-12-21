from pathlib import Path
from datetime import timedelta
import os
from dotenv import load_dotenv

from .production import parse_bool, parse_positive_float, parse_positive_int, parse_non_negative_int, parse_samesite, resolve_deployment_environment, validate_production_environment

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

DEPLOYMENT_ENV = resolve_deployment_environment(os.getenv("DJANGO_ENV"))

SVAASA_DEMO_MODE = parse_bool(os.getenv("SVAASA_DEMO_MODE", "False"), name="SVAASA_DEMO_MODE")
SVAASA_ADMIN_OWNER_USERNAME = os.getenv("SVAASA_ADMIN_OWNER_USERNAME", "").strip()
if DEPLOYMENT_ENV == "production" and SVAASA_DEMO_MODE:
    raise ValueError("SVAASA_DEMO_MODE must be false in production.")

SECRET_KEY = os.getenv("DJANGO_SECRET_KEY", "dev-only-change-me")
DEBUG = parse_bool(os.getenv("DJANGO_DEBUG", "True"), name="DJANGO_DEBUG")
DB_ENGINE = os.getenv("DB_ENGINE", "sqlite").strip().lower()
ALLOWED_HOSTS_VALUE = os.getenv(
    "DJANGO_ALLOWED_HOSTS",
    "127.0.0.1,localhost" if DEPLOYMENT_ENV in {"development", "demo"} else "",
)
CORS_ALLOWED_ORIGINS_VALUE = os.getenv(
    "CORS_ALLOWED_ORIGINS",
    "http://localhost:5173,http://127.0.0.1:5173" if DEPLOYMENT_ENV in {"development", "demo"} else "",
)
CSRF_TRUSTED_ORIGINS_VALUE = os.getenv("CSRF_TRUSTED_ORIGINS", "")
DJANGO_SECURE_COOKIES = parse_bool(
    os.getenv("DJANGO_SECURE_COOKIES", "True" if DEPLOYMENT_ENV == "production" else "False"),
    name="DJANGO_SECURE_COOKIES",
)
SECURE_SSL_REDIRECT = parse_bool(
    os.getenv("DJANGO_SECURE_SSL_REDIRECT", "True" if DEPLOYMENT_ENV == "production" else "False"),
    name="DJANGO_SECURE_SSL_REDIRECT",
)
SECURE_HSTS_SECONDS = parse_non_negative_int(
    os.getenv("DJANGO_SECURE_HSTS_SECONDS", "31536000" if DEPLOYMENT_ENV == "production" else "0"),
    name="DJANGO_SECURE_HSTS_SECONDS",
    default=0,
)
SECURE_HSTS_INCLUDE_SUBDOMAINS = parse_bool(
    os.getenv("DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS", "True" if DEPLOYMENT_ENV == "production" else "False"),
    name="DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS",
)
SECURE_HSTS_PRELOAD = parse_bool(
    os.getenv("DJANGO_SECURE_HSTS_PRELOAD", "False"),
    name="DJANGO_SECURE_HSTS_PRELOAD",
)
TRUSTED_PROXY_SSL = parse_bool(
    os.getenv("DJANGO_TRUSTED_PROXY_SSL", "False"), name="DJANGO_TRUSTED_PROXY_SSL"
)
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https") if TRUSTED_PROXY_SSL else None
DB_CONNECT_TIMEOUT = parse_positive_int(os.getenv("DB_CONNECT_TIMEOUT", "10"), name="DB_CONNECT_TIMEOUT")
DB_SSLMODE = os.getenv("DB_SSLMODE", "disable" if DEPLOYMENT_ENV == "development" else "require").strip().lower()
DB_OPTIONS = {
    "connect_timeout": DB_CONNECT_TIMEOUT,
}
if DB_ENGINE == "postgresql":
    DB_OPTIONS["sslmode"] = DB_SSLMODE
USE_CLOUDINARY = parse_bool(os.getenv("USE_CLOUDINARY", "False"), name="USE_CLOUDINARY")

if DEPLOYMENT_ENV == "production":
    production_values = validate_production_environment(
        secret_key=SECRET_KEY,
        debug=DEBUG,
        allowed_hosts=ALLOWED_HOSTS_VALUE,
        cors_origins=CORS_ALLOWED_ORIGINS_VALUE,
        csrf_origins=CSRF_TRUSTED_ORIGINS_VALUE,
        db_engine=DB_ENGINE,
        secure_cookies=DJANGO_SECURE_COOKIES,
        ssl_redirect=SECURE_SSL_REDIRECT,
        trusted_proxy_ssl=TRUSTED_PROXY_SSL,
        db_name=os.getenv("DB_NAME", ""),
        db_user=os.getenv("DB_USER", ""),
        db_password=os.getenv("DB_PASSWORD", ""),
        db_host=os.getenv("DB_HOST", ""),
        db_port=os.getenv("DB_PORT", "5432"),
        db_sslmode=DB_SSLMODE,
        db_connect_timeout=DB_CONNECT_TIMEOUT,
        use_cloudinary=USE_CLOUDINARY,
        cloud_name=os.getenv("CLOUDINARY_CLOUD_NAME", ""),
        api_key=os.getenv("CLOUDINARY_API_KEY", ""),
        api_secret=os.getenv("CLOUDINARY_API_SECRET", ""),
    )
    ALLOWED_HOSTS = production_values["allowed_hosts"]
else:
    ALLOWED_HOSTS = [h.strip() for h in ALLOWED_HOSTS_VALUE.split(",") if h.strip()]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "rest_framework_simplejwt.token_blacklist",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "corsheaders",
    "rest_framework",
    "products",
    "commerce",
    "accounts",
    "orders",
    "payments",
    "analytics",
    "notifications",
    "marketing",
    "admin_api",
    "store_settings",
]

MIDDLEWARE = [
    "config.logging.CorrelationIdMiddleware",
    "config.admin_security.AdminLoginThrottleMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

if DB_ENGINE not in {"sqlite", "postgresql"}:
    raise ValueError("DB_ENGINE must be sqlite or postgresql.")

if DB_ENGINE == "postgresql":
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": os.getenv("DB_NAME", "suhaasa"),
            "USER": os.getenv("DB_USER", "postgres"),
            "PASSWORD": os.getenv("DB_PASSWORD", ""),
            "HOST": os.getenv("DB_HOST", "localhost"),
            "PORT": os.getenv("DB_PORT", "5432"),
            "OPTIONS": DB_OPTIONS,
        }
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / os.getenv("DB_NAME", "db.sqlite3"),
            "OPTIONS": {"timeout": parse_positive_int(os.getenv("DB_SQLITE_TIMEOUT", "5"), name="DB_SQLITE_TIMEOUT")},
        }
    }

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "Asia/Kolkata"
USE_I18N = True
USE_TZ = True

STATIC_URL = os.getenv("STATIC_URL", "/static/")
STATIC_ROOT = Path(os.getenv("STATIC_ROOT", str(BASE_DIR / "staticfiles")))
MEDIA_URL = os.getenv("MEDIA_URL", "/media/")
MEDIA_ROOT = Path(os.getenv("MEDIA_ROOT", str(BASE_DIR / "media")))

if USE_CLOUDINARY:
    STORAGES = {
        "default": {
            "BACKEND": "cloudinary_storage.storage.MediaCloudinaryStorage",
        },
        "staticfiles": {
            "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage",
        },
    }
    CLOUDINARY_STORAGE = {
        'CLOUD_NAME': os.getenv('CLOUDINARY_CLOUD_NAME'),
        'API_KEY': os.getenv('CLOUDINARY_API_KEY'),
        'API_SECRET': os.getenv('CLOUDINARY_API_SECRET'),
    }
else:
    STORAGES = {
        "default": {
            "BACKEND": "django.core.files.storage.FileSystemStorage",
        },
        "staticfiles": {
            "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage",
        },
    }
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

CORS_ALLOWED_ORIGINS = [o.strip() for o in CORS_ALLOWED_ORIGINS_VALUE.split(",") if o.strip()]
CSRF_TRUSTED_ORIGINS = [o.strip() for o in CSRF_TRUSTED_ORIGINS_VALUE.split(",") if o.strip()]
CORS_ALLOW_CREDENTIALS = True
if DEPLOYMENT_ENV == "production" and "*" in CORS_ALLOWED_ORIGINS:
    raise ValueError("CORS_ALLOWED_ORIGINS cannot contain a wildcard when credentials are enabled.")

SESSION_COOKIE_SECURE = DJANGO_SECURE_COOKIES
CSRF_COOKIE_SECURE = DJANGO_SECURE_COOKIES
CSRF_COOKIE_HTTPONLY = parse_bool(
    os.getenv("DJANGO_CSRF_COOKIE_HTTPONLY", "False"),
    name="DJANGO_CSRF_COOKIE_HTTPONLY",
)
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = parse_samesite(os.getenv("DJANGO_SESSION_COOKIE_SAMESITE"))
SESSION_COOKIE_AGE = parse_positive_int(os.getenv("DJANGO_SESSION_COOKIE_AGE", str(14 * 24 * 60 * 60)), name="DJANGO_SESSION_COOKIE_AGE")
SESSION_EXPIRE_AT_BROWSER_CLOSE = parse_bool(
    os.getenv("DJANGO_SESSION_EXPIRE_AT_BROWSER_CLOSE", "False"),
    name="DJANGO_SESSION_EXPIRE_AT_BROWSER_CLOSE",
)
CSRF_COOKIE_SAMESITE = parse_samesite(os.getenv("DJANGO_CSRF_COOKIE_SAMESITE"))
CORS_ALLOW_HEADERS = [
    "accept", "accept-encoding", "authorization", "content-type", "dnt", "origin",
    "user-agent", "x-csrftoken", "x-requested-with", "x-suhaasa-guest-token", "idempotency-key",
    "x-product-image-delete-policy",
]

REST_FRAMEWORK = {
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.AllowAny"],
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework_simplejwt.authentication.JWTAuthentication",
        "rest_framework.authentication.SessionAuthentication",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "auth_login": os.getenv("DRF_THROTTLE_AUTH_LOGIN", "20/minute"),
        "auth_register": os.getenv("DRF_THROTTLE_AUTH_REGISTER", "10/hour"),
        "auth_refresh": os.getenv("DRF_THROTTLE_AUTH_REFRESH", "20/minute"),
    },
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=parse_positive_int(os.getenv("JWT_ACCESS_MINUTES", "10"), name="JWT_ACCESS_MINUTES")),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=parse_positive_int(os.getenv("JWT_REFRESH_DAYS", "7"), name="JWT_REFRESH_DAYS")),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "UPDATE_LAST_LOGIN": False,
}

RAZORPAY_KEY_ID = os.getenv("RAZORPAY_KEY_ID", "")
RAZORPAY_KEY_SECRET = os.getenv("RAZORPAY_KEY_SECRET", "")
RAZORPAY_WEBHOOK_SECRET = os.getenv("RAZORPAY_WEBHOOK_SECRET", "")
RAZORPAY_CONNECT_TIMEOUT = parse_positive_float(
    os.getenv("RAZORPAY_CONNECT_TIMEOUT", "3"), name="RAZORPAY_CONNECT_TIMEOUT", maximum=30.0
)
RAZORPAY_READ_TIMEOUT = parse_positive_float(
    os.getenv("RAZORPAY_READ_TIMEOUT", "10"), name="RAZORPAY_READ_TIMEOUT", maximum=120.0
)
RAZORPAY_REQUEST_TIMEOUT = (RAZORPAY_CONNECT_TIMEOUT, RAZORPAY_READ_TIMEOUT)
PENDING_PAYMENT_RESERVATION_SECONDS = int(os.getenv("PENDING_PAYMENT_RESERVATION_SECONDS", "1800"))

LOG_LEVEL = os.getenv("DJANGO_LOG_LEVEL", "INFO").upper()
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"structured": {"()": "config.logging.JsonFormatter"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "structured"}},
    "root": {"handlers": ["console"], "level": LOG_LEVEL},
}
