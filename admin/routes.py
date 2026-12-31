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
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates

from config.settings import get_settings, reload_settings
from database.sqlite_db import (
    add_regular_users,
    check_health,
    create_product,
    create_user,
    delete_codes_by_ids,
    delete_product,
    delete_user,
    get_activity_logs,
    get_all_products,
    get_all_settings,
    get_all_user_product_prices,
    get_dashboard_stats,
    get_product,
    get_regular_users,
    get_setting,
    get_user,
    product_exists,
    record_activity,
    remove_regular_user,
    reset_api_metrics,
    search_transactions,
    search_users,
    set_setting,
    update_user,
    user_exists,
)
from services.bot_operations import (
    adjust_user_balance,
    adjust_user_due,
    categorize_product,
    change_user_group,
    cleanup_duplicate_codes,
    export_stock_csv,
    get_baki_limit_history,
    get_balance_history,
    get_pricing_history,
    get_signup_history,
    get_stock_history,
    import_stock_codes,
    list_payment_providers,
    list_stock_entries,
    parse_unipin_text,
    remove_special_product_price,
    save_payment_provider,
    scan_duplicate_codes,
    set_global_product_price,
    set_special_product_price,
    set_special_status,
    set_user_baki_limit,
    signup_user,
    signout_user,
    delete_payment_provider,
)
from services.command_manager import (
    get_all_commands,
    reset_command_config,
    update_command_config,
)
from services.runtime import runtime
from services.templates import (
    ALL_PLACEHOLDERS,
    get_all_templates,
    get_template,
    render_transaction_message,
    reset_template,
    sample_context,
    save_template,
    validate_template,
)
from services.app_config import invalidate_app_config_cache, set_app_config
from services.player_profile import (
    clear_profile_cache,
    fetch_player_profile,
    format_standardized_profile,
    get_profile_admin_summary,
    save_profile_config,
)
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

    invalidate_app_config_cache()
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
    clear_profile_cache()
    return JSONResponse({"success": True, "apis": get_api_status_summary()})


# ═══════════════════════════════════════════════════════════
#         FREE FIRE PLAYER PROFILE API MANAGEMENT
# ═══════════════════════════════════════════════════════════

@router.get("/api/player-profile-apis")
async def api_get_player_profile_apis(admin: Dict[str, Any] = Depends(require_admin_api)):
    return JSONResponse(get_profile_admin_summary())


@router.post("/api/player-profile-apis")
async def api_save_player_profile_apis(request: Request, admin: Dict[str, Any] = Depends(require_admin_api)):
    body = await request.json()
    try:
        summary = save_profile_config(
            apis=body.get("apis"),
            options=body.get("options"),
            visible_fields=body.get("visible_fields"),
            operator=str(admin.get("u", "admin")),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    invalidate_app_config_cache()
    return JSONResponse({"success": True, **summary})


@router.post("/api/player-profile-apis/test")
async def api_test_player_profile_api(request: Request, admin: Dict[str, Any] = Depends(require_admin_api)):
    body = await request.json()
    uid = str(body.get("uid", "")).strip()
    api_id = body.get("api_id") or None
    if not uid:
        raise HTTPException(status_code=400, detail="UID is required")
    res = await fetch_player_profile(uid, use_cache=False, api_id_override=api_id)
    settings = get_settings()
    rendered = ""
    if res.get("success") and isinstance(res.get("data"), dict):
        tpl = get_template("player_profile")
        rendered = format_standardized_profile(
            res["data"],
            template_override=tpl.get("content"),
            escape_html=False,
            footer_credit=settings.developer_credit,
        )
    return JSONResponse(
        {
            "success": bool(res.get("success")),
            "provider": res.get("provider", ""),
            "api_id": res.get("api_id", ""),
            "latency_ms": res.get("latency_ms", 0.0),
            "error": res.get("error", ""),
            "attempts": res.get("attempts", []),
            "data": res.get("data") if isinstance(res.get("data"), dict) else None,
            "rendered": rendered,
        }
    )


@router.post("/api/player-profile-apis/reset-metrics")
async def api_reset_player_profile_metrics(request: Request, admin: Dict[str, Any] = Depends(require_admin_api)):
    body = {}
    try:
        body = await request.json()
    except Exception:
        pass
    api_id = body.get("api_id") or None
    if api_id:
        reset_api_metrics(api_id)
    else:
        reset_api_metrics("ff_raigen")
        reset_api_metrics("ff_quickinfo")
    clear_profile_cache()
    return JSONResponse({"success": True, **get_profile_admin_summary()})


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


# ═══════════════════════════════════════════════════════════
#                PRODUCTS & PRICING MANAGEMENT
# ═══════════════════════════════════════════════════════════

@router.get("/api/products")
async def api_list_products(admin: Dict[str, Any] = Depends(require_admin_api)):
    products = get_all_products()
    for p in products:
        p["category"] = categorize_product(p.get("product_name", ""))
        p["code_count"] = len(p.get("codes") or [])
    return JSONResponse({"products": products})


@router.post("/api/products")
async def api_create_product(request: Request, admin: Dict[str, Any] = Depends(require_admin_api)):
    body = await request.json()
    name = str(body.get("product_name", "")).strip()
    if not name:
        raise HTTPException(status_code=400, detail="product_name is required")
    try:
        price = float(body.get("price", 0))
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="Invalid price")
    if price < 0:
        raise HTTPException(status_code=400, detail="Price cannot be negative")
    usdt_price = float(body.get("usdt_price", 0.0) or 0.0)
    if product_exists(name):
        raise HTTPException(status_code=409, detail="Product already exists")
    if not create_product(name, price, usdt_price):
        raise HTTPException(status_code=500, detail="Failed to create product")
    record_activity(str(admin.get("u", "admin")), "product_created", name, f"Price {price}")
    return JSONResponse({"success": True, "product": get_product(name)})


