"""
Free Fire Player Profile Integration Service.

Integrates two configurable external profile APIs (without removing existing UID check APIs):
  1. Raigen API   (snake_case, nested under `data`)
  2. QuickInfo API (camelCase, flat top-level structure)

Features:
- Separate response parsers tailored to the inspected live JSON structures.
- Standardized internal player profile model.
- Priority ordering & automatic fallback on network, timeout, HTTP, JSON, or invalid-data errors.
- Strict URL validation & SSRF protection (blocks local/private/metadata IPs, enforces HTTPS in prod).
- API key masking (never exposed in frontend responses or logs).
- Connection pooling, controlled concurrency, limited retries, TTL caching, and in-flight deduplication.
- Field-level display toggles & safe omission of missing values.
- Telegram-safe escaping & template rendering via dynamic placeholders.
"""

from __future__ import annotations

import asyncio
import html
import ipaddress
import logging
import os
import re
import socket
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from threading import Lock
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

import httpx

from database.sqlite_db import (
    get_api_metrics,
    get_setting,
    record_activity,
    record_api_metric,
    set_setting,
)

logger = logging.getLogger("UCBot.player_profile")

PROFILE_APIS_SETTINGS_KEY = "ff_player_profile_apis"
PROFILE_OPTIONS_SETTINGS_KEY = "ff_player_profile_options"
PROFILE_FIELDS_SETTINGS_KEY = "ff_player_profile_fields"

# Rank code -> readable Free Fire tier fallback (used when API only provides numeric rank ID)
_RANK_LABEL_MAP: Dict[int, str] = {
    301: "Bronze I", 302: "Bronze II", 303: "Bronze III",
    304: "Silver I", 305: "Silver II", 306: "Silver III",
    307: "Gold I", 308: "Gold II", 309: "Gold III", 310: "Gold IV",
    311: "Platinum I", 312: "Platinum II", 313: "Platinum III", 314: "Platinum IV",
    315: "Diamond I", 316: "Diamond II", 317: "Diamond III", 318: "Diamond IV",
    319: "Heroic", 320: "Heroic", 321: "Heroic", 322: "Heroic",
    323: "Master", 324: "Master", 325: "Master", 326: "Master",
    327: "Grandmaster",
}

_RAIGEN_GENDER_MAP = {1: "Male", 2: "Female"}
_RAIGEN_LANGUAGE_MAP = {1: "English", 2: "Hindi", 3: "Indonesian", 4: "Thai", 5: "Vietnamese", 6: "Portuguese", 7: "Spanish"}
_ACCOUNT_TYPE_MAP = {1: "Garena", 2: "Guest", 3: "Facebook", 4: "VK", 5: "Google"}

# All standardized player profile fields exposed to admin UI & template engine
PLAYER_PROFILE_FIELDS: List[Dict[str, str]] = [
    {"key": "player_name", "label": "Player Name", "group": "Basic"},
    {"key": "player_uid", "label": "Player UID", "group": "Basic"},
    {"key": "player_level", "label": "Level", "group": "Basic"},
    {"key": "player_exp", "label": "Experience (EXP)", "group": "Basic"},
    {"key": "level_progress", "label": "Level Progress", "group": "Basic"},
    {"key": "player_region", "label": "Region", "group": "Basic"},
    {"key": "player_likes", "label": "Likes", "group": "Basic"},
    {"key": "account_type", "label": "Account Type", "group": "Basic"},
    {"key": "release_version", "label": "Release Version", "group": "Basic"},
    {"key": "created_at", "label": "Created Date", "group": "Basic"},
    {"key": "last_login_at", "label": "Last Login", "group": "Basic"},
    {"key": "title_name", "label": "Title", "group": "Basic"},
    {"key": "elite_pass", "label": "Elite Pass", "group": "Basic"},
    {"key": "badge_count", "label": "Badges", "group": "Basic"},
    {"key": "season_id", "label": "Season ID", "group": "Basic"},
    {"key": "prime_level", "label": "Prime Level", "group": "Basic"},
    {"key": "player_guild", "label": "Guild Name", "group": "Guild"},
    {"key": "guild_id", "label": "Guild ID", "group": "Guild"},
    {"key": "guild_level", "label": "Guild Level", "group": "Guild"},
    {"key": "guild_members", "label": "Guild Members", "group": "Guild"},
    {"key": "br_rank", "label": "BR Rank", "group": "Rank"},
    {"key": "br_rank_points", "label": "BR Rank Points", "group": "Rank"},
    {"key": "br_max_rank", "label": "BR Max Rank", "group": "Rank"},
    {"key": "cs_rank", "label": "CS Rank", "group": "Rank"},
    {"key": "cs_rank_points", "label": "CS Rank Points", "group": "Rank"},
    {"key": "cs_max_rank", "label": "CS Max Rank", "group": "Rank"},
    {"key": "cs_peak_points", "label": "CS Peak Points", "group": "Rank"},
    {"key": "pet_name", "label": "Pet Name", "group": "Pet"},
    {"key": "pet_id", "label": "Pet ID", "group": "Pet"},
    {"key": "pet_level", "label": "Pet Level", "group": "Pet"},
    {"key": "pet_exp", "label": "Pet EXP", "group": "Pet"},
    {"key": "pet_skill", "label": "Pet Skill", "group": "Pet"},
    {"key": "avatar_name", "label": "Avatar / Character", "group": "Loadout"},
    {"key": "equipped_skills", "label": "Equipped Skills", "group": "Loadout"},
    {"key": "diamond_cost", "label": "Diamond Cost", "group": "Social"},
    {"key": "credit_score", "label": "Credit Score", "group": "Social"},
    {"key": "gender", "label": "Gender", "group": "Social"},
    {"key": "language", "label": "Language", "group": "Social"},
    {"key": "signature", "label": "Signature", "group": "Social"},
]

PLAYER_PROFILE_PLACEHOLDER_KEYS = {f["key"] for f in PLAYER_PROFILE_FIELDS} | {"profile_provider", "profile_latency_ms"}

DEFAULT_VISIBLE_FIELDS: Dict[str, bool] = {f["key"]: True for f in PLAYER_PROFILE_FIELDS}


