"""
Admin Panel routes: authentication, dashboard telemetry, configuration,
user management, UID API management, and system monitoring/controls.
"""

from __future__ import annotations

import hmac
import logging
import os
import platform
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from config.settings import get_settings, reload_settings
from database.sqlite_db import (
    add_regular_users,
    check_health,
    create_user,
    delete_user,
    get_all_settings,
    get_dashboard_stats,
    get_regular_users,
    get_setting,
    get_user,
    remove_regular_user,
    reset_api_metrics,
    search_users,
    set_setting,
    update_user,
    user_exists,
)
from services.runtime import runtime
from services.uid_checker import (
    clear_uid_cache,
    fetch_uid_info,
    get_api_status_summary,
    save_api_configs,
)
from utils.logging_config import clear_recent_logs, get_recent_logs
from utils.security import (
    check_login_rate_limit,
    clear_login_failures,
    create_session_token,
    record_login_failure,
    verify_admin_credentials,
    verify_session_token,
)

logger = logging.getLogger("UCBot.admin")

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

COOKIE_NAME = "ucbot_admin_session"
router = APIRouter(prefix="/admin", tags=["Admin Panel"])


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _get_session_payload(request: Request) -> Optional[Dict[str, Any]]:
    token = request.cookies.get(COOKIE_NAME, "")
    if not token:
        return None
    settings = get_settings()
    return verify_session_token(token, settings.admin_secret_key)


async def require_admin_api(request: Request) -> Dict[str, Any]:
    payload = _get_session_payload(request)
    if not payload:
        raise HTTPException(status_code=401, detail="Authentication required")

    if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        csrf_hdr = request.headers.get("X-CSRF-Token", "")
        expected_csrf = str(payload.get("csrf", ""))
        if not csrf_hdr or not expected_csrf or not hmac.compare_digest(csrf_hdr, expected_csrf):
            raise HTTPException(status_code=403, detail="Invalid or missing CSRF token")

    return payload


def _discover_command_modules() -> List[str]:
    commands_dir = Path(__file__).resolve().parent.parent / "commands"
    if not commands_dir.exists():
        return []
    return sorted(
        p.stem
        for p in commands_dir.iterdir()
        if p.is_file() and p.suffix == ".py" and not p.name.startswith("_")
    )


def _runtime_info() -> Dict[str, Any]:
    mem_mb = None
    cpu_pct = None
    try:
        import psutil
        proc = psutil.Process(os.getpid())
        mem_mb = round(proc.memory_info().rss / (1024 * 1024), 1)
        cpu_pct = round(psutil.cpu_percent(interval=None), 1)
    except Exception:
        pass

    return {
        "python_version": sys.version.split()[0],
        "platform": f"{platform.system()} {platform.release()}",
        "pid": os.getpid(),
        "uptime_sec": round(runtime.uptime_seconds(), 1),
        "memory_mb": mem_mb,
        "cpu_percent": cpu_pct,
    }


# ═══════════════════════════════════════════════════════════
#                    HTML PAGE ROUTES
# ═══════════════════════════════════════════════════════════

@router.get("/login", response_class=HTMLResponse)
async def login_page(request: Request):
    if _get_session_payload(request):
        return RedirectResponse(url="/admin", status_code=302)
    settings = get_settings()
    return templates.TemplateResponse(
        request=request,
        name="login.html",
        context={
            "bot_name": settings.bot_name,
            "developer_credit": settings.developer_credit,
        },
    )


@router.get("", response_class=HTMLResponse)
@router.get("/", response_class=HTMLResponse)
async def admin_dashboard_page(request: Request):
    payload = _get_session_payload(request)
    if not payload:
        return RedirectResponse(url="/admin/login", status_code=302)
    settings = get_settings()
    return templates.TemplateResponse(
        request=request,
        name="dashboard.html",
        context={
            "admin_user": payload.get("u", "admin"),
            "csrf_token": payload.get("csrf", ""),
            "bot_name": settings.bot_name,
            "developer_credit": settings.developer_credit,
        },
    )