@router.post("/api/products/load-defaults")
async def api_load_default_products(admin: Dict[str, Any] = Depends(require_admin_api)):
    from commands.rateandproduct import DEFAULT_PRICES

    added: List[str] = []
    skipped: List[str] = []
    for name, price in DEFAULT_PRICES.items():
        if product_exists(name):
            skipped.append(name)
        elif create_product(name, float(price), 0.0):
            added.append(name)
    record_activity(str(admin.get("u", "admin")), "products_seeded", "", f"Added {len(added)}, skipped {len(skipped)}")
    return JSONResponse({"success": True, "added": added, "skipped": skipped})


@router.delete("/api/products/{product_name}")
async def api_delete_product(product_name: str, admin: Dict[str, Any] = Depends(require_admin_api)):
    if not product_exists(product_name):
        raise HTTPException(status_code=404, detail="Product not found")
    delete_product(product_name)
    record_activity(str(admin.get("u", "admin")), "product_deleted", product_name, "Deleted product")
    return JSONResponse({"success": True})


@router.get("/api/pricing")
async def api_get_pricing(admin: Dict[str, Any] = Depends(require_admin_api)):
    from services.catalog_manager import list_catalog_products
    catalog = list_catalog_products()
    # Keep existing fields expected by other sections while adding product_id & special_price
    products = []
    for c in catalog:
        products.append({
            "product_id": c.get("product_id", ""),
            "product_name": c["product_name"],
            "display_name": c.get("display_name") or c["product_name"],
            "price": float(c.get("normal_price", c.get("db_price", 0)) or 0),
            "normal_price": float(c.get("normal_price", c.get("db_price", 0)) or 0),
            "special_price": float(c["special_price"]) if c.get("special_price") is not None else None,
            "usdt_price": float(c.get("usdt_price") or 0),
            "category": c.get("category_name") or categorize_product(c.get("product_name", "")),
            "category_id": c.get("category_id"),
            "voucher_prefixes": c.get("voucher_prefixes", ""),
            "code_count": int(c.get("stock_count") or 0),
            "is_active": bool(c.get("is_active", True)),
        })
    products.sort(key=lambda x: str(x["product_name"]).lower())
    users = search_users(limit=300)
    special_rates: List[Dict[str, Any]] = []
    for u in users:
        uid = str(u.get("user_id", ""))
        custom = get_all_user_product_prices(uid) or {}
        for pname, cprice in custom.items():
            special_rates.append(
                {
                    "user_id": uid,
                    "name": u.get("name", ""),
                    "username": u.get("username", ""),
                    "status": u.get("status", "Regular"),
                    "product_name": pname,
                    "custom_price": cprice,
                }
            )
    special_rates.sort(key=lambda r: (str(r.get("product_name") or "").lower(), str(r.get("name") or "").lower()))
    return JSONResponse(
        {
            "special_pricing_enabled": bool(get_setting("special_pricing_enabled", True)),
            "products": products,
            "special_rates": special_rates,
            "history": get_pricing_history(limit=100),
        }
    )


@router.post("/api/pricing/global")
async def api_set_global_price(request: Request, admin: Dict[str, Any] = Depends(require_admin_api)):
    body = await request.json()
    res = set_global_product_price(
        product_name=str(body.get("product_name", "")).strip(),
        price=body.get("price", 0),
        currency=str(body.get("currency", "bdt")).strip().lower() or "bdt",
        operator=str(admin.get("u", "admin")),
    )
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res.get("error", "Failed updating global price"))
    return JSONResponse({"success": True, **res})


@router.post("/api/pricing/special")
async def api_set_special_price(request: Request, admin: Dict[str, Any] = Depends(require_admin_api)):
    body = await request.json()
    res = set_special_product_price(
        user_id=str(body.get("user_id", "")).strip(),
        product_name=str(body.get("product_name", "")).strip(),
        price=body.get("price", 0),
        currency=str(body.get("currency", "bdt")).strip().lower() or "bdt",
        operator=str(admin.get("u", "admin")),
    )
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res.get("error", "Failed setting special rate"))
    return JSONResponse({"success": True, **res})