@dataclass
class PlayerProfile:
    """Standardized internal Free Fire player profile model."""

    player_uid: str
    player_name: Optional[str] = None
    player_level: Optional[int] = None
    player_exp: Optional[int] = None
    level_progress: Optional[str] = None
    player_region: Optional[str] = None
    player_likes: Optional[int] = None
    account_type: Optional[str] = None
    release_version: Optional[str] = None
    created_at: Optional[str] = None
    last_login_at: Optional[str] = None
    title_name: Optional[str] = None
    elite_pass: Optional[str] = None
    badge_count: Optional[int] = None
    season_id: Optional[int] = None
    prime_level: Optional[int] = None

    player_guild: Optional[str] = None
    guild_id: Optional[str] = None
    guild_level: Optional[int] = None
    guild_members: Optional[str] = None

    br_rank: Optional[str] = None
    br_rank_points: Optional[int] = None
    br_max_rank: Optional[str] = None
    cs_rank: Optional[str] = None
    cs_rank_points: Optional[int] = None
    cs_max_rank: Optional[str] = None
    cs_peak_points: Optional[int] = None

    pet_name: Optional[str] = None
    pet_id: Optional[int] = None
    pet_level: Optional[int] = None
    pet_exp: Optional[int] = None
    pet_skill: Optional[str] = None

    avatar_name: Optional[str] = None
    equipped_skills: Optional[str] = None

    diamond_cost: Optional[int] = None
    credit_score: Optional[int] = None
    gender: Optional[str] = None
    language: Optional[str] = None
    signature: Optional[str] = None

    provider: str = ""
    api_id: str = ""
    latency_ms: float = 0.0
    cached: bool = False
    raw_extra: Dict[str, Any] = field(default_factory=dict)

    def to_template_dict(self) -> Dict[str, Any]:
        """Return dict containing only non-empty, sanitized values for rendering."""
        d = asdict(self)
        d.pop("raw_extra", None)
        d["profile_provider"] = self.provider
        d["profile_latency_ms"] = f"{self.latency_ms:.0f}ms"
        return d

    def has_valid_identity(self) -> bool:
        """Require a valid UID and a real player name."""
        return bool(self.player_uid and self.player_name and self.player_name.strip())


# ═══════════════════════════════════════════════════════════
#             URL VALIDATION & SSRF PROTECTION
# ═══════════════════════════════════════════════════════════

_ALLOWED_DEFAULT_HOSTS = {
    "raigen.site",
    "qckinfo.vercel.app",
    "nahianx.shop",
    "topupkoro.com",
    "8035.pinbot.shop",
    "freefire-api-hkqw.onrender.com",
}

_BLOCKED_HOSTNAMES = {"localhost", "metadata.google.internal", "metadata", "ip6-localhost"}


def _is_production() -> bool:
    return os.getenv("ENVIRONMENT", os.getenv("ENV", "development")).strip().lower() in {
        "prod", "production"
    }


def _is_private_or_reserved_ip(ip_str: str) -> bool:
    try:
        ip = ipaddress.ip_address(ip_str)
    except ValueError:
        return True
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def validate_api_url(url: str, *, require_uid_placeholder: bool = False, resolve_dns: bool = False) -> Tuple[bool, str]:
    """Validate configurable API URL against SSRF, bad schemes, and missing placeholders."""
    raw = str(url or "").strip()
    if not raw:
        return False, "API URL cannot be empty."

    if require_uid_placeholder and "{uid}" not in raw and "{}" not in raw:
        return False, "API URL must include the {uid} placeholder."

    # Substitute sample values before parsing URL structure
    sample = raw.replace("{uid}", "123456789").replace("{region}", "BD").replace("{key}", "sample").replace("{}", "123456789")
    parsed = urlparse(sample)

    if parsed.scheme not in {"https", "http"}:
        return False, f"Unsupported URL scheme: {parsed.scheme!r}. Use https://"
    if _is_production() and parsed.scheme != "https":
        return False, "HTTPS is required for external API URLs in production."

    host = (parsed.hostname or "").strip().lower()
    if not host:
        return False, "API URL is missing a valid hostname."
    if host in _BLOCKED_HOSTNAMES or host.endswith(".local") or host.endswith(".internal"):
        return False, f"Host {host!r} is blocked by SSRF protection."

    # Block direct private/loopback IP literals
    try:
        ipaddress.ip_address(host)
        if _is_private_or_reserved_ip(host):
            return False, f"IP address {host!r} is blocked by SSRF protection."
    except ValueError:
        pass

    # Optional allowlist enforcement via env var FF_ALLOWED_API_HOSTS
    extra_hosts_env = os.getenv("FF_ALLOWED_API_HOSTS", "").strip()
    if extra_hosts_env:
        allowed = {h.strip().lower() for h in extra_hosts_env.split(",") if h.strip()} | _ALLOWED_DEFAULT_HOSTS
        if host not in allowed and not any(host.endswith("." + a) for a in allowed):
            return False, f"Host {host!r} is not in allowed API hosts."

    if resolve_dns:
        try:
            infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80), proto=socket.IPPROTO_TCP)
            for info in infos:
                addr = info[4][0]
                if _is_private_or_reserved_ip(addr):
                    return False, f"Host {host!r} resolves to private/internal IP and is blocked."
        except socket.gaierror:
            return False, f"Unable to resolve hostname {host!r}."

    return True, ""


def mask_url_secrets(url: str) -> str:
    """Mask `key`, `api_key`, `apikey`, `token` query parameters for safe display/logging."""
    raw = str(url or "").strip()
    if not raw:
        return ""
    try:
        # Preserve {uid} placeholder safely
        sentinel = "__UID_PLACEHOLDER__"
        temp = raw.replace("{uid}", sentinel)
        parsed = urlparse(temp)
        if not parsed.query:
            return raw
        q_pairs = parse_qsl(parsed.query, keep_blank_values=True)
        masked_pairs = []
        for k, v in q_pairs:
            if k.lower() in {"key", "api_key", "apikey", "token", "secret"} and v and v != "{key}":
                masked = (v[:2] + "****") if len(v) > 2 else "****"
                masked_pairs.append((k, masked))
            else:
                masked_pairs.append((k, v))
        new_query = urlencode(masked_pairs, safe="{}_")
        rebuilt = urlunparse((parsed.scheme, parsed.netloc, parsed.path, parsed.params, new_query, parsed.fragment))
        return rebuilt.replace(sentinel, "{uid}")
    except Exception:
        return re.sub(r"([?&](?:key|api_key|apikey|token|secret)=)[^&]+", r"\1****", raw, flags=re.I)


def mask_secret_value(val: str) -> str:
    s = str(val or "").strip()
    if not s:
        return ""
    return (s[:2] + "•" * min(8, max(4, len(s) - 2))) if len(s) > 2 else "••••"


# ═══════════════════════════════════════════════════════════
#                CONFIG MANAGEMENT (DB-BACKED)
# ═══════════════════════════════════════════════════════════

