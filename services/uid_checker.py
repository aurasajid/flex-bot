"""
Configurable Free Fire UID & Player Name Lookup Service.

Supports 3 configurable APIs with distinct JSON parsers, priority ordering,
per-API enable/disable toggles, configurable timeouts, TTL caching,
automatic fallback on failures, and persistent API request metrics.
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
from threading import Lock
from typing import Any, Dict, List, Optional, Tuple

import httpx

from config.settings import get_settings
from database.sqlite_db import (
    get_api_metrics,
    get_setting,
    record_api_metric,
    set_setting,
)

logger = logging.getLogger("UCBot.uid_api")

_SETTINGS_KEY = "uid_apis_config"
_cache_lock = Lock()
_uid_cache: Dict[str, Tuple[float, Dict[str, Any]]] = {}
_shared_async_client: Optional[httpx.AsyncClient] = None


def _default_api_configs() -> List[Dict[str, Any]]:
    s = get_settings()
    return [
        {
            "id": "api_1",
            "name": "NahianX UID Check",
            "url": s.uid_api_1_url,
            "parser": "nahianx",
            "enabled": True,
            "priority": 1,
            "timeout": s.uid_api_timeout,
        },
        {
            "id": "api_2",
            "name": "TopupKoro CheckUID",
            "url": s.uid_api_2_url,
            "parser": "topupkoro",
            "enabled": True,
            "priority": 2,
            "timeout": s.uid_api_timeout,
        },
        {
            "id": "api_3",
            "name": "Pinbot UID Check",
            "url": s.uid_api_3_url,
            "parser": "pinbot",
            "enabled": True,
            "priority": 3,
            "timeout": s.uid_api_timeout,
        },
    ]


def get_api_configs() -> List[Dict[str, Any]]:
    """Return UID API configurations merged with persisted admin overrides."""
    defaults = {c["id"]: c for c in _default_api_configs()}
    saved = get_setting(_SETTINGS_KEY)
    if isinstance(saved, list):
        merged: List[Dict[str, Any]] = []
        seen = set()
        for item in saved:
            if not isinstance(item, dict) or item.get("id") not in defaults:
                continue
            api_id = item["id"]
            base = dict(defaults[api_id])
            base.update(
                {
                    "name": str(item.get("name") or base["name"]).strip()[:60],
                    "url": str(item.get("url") or base["url"]).strip(),
                    "enabled": bool(item.get("enabled", base["enabled"])),
                    "priority": int(item.get("priority", base["priority"])),
                    "timeout": float(item.get("timeout", base["timeout"])),
                }
            )
            merged.append(base)
            seen.add(api_id)
        for api_id, base in defaults.items():
            if api_id not in seen:
                merged.append(base)
        merged.sort(key=lambda x: (int(x["priority"]), x["id"]))
        return merged

    configs = list(defaults.values())
    configs.sort(key=lambda x: (int(x["priority"]), x["id"]))
    return configs


def save_api_configs(configs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Persist updated UID API configurations and clear stale cache."""
    defaults = {c["id"]: c for c in _default_api_configs()}
    clean: List[Dict[str, Any]] = []
    for item in configs:
        api_id = str(item.get("id", "")).strip()
        if api_id not in defaults:
            continue
        base = defaults[api_id]
        timeout_val = float(item.get("timeout", base["timeout"]))
        timeout_val = max(1.0, min(60.0, timeout_val))
        priority_val = max(1, min(10, int(item.get("priority", base["priority"]))))
        url_val = str(item.get("url") or base["url"]).strip()
        clean.append(
            {
                "id": api_id,
                "name": str(item.get("name") or base["name"]).strip()[:60] or base["name"],
                "url": url_val,
                "parser": base["parser"],
                "enabled": bool(item.get("enabled", True)),
                "priority": priority_val,
                "timeout": timeout_val,
            }
        )
    clean.sort(key=lambda x: (x["priority"], x["id"]))
    set_setting(_SETTINGS_KEY, clean)
    clear_uid_cache()
    return clean


