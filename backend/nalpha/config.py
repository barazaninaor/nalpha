"""Settings from the environment (secrets) and from strategy.yaml (thresholds)."""
from __future__ import annotations

import json
import os
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BACKEND_DIR.parent / ".env")


@lru_cache
def strategy() -> dict[str, Any]:
    with open(BACKEND_DIR / "config" / "strategy.yaml", encoding="utf-8") as handle:
        return yaml.safe_load(handle)


@lru_cache
def screener_symbols() -> dict[str, dict[str, Any]]:
    """Every symbol of the Screener page. `bot` marks the ones the trading system may trade."""
    with open(BACKEND_DIR / "config" / "symbols.yaml", encoding="utf-8") as handle:
        extra = yaml.safe_load(handle)["symbols"]
    return ({s: info | {"bot": True} for s, info in strategy()["universe"].items()}
            | {s: info | {"bot": False} for s, info in extra.items()})


def method_version() -> str:
    """Short fingerprint of the trading rules. It changes with any setting, so results can be told apart."""
    return sha256(json.dumps(strategy(), sort_keys=True).encode()).hexdigest()[:7]


def database_url() -> str:
    url = os.getenv("DATABASE_URL", "").strip()
    if not url:
        raise RuntimeError("DATABASE_URL is not set")
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


def secret_key() -> str:
    key = os.getenv("SECRET_KEY", "").strip()
    if len(key) < 32:
        raise RuntimeError("SECRET_KEY must be set to at least 32 characters")
    return key


def cors_origins() -> list[str]:
    raw = os.getenv("CORS_ORIGINS", "http://localhost:5173,https://barazaninaor.github.io")
    return [origin.strip().rstrip("/") for origin in raw.split(",") if origin.strip()]