def _default_profile_apis() -> List[Dict[str, Any]]:
    return [
        {
            "id": "ff_raigen",
            "name": "Raigen API",
            "url": os.getenv(
                "FF_PROFILE_API_1_URL",
                "https://raigen.site/raigen/infoff.php/ffinfo?key=raigenff&uid={uid}&region=BD",
            ).strip(),
            "api_key": os.getenv("FF_PROFILE_API_1_KEY", "raigenff").strip(),
            "region": os.getenv("FF_PROFILE_API_1_REGION", "BD").strip() or "BD",
            "parser": "raigen",
            "enabled": True,
            "priority": 1,
            "timeout": float(os.getenv("FF_PROFILE_API_TIMEOUT", "10")),
            "retry_count": 1,
            "field_mappings": {},
        },
        {
            "id": "ff_quickinfo",
            "name": "QuickInfo API",
            "url": os.getenv(
                "FF_PROFILE_API_2_URL",
                "https://qckinfo.vercel.app/info?uid={uid}&key=quickog",
            ).strip(),
            "api_key": os.getenv("FF_PROFILE_API_2_KEY", "quickog").strip(),
            "region": os.getenv("FF_PROFILE_API_2_REGION", "BD").strip() or "BD",
            "parser": "quickinfo",
            "enabled": True,
            "priority": 2,
            "timeout": float(os.getenv("FF_PROFILE_API_TIMEOUT", "10")),
            "retry_count": 1,
            "field_mappings": {},
        },
    ]


def _default_profile_options() -> Dict[str, Any]:
    return {
        "fallback_enabled": True,
        "cache_ttl_seconds": 120,
        "max_concurrency": 6,
        "rate_limit_per_user_per_min": 15,
        "connect_timeout": 5.0,
    }


def _strip_key_from_url_if_separate(url: str) -> str:
    """Keep url template intact; if explicit api_key is provided, replace key= query param at call time."""
    return url


def _build_request_url(api_cfg: Dict[str, Any], uid: str) -> str:
    raw_url = str(api_cfg.get("url") or "").strip()
    region = str(api_cfg.get("region") or "BD").strip() or "BD"
    api_key = str(api_cfg.get("api_key") or "").strip()

    if "{uid}" in raw_url:
        url = raw_url.replace("{uid}", uid)
    elif "{}" in raw_url:
        url = raw_url.replace("{}", uid)
    else:
        sep = "&" if "?" in raw_url else "?"
        url = f"{raw_url}{sep}uid={uid}"

    url = url.replace("{region}", region).replace("{key}", api_key)

    # Apply explicit api_key or region override if present in config and query param exists
    try:
        parsed = urlparse(url)
        pairs = parse_qsl(parsed.query, keep_blank_values=True)
        updated_pairs = []
        has_region = False
        for k, v in pairs:
            kl = k.lower()
            if kl == "key" and api_key:
                updated_pairs.append((k, api_key))
            elif kl == "region" and region:
                updated_pairs.append((k, region))
                has_region = True
            else:
                updated_pairs.append((k, v))
        if not has_region and api_cfg.get("parser") == "raigen" and region:
            updated_pairs.append(("region", region))
        url = urlunparse((parsed.scheme, parsed.netloc, parsed.path, parsed.params, urlencode(updated_pairs), parsed.fragment))
    except Exception:
        pass
    return url


_cfg_lock = Lock()
_cached_apis: Optional[List[Dict[str, Any]]] = None
_cached_opts: Optional[Dict[str, Any]] = None
_cached_fields: Optional[Dict[str, bool]] = None


def invalidate_profile_config_cache() -> None:
    global _cached_apis, _cached_opts, _cached_fields
    with _cfg_lock:
        _cached_apis = None
        _cached_opts = None
        _cached_fields = None
    clear_profile_cache()


def get_profile_api_configs(*, include_secrets: bool = False) -> List[Dict[str, Any]]:
    global _cached_apis
    with _cfg_lock:
        if _cached_apis is None:
            defaults = {c["id"]: c for c in _default_profile_apis()}
            saved = get_setting(PROFILE_APIS_SETTINGS_KEY)
            merged: List[Dict[str, Any]] = []
            seen = set()
            if isinstance(saved, list):
                for item in saved:
                    if not isinstance(item, dict) or item.get("id") not in defaults:
                        continue
                    aid = item["id"]
                    base = dict(defaults[aid])
                    base.update(
                        {
                            "name": str(item.get("name") or base["name"]).strip()[:60] or base["name"],
                            "url": str(item.get("url") or base["url"]).strip(),
                            "api_key": str(item.get("api_key") if item.get("api_key") is not None else base["api_key"]).strip(),
                            "region": str(item.get("region") or base["region"]).strip() or "BD",
                            "enabled": bool(item.get("enabled", base["enabled"])),
                            "priority": max(1, min(10, int(item.get("priority", base["priority"])))),
                            "timeout": max(1.0, min(60.0, float(item.get("timeout", base["timeout"])))),
                            "retry_count": max(0, min(3, int(item.get("retry_count", base["retry_count"])))),
                            "field_mappings": item.get("field_mappings") if isinstance(item.get("field_mappings"), dict) else {},
                        }
                    )
                    merged.append(base)
                    seen.add(aid)
            for aid, base in defaults.items():
                if aid not in seen:
                    merged.append(dict(base))
            merged.sort(key=lambda x: (int(x["priority"]), x["id"]))
            _cached_apis = merged
        raw_list = [dict(c) for c in _cached_apis]

    if include_secrets:
        return raw_list

    # Safe copy for frontend / logs (never expose secrets)
    safe_list: List[Dict[str, Any]] = []
    for c in raw_list:
        safe = dict(c)
        key_val = safe.pop("api_key", "")
        safe["api_key_configured"] = bool(key_val)
        safe["api_key_masked"] = mask_secret_value(key_val)
        safe["url_display"] = mask_url_secrets(safe.get("url", ""))
        safe["url"] = mask_url_secrets(safe.get("url", ""))
        safe_list.append(safe)
    return safe_list


def get_profile_options() -> Dict[str, Any]:
    global _cached_opts
    with _cfg_lock:
        if _cached_opts is None:
            opts = dict(_default_profile_options())
            saved = get_setting(PROFILE_OPTIONS_SETTINGS_KEY)
            if isinstance(saved, dict):
                opts["fallback_enabled"] = bool(saved.get("fallback_enabled", opts["fallback_enabled"]))
                opts["cache_ttl_seconds"] = max(0, min(3600, int(saved.get("cache_ttl_seconds", opts["cache_ttl_seconds"]))))
                opts["max_concurrency"] = max(1, min(32, int(saved.get("max_concurrency", opts["max_concurrency"]))))
                opts["rate_limit_per_user_per_min"] = max(1, min(120, int(saved.get("rate_limit_per_user_per_min", opts["rate_limit_per_user_per_min"]))))
                opts["connect_timeout"] = max(1.0, min(20.0, float(saved.get("connect_timeout", opts["connect_timeout"]))))
            _cached_opts = opts
        return dict(_cached_opts)