@router.delete("/api/pricing/special")
async def api_remove_special_price(request: Request, admin: Dict[str, Any] = Depends(require_admin_api)):
    body: Dict[str, Any] = {}
    try:
        body = await request.json()
    except Exception:
        body = {}
    user_id = str(body.get("user_id") or request.query_params.get("user_id") or "").strip()
    product_name = str(body.get("product_name") or request.query_params.get("product_name") or "").strip()
    res = remove_special_product_price(
        user_id=user_id,
        product_name=product_name,
        operator=str(admin.get("u", "admin")),
    )
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res.get("error", "Failed removing special rate"))
    return JSONResponse({"success": True, **res})


@router.post("/api/pricing/special-toggle")
async def api_toggle_special_pricing(request: Request, admin: Dict[str, Any] = Depends(require_admin_api)):
    body = await request.json()
    enabled = bool(body.get("enabled", True))
    set_setting("special_pricing_enabled", enabled)
    record_activity(
        str(admin.get("u", "admin")),
        "special_pricing_toggled",
        "",
        f"Special pricing {'enabled' if enabled else 'disabled'}",
    )
    return JSONResponse({"success": True, "special_pricing_enabled": enabled})


@router.get("/api/pricing/rate-format")
async def api_get_rate_format(admin: Dict[str, Any] = Depends(require_admin_api)):
    from services.catalog_manager import build_dynamic_rate_message, get_rate_format_config, list_catalog_products
    cfg = get_rate_format_config()
    prods = [
        {"product_name": p["product_name"], "display_name": p.get("display_name") or p["product_name"]}
        for p in list_catalog_products()
        if p.get("is_active")
    ]
    return JSONResponse({
        "config": cfg,
        "products": prods,
        "preview_normal": build_dynamic_rate_message(is_special_user=False, html_mode=False),
        "preview_special": build_dynamic_rate_message(is_special_user=True, html_mode=False),
    })


@router.post("/api/pricing/rate-format")
async def api_save_rate_format(request: Request, admin: Dict[str, Any] = Depends(require_admin_api)):
    from services.catalog_manager import build_dynamic_rate_message, save_rate_format_config
    body = await request.json()
    saved = save_rate_format_config(body, operator=str(admin.get("u", "admin")))
    return JSONResponse({
        "success": True,
        "config": saved,
        "preview_normal": build_dynamic_rate_message(is_special_user=False, html_mode=False),
        "preview_special": build_dynamic_rate_message(is_special_user=True, html_mode=False),
    })


@router.post("/api/pricing/rate-preview")
async def api_post_rate_preview(request: Request, admin: Dict[str, Any] = Depends(require_admin_api)):
    from services.catalog_manager import build_dynamic_rate_message
    body = await request.json()
    special = bool(body.get("special", False))
    override = body.get("config") if isinstance(body.get("config"), dict) else None
    return JSONResponse({
        "preview": build_dynamic_rate_message(is_special_user=special, html_mode=False, format_override=override),
    })


@router.get("/api/pricing/history")
async def api_pricing_history(limit: int = 100, admin: Dict[str, Any] = Depends(require_admin_api)):
    return JSONResponse({"history": get_pricing_history(limit=max(1, min(limit, 500)))})


# ═══════════════════════════════════════════════════════════
#         STOCK, UNIPIN VOUCHERS & DUPLICATE CLEANUP
# ═══════════════════════════════════════════════════════════

@router.get("/api/stock")
async def api_list_stock(
    product_name: str = "",
    category: str = "all",
    status: str = "all",
    q: str = "",
    limit: int = 100,
    offset: int = 0,
    admin: Dict[str, Any] = Depends(require_admin_api),
):
    data = list_stock_entries(
        product_name=product_name,
        category=category,
        status=status,
        q=q,
        limit=max(1, min(limit, 500)),
        offset=max(0, offset),
    )
    products = get_all_products()
    return JSONResponse({**data, "products": products})


@router.post("/api/stock/import")
async def api_import_stock(request: Request, admin: Dict[str, Any] = Depends(require_admin_api)):
    body = await request.json()
    raw_text = str(body.get("codes_text", "") or body.get("text", "")).strip()
    product_name = str(body.get("product_name", "")).strip()
    auto_detect = bool(body.get("auto_detect", False))
    preview_only = bool(body.get("preview_only", False))

    if not raw_text:
        raise HTTPException(status_code=400, detail="codes_text is required")
    if preview_only and auto_detect:
        parsed = parse_unipin_text(raw_text)
        return JSONResponse({"success": True, "preview": parsed})

    res = import_stock_codes(
        raw_text,
        product_name=product_name,
        auto_detect=auto_detect,
        operator=str(admin.get("u", "admin")),
    )
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res.get("error", "Import failed"))
    return JSONResponse({"success": True, **res})


