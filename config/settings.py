"""
Centralized environment configuration management.
Loads and validates all credentials, endpoints, and runtime settings from .env.
"""

from __future__ import annotations

import os
import secrets
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ENV_FILE_PATH = PROJECT_ROOT / ".env"


class ConfigError(Exception):
    """Raised when required configuration is missing or invalid."""


def _parse_bool(value: Optional[str], default: bool = False) -> bool:
    if value is None or value.strip() == "":
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _parse_int(value: Optional[str], default: int, name: str) -> int:
    if value is None or value.strip() == "":
        return default
    try:
        return int(value.strip())
    except ValueError as exc:
        raise ConfigError(f"{name} must be an integer, got: {value!r}") from exc


def _parse_float(value: Optional[str], default: float, name: str) -> float:
    if value is None or value.strip() == "":
        return default
    try:
        return float(value.strip())
    except ValueError as exc:
        raise ConfigError(f"{name} must be a number, got: {value!r}") from exc


def _parse_int_list(value: Optional[str]) -> List[int]:
    if not value:
        return []
    result: List[int] = []
    for part in value.split(","):
        item = part.strip()
        if item:
            try:
                result.append(int(item))
            except ValueError:
                continue
    return result


def _parse_str_list(value: Optional[str]) -> List[str]:
    if not value:
        return []
    return [part.strip() for part in value.split(",") if part.strip()]


def _default_db_path() -> str:
    env_db = os.getenv("DB_PATH", "").strip()
    if env_db:
        return env_db
    if Path("/app/data").exists():
        return "/app/data/database.db"
    return str(PROJECT_ROOT / "data" / "database.db")


def _is_valid_http_url(url: str) -> bool:
    if not url:
        return False
    parsed = urlparse(url.format("123456") if "{}" in url else url)
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


@dataclass
class Settings:
    """Application-wide centralized settings loaded from .env."""

    # Telegram
    api_id: Optional[int] = None
    api_hash: str = ""
    session_string: str = ""
    command_prefix: str = "."
    admin_ids: List[int] = field(default_factory=list)
    admin_log_chat: str = ""

    # Branding & Developer Credit
    bot_name: str = "UCBot"
    developer_credit: str = "Flex Solutions"

    # Database
    db_path: str = ""

    # Admin Panel
    admin_enabled: bool = True
    admin_host: str = "0.0.0.0"
    admin_port: int = 8080
    admin_username: str = "admin"
    admin_password: str = ""
    admin_password_hash: str = ""
    admin_secret_key: str = ""

    # UID / Name-Fetching APIs
    uid_api_1_url: str = "https://nahianx.shop/api/uid-check?uid={}"
    uid_api_2_url: str = "https://topupkoro.com/api/checkuid?uid={}"
    uid_api_3_url: str = "https://8035.pinbot.shop/api/web/uid-check?uid={}"
    uid_api_timeout: float = 8.0
    uid_cache_ttl: int = 60
    ff_stats_api_url: str = (
        "https://freefire-api-hkqw.onrender.com/get_player_stats"
        "?server={server}&uid={uid}&matchmode={matchmode}&gamemode={gamemode}"
    )

    # Payment & Topup
    zinipay_api_key: str = ""
    zinipay_redirect_url: str = "https://autopaymentzinipay.onrender.com/success"
    zinipay_cancel_url: str = "https://autopaymentzinipay.onrender.com/cancel"
    zinipay_webhook_url: str = "https://autopaymentzinipay.onrender.com/webhook"
    zinipay_cus_email: str = "payments@flexsolutions.local"
    bkash: str = "Not Available"
    nagad: str = "Not Available"
    rocket: str = "Not Available"
    upay: str = "Not Available"
    binance_id: str = "Not Set"
    bank_details: str = "Not Set"

    topup_url: str = ""
    topup_api_key: str = ""
    topup_receiver_url: str = ""

    # AI / OpenRouter
    openrouter_api_keys: List[str] = field(default_factory=list)
    model_names: List[str] = field(default_factory=list)
    bot_referer_url: str = "https://t.me"

    # Logging
    log_level: str = "INFO"
    log_dir: str = str(PROJECT_ROOT / "logs")

    def sensitive_values(self) -> List[str]:
        """Return non-empty sensitive strings for log scrubbing."""
        values = [
            self.api_hash,
            self.session_string,
            self.admin_password,
            self.admin_password_hash,
            self.admin_secret_key,
            self.zinipay_api_key,
            self.topup_api_key,
            os.getenv("SG_PASSWORD", ""),
            os.getenv("SG_AUTOCODE", ""),
            os.getenv("INDO_PASSWORD", ""),
            os.getenv("INDO_AUTOCODE", ""),
            os.getenv("TARGET_MONGO_URI", ""),
        ]
        values.extend(self.openrouter_api_keys)
        return [v for v in values if v and len(v.strip()) >= 6]

    def to_safe_dict(self) -> Dict[str, Any]:
        """Return configuration metadata safe for admin panel display (no secrets)."""
        return {
            "bot_name": self.bot_name,
            "developer_credit": self.developer_credit,
            "command_prefix": self.command_prefix,
            "admin_ids_count": len(self.admin_ids),
            "admin_host": self.admin_host,
            "admin_port": self.admin_port,
            "admin_username": self.admin_username,
            "admin_password_configured": bool(self.admin_password_hash or self.admin_password),
            "telegram_api_configured": bool(self.api_id and self.api_hash),
            "telegram_session_configured": bool(self.session_string),
            "db_path": self.db_path,
            "uid_api_1_url": self.uid_api_1_url,
            "uid_api_2_url": self.uid_api_2_url,
            "uid_api_3_url": self.uid_api_3_url,
            "uid_api_timeout": self.uid_api_timeout,
            "uid_cache_ttl": self.uid_cache_ttl,
            "zinipay_configured": bool(self.zinipay_api_key),
            "topup_api_configured": bool(self.topup_url and self.topup_api_key),
            "openrouter_configured": bool(self.openrouter_api_keys and self.model_names),
            "log_level": self.log_level,
        }