def get_visible_profile_fields() -> Dict[str, bool]:
    global _cached_fields
    with _cfg_lock:
        if _cached_fields is None:
            fields = dict(DEFAULT_VISIBLE_FIELDS)
            saved = get_setting(PROFILE_FIELDS_SETTINGS_KEY)
            if isinstance(saved, dict):
                for k in fields:
                    if k in saved:
                        fields[k] = bool(saved[k])
            _cached_fields = fields
        return dict(_cached_fields)


def save_profile_config(
    apis: Optional[List[Dict[str, Any]]] = None,
    options: Optional[Dict[str, Any]] = None,
    visible_fields: Optional[Dict[str, bool]] = None,
    operator: str = "admin",
) -> Dict[str, Any]:
    """Validate and persist Free Fire Player Profile API config, preserving existing secrets when masked."""
    existing_map = {c["id"]: c for c in get_profile_api_configs(include_secrets=True)}
    defaults_map = {c["id"]: c for c in _default_profile_apis()}

    if apis is not None:
        cleaned: List[Dict[str, Any]] = []
        for item in apis:
            aid = str(item.get("id", "")).strip()
            if aid not in defaults_map:
                continue
            prev = existing_map.get(aid, defaults_map[aid])
            raw_url = str(item.get("url") or "").strip()
            # If frontend echoed back the masked URL, preserve existing real URL
            if "****" in raw_url or not raw_url:
                raw_url = prev["url"]

            ok, err = validate_api_url(raw_url, require_uid_placeholder=True)
            if not ok:
                raise ValueError(f"{prev['name']}: {err}")

            # Preserve existing API key unless admin explicitly provides a new unmasked key
            incoming_key = item.get("api_key")
            if incoming_key is None or str(incoming_key).strip() == "" or "•" in str(incoming_key) or "****" in str(incoming_key):
                api_key = prev.get("api_key", "")
            else:
                api_key = str(incoming_key).strip()

            cleaned.append(
                {
                    "id": aid,
                    "name": str(item.get("name") or prev["name"]).strip()[:60] or prev["name"],
                    "url": raw_url,
                    "api_key": api_key,
                    "region": str(item.get("region") or prev.get("region") or "BD").strip()[:10] or "BD",
                    "parser": prev["parser"],
                    "enabled": bool(item.get("enabled", prev.get("enabled", True))),
                    "priority": max(1, min(10, int(item.get("priority", prev.get("priority", 1))))),
                    "timeout": max(1.0, min(60.0, float(item.get("timeout", prev.get("timeout", 10.0))))),
                    "retry_count": max(0, min(3, int(item.get("retry_count", prev.get("retry_count", 1))))),
                    "field_mappings": item.get("field_mappings") if isinstance(item.get("field_mappings"), dict) else prev.get("field_mappings", {}),
                }
            )
        cleaned.sort(key=lambda x: (x["priority"], x["id"]))
        set_setting(PROFILE_APIS_SETTINGS_KEY, cleaned)

    if options is not None:
        cur = get_profile_options()
        new_opts = {
            "fallback_enabled": bool(options.get("fallback_enabled", cur["fallback_enabled"])),
            "cache_ttl_seconds": max(0, min(3600, int(options.get("cache_ttl_seconds", cur["cache_ttl_seconds"])))),
            "max_concurrency": max(1, min(32, int(options.get("max_concurrency", cur["max_concurrency"])))),
            "rate_limit_per_user_per_min": max(1, min(120, int(options.get("rate_limit_per_user_per_min", cur["rate_limit_per_user_per_min"])))),
            "connect_timeout": max(1.0, min(20.0, float(options.get("connect_timeout", cur["connect_timeout"])))),
        }
        set_setting(PROFILE_OPTIONS_SETTINGS_KEY, new_opts)

    if visible_fields is not None:
        cur_f = get_visible_profile_fields()
        for k in cur_f:
            if k in visible_fields:
                cur_f[k] = bool(visible_fields[k])
        set_setting(PROFILE_FIELDS_SETTINGS_KEY, cur_f)

    invalidate_profile_config_cache()
    record_activity(operator, "ff_profile_api_updated", "player_profile", "Updated Free Fire Player Profile API settings")
    return get_profile_admin_summary()


# ═══════════════════════════════════════════════════════════
#             RESPONSE SANITIZATION & PARSERS
# ═══════════════════════════════════════════════════════════

def _clean_str(val: Any) -> Optional[str]:
    if val is None:
        return None
    s = str(val).replace("\xa0", " ").replace("\x00", "").strip()
    if not s or s.lower() in {"none", "null", "n/a", "undefined"}:
        return None
    # Limit length to prevent payload abuse
    return s[:200]


def _clean_int(val: Any) -> Optional[int]:
    if val is None or isinstance(val, bool):
        return None
    try:
        return int(val)
    except (TypeError, ValueError):
        return None


def _fmt_unix_ts(val: Any) -> Optional[str]:
    ts = _clean_int(val)
    if ts is None or ts <= 0:
        return None
    try:
        dt = datetime.fromtimestamp(ts, tz=timezone.utc)
        return dt.strftime("%d %b %Y, %I:%M %p")
    except Exception:
        return None


def _format_rank_code(rank_id: Any, rank_name: Any = None) -> Optional[str]:
    name = _clean_str(rank_name)
    if name:
        return name
    code = _clean_int(rank_id)
    if code is None:
        return None
    label = _RANK_LABEL_MAP.get(code)
    if label:
        return f"{label} ({code})"
    return str(code)


def _get_nested(obj: Any, path: str) -> Any:
    cur = obj
    for part in str(path or "").split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return None
    return cur


def _apply_field_mappings(profile: PlayerProfile, payload: Dict[str, Any], mappings: Dict[str, str]) -> None:
    if not mappings:
        return
    for internal_field, json_path in mappings.items():
        if internal_field in PLAYER_PROFILE_PLACEHOLDER_KEYS and json_path:
            val = _get_nested(payload, json_path)
            cleaned = _clean_str(val)
            if cleaned is not None and hasattr(profile, internal_field):
                setattr(profile, internal_field, cleaned)