@router.post("/api/stock/delete-selected")
async def api_delete_selected_stock(request: Request, admin: Dict[str, Any] = Depends(require_admin_api)):
    body = await request.json()
    ids = body.get("ids") or []
    if not isinstance(ids, list) or not ids:
        raise HTTPException(status_code=400, detail="ids list is required")
    deleted = delete_codes_by_ids(ids, operator=str(admin.get("u", "admin")))
    record_activity(str(admin.get("u", "admin")), "stock_bulk_deleted", "", f"Deleted {deleted} entries")
    return JSONResponse({"success": True, "deleted": deleted})


@router.delete("/api/stock/{code_id}")
async def api_delete_single_stock(code_id: int, admin: Dict[str, Any] = Depends(require_admin_api)):
    deleted = delete_codes_by_ids([code_id], operator=str(admin.get("u", "admin")))
    if deleted == 0:
        raise HTTPException(status_code=404, detail="Stock item not found")
    return JSONResponse({"success": True, "deleted": deleted})


@router.get("/api/stock/history")
async def api_stock_history(limit: int = 100, admin: Dict[str, Any] = Depends(require_admin_api)):
    return JSONResponse({"history": get_stock_history(limit=max(1, min(limit, 500)))})


@router.get("/api/stock/export")
async def api_export_stock(
    category: str = "all",
    status: str = "all",
    admin: Dict[str, Any] = Depends(require_admin_api),
):
    csv_text = export_stock_csv(category=category, status=status)
    return Response(
        content=csv_text,
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="stock_export.csv"'},
    )


@router.get("/api/duplicates/scan")
async def api_scan_duplicates(
    product_name: str = "",
    category: str = "all",
    admin: Dict[str, Any] = Depends(require_admin_api),
):
    res = scan_duplicate_codes(product_name=product_name, category=category)
    return JSONResponse({"success": True, **res})


@router.post("/api/duplicates/cleanup")
async def api_cleanup_duplicates(request: Request, admin: Dict[str, Any] = Depends(require_admin_api)):
    body = {}
    try:
        body = await request.json()
    except Exception:
        pass
    res = cleanup_duplicate_codes(
        product_name=str(body.get("product_name", "")).strip(),
        category=str(body.get("category", "all")).strip() or "all",
        operator=str(admin.get("u", "admin")),
    )
    return JSONResponse({"success": True, **res})


# ═══════════════════════════════════════════════════════════
#                  PAYMENT SETTINGS
# ═══════════════════════════════════════════════════════════

@router.get("/api/payments")
async def api_list_payments(admin: Dict[str, Any] = Depends(require_admin_api)):
    return JSONResponse({"providers": list_payment_providers()})


@router.post("/api/payments")
async def api_save_payment(request: Request, admin: Dict[str, Any] = Depends(require_admin_api)):
    body = await request.json()
    res = save_payment_provider(
        provider_id=body.get("id"),
        provider=str(body.get("provider", "")).strip(),
        label=str(body.get("label", "")).strip(),
        account_value=str(body.get("account_value", "")).strip(),
        is_default=bool(body.get("is_default", False)),
        is_enabled=bool(body.get("is_enabled", True)),
        operator=str(admin.get("u", "admin")),
    )
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res.get("error", "Invalid payment configuration"))
    return JSONResponse({"success": True, "providers": list_payment_providers()})


@router.delete("/api/payments/{provider_id}")
async def api_delete_payment(provider_id: int, admin: Dict[str, Any] = Depends(require_admin_api)):
    res = delete_payment_provider(provider_id, operator=str(admin.get("u", "admin")))
    if not res.get("ok"):
        raise HTTPException(status_code=404, detail=res.get("error", "Payment entry not found"))
    return JSONResponse({"success": True, "providers": list_payment_providers()})


# ═══════════════════════════════════════════════════════════
#             SIGNUP / SIGNOUT, BALANCE & BAKI
# ═══════════════════════════════════════════════════════════

@router.post("/api/signup")
async def api_signup_user(request: Request, admin: Dict[str, Any] = Depends(require_admin_api)):
    body = await request.json()
    res = signup_user(
        user_id=str(body.get("user_id", "")).strip(),
        name=str(body.get("name", "")).strip(),
        group_id=str(body.get("group_id", "")).strip(),
        username=str(body.get("username", "")).strip(),
        status=str(body.get("status", "Regular")).strip() or "Regular",
        balance=float(body.get("balance", 0) or 0),
        due_limit=float(body.get("due_limit", 0) or 0),
        operator=str(admin.get("u", "admin")),
    )
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res.get("error", "Signup failed"))
    return JSONResponse({"success": True, **res})


@router.post("/api/signout")
async def api_signout_user(request: Request, admin: Dict[str, Any] = Depends(require_admin_api)):
    body = await request.json()
    res = signout_user(
        user_id=str(body.get("user_id", "")).strip(),
        operator=str(admin.get("u", "admin")),
    )
    if not res.get("ok"):
        raise HTTPException(status_code=404, detail=res.get("error", "Signout failed"))
    return JSONResponse({"success": True, **res})