def clear_uid_cache() -> None:
    with _cache_lock:
        _uid_cache.clear()


async def close_http_client() -> None:
    """Close shared async HTTP client on application shutdown."""
    global _shared_async_client
    if _shared_async_client is not None:
        try:
            await _shared_async_client.aclose()
        except Exception:
            pass
        _shared_async_client = None


def _get_async_client() -> httpx.AsyncClient:
    global _shared_async_client
    if _shared_async_client is None or _shared_async_client.is_closed:
        _shared_async_client = httpx.AsyncClient(
            headers={"User-Agent": f"{get_settings().bot_name}-UIDChecker/2.0", "Accept": "application/json"},
            follow_redirects=True,
        )
    return _shared_async_client


# ═══════════════════════════════════════════════════════════
#             PROVIDER-SPECIFIC RESPONSE PARSERS
# ═══════════════════════════════════════════════════════════

def _clean_name(value: Any) -> str:
    if value is None:
        return ""
    return str(value).replace("\xa0", " ").strip()


def _parse_nahianx(uid: str, status_code: int, payload: Any) -> Dict[str, Any]:
    """
    Parser for https://nahianx.shop/api/uid-check?uid={}
    Valid:   {"success":true,"nickname":"NAME : ... | LEVEL : 76","raw_name":"...","level":76,"region":"BD"}
    Invalid: {"success":true,"nickname":"NAME : 999999999999","raw_name":"999999999999","level":null}
    """
    if status_code >= 500 or not isinstance(payload, dict):
        raise ValueError(f"Unexpected NahianX response (HTTP {status_code})")

    if payload.get("success") is False:
        err = str(payload.get("message") or payload.get("error") or "invalid_uid")
        if "invalid" in err.lower() or "not found" in err.lower():
            return {"valid": False, "invalid_uid": True, "error": "Invalid UID"}
        raise ValueError(err)

    if payload.get("success") is not True:
        raise ValueError("NahianX response missing success=true")

    raw_name = _clean_name(payload.get("raw_name"))
    if not raw_name:
        nick = _clean_name(payload.get("nickname"))
        m = re.search(r"NAME\s*:\s*(.+?)(?:\|\s*LEVEL|$)", nick, re.I)
        if m:
            raw_name = m.group(1).strip()

    level = payload.get("level")
    region = _clean_name(payload.get("region")) or None

    # NahianX returns raw_name == uid and level == None when UID does not exist
    if not raw_name or (raw_name == str(uid) and level is None and not region):
        return {"valid": False, "invalid_uid": True, "error": "UID not found"}

    return {
        "valid": True,
        "name": raw_name,
        "level": level,
        "region": region,
    }


def _parse_topupkoro(uid: str, status_code: int, payload: Any) -> Dict[str, Any]:
    """
    Parser for https://topupkoro.com/api/checkuid?uid={}
    Valid:   HTTP 200 {"message":"PlayerName"}
    Invalid: HTTP 400 {"message":"UID INVALID"}
    """
    if not isinstance(payload, dict):
        raise ValueError(f"Unexpected TopupKoro response (HTTP {status_code})")

    msg = _clean_name(payload.get("message"))
    upper = msg.upper()

    if status_code == 400 or upper in {"UID INVALID", "INVALID UID", "NOT FOUND", "PLAYER NOT FOUND"}:
        return {"valid": False, "invalid_uid": True, "error": msg or "UID INVALID"}

    if status_code != 200:
        raise ValueError(f"TopupKoro HTTP {status_code}: {msg or 'error'}")

    if not msg:
        raise ValueError("TopupKoro returned empty message")

    return {
        "valid": True,
        "name": msg,
        "level": payload.get("level"),
        "region": _clean_name(payload.get("region")) or None,
    }