def parse_raigen_response(uid: str, status_code: int, payload: Any, field_mappings: Optional[Dict[str, str]] = None) -> PlayerProfile:
    """
    Parse verified Raigen API response structure:
      {"success": true, "region": "BD", "uid": "...", "data": {
          "basic_info": {account_id, nickname, level, exp, region, liked, account_type,
                         rank, ranking_points, max_rank, cs_rank, cs_ranking_points, cs_max_rank,
                         has_elite_pass, badge_cnt, season_id, release_version, create_at, last_login_at},
          "clan_basic_info": {clan_id, clan_name, clan_level, current_members, max_members},
          "pet_info": {pet_id, level, exp},
          "social_info": {gender, language, social_highlight},
          "diamond_cost_res": {diamond_cost},
          "credit_score_info": {score}
      }}
    """
    if status_code != 200:
        raise ValueError(f"Raigen API returned HTTP {status_code}")
    if not isinstance(payload, dict) or payload.get("success") is not True:
        raise ValueError("Raigen API did not return success=true")

    data = payload.get("data")
    if not isinstance(data, dict):
        raise ValueError("Raigen API response missing 'data' object")

    basic = data.get("basic_info") or {}
    if not isinstance(basic, dict):
        raise ValueError("Raigen API response missing 'data.basic_info'")

    clan = data.get("clan_basic_info") or {}
    pet = data.get("pet_info") or {}
    social = data.get("social_info") or {}
    diamond = data.get("diamond_cost_res") or {}
    credit = data.get("credit_score_info") or {}

    player_uid = _clean_str(basic.get("account_id") or payload.get("uid")) or uid
    player_name = _clean_str(basic.get("nickname"))
    if not player_name:
        raise ValueError("Raigen API response missing player nickname")

    cur_m = _clean_int(clan.get("current_members"))
    max_m = _clean_int(clan.get("max_members"))
    guild_members = f"{cur_m}/{max_m}" if (cur_m is not None and max_m is not None) else None

    ep = basic.get("has_elite_pass")
    elite_pass = "Yes" if ep is True else ("No" if ep is False else None)

    acc_type_raw = _clean_int(basic.get("account_type"))
    account_type = _ACCOUNT_TYPE_MAP.get(acc_type_raw) if acc_type_raw is not None else None

    gender_raw = _clean_int(social.get("gender"))
    gender = _RAIGEN_GENDER_MAP.get(gender_raw) if gender_raw is not None else _clean_str(social.get("gender"))

    lang_raw = _clean_int(social.get("language"))
    language = _RAIGEN_LANGUAGE_MAP.get(lang_raw) if lang_raw is not None else _clean_str(social.get("language"))

    profile = PlayerProfile(
        player_uid=player_uid,
        player_name=player_name,
        player_level=_clean_int(basic.get("level")),
        player_exp=_clean_int(basic.get("exp")),
        player_region=_clean_str(basic.get("region") or payload.get("region")),
        player_likes=_clean_int(basic.get("liked")),
        account_type=account_type,
        release_version=_clean_str(basic.get("release_version")),
        created_at=_fmt_unix_ts(basic.get("create_at")),
        last_login_at=_fmt_unix_ts(basic.get("last_login_at")),
        elite_pass=elite_pass,
        badge_count=_clean_int(basic.get("badge_cnt")),
        season_id=_clean_int(basic.get("season_id")),
        player_guild=_clean_str(clan.get("clan_name")),
        guild_id=_clean_str(clan.get("clan_id")),
        guild_level=_clean_int(clan.get("clan_level")),
        guild_members=guild_members,
        br_rank=_format_rank_code(basic.get("rank")),
        br_rank_points=_clean_int(basic.get("ranking_points")),
        br_max_rank=_format_rank_code(basic.get("max_rank")),
        cs_rank=_format_rank_code(basic.get("cs_rank")),
        cs_rank_points=_clean_int(basic.get("cs_ranking_points")),
        cs_max_rank=_format_rank_code(basic.get("cs_max_rank")),
        pet_id=_clean_int(pet.get("pet_id")),
        pet_level=_clean_int(pet.get("level")),
        pet_exp=_clean_int(pet.get("exp")),
        diamond_cost=_clean_int(diamond.get("diamond_cost")),
        credit_score=_clean_int(credit.get("score")),
        gender=gender,
        language=language,
        signature=_clean_str(social.get("social_highlight")),
    )
    if field_mappings:
        _apply_field_mappings(profile, payload, field_mappings)
    return profile


def parse_quickinfo_response(uid: str, status_code: int, payload: Any, field_mappings: Optional[Dict[str, str]] = None) -> PlayerProfile:
    """
    Parse verified QuickInfo API response structure (flat camelCase):
      {"basicInfo": {accountId, nickname, level, levelProgress, exp, region, liked, accountType,
                     rank, rankingName, rankingPoints, maxRank, csRank, csRankingName, csRankingPoints,
                     csMaxRank, csPeakPoints, hasElitePass, badgeCnt, seasonId, releaseVersion,
                     createAt, lastLoginAt, titleName, primePrivilegeDetail: {primeLevel}},
       "clanBasicInfo": {clanId, clanName, clanLevel, memberNum, capacity},
       "petInfo": {id, idName, level, exp, selectedSkillIdName},
       "profileInfo": {avatarIdName, equippedSkillsNames},
       "socialInfo": {gender, language, signature},
       "diamondCostRes": {diamondCost},
       "creditScoreInfo": {creditScore}}
    """
    if status_code != 200:
        raise ValueError(f"QuickInfo API returned HTTP {status_code}")
    if not isinstance(payload, dict):
        raise ValueError("QuickInfo API returned non-object JSON")

    basic = payload.get("basicInfo")
    if not isinstance(basic, dict):
        raise ValueError("QuickInfo API response missing 'basicInfo' object")

    clan = payload.get("clanBasicInfo") or {}
    pet = payload.get("petInfo") or {}
    profile_info = payload.get("profileInfo") or {}
    social = payload.get("socialInfo") or {}
    diamond = payload.get("diamondCostRes") or {}
    credit = payload.get("creditScoreInfo") or {}
    prime = basic.get("primePrivilegeDetail") or {}

    player_uid = _clean_str(basic.get("accountId")) or uid
    player_name = _clean_str(basic.get("nickname"))
    if not player_name:
        raise ValueError("QuickInfo API response missing player nickname")

    cur_m = _clean_int(clan.get("memberNum"))
    max_m = _clean_int(clan.get("capacity"))
    guild_members = f"{cur_m}/{max_m}" if (cur_m is not None and max_m is not None) else None

    ep = basic.get("hasElitePass")
    elite_pass = "Yes" if ep is True else ("No" if ep is False else None)

    acc_type_raw = _clean_int(basic.get("accountType"))
    account_type = _ACCOUNT_TYPE_MAP.get(acc_type_raw) if acc_type_raw is not None else None

    profile = PlayerProfile(
        player_uid=player_uid,
        player_name=player_name,
        player_level=_clean_int(basic.get("level")),
        player_exp=_clean_int(basic.get("exp")),
        level_progress=_clean_str(basic.get("levelProgress")),
        player_region=_clean_str(basic.get("region")),
        player_likes=_clean_int(basic.get("liked")),
        account_type=account_type,
        release_version=_clean_str(basic.get("releaseVersion")),
        created_at=_fmt_unix_ts(basic.get("createAt")),
        last_login_at=_fmt_unix_ts(basic.get("lastLoginAt")),
        title_name=_clean_str(basic.get("titleName")),
        elite_pass=elite_pass,
        badge_count=_clean_int(basic.get("badgeCnt")),
        season_id=_clean_int(basic.get("seasonId")),
        prime_level=_clean_int(prime.get("primeLevel")) if isinstance(prime, dict) else None,
        player_guild=_clean_str(clan.get("clanName")),
        guild_id=_clean_str(clan.get("clanId")),
        guild_level=_clean_int(clan.get("clanLevel")),
        guild_members=guild_members,
        br_rank=_format_rank_code(basic.get("rank"), basic.get("rankingName")),
        br_rank_points=_clean_int(basic.get("rankingPoints")),
        br_max_rank=_format_rank_code(basic.get("maxRank")),
        cs_rank=_format_rank_code(basic.get("csRank"), basic.get("csRankingName")),
        cs_rank_points=_clean_int(basic.get("csRankingPoints")),
        cs_max_rank=_format_rank_code(basic.get("csMaxRank")),
        cs_peak_points=_clean_int(basic.get("csPeakPoints")),
        pet_name=_clean_str(pet.get("idName")),
        pet_id=_clean_int(pet.get("id")),
        pet_level=_clean_int(pet.get("level")),
        pet_exp=_clean_int(pet.get("exp")),
        pet_skill=_clean_str(pet.get("selectedSkillIdName")),
        avatar_name=_clean_str(profile_info.get("avatarIdName")),
        equipped_skills=_clean_str(profile_info.get("equippedSkillsNames")),
        diamond_cost=_clean_int(diamond.get("diamondCost")),
        credit_score=_clean_int(credit.get("creditScore")),
        gender=_clean_str(social.get("gender")),
        language=_clean_str(social.get("language")),
        signature=_clean_str(social.get("signature")),
    )
    if field_mappings:
        _apply_field_mappings(profile, payload, field_mappings)
    return profile