@router.post("/api/users/{user_id}/group")
async def api_change_user_group(user_id: str, request: Request, admin: Dict[str, Any] = Depends(require_admin_api)):
    body = await request.json()
    res = change_user_group(
        user_id=user_id,
        new_group_id=str(body.get("group_id", "")).strip(),
        operator=str(admin.get("u", "admin")),
    )
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res.get("error", "Failed changing group"))
    return JSONResponse({"success": True, **res})


@router.post("/api/users/{user_id}/special")
async def api_set_special_status(user_id: str, request: Request, admin: Dict[str, Any] = Depends(require_admin_api)):
    body = await request.json()
    res = set_special_status(
        user_id=user_id,
        special=bool(body.get("special", True)),
        operator=str(admin.get("u", "admin")),
    )
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res.get("error", "Failed updating special status"))
    return JSONResponse({"success": True, **res})


@router.get("/api/signup/history")
async def api_signup_history(limit: int = 100, admin: Dict[str, Any] = Depends(require_admin_api)):
    return JSONResponse({"history": get_signup_history(limit=max(1, min(limit, 500)))})


@router.post("/api/balance/adjust")
async def api_adjust_balance(request: Request, admin: Dict[str, Any] = Depends(require_admin_api)):
    body = await request.json()
    res = adjust_user_balance(
        user_id=str(body.get("user_id", "")).strip(),
        mode=str(body.get("mode", "add")).strip(),
        amount=body.get("amount", 0),
        operator=str(admin.get("u", "admin")),
        reason=str(body.get("reason", "")).strip(),
        allow_negative=bool(body.get("allow_negative", False)),
    )
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res.get("error", "Balance adjustment failed"))
    return JSONResponse({"success": True, **res})


@router.get("/api/balance/history")
async def api_balance_history(
    user_id: str = "",
    limit: int = 100,
    admin: Dict[str, Any] = Depends(require_admin_api),
):
    return JSONResponse({"history": get_balance_history(user_id=user_id, limit=max(1, min(limit, 500)))})


@router.post("/api/baki/limit")
async def api_set_baki_limit(request: Request, admin: Dict[str, Any] = Depends(require_admin_api)):
    body = await request.json()
    baki_enabled = body.get("baki_enabled")
    res = set_user_baki_limit(
        user_id=str(body.get("user_id", "")).strip(),
        new_limit=body.get("limit", 0),
        baki_enabled=None if baki_enabled is None else bool(baki_enabled),
        operator=str(admin.get("u", "admin")),
        reason=str(body.get("reason", "")).strip(),
    )
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res.get("error", "Failed updating Baki limit"))
    return JSONResponse({"success": True, **res})


@router.post("/api/baki/adjust")
async def api_adjust_baki(request: Request, admin: Dict[str, Any] = Depends(require_admin_api)):
    body = await request.json()
    res = adjust_user_due(
        user_id=str(body.get("user_id", "")).strip(),
        mode=str(body.get("mode", "add")).strip(),
        amount=body.get("amount", 0),
        operator=str(admin.get("u", "admin")),
        reason=str(body.get("reason", "")).strip(),
    )
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res.get("error", "Failed updating due balance"))
    return JSONResponse({"success": True, **res})


@router.post("/api/baki/clear")
async def api_clear_baki(request: Request, admin: Dict[str, Any] = Depends(require_admin_api)):
    body = await request.json()
    res = adjust_user_due(
        user_id=str(body.get("user_id", "")).strip(),
        mode="clear",
        amount=0,
        operator=str(admin.get("u", "admin")),
        reason=str(body.get("reason", "Cleared by admin")).strip(),
    )
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res.get("error", "Failed clearing due balance"))
    return JSONResponse({"success": True, **res})


@router.get("/api/baki/history")
async def api_baki_history(limit: int = 100, admin: Dict[str, Any] = Depends(require_admin_api)):
    return JSONResponse({"history": get_baki_limit_history(limit=max(1, min(limit, 500)))})


# ═══════════════════════════════════════════════════════════
#         TRANSACTION HISTORY & FINANCIAL AUDIT
# ═══════════════════════════════════════════════════════════

@router.get("/api/transactions")
async def api_list_transactions(
    q: str = "",
    status: str = "all",
    user_id: str = "",
    date_from: str = "",
    date_to: str = "",
    limit: int = 100,
    offset: int = 0,
    admin: Dict[str, Any] = Depends(require_admin_api),
):
    data = search_transactions(
        q=q,
        status=status,
        user_id=user_id,
        date_from=date_from,
        date_to=date_to,
        limit=max(1, min(limit, 500)),
        offset=max(0, offset),
    )
    return JSONResponse(data)