def _parse_pinbot(uid: str, status_code: int, payload: Any) -> Dict[str, Any]:
    """
    Parser for https://8035.pinbot.shop/api/web/uid-check?uid={}
    Valid:   HTTP 200 {"ok":true,"name":"PlayerName","supported":true,"level":76,"region":"BD"}
    Invalid: HTTP 200 {"ok":true,"name":null,"supported":true,"level":null,"region":null}
    """
    if status_code >= 500 or not isinstance(payload, dict):
        raise ValueError(f"Unexpected Pinbot response (HTTP {status_code})")

    if payload.get("ok") is False:
        err = _clean_name(payload.get("error") or payload.get("message") or "API returned ok=false")
        if "invalid" in err.lower() or "not found" in err.lower():
            return {"valid": False, "invalid_uid": True, "error": err}
        raise ValueError(err)

    if payload.get("ok") is not True:
        raise ValueError("Pinbot response missing ok=true")

    name = _clean_name(payload.get("name"))
    level = payload.get("level")
    region = _clean_name(payload.get("region")) or None

    if not name:
        return {"valid": False, "invalid_uid": True, "error": "UID not found"}

    return {
        "valid": True,
        "name": name,
        "level": level,
        "region": region,
        "supported": payload.get("supported"),
    }


def _parse_generic(uid: str, status_code: int, payload: Any) -> Dict[str, Any]:
    if status_code >= 500 or not isinstance(payload, dict):
        raise ValueError(f"Unexpected response (HTTP {status_code})")
    for key in ("raw_name", "name", "nickname", "player_name", "username", "message"):
        val = _clean_name(payload.get(key))
        if val and val.upper() not in {"UID INVALID", "INVALID UID", "NOT FOUND"} and val != str(uid):
            return {
                "valid": True,
                "name": val,
                "level": payload.get("level"),
                "region": _clean_name(payload.get("region")) or None,
            }
    return {"valid": False, "invalid_uid": True, "error": "UID not found"}


_PARSERS = {
    "nahianx": _parse_nahianx,
    "topupkoro": _parse_topupkoro,
    "pinbot": _parse_pinbot,
    "generic": _parse_generic,
}


def _format_endpoint(url_template: str, uid: str) -> str:
    if "{uid}" in url_template:
        return url_template.format(uid=uid)
    if "{}" in url_template:
        return url_template.format(uid)
    sep = "&" if "?" in url_template else "?"
    return f"{url_template}{sep}uid={uid}"


async def _query_single_api(api_cfg: Dict[str, Any], uid: str) -> Dict[str, Any]:
    api_id = api_cfg["id"]
    url = _format_endpoint(api_cfg["url"], uid)
    timeout = float(api_cfg.get("timeout", 8.0))
    parser_fn = _PARSERS.get(api_cfg.get("parser", "generic"), _parse_generic)

    client = _get_async_client()
    t0 = time.perf_counter()
    try:
        resp = await client.get(url, timeout=timeout)
        latency_ms = round((time.perf_counter() - t0) * 1000, 1)

        try:
            payload = resp.json()
        except Exception as exc:
            raise ValueError(f"Invalid JSON from {api_id} (HTTP {resp.status_code})") from exc

        parsed = parser_fn(uid, resp.status_code, payload)

        if parsed.get("valid"):
            await asyncio.to_thread(record_api_metric, api_id, True, latency_ms, "")
            return {
                "success": True,
                "uid": uid,
                "name": parsed["name"],
                "nickname": parsed["name"],
                "level": parsed.get("level"),
                "region": parsed.get("region"),
                "provider": api_cfg["name"],
                "api_id": api_id,
                "latency_ms": latency_ms,
                "cached": False,
            }

        if parsed.get("invalid_uid"):
            # API responded cleanly and confirmed UID does not exist
            await asyncio.to_thread(record_api_metric, api_id, True, latency_ms, "")
            return {
                "success": False,
                "invalid_uid": True,
                "uid": uid,
                "error": parsed.get("error", "Invalid UID"),
                "provider": api_cfg["name"],
                "api_id": api_id,
                "latency_ms": latency_ms,
            }

        raise ValueError(parsed.get("error", "Unknown parse state"))

    except httpx.TimeoutException:
        latency_ms = round((time.perf_counter() - t0) * 1000, 1)
        err = f"Timeout after {timeout}s"
        logger.warning("UID API %s (%s) timed out for uid=%s", api_id, api_cfg["name"], uid)
        await asyncio.to_thread(record_api_metric, api_id, False, latency_ms, err)
        return {"success": False, "error": err, "api_id": api_id, "provider": api_cfg["name"]}
    except httpx.RequestError as exc:
        latency_ms = round((time.perf_counter() - t0) * 1000, 1)
        err = f"Connection error: {exc}"
        logger.warning("UID API %s (%s) connection failed: %s", api_id, api_cfg["name"], exc)
        await asyncio.to_thread(record_api_metric, api_id, False, latency_ms, err)
        return {"success": False, "error": err, "api_id": api_id, "provider": api_cfg["name"]}
    except Exception as exc:
        latency_ms = round((time.perf_counter() - t0) * 1000, 1)
        err = str(exc)
        logger.warning("UID API %s (%s) failed for uid=%s: %s", api_id, api_cfg["name"], uid, err)
        await asyncio.to_thread(record_api_metric, api_id, False, latency_ms, err)
        return {"success": False, "error": err, "api_id": api_id, "provider": api_cfg["name"]}