_PROFILE_PARSERS = {
    "raigen": parse_raigen_response,
    "quickinfo": parse_quickinfo_response,
}


# ═══════════════════════════════════════════════════════════
#   ASYNC HTTP POOL, CACHING, DEDUPLICATION & RATE LIMIT
# ═══════════════════════════════════════════════════════════

_cache_lock = Lock()
_profile_cache: Dict[str, Tuple[float, Dict[str, Any]]] = {}
_inflight_lock = Lock()
_inflight_requests: Dict[str, asyncio.Future] = {}
_rate_lock = Lock()
_user_rate_buckets: Dict[str, List[float]] = {}
_shared_client: Optional[httpx.AsyncClient] = None
_semaphore: Optional[asyncio.Semaphore] = None
_semaphore_limit: int = 0


def clear_profile_cache() -> None:
    with _cache_lock:
        _profile_cache.clear()


def _get_client() -> httpx.AsyncClient:
    global _shared_client
    if _shared_client is None or _shared_client.is_closed:
        limits = httpx.Limits(max_keepalive_connections=10, max_connections=20)
        _shared_client = httpx.AsyncClient(
            headers={"User-Agent": f"{os.getenv('BOT_NAME', 'Bot')}-PlayerProfile/2.0", "Accept": "application/json"},
            follow_redirects=False,
            limits=limits,
        )
    return _shared_client


def _get_semaphore() -> asyncio.Semaphore:
    global _semaphore, _semaphore_limit
    max_c = get_profile_options().get("max_concurrency", 6)
    if _semaphore is None or _semaphore_limit != max_c:
        _semaphore = asyncio.Semaphore(max_c)
        _semaphore_limit = max_c
    return _semaphore


async def close_profile_http_client() -> None:
    global _shared_client
    if _shared_client is not None:
        try:
            await _shared_client.aclose()
        except Exception:
            pass
        _shared_client = None


def check_profile_rate_limit(requester_id: Optional[str]) -> bool:
    if not requester_id:
        return True
    limit = get_profile_options().get("rate_limit_per_user_per_min", 15)
    now = time.time()
    cutoff = now - 60.0
    key = str(requester_id)
    with _rate_lock:
        ts_list = [t for t in _user_rate_buckets.get(key, []) if t > cutoff]
        if len(ts_list) >= limit:
            _user_rate_buckets[key] = ts_list
            return False
        ts_list.append(now)
        _user_rate_buckets[key] = ts_list
        return True


def validate_ff_uid(uid: Any) -> Tuple[bool, str, str]:
    s = str(uid or "").strip()
    if not s.isdigit() or not (5 <= len(s) <= 15):
        return False, s, "UID must be 5 to 15 numeric digits."
    return True, s, ""