_cached_settings: Optional[Settings] = None
_ephemeral_secret_key: str = secrets.token_hex(32)


def _load_from_env() -> Settings:
    if ENV_FILE_PATH.exists():
        load_dotenv(dotenv_path=ENV_FILE_PATH, override=False)
    else:
        load_dotenv(override=False)

    raw_api_id = os.getenv("API_ID", "").strip()
    api_id: Optional[int] = None
    if raw_api_id and raw_api_id.isdigit():
        api_id = int(raw_api_id)

    secret_key = os.getenv("ADMIN_SECRET_KEY", "").strip() or _ephemeral_secret_key

    return Settings(
        api_id=api_id,
        api_hash=os.getenv("API_HASH", "").strip(),
        session_string=os.getenv("SESSION_STRING", "").strip(),
        command_prefix=os.getenv("COMMAND_PREFIX", ".") or ".",
        admin_ids=_parse_int_list(os.getenv("ADMIN_IDS", "")),
        admin_log_chat=os.getenv("ADMIN_LOG_CHAT", "").strip(),
        bot_name=os.getenv("BOT_NAME", "UCBot").strip() or "UCBot",
        developer_credit=os.getenv("DEVELOPER_CREDIT", "Flex Solutions").strip() or "Flex Solutions",
        db_path=_default_db_path(),
        admin_enabled=_parse_bool(os.getenv("ADMIN_ENABLED"), default=True),
        admin_host=os.getenv("ADMIN_HOST", "0.0.0.0").strip() or "0.0.0.0",
        admin_port=_parse_int(os.getenv("ADMIN_PORT"), 8080, "ADMIN_PORT"),
        admin_username=os.getenv("ADMIN_USERNAME", "admin").strip() or "admin",
        admin_password=os.getenv("ADMIN_PASSWORD", ""),
        admin_password_hash=os.getenv("ADMIN_PASSWORD_HASH", "").strip(),
        admin_secret_key=secret_key,
        uid_api_1_url=os.getenv("UID_API_1_URL", "https://nahianx.shop/api/uid-check?uid={}").strip(),
        uid_api_2_url=os.getenv("UID_API_2_URL", "https://topupkoro.com/api/checkuid?uid={}").strip(),
        uid_api_3_url=os.getenv("UID_API_3_URL", "https://8035.pinbot.shop/api/web/uid-check?uid={}").strip(),
        uid_api_timeout=_parse_float(os.getenv("UID_API_TIMEOUT"), 8.0, "UID_API_TIMEOUT"),
        uid_cache_ttl=_parse_int(os.getenv("UID_CACHE_TTL"), 60, "UID_CACHE_TTL"),
        ff_stats_api_url=os.getenv(
            "FF_STATS_API_URL",
            "https://freefire-api-hkqw.onrender.com/get_player_stats"
            "?server={server}&uid={uid}&matchmode={matchmode}&gamemode={gamemode}",
        ).strip(),
        zinipay_api_key=os.getenv("ZINIPAY_API_KEY", "").strip(),
        zinipay_redirect_url=os.getenv(
            "ZINIPAY_REDIRECT_URL", "https://autopaymentzinipay.onrender.com/success"
        ).strip(),
        zinipay_cancel_url=os.getenv(
            "ZINIPAY_CANCEL_URL", "https://autopaymentzinipay.onrender.com/cancel"
        ).strip(),
        zinipay_webhook_url=os.getenv(
            "ZINIPAY_WEBHOOK_URL", "https://autopaymentzinipay.onrender.com/webhook"
        ).strip(),
        zinipay_cus_email=os.getenv("ZINIPAY_CUS_EMAIL", "payments@flexsolutions.local").strip(),
        bkash=os.getenv("BKASH", "Not Available").strip(),
        nagad=os.getenv("NAGAD", "Not Available").strip(),
        rocket=os.getenv("ROCKET", "Not Available").strip(),
        upay=os.getenv("UPAY", "Not Available").strip(),
        binance_id=os.getenv("BINANCE_ID", "Not Set").strip(),
        bank_details=os.getenv("BANK_DETAILS", "Not Set").strip(),
        topup_url=os.getenv("TOPUP_URL", "").strip(),
        topup_api_key=os.getenv("TOPUP_API_KEY", "").strip(),
        topup_receiver_url=os.getenv("TOPUP_RECIEVER_URL", "").strip(),
        openrouter_api_keys=_parse_str_list(os.getenv("OPENROUTER_API_KEYS", "")),
        model_names=_parse_str_list(os.getenv("MODEL_NAMES", "")),
        bot_referer_url=os.getenv("BOT_REFERER_URL", "https://t.me").strip(),
        log_level=os.getenv("LOG_LEVEL", "INFO").strip().upper() or "INFO",
        log_dir=os.getenv("LOG_DIR", str(PROJECT_ROOT / "logs")).strip() or str(PROJECT_ROOT / "logs"),
    )


