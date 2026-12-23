from __future__ import annotations

import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = Path(os.getenv("DATA_DIR", str(PROJECT_ROOT / "data"))).resolve()
DB_PATH = Path(os.getenv("DB_PATH", str(DATA_DIR / "homy_cafe.db"))).resolve()
UPLOAD_DIR = Path(os.getenv("UPLOAD_DIR", str(DATA_DIR / "uploads"))).resolve()
ADMIN_DIR = Path(os.getenv("ADMIN_DIR", str(PROJECT_ROOT / "admin"))).resolve()
DISPLAY_DIR = Path(os.getenv("DISPLAY_DIR", str(PROJECT_ROOT / "display"))).resolve()

MENU_HOSTS = {
    h.strip().lower()
    for h in os.getenv(
        "MENU_HOSTS",
        os.getenv("MENU_HOST", "menu.local,menu.example.com"),
    ).split(",")
    if h.strip()
}
MANAGE_HOSTS = {
    h.strip().lower()
    for h in os.getenv(
        "MANAGE_HOSTS",
        os.getenv("MANAGE_HOST", "manage.local,manage.example.com"),
    ).split(",")
    if h.strip()
}
MENU_HOST = next(iter(MENU_HOSTS))
MANAGE_HOST = next(iter(MANAGE_HOSTS))

RAW_DIR = UPLOAD_DIR / "raw"
WEBP_DIR = UPLOAD_DIR / "webp"
THUMB_DIR = UPLOAD_DIR / "thumbs"

DEFAULT_SCREEN_CODE = os.getenv("DEFAULT_SCREEN_CODE", "homy-main-24")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "homyadmin")
HOMY_API_KEY = os.getenv("HOMY_API_KEY", "homy-dev-key-change-me")
SESSION_SECRET = os.getenv("SESSION_SECRET", "homy-local-session-secret-change-me")
APP_TIMEZONE = os.getenv("TZ", "Asia/Shanghai")
CORS_ORIGINS = [
    origin.strip()
    for origin in os.getenv("CORS_ORIGINS", "*").split(",")
    if origin.strip()
]

MAX_UPLOAD_BYTES = int(os.getenv("MAX_UPLOAD_BYTES", str(15 * 1024 * 1024)))
WEBP_MAX_DIM = int(os.getenv("WEBP_MAX_DIM", "1600"))
THUMB_MAX_DIM = int(os.getenv("THUMB_MAX_DIM", "360"))

# DeepSeek AI Assistant configuration
DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY", "").strip()
DEEPSEEK_BASE_URL = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com/v1").rstrip("/")
DEEPSEEK_MODEL = os.getenv("DEEPSEEK_MODEL", "deepseek-chat").strip()


def ensure_directories() -> None:
    for d in (DATA_DIR, UPLOAD_DIR, RAW_DIR, WEBP_DIR, THUMB_DIR):
        d.mkdir(parents=True, exist_ok=True)