async def _call_single_profile_api(api_cfg: Dict[str, Any], uid: str) -> Dict[str, Any]:
    api_id = api_cfg["id"]
    api_name = api_cfg["name"]
    parser_fn = _PROFILE_PARSERS.get(api_cfg.get("parser", ""))
    if not parser_fn:
        return {"success": False, "error": f"No parser configured for {api_name}", "api_id": api_id, "provider": api_name}

    ok, err = validate_api_url(api_cfg.get("url", ""), require_uid_placeholder=False)
    if not ok:
        logger.warning("Blocked invalid profile API URL for %s: %s", api_id, err)
        return {"success": False, "error": "API URL rejected by security validation", "api_id": api_id, "provider": api_name}

    url = _build_request_url(api_cfg, uid)
    read_timeout = float(api_cfg.get("timeout", 10.0))
    connect_timeout = float(get_profile_options().get("connect_timeout", 5.0))
    timeout = httpx.Timeout(read_timeout, connect=connect_timeout)
    retries = max(0, min(3, int(api_cfg.get("retry_count", 1))))
    client = _get_client()
    sem = _get_semaphore()

    last_err = "Request failed"
    for attempt in range(retries + 1):
        t0 = time.perf_counter()
        try:
            async with sem:
                resp = await client.get(url, timeout=timeout)
            latency_ms = round((time.perf_counter() - t0) * 1000, 1)

            # Permanent client errors (except 429) should not be retried
            if 400 <= resp.status_code < 500 and resp.status_code != 429:
                err_msg = f"HTTP {resp.status_code}"
                await asyncio.to_thread(record_api_metric, api_id, False, latency_ms, err_msg)
                return {"success": False, "error": err_msg, "status_code": resp.status_code, "api_id": api_id, "provider": api_name}

            try:
                payload = resp.json()
            except Exception as exc:
                raise ValueError(f"Invalid JSON (HTTP {resp.status_code})") from exc

            profile = parser_fn(uid, resp.status_code, payload, api_cfg.get("field_mappings"))
            if not profile.has_valid_identity():
                raise ValueError("Parsed response missing required player name/UID")

            profile.provider = api_name
            profile.api_id = api_id
            profile.latency_ms = latency_ms
            await asyncio.to_thread(record_api_metric, api_id, True, latency_ms, "")
            return {
                "success": True,
                "profile": profile,
                "data": profile.to_template_dict(),
                "provider": api_name,
                "api_id": api_id,
                "latency_ms": latency_ms,
                "cached": False,
            }

        except httpx.TimeoutException:
            latency_ms = round((time.perf_counter() - t0) * 1000, 1)
            last_err = f"Timeout after {read_timeout}s"
            logger.warning("Profile API %s timed out for uid=%s (attempt %d/%d)", api_id, uid, attempt + 1, retries + 1)
            await asyncio.to_thread(record_api_metric, api_id, False, latency_ms, last_err)
        except httpx.RequestError as exc:
            latency_ms = round((time.perf_counter() - t0) * 1000, 1)
            last_err = f"Connection error ({type(exc).__name__})"
            logger.warning("Profile API %s connection error for uid=%s: %s", api_id, uid, type(exc).__name__)
            await asyncio.to_thread(record_api_metric, api_id, False, latency_ms, last_err)
        except Exception as exc:
            latency_ms = round((time.perf_counter() - t0) * 1000, 1)
            last_err = str(exc)[:160]
            logger.warning("Profile API %s failed for uid=%s: %s", api_id, uid, last_err)
            await asyncio.to_thread(record_api_metric, api_id, False, latency_ms, last_err)
            # Invalid JSON/data or 500 for invalid UID typically won't succeed on immediate retry unless transient
            if "HTTP 500" in last_err or "HTTP 502" in last_err:
                break

        if attempt < retries:
            await asyncio.sleep(0.3 * (attempt + 1))

    return {"success": False, "error": last_err, "api_id": api_id, "provider": api_name}


async def _fetch_player_profile_uncached(uid: str, api_id_override: Optional[str] = None) -> Dict[str, Any]:
    configs = get_profile_api_configs(include_secrets=True)
    opts = get_profile_options()

    if api_id_override:
        targets = [c for c in configs if c["id"] == api_id_override]
    else:
        targets = [c for c in configs if c.get("enabled", True)]

    if not targets:
        return {"success": False, "uid": uid, "error": "No player profile APIs are enabled."}

    attempts: List[Dict[str, Any]] = []
    for idx, api_cfg in enumerate(targets):
        res = await _call_single_profile_api(api_cfg, uid)
        attempts.append({
            "api_id": api_cfg["id"],
            "provider": api_cfg["name"],
            "success": bool(res.get("success")),
            "error": res.get("error", ""),
            "latency_ms": res.get("latency_ms", 0.0),
        })
        if res.get("success"):
            res["attempts"] = attempts
            return res
        if not opts.get("fallback_enabled", True) and not api_id_override:
            break
        if idx < len(targets) - 1:
            logger.info("Falling back from %s to next profile API for uid=%s", api_cfg["name"], uid)

    return {
        "success": False,
        "uid": uid,
        "error": "Unable to retrieve player profile from configured APIs.",
        "attempts": attempts,
    }


