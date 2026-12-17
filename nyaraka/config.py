import os
from datetime import timedelta

from dotenv import load_dotenv

load_dotenv()


class Config:
    SECRET_KEY = os.environ.get("NYARAKA_SECRET_KEY", "dev-secret")
    SQLALCHEMY_DATABASE_URI = os.environ.get(
        "DATABASE_URL",
        "postgresql://nyaraka:devpassword@localhost:5432/nyaraka",
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True}
    JSON_SORT_KEYS = False

    MAX_CONTENT_LENGTH = 50 * 1024 * 1024

    JWT_SECRET_KEY = os.environ.get("NYARAKA_JWT_SECRET", SECRET_KEY)
    JWT_ACCESS_TOKEN_EXPIRES = timedelta(hours=1)
    JWT_REFRESH_TOKEN_EXPIRES = timedelta(days=30)
    JWT_TOKEN_LOCATION = ["headers"]

    RATELIMIT_ENABLED = os.environ.get(
        "NYARAKA_RATELIMIT_ENABLED", "1"
    ) == "1"
    RATELIMIT_STORAGE_URI = os.environ.get(
        "NYARAKA_RATELIMIT_STORAGE", "memory://"
    )
    RATELIMIT_HEADERS_ENABLED = True
    RATELIMIT_STRATEGY = "fixed-window"
