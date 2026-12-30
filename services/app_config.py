"""
Centralized Database-Backed Operational Configuration with Caching.

Provides a single source of truth for operational settings that admins can
change at runtime (no module-level hardcoded constants required).
Secrets and deployment settings continue to come from .env via config.settings.
"""

from __future__ import annotations

import logging
import time
from threading import Lock
from typing import Any, Dict, Optional

from config.settings import get_settings
from database.sqlite_db import get_setting, set_setting

logger = logging.getLogger("UCBot.app_config")

_DEFAULT_OPERATIONAL: Dict[str, Any] = {
    "auto_cid_enabled": True,
    "baki_system": "on",
    "cookie_generator_enabled": True,
    "special_pricing_enabled": True,
    "maintenance_mode": False,
    "maintenance_message": "Bot is currently under maintenance. Please try again shortly.",
    "support_contact": "",
    "player_profile_escape_mode": "plain",  # plain | html
    "uid_cache_ttl": 60,
    "ff_profile_cache_ttl": 120,
    "ff_profile_fallback_enabled": True,
}

_lock = Lock()
_cache: Dict[str, Any] = {}
_cache_loaded_at: float = 0.0
_CACHE_TTL_SEC: float = 30.0


def _refresh_locked() -> None:
    global _cache, _cache_loaded_at
    settings = get_settings()
    defaults = dict(_DEFAULT_OPERATIONAL)
    defaults["uid_cache_ttl"] = settings.uid_cache_ttl
    merged: Dict[str, Any] = {}
    for k, default_val in defaults.items():
        val = get_setting(k, None)
        merged[k] = default_val if val is None else val
    _cache = merged
    _cache_loaded_at = time.time()


def invalidate_app_config_cache() -> None:
    """Clear cached operational configuration immediately after admin edits."""
    global _cache_loaded_at
    with _lock:
        _cache_loaded_at = 0.0
        _cache.clear()


def get_app_config(key: str, default: Any = None) -> Any:
    """Get a single operational config value from DB-backed cache."""
    with _lock:
        if not _cache or (time.time() - _cache_loaded_at) > _CACHE_TTL_SEC:
            _refresh_locked()
        if key in _cache:
            return _cache[key]
    val = get_setting(key, None)
    return default if val is None else val


def get_all_app_configs() -> Dict[str, Any]:
    with _lock:
        if not _cache or (time.time() - _cache_loaded_at) > _CACHE_TTL_SEC:
            _refresh_locked()
        return dict(_cache)


def set_app_config(key: str, value: Any) -> Any:
    set_setting(key, value)
    invalidate_app_config_cache()
    return value


def set_app_configs(updates: Dict[str, Any]) -> Dict[str, Any]:
    for k, v in updates.items():
        set_setting(k, v)
    invalidate_app_config_cache()
    return get_all_app_configs()