async def fetch_player_profile(
    uid: Any,
    *,
    use_cache: bool = True,
    api_id_override: Optional[str] = None,
    requester_id: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Fetch standardized Free Fire player profile with priority fallback,
    TTL caching, rate limiting, and in-flight request deduplication.
    """
    valid, clean_uid, err = validate_ff_uid(uid)
    if not valid:
        return {"success": False, "invalid_uid": True, "uid": clean_uid, "error": err}

    if requester_id and not check_profile_rate_limit(requester_id):
        return {"success": False, "rate_limited": True, "uid": clean_uid, "error": "Too many profile requests. Please wait a moment."}

    ttl = get_profile_options().get("cache_ttl_seconds", 120)
    if use_cache and ttl > 0 and not api_id_override:
        now = time.time()
        with _cache_lock:
            hit = _profile_cache.get(clean_uid)
            if hit and hit[0] > now:
                out = dict(hit[1])
                out["cached"] = True
                if isinstance(out.get("data"), dict):
                    out["data"] = dict(out["data"])
                return out

    # Deduplicate concurrent in-flight requests for the same UID
    dedup_key = f"{clean_uid}:{api_id_override or 'auto'}"
    with _inflight_lock:
        existing_fut = _inflight_requests.get(dedup_key)
        if existing_fut is not None and not existing_fut.done():
            is_owner = False
            fut = existing_fut
        else:
            loop = asyncio.get_running_loop()
            fut = loop.create_future()
            _inflight_requests[dedup_key] = fut
            is_owner = True

    if not is_owner:
        res = await asyncio.shield(fut)
        return dict(res)

    try:
        res = await _fetch_player_profile_uncached(clean_uid, api_id_override=api_id_override)
        if res.get("success") and use_cache and ttl > 0 and not api_id_override:
            with _cache_lock:
                _profile_cache[clean_uid] = (time.time() + ttl, dict(res))
        if not fut.done():
            fut.set_result(res)
        return res
    except Exception as exc:
        err_res = {"success": False, "uid": clean_uid, "error": "Internal profile lookup error."}
        logger.error("Unexpected error in fetch_player_profile(%s): %s", clean_uid, exc)
        if not fut.done():
            fut.set_result(err_res)
        return err_res
    finally:
        with _inflight_lock:
            if _inflight_requests.get(dedup_key) is fut:
                _inflight_requests.pop(dedup_key, None)


# ═══════════════════════════════════════════════════════════
#                RENDERING (OMITS MISSING FIELDS)
# ═══════════════════════════════════════════════════════════

def _fmt_num(val: Any) -> Optional[str]:
    if val is None or val == "":
        return None
    try:
        return f"{int(val):,}"
    except (TypeError, ValueError):
        return str(val)


def _safe_text(val: Any, escape_html: bool = False) -> str:
    s = str(val)
    return html.escape(s) if escape_html else s


def format_standardized_profile(
    profile_data: Dict[str, Any],
    *,
    template_override: Optional[str] = None,
    escape_html: bool = False,
    footer_credit: str = "",
) -> str:
    """
    Render standardized player profile dictionary while strictly omitting
    missing, None, null, N/A, or admin-hidden fields.
    """
    visible = get_visible_profile_fields()

    def _get_val(key: str, *, format_number: bool = False) -> Optional[str]:
        if not visible.get(key, True):
            return None
        raw = profile_data.get(key)
        if raw is None:
            return None
        s = str(raw).strip()
        if not s or s.lower() in {"none", "null", "n/a", "undefined"}:
            return None
        if format_number:
            s = _fmt_num(raw) or s
        return _safe_text(s, escape_html=escape_html)

    # Custom template rendering with automatic missing-field line omission
    if template_override and template_override.strip():
        out_lines: List[str] = []
        prepared: Dict[str, Optional[str]] = {}
        for k in PLAYER_PROFILE_PLACEHOLDER_KEYS:
            fmt_num = k in {"player_exp", "player_likes", "diamond_cost", "br_rank_points", "cs_rank_points", "cs_peak_points", "pet_exp"}
            prepared[k] = _get_val(k, format_number=fmt_num)
        prepared["profile_provider"] = _safe_text(profile_data.get("profile_provider") or profile_data.get("provider") or "", escape_html=escape_html)
        prepared["developer_credit"] = _safe_text(footer_credit, escape_html=escape_html) if footer_credit else None

        for line in template_override.splitlines():
            refs = re.findall(r"\{([a-zA-Z0-9_]+)\}", line)
            if refs and all((ref in prepared and not prepared[ref]) for ref in refs):
                continue
            if any(ref in prepared and not prepared[ref] for ref in refs):
                # Omit line if a referenced profile field is missing/hidden
                continue
            rendered = line
            for ref in refs:
                val = prepared.get(ref)
                if val is not None:
                    rendered = rendered.replace("{" + ref + "}", val)
            out_lines.append(rendered)
        return "\n".join(out_lines)[:4096]

    def _add(target: List[str], label: str, key: str, *, fmt_num: bool = False) -> None:
        v = _get_val(key, format_number=fmt_num)
        if v is not None:
            target.append(f"• {label:<14}: {v}")

    basic_lines: List[str] = []
    _add(basic_lines, "Name", "player_name")
    _add(basic_lines, "UID", "player_uid")
    _add(basic_lines, "Level", "player_level")
    _add(basic_lines, "EXP", "player_exp", fmt_num=True)
    _add(basic_lines, "Progress", "level_progress")
    _add(basic_lines, "Region", "player_region")
    _add(basic_lines, "Likes", "player_likes", fmt_num=True)
    _add(basic_lines, "Account Type", "account_type")
    _add(basic_lines, "Title", "title_name")
    _add(basic_lines, "Elite Pass", "elite_pass")
    _add(basic_lines, "Badges", "badge_count")
    _add(basic_lines, "Prime Level", "prime_level")
    _add(basic_lines, "Season", "season_id")
    _add(basic_lines, "Version", "release_version")
    _add(basic_lines, "Created", "created_at")
    _add(basic_lines, "Last Login", "last_login_at")

    rank_lines: List[str] = []
    _add(rank_lines, "BR Rank", "br_rank")
    _add(rank_lines, "BR Points", "br_rank_points", fmt_num=True)
    _add(rank_lines, "BR Max Rank", "br_max_rank")
    _add(rank_lines, "CS Rank", "cs_rank")
    _add(rank_lines, "CS Points", "cs_rank_points", fmt_num=True)
    _add(rank_lines, "CS Max Rank", "cs_max_rank")
    _add(rank_lines, "CS Peak", "cs_peak_points", fmt_num=True)

    guild_lines: List[str] = []
    _add(guild_lines, "Guild", "player_guild")
    _add(guild_lines, "Guild ID", "guild_id")
    _add(guild_lines, "Guild Level", "guild_level")
    _add(guild_lines, "Members", "guild_members")

    pet_lines: List[str] = []
    _add(pet_lines, "Pet", "pet_name")
    _add(pet_lines, "Pet ID", "pet_id")
    _add(pet_lines, "Pet Level", "pet_level")
    _add(pet_lines, "Pet EXP", "pet_exp", fmt_num=True)
    _add(pet_lines, "Pet Skill", "pet_skill")

    loadout_lines: List[str] = []
    _add(loadout_lines, "Avatar", "avatar_name")
    _add(loadout_lines, "Skills", "equipped_skills")

    social_lines: List[str] = []
    _add(social_lines, "Credit Score", "credit_score")
    _add(social_lines, "Diamond Cost", "diamond_cost", fmt_num=True)
    _add(social_lines, "Gender", "gender")
    _add(social_lines, "Language", "language")
    _add(social_lines, "Signature", "signature")

    sections: List[str] = ["Free Fire Player Profile", "────────────────────────"]
    if basic_lines:
        sections.extend(basic_lines)
    if rank_lines:
        sections.extend(["", "Rank Info", *rank_lines])
    if guild_lines:
        sections.extend(["", "Guild Info", *guild_lines])
    if pet_lines:
        sections.extend(["", "Pet Info", *pet_lines])
    if loadout_lines:
        sections.extend(["", "Loadout", *loadout_lines])
    if social_lines:
        sections.extend(["", "Social", *social_lines])
    if footer_credit:
        sections.extend(["────────────────────────", f"Powered by {_safe_text(footer_credit, escape_html=escape_html)}"])

    body = "\n".join(sections)
    return f"<pre>{body}</pre>" if escape_html else f"```\n{body}\n```"


def get_profile_admin_summary() -> Dict[str, Any]:
    """Return complete safe summary of Free Fire Player Profile APIs, metrics, options & field toggles."""
    apis = get_profile_api_configs(include_secrets=False)
    metrics = get_api_metrics()
    enriched: List[Dict[str, Any]] = []
    for cfg in apis:
        m = metrics.get(cfg["id"], {})
        enriched.append(
            {
                **cfg,
                "total_requests": m.get("total_requests", 0),
                "success_count": m.get("success_count", 0),
                "failure_count": m.get("failure_count", 0),
                "success_rate": m.get("success_rate", 0.0),
                "avg_latency_ms": m.get("avg_latency_ms", 0.0),
                "last_error": m.get("last_error", ""),
                "last_checked_at": m.get("last_checked_at", ""),
            }
        )
    return {
        "apis": enriched,
        "options": get_profile_options(),
        "visible_fields": get_visible_profile_fields(),
        "fields_catalog": PLAYER_PROFILE_FIELDS,
        "placeholders": sorted(PLAYER_PROFILE_PLACEHOLDER_KEYS),
    }