def get_settings() -> Settings:
    """Return cached Settings instance, loading from environment if needed."""
    global _cached_settings
    if _cached_settings is None:
        _cached_settings = _load_from_env()
    return _cached_settings


def reload_settings() -> Settings:
    """Force reload of .env and refresh cached Settings."""
    global _cached_settings
    _cached_settings = _load_from_env()
    return _cached_settings


def validate_startup_config(require_telegram: bool = True) -> List[str]:
    """
    Validate configuration at startup.
    Returns non-fatal warnings and raises ConfigError on fatal misconfiguration.
    """
    settings = reload_settings()
    errors: List[str] = []
    warnings: List[str] = []

    raw_api_id = os.getenv("API_ID", "").strip()
    if raw_api_id and (not raw_api_id.isdigit() or int(raw_api_id) <= 0):
        errors.append("API_ID must be a positive numeric Telegram API ID.")

    if require_telegram:
        if not settings.api_id:
            errors.append("API_ID is missing or invalid in .env.")
        if not settings.api_hash or settings.api_hash == "your_telegram_api_hash":
            errors.append("API_HASH is missing in .env.")

    if not (1 <= settings.admin_port <= 65535):
        errors.append(f"ADMIN_PORT must be between 1 and 65535 (got {settings.admin_port}).")

    if settings.uid_api_timeout <= 0 or settings.uid_api_timeout > 60:
        errors.append("UID_API_TIMEOUT must be > 0 and <= 60 seconds.")

    for idx, url in enumerate(
        [settings.uid_api_1_url, settings.uid_api_2_url, settings.uid_api_3_url], start=1
    ):
        if url and not _is_valid_http_url(url):
            errors.append(f"UID_API_{idx}_URL is not a valid HTTP/HTTPS URL: {url!r}")

    if not settings.admin_password_hash and not settings.admin_password:
        warnings.append(
            "Neither ADMIN_PASSWORD_HASH nor ADMIN_PASSWORD is set; admin login will be disabled until configured."
        )
    elif settings.admin_password == "change_this_password":
        warnings.append(
            "ADMIN_PASSWORD is still set to the default 'change_this_password'. Update it in .env for production."
        )

    if not settings.admin_ids:
        warnings.append("ADMIN_IDS is empty; Telegram admin commands will deny all senders.")

    if errors:
        raise ConfigError("Invalid configuration:\n  - " + "\n  - ".join(errors))

    return warnings