@router.get("/api/transactions/export")
async def api_export_transactions(
    q: str = "",
    status: str = "all",
    user_id: str = "",
    date_from: str = "",
    date_to: str = "",
    admin: Dict[str, Any] = Depends(require_admin_api),
):
    import csv
    import io

    data = search_transactions(
        q=q,
        status=status,
        user_id=user_id,
        date_from=date_from,
        date_to=date_to,
        limit=5000,
        offset=0,
    )
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "Transaction ID",
            "User ID",
            "Username",
            "Gateway",
            "Type",
            "Player UID",
            "Player Name",
            "Package",
            "Amount",
            "Previous Balance",
            "Remaining Balance",
            "Status",
            "Operator",
            "Failure Reason",
            "Created At",
        ]
    )
    for r in data.get("items", []):
        writer.writerow(
            [
                r.get("trxid") or "",
                r.get("user_id") or "",
                r.get("username") or "",
                r.get("gateway") or "",
                r.get("subtype") or "",
                r.get("player_id") or "",
                r.get("player") or "",
                r.get("package_name") or "",
                r.get("amount"),
                r.get("previous_balance"),
                r.get("remaining_balance"),
                r.get("status") or "",
                r.get("operator") or "",
                r.get("failure_reason") or "",
                r.get("created_at") or "",
            ]
        )
    return Response(
        content=buf.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="transactions_export.csv"'},
    )


# ═══════════════════════════════════════════════════════════
#           TELEGRAM COMMAND & RESPONSE MANAGER
# ═══════════════════════════════════════════════════════════

@router.get("/api/commands")
async def api_list_commands(admin: Dict[str, Any] = Depends(require_admin_api)):
    return JSONResponse({"commands": get_all_commands()})