@router.get("/logout")
async def logout_redirect():
    resp = RedirectResponse(url="/admin/login", status_code=302)
    resp.delete_cookie(COOKIE_NAME, path="/admin")
    return resp


# ═══════════════════════════════════════════════════════════
#                  AUTH API ENDPOINTS
# ═══════════════════════════════════════════════════════════

@router.post("/api/login")
async def api_login(request: Request):
    ip = _client_ip(request)
    allowed, retry_after = check_login_rate_limit(ip)
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail=f"Too many failed login attempts. Try again in {retry_after} seconds.",
        )

    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON payload")

    username = str(body.get("username", "")).strip()
    password = str(body.get("password", ""))
    settings = get_settings()

    if not settings.admin_password_hash and not settings.admin_password:
        raise HTTPException(
            status_code=503,
            detail="Admin credentials are not configured in .env.",
        )

    if not verify_admin_credentials(
        username,
        password,
        settings.admin_username,
        settings.admin_password_hash,
        settings.admin_password,
    ):
        record_login_failure(ip)
        logger.warning("Failed admin login attempt for username=%r from ip=%s", username, ip)
        raise HTTPException(status_code=401, detail="Invalid username or password")

    clear_login_failures(ip)
    token = create_session_token(settings.admin_username, settings.admin_secret_key)
    logger.info("Admin user %r signed in from %s", settings.admin_username, ip)

    resp = JSONResponse({"success": True, "username": settings.admin_username})
    resp.set_cookie(
        key=COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        max_age=43200,
        path="/admin",
    )
    return resp


@router.post("/api/logout")
async def api_logout(admin: Dict[str, Any] = Depends(require_admin_api)):
    logger.info("Admin user %r logged out", admin.get("u"))
    resp = JSONResponse({"success": True})
    resp.delete_cookie(COOKIE_NAME, path="/admin")
    return resp


# ═══════════════════════════════════════════════════════════
#                DASHBOARD & SYSTEM OVERVIEW
# ═══════════════════════════════════════════════════════════

@router.get("/api/overview")
async def api_overview(admin: Dict[str, Any] = Depends(require_admin_api)):
    settings = get_settings()
    stats = get_dashboard_stats()
    db_health = check_health()
    uid_apis = get_api_status_summary()
    recent_errors = get_recent_logs(errors_only=True, limit=25)

    return JSONResponse(
        {
            "app_status": "restarting" if runtime.restart_requested else "online",
            "bot": {
                "connected": runtime.bot_connected,
                "user": runtime.bot_user,
                "prefix": settings.command_prefix,
                "loaded_modules_count": len(runtime.loaded_modules),
                "disabled_modules_count": len(runtime.disabled_modules),
                "failed_modules_count": len(runtime.failed_modules),
            },
            "runtime": _runtime_info(),
            "stats": stats,
            "db_health": db_health,
            "uid_apis": uid_apis,
            "recent_errors": recent_errors,
            "branding": {
                "bot_name": settings.bot_name,
                "developer_credit": settings.developer_credit,
            },
        }
    )


# ═══════════════════════════════════════════════════════════
#               CONFIGURATION MANAGEMENT
# ═══════════════════════════════════════════════════════════

@router.get("/api/config")
async def api_get_config(admin: Dict[str, Any] = Depends(require_admin_api)):
    settings = get_settings()
    all_modules = _discover_command_modules()
    disabled = set(get_setting("disabled_modules", []) or [])
    runtime.disabled_modules = disabled

    modules = []
    for mod in all_modules:
        if mod in runtime.failed_modules:
            status = "failed"
        elif mod in disabled:
            status = "disabled"
        elif mod in runtime.loaded_modules:
            status = "loaded"
        else:
            status = "pending"
        modules.append(
            {
                "name": mod,
                "enabled": mod not in disabled,
                "status": status,
                "error": runtime.failed_modules.get(mod, ""),
            }
        )

    operational = {
        "auto_cid_enabled": bool(get_setting("auto_cid_enabled", True)),
        "baki_system": str(get_setting("baki_system", "on")),
        "cookie_generator_enabled": bool(
            get_setting("cookie_generator_enabled", os.getenv("COOKIE_GENERATOR", "true").lower() == "true")
        ),
        "uid_cache_ttl": int(get_setting("uid_cache_ttl", settings.uid_cache_ttl)),
        "developer_credit": settings.developer_credit,
        "bot_name": settings.bot_name,
        "command_prefix": settings.command_prefix,
        "log_level": settings.log_level,
    }

    return JSONResponse(
        {
            "safe_env": settings.to_safe_dict(),
            "operational": operational,
            "modules": modules,
            "stored_settings": get_all_settings(),
        }
    )


