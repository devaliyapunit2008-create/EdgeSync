import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")

DATABASE_URL = os.getenv("DATABASE_URL")
NODE_URLS = {
    "node2": os.getenv("NODE2_URL", "http://127.0.0.1:8002").rstrip("/"),
    "node3": os.getenv("NODE3_URL", "http://127.0.0.1:8003").rstrip("/"),
}
MAX_BYTES = int(os.getenv("MAX_UPLOAD_MB", "25")) * 1024 * 1024
PUBLIC_URL = os.getenv("PUBLIC_URL", "http://127.0.0.1:8001").rstrip("/")
NODE_SECRET = os.getenv("EDGESYNC_NODE_SECRET", "")
JWT_SECRET = os.getenv("EDGESYNC_JWT_SECRET", "")


def require_secret(value, name):
    if len(value) < 32 or value.startswith("replace-"):
        raise RuntimeError(f"Configure {name} with at least 32 random characters in .env")
    return value