@router.put("/api/commands/{command_name}")
async def api_update_command(
    command_name: str,
    request: Request,
    admin: Dict[str, Any] = Depends(require_admin_api),
):
    body = await request.json()
    try:
        updated = update_command_config(
            command_name,
            enabled=body.get("enabled"),
            required_permission=body.get("required_permission"),
            response_mode=body.get("response_mode"),
            visibility=body.get("visibility"),
            use_custom_response=body.get("use_custom_response"),
            custom_response=body.get("custom_response"),
            description=body.get("description"),
            operator=str(admin.get("u", "admin")),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return JSONResponse({"success": True, "command": updated})


@router.post("/api/commands/{command_name}/reset")
async def api_reset_command(command_name: str, admin: Dict[str, Any] = Depends(require_admin_api)):
    try:
        updated = reset_command_config(command_name, operator=str(admin.get("u", "admin")))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    return JSONResponse({"success": True, "command": updated})


# ═══════════════════════════════════════════════════════════
#            TRANSACTION MESSAGE TEMPLATES & PREVIEW
# ═══════════════════════════════════════════════════════════

@router.get("/api/templates")
async def api_list_templates(admin: Dict[str, Any] = Depends(require_admin_api)):
    return JSONResponse({"templates": get_all_templates(), "placeholders": sorted(ALL_PLACEHOLDERS)})


@router.post("/api/templates/{template_key}/preview")
async def api_preview_template(
    template_key: str,
    request: Request,
    admin: Dict[str, Any] = Depends(require_admin_api),
):
    body = await request.json()
    tpl = get_template(template_key)
    if not tpl:
        raise HTTPException(status_code=404, detail="Template not found")
    content = body.get("content", tpl["content"])
    precision = int(body.get("decimal_precision", tpl.get("decimal_precision", 2)))
    ctx = sample_context(template_key)
    if isinstance(body.get("context"), dict):
        ctx.update(body["context"])
    validation = validate_template(content)
    rendered = render_transaction_message(
        template_key,
        ctx,
        content_override=content,
        precision_override=precision,
    )
    return JSONResponse(
        {
            "success": True,
            "rendered": rendered,
            "length": len(rendered),
            "validation": validation,
            "sample_context": ctx,
        }
    )


@router.put("/api/templates/{template_key}")
async def api_save_template(
    template_key: str,
    request: Request,
    admin: Dict[str, Any] = Depends(require_admin_api),
):
    body = await request.json()
    try:
        updated = save_template(
            template_key=template_key,
            content=str(body.get("content", "")),
            enabled=bool(body.get("enabled", True)),
            decimal_precision=int(body.get("decimal_precision", 2)),
            audience=body.get("audience"),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    record_activity(str(admin.get("u", "admin")), "template_updated", template_key)
    return JSONResponse({"success": True, "template": updated})


@router.post("/api/templates/{template_key}/reset")
async def api_reset_template(template_key: str, admin: Dict[str, Any] = Depends(require_admin_api)):
    try:
        updated = reset_template(template_key)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    record_activity(str(admin.get("u", "admin")), "template_reset", template_key)
    return JSONResponse({"success": True, "template": updated})


# ═══════════════════════════════════════════════════════════
#                    ACTIVITY AUDIT LOGS
# ═══════════════════════════════════════════════════════════

@router.get("/api/activity")
async def api_activity_logs(
    q: str = "",
    limit: int = 120,
    admin: Dict[str, Any] = Depends(require_admin_api),
):
    return JSONResponse({"items": get_activity_logs(limit=max(1, min(limit, 500)), q=q)})


@router.post("/api/system/restart")
async def api_safe_restart(admin: Dict[str, Any] = Depends(require_admin_api)):
    logger.warning("Safe restart requested by admin %r", admin.get("u"))
    runtime.restart_requested = True
    if runtime.shutdown_event is not None:
        runtime.shutdown_event.set()
    return JSONResponse(
        {"success": True, "message": "Graceful restart initiated."}
    )


# ═══════════════════════════════════════════════════════════
#         MANUAL TRANSACTION / ADD MONEY MANAGEMENT
# ═══════════════════════════════════════════════════════════

@router.get("/api/manual-transactions")
async def api_list_manual_tx(
    q: str = "",
    provider: str = "all",
    operator: str = "",
    status: str = "all",
    date_from: str = "",
    date_to: str = "",
    limit: int = 100,
    offset: int = 0,
    admin: Dict[str, Any] = Depends(require_admin_api),
):
    from services.manual_tx import list_manual_transactions
    data = list_manual_transactions(
        q=q,
        provider=provider,
        operator=operator,
        status=status,
        date_from=date_from,
        date_to=date_to,
        limit=limit,
        offset=offset,
    )
    return JSONResponse(data)


@router.get("/api/manual-transactions/check-trx")
async def api_check_manual_trx(trx_id: str = "", admin: Dict[str, Any] = Depends(require_admin_api)):
    from services.manual_tx import find_duplicate_trx
    dup = find_duplicate_trx(trx_id)
    return JSONResponse({"duplicate": bool(dup), "existing": dup})


@router.post("/api/manual-transactions")
async def api_create_manual_tx(request: Request, admin: Dict[str, Any] = Depends(require_admin_api)):
    from services.manual_tx import create_manual_transaction
    body = await request.json()
    res = create_manual_transaction(
        customer_number=str(body.get("customer_number", "")).strip(),
        provider=str(body.get("provider", "bKash")).strip(),
        trx_id=str(body.get("trx_id", "")).strip(),
        amount=body.get("amount", 0),
        note=str(body.get("note", "")).strip(),
        operator=str(admin.get("u", "admin")),
    )
    if not res.get("ok"):
        status_code = 409 if res.get("duplicate") else 400
        return JSONResponse(res, status_code=status_code)

    return JSONResponse({"success": True, **res})


@router.post("/api/manual-transactions/{tx_id}/reverse")
async def api_reverse_manual_tx(tx_id: int, request: Request, admin: Dict[str, Any] = Depends(require_admin_api)):
    from services.manual_tx import reverse_manual_transaction
    body = await request.json()
    res = reverse_manual_transaction(
        tx_id=tx_id,
        reason=str(body.get("reason", "Manual reversal")).strip(),
        operator=str(admin.get("u", "admin")),
    )
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res.get("error", "Reversal failed"))
    return JSONResponse({"success": True, **res})


@router.get("/api/manual-transactions/export")
async def api_export_manual_tx(
    q: str = "",
    provider: str = "all",
    operator: str = "",
    status: str = "all",
    date_from: str = "",
    date_to: str = "",
    admin: Dict[str, Any] = Depends(require_admin_api),
):
    from services.manual_tx import export_manual_transactions_csv
    csv_text = export_manual_transactions_csv(
        q=q,
        provider=provider,
        operator=operator,
        status=status,
        date_from=date_from,
        date_to=date_to,
    )
    return Response(
        content=csv_text,
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="manual_transactions.csv"'},
    )


# ═══════════════════════════════════════════════════════════
#     CATEGORIES, CATALOG PRODUCTS & COMMAND MAPPINGS
# ═══════════════════════════════════════════════════════════

@router.get("/api/categories")
async def api_list_categories(admin: Dict[str, Any] = Depends(require_admin_api)):
    from services.catalog_manager import list_categories
    return JSONResponse({"categories": list_categories()})


@router.post("/api/categories")
async def api_save_category(request: Request, admin: Dict[str, Any] = Depends(require_admin_api)):
    from services.catalog_manager import save_category
    body = await request.json()
    res = save_category(
        category_id=body.get("id"),
        name=str(body.get("name", "")).strip(),
        description=str(body.get("description", "")).strip(),
        icon=str(body.get("icon", "")).strip(),
        heading=str(body.get("heading", "")).strip(),
        display_order=int(body.get("display_order", 0) or 0),
        is_active=bool(body.get("is_active", True)),
        operator=str(admin.get("u", "admin")),
    )
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res.get("error", "Failed saving category"))
    return JSONResponse({"success": True, **res})


@router.delete("/api/categories/{category_id}")
async def api_delete_category(
    category_id: int,
    delete_products: bool = False,
    admin: Dict[str, Any] = Depends(require_admin_api),
):
    from services.catalog_manager import delete_category
    res = delete_category(category_id, delete_products=delete_products, operator=str(admin.get("u", "admin")))
    if not res.get("ok"):
        raise HTTPException(status_code=404, detail=res.get("error", "Category not found"))
    return JSONResponse({"success": True, **res})