@router.post("/api/config")
async def api_update_config(request: Request, admin: Dict[str, Any] = Depends(require_admin_api)):
    body = await request.json()
    from session import update_env_file

    env_updates: Dict[str, str] = {}
    if "developer_credit" in body and str(body["developer_credit"]).strip():
        env_updates["DEVELOPER_CREDIT"] = str(body["developer_credit"]).strip()
    if "bot_name" in body and str(body["bot_name"]).strip():
        env_updates["BOT_NAME"] = str(body["bot_name"]).strip()
    if "command_prefix" in body and str(body["command_prefix"]).strip():
        env_updates["COMMAND_PREFIX"] = str(body["command_prefix"]).strip()
    if "log_level" in body and str(body["log_level"]).strip().upper() in {
        "DEBUG",
        "INFO",
        "WARNING",
        "ERROR",
    }:
        lvl = str(body["log_level"]).strip().upper()
        env_updates["LOG_LEVEL"] = lvl
        logging.getLogger().setLevel(getattr(logging, lvl))

    if env_updates:
        update_env_file(env_updates)
        reload_settings()

    if "auto_cid_enabled" in body:
        set_setting("auto_cid_enabled", bool(body["auto_cid_enabled"]))
    if "baki_system" in body:
        val = "on" if str(body["baki_system"]).lower() in {"on", "true", "1"} else "off"
        set_setting("baki_system", val)
    if "cookie_generator_enabled" in body:
        enabled = bool(body["cookie_generator_enabled"])
        set_setting("cookie_generator_enabled", enabled)
        try:
            import commands.redeem as redeem_mod
            redeem_mod.COOKIE_CONFIG["enabled"] = enabled
        except Exception:
            pass
    if "uid_cache_ttl" in body:
        ttl = max(0, min(3600, int(body["uid_cache_ttl"])))
        set_setting("uid_cache_ttl", ttl)
        update_env_file({"UID_CACHE_TTL": str(ttl)})
        reload_settings()

    logger.info("Admin %r updated configuration", admin.get("u"))
    return JSONResponse({"success": True})


@router.post("/api/modules/toggle")
async def api_toggle_module(request: Request, admin: Dict[str, Any] = Depends(require_admin_api)):
    body = await request.json()
    mod_name = str(body.get("name", "")).strip()
    enabled = bool(body.get("enabled", True))
    available = set(_discover_command_modules())
    if mod_name not in available:
        raise HTTPException(status_code=404, detail=f"Module {mod_name!r} not found")

    disabled = set(get_setting("disabled_modules", []) or [])
    if enabled:
        disabled.discard(mod_name)
    else:
        disabled.add(mod_name)
    set_setting("disabled_modules", sorted(disabled))
    runtime.disabled_modules = disabled

    reloaded = False
    if callable(runtime.reload_commands_callback):
        try:
            runtime.reload_commands_callback()
            reloaded = True
        except Exception as exc:
            logger.error("Failed reloading commands after toggling %s: %s", mod_name, exc)

    logger.info("Module %s set enabled=%s by %r", mod_name, enabled, admin.get("u"))
    return JSONResponse({"success": True, "module": mod_name, "enabled": enabled, "reloaded": reloaded})


# ═══════════════════════════════════════════════════════════
#                   USER MANAGEMENT
# ═══════════════════════════════════════════════════════════

