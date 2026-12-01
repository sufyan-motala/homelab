import os

FRONTEND_HOST = "https://videos.sufyan.ca"
CSRF_TRUSTED_ORIGINS = ["https://videos.sufyan.ca"]
PORTAL_NAME = "Sufyan's Videos"

# Database & Redis (read from compose.yaml environment)
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.environ.get("POSTGRES_DB", "mediacms"),
        "USER": os.environ.get("POSTGRES_USER", "mediacms"),
        "PASSWORD": os.environ.get("POSTGRES_PASSWORD", ""),
        "HOST": os.environ.get("POSTGRES_HOST", "mediacms-db"),
        "PORT": os.environ.get("POSTGRES_PORT", "5432"),
    }
}

REDIS_LOCATION = os.environ.get("REDIS_LOCATION", "redis://mediacms-redis:6379/1")
CELERY_BROKER_URL = REDIS_LOCATION
CELERY_RESULT_BACKEND = REDIS_LOCATION

# Public viewing, no guest signups
GLOBAL_LOGIN_REQUIRED = False
REGISTER_ALLOWED = False
USERS_CAN_SELF_REGISTER = False

# Admin-only uploads & private user list
CAN_ADD_MEDIA = "advancedUser"
ALLOW_ANONYMOUS_USER_LISTING = False
