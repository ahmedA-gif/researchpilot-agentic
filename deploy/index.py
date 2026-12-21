"""Production-only Vercel ASGI entry point."""
import os

url = os.getenv("DATABASE_URL_UNPOOLED") or os.environ["DATABASE_URL"]
if not url.startswith(("postgresql://", "postgresql+psycopg://", "postgres://")):
    raise RuntimeError("The hosted API requires a PostgreSQL database")
os.environ.update(
    DATABASE_URL="postgresql+psycopg://" + url.split("://",1)[1],
    APP_ENV="production", COOKIE_SECURE="true", INLINE_WORKER="false",
    DATA_DIR="/tmp/researchpilot", SERVERLESS="true",
)
from backend.main import app