@router.get("/api/users")
async def api_list_users(
    q: str = "",
    status: str = "all",
    limit: int = 100,
    admin: Dict[str, Any] = Depends(require_admin_api),
):
    users = search_users(query_str=q, status=status, limit=max(1, min(limit, 500)))
    groups = get_regular_users()
    return JSONResponse({"users": users, "authorized_groups": groups})


@router.get("/api/users/{user_id}")
async def api_get_user(user_id: str, admin: Dict[str, Any] = Depends(require_admin_api)):
    user = get_user(user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    return JSONResponse({"user": user})


@router.post("/api/users")
async def api_create_user(request: Request, admin: Dict[str, Any] = Depends(require_admin_api)):
    body = await request.json()
    uid = str(body.get("user_id", "")).strip()
    name = str(body.get("name", "")).strip() or "User"
    if not uid:
        raise HTTPException(status_code=400, detail="user_id is required")
    if user_exists(uid):
        raise HTTPException(status_code=409, detail="User already exists")

    ok = create_user(
        user_id=uid,
        name=name,
        group_id=str(body.get("group_id", "")).strip(),
        balance=float(body.get("balance", 0.0)),
        status=str(body.get("status", "Regular")) or "Regular",
        due_limit=float(body.get("due_limit", 0.0)),
        due_balance=float(body.get("due_balance", 0.0)),
    )
    if not ok:
        raise HTTPException(status_code=500, detail="Failed to create user")
    logger.info("Admin %r created user %s", admin.get("u"), uid)
    return JSONResponse({"success": True, "user": get_user(uid)})


@router.put("/api/users/{user_id}")
async def api_update_user(
    user_id: str,
    request: Request,
    admin: Dict[str, Any] = Depends(require_admin_api),
):
    if not user_exists(user_id):
        raise HTTPException(status_code=404, detail="User not found")
    body = await request.json()
    updates: Dict[str, Any] = {}
    for field in ("name", "group_id", "status"):
        if field in body:
            updates[field] = str(body[field]).strip()
    for num_field in ("balance", "due_limit", "due_balance"):
        if num_field in body:
            updates[num_field] = float(body[num_field])
    if "usdt_status" in body:
        updates["usdt_status"] = str(body["usdt_status"]).strip()

    if not updates:
        raise HTTPException(status_code=400, detail="No valid fields provided")

    ok = update_user(user_id, **updates)
    if not ok:
        raise HTTPException(status_code=500, detail="Failed to update user")
    logger.info("Admin %r updated user %s (%s)", admin.get("u"), user_id, list(updates.keys()))
    return JSONResponse({"success": True, "user": get_user(user_id)})


@router.delete("/api/users/{user_id}")
async def api_delete_user(user_id: str, admin: Dict[str, Any] = Depends(require_admin_api)):
    if not user_exists(user_id):
        raise HTTPException(status_code=404, detail="User not found")
    delete_user(user_id)
    logger.info("Admin %r deleted user %s", admin.get("u"), user_id)
    return JSONResponse({"success": True})


@router.post("/api/groups")
async def api_add_group(request: Request, admin: Dict[str, Any] = Depends(require_admin_api)):
    body = await request.json()
    gid = str(body.get("group_id", "")).strip()
    if not gid:
        raise HTTPException(status_code=400, detail="group_id is required")
    add_regular_users(gid)
    logger.info("Admin %r authorized group/user %s", admin.get("u"), gid)
    return JSONResponse({"success": True, "authorized_groups": get_regular_users()})


@router.delete("/api/groups/{group_id}")
async def api_remove_group(group_id: str, admin: Dict[str, Any] = Depends(require_admin_api)):
    remove_regular_user(group_id)
    logger.info("Admin %r removed authorized group/user %s", admin.get("u"), group_id)
    return JSONResponse({"success": True, "authorized_groups": get_regular_users()})


# ═══════════════════════════════════════════════════════════
#                   UID API MANAGEMENT
# ═══════════════════════════════════════════════════════════

@router.get("/api/uid-apis")
async def api_list_uid_apis(admin: Dict[str, Any] = Depends(require_admin_api)):
    return JSONResponse({"apis": get_api_status_summary()})


@router.post("/api/uid-apis")
async def api_save_uid_apis(request: Request, admin: Dict[str, Any] = Depends(require_admin_api)):
    body = await request.json()
    apis = body.get("apis")
    if not isinstance(apis, list):
        raise HTTPException(status_code=400, detail="apis list is required")

    saved = save_api_configs(apis)
    # Persist URLs and shared timeout back to .env when changed
    from session import update_env_file
    env_map = {}
    for item in saved:
        if item["id"] == "api_1":
            env_map["UID_API_1_URL"] = item["url"]
        elif item["id"] == "api_2":
            env_map["UID_API_2_URL"] = item["url"]
        elif item["id"] == "api_3":
            env_map["UID_API_3_URL"] = item["url"]
    if env_map:
        update_env_file(env_map)
        reload_settings()

    logger.info("Admin %r updated UID API configuration", admin.get("u"))
    return JSONResponse({"success": True, "apis": get_api_status_summary()})


@router.post("/api/uid-apis/test")
async def api_test_uid(request: Request, admin: Dict[str, Any] = Depends(require_admin_api)):
    body = await request.json()
    uid = str(body.get("uid", "")).strip()
    api_id = body.get("api_id") or None
    if not uid:
        raise HTTPException(status_code=400, detail="UID is required")
    result = await fetch_uid_info(uid, use_cache=False, api_id_override=api_id)
    return JSONResponse(result)


@router.post("/api/uid-apis/reset-metrics")
async def api_reset_uid_metrics(request: Request, admin: Dict[str, Any] = Depends(require_admin_api)):
    body = {}
    try:
        body = await request.json()
    except Exception:
        pass
    api_id = body.get("api_id") or None
    reset_api_metrics(api_id)
    clear_uid_cache()
    return JSONResponse({"success": True, "apis": get_api_status_summary()})


# ═══════════════════════════════════════════════════════════
#                  SYSTEM MANAGEMENT & LOGS
# ═══════════════════════════════════════════════════════════

@router.get("/api/system/logs")
async def api_system_logs(
    level: str = "ALL",
    limit: int = 120,
    admin: Dict[str, Any] = Depends(require_admin_api),
):
    return JSONResponse({"logs": get_recent_logs(level=level, limit=limit)})


@router.post("/api/system/logs/clear")
async def api_clear_logs(admin: Dict[str, Any] = Depends(require_admin_api)):
    clear_recent_logs()
    logger.info("In-memory log buffer cleared by %r", admin.get("u"))
    return JSONResponse({"success": True})


@router.get("/api/system/status")
async def api_system_status(admin: Dict[str, Any] = Depends(require_admin_api)):
    return JSONResponse(
        {
            "runtime": _runtime_info(),
            "db": check_health(),
            "tasks": runtime.get_tasks_snapshot(),
            "modules": {
                "loaded": runtime.loaded_modules,
                "disabled": sorted(runtime.disabled_modules),
                "failed": runtime.failed_modules,
            },
        }
    )


@router.post("/api/system/reload-commands")
async def api_reload_commands(admin: Dict[str, Any] = Depends(require_admin_api)):
    if not callable(runtime.reload_commands_callback):
        raise HTTPException(status_code=503, detail="Command reload callback unavailable")
    count = runtime.reload_commands_callback()
    logger.info("Admin %r triggered command reload (%s loaded)", admin.get("u"), count)
    return JSONResponse({"success": True, "loaded_count": count})


@router.post("/api/system/restart")
async def api_safe_restart(admin: Dict[str, Any] = Depends(require_admin_api)):
    logger.warning("Safe restart requested by admin %r", admin.get("u"))
    runtime.restart_requested = True
    if runtime.shutdown_event is not None:
        runtime.shutdown_event.set()
    return JSONResponse(
        {"success": True, "message": "Graceful restart initiated."}
    )