async def fetch_uid_info(
    uid: str,
    *,
    use_cache: bool = True,
    api_id_override: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Fetch Free Fire player info for a UID using configured APIs with automatic fallback.

    Returns normalized dict:
      Success: {"success": True, "uid": ..., "name": ..., "nickname": ..., "level": ..., "region": ..., "provider": ...}
      Failure: {"success": False, "uid": ..., "error": ..., "invalid_uid": bool}
    """
    uid_clean = str(uid or "").strip()
    if not uid_clean.isdigit() or not (5 <= len(uid_clean) <= 15):
        return {
            "success": False,
            "invalid_uid": True,
            "uid": uid_clean,
            "error": "UID must be 5 to 15 digits.",
        }

    ttl = max(0, get_settings().uid_cache_ttl)
    if use_cache and ttl > 0 and not api_id_override:
        now = time.time()
        with _cache_lock:
            cached = _uid_cache.get(uid_clean)
            if cached and cached[0] > now:
                hit = dict(cached[1])
                hit["cached"] = True
                return hit

    configs = get_api_configs()
    if api_id_override:
        targets = [c for c in configs if c["id"] == api_id_override]
    else:
        targets = [c for c in configs if c.get("enabled", True)]

    if not targets:
        logger.error("No UID APIs are enabled for lookup!")
        return {
            "success": False,
            "invalid_uid": False,
            "uid": uid_clean,
            "error": "No UID lookup APIs are enabled.",
        }

    last_error = "All UID APIs failed"
    for api_cfg in targets:
        res = await _query_single_api(api_cfg, uid_clean)
        if res.get("success"):
            if use_cache and ttl > 0 and not api_id_override:
                with _cache_lock:
                    _uid_cache[uid_clean] = (time.time() + ttl, dict(res))
            return res

        if res.get("invalid_uid"):
            if use_cache and ttl > 0 and not api_id_override:
                with _cache_lock:
                    _uid_cache[uid_clean] = (time.time() + min(ttl, 30), dict(res))
            return res

        last_error = f"{res.get('provider', api_cfg['id'])}: {res.get('error', 'Failed')}"

    logger.error("All configured UID APIs failed for uid=%s. Last error: %s", uid_clean, last_error)
    return {
        "success": False,
        "invalid_uid": False,
        "uid": uid_clean,
        "error": last_error,
    }


async def fetch_player_name(uid: str) -> Optional[str]:
    """Convenience helper returning only the player nickname, or None if lookup fails."""
    res = await fetch_uid_info(uid)
    if res.get("success"):
        return res.get("name")
    return None


def get_api_status_summary() -> List[Dict[str, Any]]:
    """Combine API configs with persisted request/failure metrics for the Admin Panel."""
    configs = get_api_configs()
    metrics = get_api_metrics()
    summary: List[Dict[str, Any]] = []
    for cfg in configs:
        m = metrics.get(cfg["id"], {})
        summary.append(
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
    return summary