@router.get("/api/catalog-products")
async def api_list_catalog_products(admin: Dict[str, Any] = Depends(require_admin_api)):
    from services.catalog_manager import list_catalog_products, list_categories
    return JSONResponse({"products": list_catalog_products(), "categories": list_categories()})


@router.post("/api/catalog-products")
async def api_upsert_catalog_product(request: Request, admin: Dict[str, Any] = Depends(require_admin_api)):
    from services.catalog_manager import upsert_catalog_product
    body = await request.json()
    res = upsert_catalog_product(body, operator=str(admin.get("u", "admin")))
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res.get("error", "Failed saving product"))
    return JSONResponse({"success": True, **res})


@router.get("/api/catalog-products/preview-rate")
async def api_preview_dynamic_rate(special: bool = False, admin: Dict[str, Any] = Depends(require_admin_api)):
    from services.catalog_manager import build_dynamic_rate_message
    return JSONResponse({"preview": build_dynamic_rate_message(is_special_user=special)})


@router.get("/api/stock/unipin-summary")
async def api_unipin_voucher_summary(
    q: str = "",
    status: str = "all",
    admin: Dict[str, Any] = Depends(require_admin_api),
):
    from services.catalog_manager import get_unipin_voucher_summary
    return JSONResponse({"items": get_unipin_voucher_summary(search=q, status=status)})


# ═══════════════════════════════════════════════════════════
#         READY-TO-USE CUSTOMER REPLY TEMPLATES
# ═══════════════════════════════════════════════════════════

@router.get("/api/reply-templates")
async def api_list_reply_templates(
    audience: str = "all",
    category: str = "all",
    admin: Dict[str, Any] = Depends(require_admin_api),
):
    from services.catalog_manager import REPLY_TEMPLATE_CATEGORIES, list_reply_templates
    return JSONResponse({
        "items": list_reply_templates(audience=audience, category=category),
        "categories": REPLY_TEMPLATE_CATEGORIES,
    })


@router.post("/api/reply-templates/{template_id}/duplicate")
async def api_duplicate_reply_template(template_id: int, admin: Dict[str, Any] = Depends(require_admin_api)):
    from services.catalog_manager import duplicate_reply_template
    res = duplicate_reply_template(template_id, operator=str(admin.get("u", "admin")))
    if not res.get("ok"):
        raise HTTPException(status_code=404, detail=res.get("error", "Reply template not found"))
    return JSONResponse({"success": True, **res})


@router.post("/api/reply-templates/preview")
async def api_preview_reply_template(request: Request, admin: Dict[str, Any] = Depends(require_admin_api)):
    from services.catalog_manager import render_reply_for_customer
    body = await request.json()
    content = str(body.get("content", ""))
    user_id = str(body.get("user_id", "")).strip()
    user_doc = get_user(user_id) if user_id else None
    return JSONResponse({"rendered": render_reply_for_customer(content, user_doc)})


@router.post("/api/reply-templates")
async def api_save_reply_template(request: Request, admin: Dict[str, Any] = Depends(require_admin_api)):
    from services.catalog_manager import save_reply_template
    body = await request.json()
    res = save_reply_template(
        template_id=body.get("id"),
        title=str(body.get("title", "")).strip(),
        audience=str(body.get("audience", "normal")).strip(),
        category=str(body.get("category", "general")).strip(),
        content=str(body.get("content", "")).strip(),
        is_enabled=bool(body.get("is_enabled", True)),
        operator=str(admin.get("u", "admin")),
    )
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res.get("error", "Failed saving reply template"))
    return JSONResponse({"success": True, **res})


@router.delete("/api/reply-templates/{template_id}")
async def api_delete_reply_template(template_id: int, admin: Dict[str, Any] = Depends(require_admin_api)):
    from services.catalog_manager import delete_reply_template
    res = delete_reply_template(template_id, operator=str(admin.get("u", "admin")))
    if not res.get("ok"):
        raise HTTPException(status_code=404, detail=res.get("error", "Reply template not found"))
    return JSONResponse({"success": True, **res})


@router.post("/api/reply-templates/send")
async def api_send_reply_template(request: Request, admin: Dict[str, Any] = Depends(require_admin_api)):
    from services.manual_tx import send_telegram_notification
    body = await request.json()
    user_id = str(body.get("user_id", "")).strip()
    message = str(body.get("message", "")).strip()
    if not user_id or not message:
        raise HTTPException(status_code=400, detail="user_id and message are required")
    sent, err = await send_telegram_notification(user_id, message)
    if not sent:
        raise HTTPException(status_code=503, detail=err or "Failed sending Telegram message")
    record_activity(str(admin.get("u", "admin")), "reply_template_sent", user_id, message[:60])
    return JSONResponse({"success": True, "sent": True})
