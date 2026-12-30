"""
Telegram Command Discovery, Permission Enforcement & Custom Response Manager.

Automatically discovers commands from commands/, stores per-command metadata,
enforces response permission modes (admin_only / customers_only / everyone / disabled)
independently of administrative authorization, and supports custom responses with
dynamic Telegram placeholders.
"""

from __future__ import annotations

import logging
import os
import re
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional

from telethon import events

from config.settings import get_settings
from database.sqlite_db import _get_current_timestamp, execute_query, get_user, is_regular_user, record_activity
from services.templates import format_bd_time

logger = logging.getLogger("UCBot.cmd_mgr")

# Built-in catalog describing command metadata & inherent admin authorization
COMMAND_CATALOG: Dict[str, Dict[str, Any]] = {
    "signup": {"module": "adduser", "description": "Register replied user in current group", "perm": "admin"},
    "signout": {"module": "removeuser", "description": "Remove replied user from database", "perm": "admin"},
    "addbalance": {"module": "addbalance", "description": "Add or deduct user balance", "perm": "admin"},
    "baki": {"module": "baki", "description": "Add or reduce user due balance", "perm": "admin"},
    "bakilimit": {"module": "bakilimit", "description": "Set user due credit limit", "perm": "admin"},
    "bakiclear": {"module": "bakiclear", "description": "Clear user's outstanding due balance", "perm": "admin"},
    "resetbaki": {"module": "resetbaki", "description": "Pay off own due using available balance", "perm": "user"},
    "balance": {"module": "balance", "description": "View balance or user balance (admin)", "perm": "user"},
    "due": {"module": "due", "description": "View due balance or user due (admin)", "perm": "user"},
    "profile": {"module": "profile", "description": "View profile details", "perm": "user"},
    "groupchange": {"module": "groupchange", "description": "Move user to a new group", "perm": "admin"},
    "setgroup": {"module": "setgroup", "description": "Authorize current group", "perm": "admin"},
    "dismissgroup": {"module": "setgroup", "description": "Remove current group authorization", "perm": "admin"},
    "listgroups": {"module": "setgroup", "description": "List authorized groups", "perm": "admin"},
    "setspecialuser": {"module": "specialuser", "description": "Promote user to Special status", "perm": "admin"},
    "removespecialuser": {"module": "removespecialuser", "description": "Revert Special user to Regular", "perm": "admin"},
    "specialusers": {"module": "specialcustomers", "description": "List all Special users", "perm": "admin"},
    "advanceuser": {"module": "advanceusers", "description": "List users with positive balance", "perm": "admin"},
    "customers": {"module": "customers", "description": "List all registered customers", "perm": "admin"},
    "bakicustomers": {"module": "duecustomers", "description": "List customers with outstanding due", "perm": "admin"},
    "totaldue": {"module": "totaldue", "description": "Show total outstanding due across users", "perm": "admin"},
    "addproduct": {"module": "addproduct", "description": "Create a new product", "perm": "admin"},
    "deleteproduct": {"module": "deleteproducts", "description": "Delete a product", "perm": "admin"},
    "loadallproduct": {"module": "rateandproduct", "description": "Bulk-load default products", "perm": "admin"},
    "rate": {"module": "rateandproduct", "description": "View product price list", "perm": "user"},
    "refreshrate": {"module": "rateandproduct", "description": "Refresh rate list", "perm": "admin"},
    "setrate": {"module": "ratemanage", "description": "Set global BDT rate", "perm": "admin"},
    "setusdrate": {"module": "ratemanage", "description": "Set global USDT rate", "perm": "admin"},
    "setspecialrate": {"module": "ratemanage", "description": "Set custom BDT rate for user", "perm": "admin"},
    "setspecialusdrate": {"module": "ratemanage", "description": "Set custom USDT rate for user", "perm": "admin"},
    "removespecialrate": {"module": "ratemanage", "description": "Remove custom BDT rate", "perm": "admin"},
    "removespecialusdrate": {"module": "ratemanage", "description": "Remove custom USDT rate", "perm": "admin"},
    "removeallspecialrate": {"module": "ratemanage", "description": "Clear all custom rates for user", "perm": "admin"},
    "specialrate": {"module": "specialratecheck", "description": "View personalized rate list", "perm": "user"},
    "diamond": {"module": "diamond", "description": "View diamond price list", "perm": "user"},
    "diamondspecial": {"module": "diamond", "description": "View user special diamond rates", "perm": "admin"},
    "stock": {"module": "stock", "description": "View inventory stock summary", "perm": "admin"},
    "autoload": {"module": "autoload", "description": "Auto-detect and load Unipin vouchers", "perm": "admin"},
    "shelload": {"module": "shellload", "description": "Load 16-digit shell codes", "perm": "admin"},
    "deletestock": {"module": "deletestock", "description": "Delete stock codes for a product", "perm": "admin"},
    "duplicatecheck": {"module": "duplicatecheck", "description": "Check and remove duplicate Unipin codes", "perm": "admin"},
    "shellduplicate": {"module": "shellduplicate", "description": "Check and remove duplicate Shell codes", "perm": "admin"},
    "uc": {"module": "uc", "description": "Purchase UC voucher codes", "perm": "user"},
    "ucbaki": {"module": "uc", "description": "Purchase UC voucher codes on due", "perm": "user"},
    "tp": {"module": "uc", "description": "Auto top-up to Free Fire UID", "perm": "user"},
    "tpbaki": {"module": "uc", "description": "Auto top-up on due", "perm": "user"},
    "shell": {"module": "shell", "description": "Purchase Garena Shell codes", "perm": "user"},
    "shellbaki": {"module": "shell", "description": "Purchase Garena Shell codes on due", "perm": "user"},
    "pay": {"module": "pay", "description": "Create payment invoice & show payment numbers", "perm": "user"},
    "verify": {"module": "verify", "description": "Verify SMS transaction and add balance", "perm": "user"},
    "adminverify": {"module": "adminverify", "description": "Check ZiniPay invoice status", "perm": "admin"},
    "number": {"module": "numbers", "description": "Show payment gateway numbers", "perm": "admin"},
    "bank": {"module": "bank", "description": "Show bank account details", "perm": "everyone"},
    "binance": {"module": "binance", "description": "Show Binance Pay ID", "perm": "everyone"},
    "cid": {"module": "cid", "description": "Lookup Free Fire player name/profile by UID", "perm": "everyone"},
    "ps": {"module": "ps", "description": "Fetch Free Fire player BR/CS statistics", "perm": "everyone"},
    "sk": {"module": "ask", "description": "Ask AI customer assistant", "perm": "everyone"},
    "alive": {"module": "alive", "description": "Show bot online status and uptime", "perm": "everyone"},
    "ping": {"module": "ping", "description": "Measure bot response latency", "perm": "everyone"},
    "help": {"module": "help", "description": "Show user command guide", "perm": "everyone"},
    "helpadmin": {"module": "helpadmin", "description": "Show admin command guide", "perm": "admin"},
    "list": {"module": "list", "description": "Show UC to Diamond conversion table", "perm": "everyone"},
    "uctodiamond": {"module": "rateandproduct", "description": "Show copyable UC to Diamond conversion table", "perm": "everyone"},
    "info": {"module": "userinfo", "description": "Inspect replied Telegram user/chat details", "perm": "admin"},
    "myinfo": {"module": "userinfo", "description": "View own Telegram ID details", "perm": "everyone"},
    "notify": {"module": "notify", "description": "Broadcast message to due customers", "perm": "admin"},
    "notifyall": {"module": "notify", "description": "Broadcast message to all customers", "perm": "admin"},
    "forward": {"module": "forward", "description": "Forward message to all customers", "perm": "admin"},
    "forwardbaki": {"module": "forward", "description": "Forward message to due customers", "perm": "admin"},
    "snapshot": {"module": "snapshot", "description": "Export user & rate snapshot file", "perm": "admin"},
    "stocksnapshot": {"module": "snapshot", "description": "Export stock snapshot file", "perm": "admin"},
    "createapikey": {"module": "apikey", "description": "Create REST API key for user", "perm": "admin"},
    "revokeapikey": {"module": "apikey", "description": "Revoke user's REST API key", "perm": "admin"},
    "viewapikey": {"module": "apikey", "description": "Inspect user's REST API key", "perm": "admin"},
    "apikeys": {"module": "apikey", "description": "List active REST API keys", "perm": "admin"},
    "mykey": {"module": "apikey", "description": "View own REST API key", "perm": "user"},
    "cookiepool": {"module": "redeem", "description": "Show DataDome cookie pool status", "perm": "admin"},
    "cookiestart": {"module": "redeem", "description": "Start DataDome cookie generator", "perm": "admin"},
    "cookiestop": {"module": "redeem", "description": "Stop DataDome cookie generator", "perm": "admin"},
    "cookielimit": {"module": "redeem", "description": "Configure cookie pool min/max", "perm": "admin"},
    "cookieclear": {"module": "redeem", "description": "Clear DataDome cookie pool", "perm": "admin"},
    "testcookie": {"module": "redeem", "description": "Test DataDome cookie generation", "perm": "admin"},
    "cookiehelp": {"module": "redeem", "description": "Show voucher redemption help", "perm": "user"},
    "emojiinfo": {"module": "emojiinfo", "description": "Inspect custom emoji IDs", "perm": "admin"},
    "migrateusers": {"module": "datatransfer", "description": "Migrate users to target MongoDB", "perm": "admin"},
}


def seed_default_commands() -> None:
    """Register all discovered commands into command_configs table if missing."""
    ts = _get_current_timestamp()
    for cmd, meta in COMMAND_CATALOG.items():
        existing = execute_query(
            "SELECT command_name FROM command_configs WHERE command_name = ?",
            (cmd,),
            fetch_one=True,
        )
        if not existing:
            default_mode = "admin_only" if meta["perm"] == "admin" else ("customers_only" if meta["perm"] == "user" else "everyone")
            execute_query(
                """
                INSERT INTO command_configs
                (command_name, module_name, description, enabled, required_permission,
                 response_mode, visibility, use_custom_response, custom_response, default_response, updated_at)
                VALUES (?, ?, ?, 1, ?, ?, 'public', 0, '', '', ?)
                """,
                (cmd, meta["module"], meta["description"], meta["perm"], default_mode, ts),
            )


def get_all_commands() -> List[Dict[str, Any]]:
    seed_default_commands()
    rows = execute_query(
        "SELECT * FROM command_configs ORDER BY command_name ASC",
        (),
        fetch_all=True,
    )
    for r in rows:
        r["enabled"] = bool(r.get("enabled", 1))
        r["use_custom_response"] = bool(r.get("use_custom_response", 0))
        if r.get("required_permission") == "user":
            r["required_permission"] = "customer"
    return rows


def get_command_config(command_name: str) -> Optional[Dict[str, Any]]:
    seed_default_commands()
    row = execute_query(
        "SELECT * FROM command_configs WHERE command_name = ?",
        (command_name,),
        fetch_one=True,
    )
    if not row:
        return None
    row["enabled"] = bool(row.get("enabled", 1))
    row["use_custom_response"] = bool(row.get("use_custom_response", 0))
    if row.get("required_permission") == "user":
        row["required_permission"] = "customer"
    return row


def update_command_config(
    command_name: str,
    *,
    enabled: Optional[bool] = None,
    required_permission: Optional[str] = None,
    response_mode: Optional[str] = None,
    visibility: Optional[str] = None,
    use_custom_response: Optional[bool] = None,
    custom_response: Optional[str] = None,
    description: Optional[str] = None,
    operator: str = "admin",
) -> Dict[str, Any]:
    seed_default_commands()
    cfg = get_command_config(command_name)
    if not cfg:
        raise ValueError(f"Unknown command: {command_name}")

    valid_perms = {"admin", "customer", "everyone"}
    norm_perm: Optional[str] = None
    if required_permission is not None:
        raw_perm = str(required_permission).strip().lower()
        if raw_perm == "user":
            raw_perm = "customer"
        if raw_perm not in valid_perms:
            raise ValueError(f"Invalid required_permission: {required_permission}")
        norm_perm = raw_perm

    valid_modes = {"admin_only", "customers_only", "everyone", "disabled"}
    if response_mode is not None and response_mode not in valid_modes:
        raise ValueError(f"Invalid response_mode: {response_mode}")

    # Keep response_mode synced to required_permission
    if norm_perm is not None and response_mode is None:
        response_mode = (
            "admin_only"
            if norm_perm == "admin"
            else ("customers_only" if norm_perm == "customer" else "everyone")
        )

    parts: List[str] = []
    params: List[Any] = []
    if enabled is not None:
        parts.append("enabled = ?")
        params.append(1 if enabled else 0)
    if norm_perm is not None:
        parts.append("required_permission = ?")
        params.append(norm_perm)
    if response_mode is not None:
        parts.append("response_mode = ?")
        params.append(response_mode)
    if visibility is not None:
        parts.append("visibility = ?")
        params.append(visibility)
    if use_custom_response is not None:
        parts.append("use_custom_response = ?")
        params.append(1 if use_custom_response else 0)
    if custom_response is not None:
        parts.append("custom_response = ?")
        params.append(custom_response)
    if description is not None:
        parts.append("description = ?")
        params.append(description)

    parts.append("updated_at = ?")
    params.append(_get_current_timestamp())
    params.append(command_name)

    execute_query(
        f"UPDATE command_configs SET {', '.join(parts)} WHERE command_name = ?",
        tuple(params),
    )
    record_activity(
        operator,
        "command_config_update",
        command_name,
        f"permission={norm_perm or cfg['required_permission']}",
    )
    return get_command_config(command_name)  # type: ignore[return-value]


def reset_command_config(command_name: str, *, operator: str = "admin") -> Dict[str, Any]:
    meta = COMMAND_CATALOG.get(command_name)
    if not meta:
        raise ValueError(f"Unknown command: {command_name}")
    default_perm = "customer" if meta["perm"] == "user" else meta["perm"]
    default_mode = "admin_only" if default_perm == "admin" else ("customers_only" if default_perm == "customer" else "everyone")
    return update_command_config(
        command_name,
        enabled=True,
        required_permission=default_perm,
        response_mode=default_mode,
        visibility="public",
        use_custom_response=False,
        custom_response="",
        description=meta["description"],
        operator=operator,
    )


def _extract_command_name(module_name: str, builder: Any) -> Optional[str]:
    """Infer command name from a Telethon NewMessage pattern."""
    pat = getattr(builder, "pattern", None)
    if isinstance(pat, str):
        pattern_str = pat
    elif hasattr(pat, "__self__") and hasattr(pat.__self__, "pattern"):
        pattern_str = str(pat.__self__.pattern)
    else:
        pattern_str = str(getattr(pat, "pattern", "")) if pat else ""
    if not pattern_str:
        # Check for voucher handler in redeem.py
        if module_name == "redeem":
            return "voucher_redeem"
        return None

    # Strip prefix regex e.g. ^\. or ^[Aa]
    cleaned = re.sub(r"^\^(?:\\.|\[[A-Za-z]{2}\])+", "", pattern_str)
    m = re.match(r"([a-zA-Z0-9_]+)", cleaned)
    if m:
        cmd = m.group(1).lower()
        if cmd in COMMAND_CATALOG:
            return cmd
        # Handle prefix aliases like tpbaki / ucbaki / shellbaki
        if cmd in {"tp", "uc", "shell"}:
            return cmd
    if "7,12" in pattern_str and module_name == "cid":
        return "cid"
    return None


class _SafeFmt(dict):
    def __missing__(self, key: str) -> str:
        return "{" + key + "}"


async def render_custom_command_response(template: str, event: Any, command_name: str) -> str:
    """Render a custom command response template with live Telegram & DB context."""
    settings = get_settings()
    sender = None
    try:
        sender = await event.get_sender()
    except Exception:
        pass
    uid = getattr(event, "sender_id", "")
    user_doc = get_user(uid) or {}
    first_name = getattr(sender, "first_name", "") or user_doc.get("name", "User")
    username = getattr(sender, "username", "") or user_doc.get("username", "")
    username_disp = f"@{username}" if username and not str(username).startswith("@") else (username or "N/A")

    ctx = {
        "username": username_disp,
        "user_id": str(uid),
        "first_name": str(first_name),
        "balance": f"{float(user_doc.get('balance', 0.0)):.2f}",
        "due_balance": f"{float(user_doc.get('due_balance', 0.0)):.2f}",
        "due_limit": f"{float(user_doc.get('due_limit', 0.0)):.2f}",
        "price": "0.00",
        "uid": "",
        "player_name": "",
        "package": "",
        "time": format_bd_time(),
        "command": command_name,
        "bot_name": settings.bot_name,
        "developer_credit": settings.developer_credit,
    }
    return template.format_map(_SafeFmt(ctx))[:4096]


class ManagedTelegramClient:
    """
    Transparent wrapper around Telethon's TelegramClient passed to module.register().
    Enforces command enable/disable, response permission modes, independent admin
    authorization, and custom command responses dynamically from SQLite.
    """

    def __init__(self, real_client: Any) -> None:
        self._client = real_client
        self._current_module = ""

    def set_module(self, module_name: str) -> None:
        self._current_module = module_name

    def __getattr__(self, item: str) -> Any:
        return getattr(self._client, item)

    def on(self, builder: Any) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
        module_name = self._current_module
        inferred_cmd = _extract_command_name(module_name, builder)

        def decorator(func: Callable[..., Any]) -> Callable[..., Any]:
            async def wrapped(event: Any) -> Any:
                # Only wrap NewMessage handlers that map to a catalogued command
                if inferred_cmd and isinstance(builder, events.NewMessage):
                    cfg = get_command_config(inferred_cmd)
                    if cfg:
                        if not cfg["enabled"]:
                            return None

                        sender_id = getattr(event, "sender_id", None)
                        admin_ids = set(get_settings().admin_ids)
                        is_admin = sender_id in admin_ids

                        perm = cfg.get("required_permission", "everyone")
                        if perm == "user":
                            perm = "customer"

                        # Listen & respond strictly based on required_permission:
                        # - admin: admin only
                        # - customer: admin + registered customers
                        # - everyone: admin + customers + anyone
                        if perm == "admin" and not is_admin:
                            return None
                        if perm == "customer" and not is_admin:
                            chat_id = getattr(event, "chat_id", None)
                            is_cust = (
                                bool(sender_id and (get_user(sender_id) or is_regular_user(sender_id)))
                                or bool(chat_id and is_regular_user(chat_id))
                            )
                            if not is_cust:
                                return None

                        if cfg["use_custom_response"] and cfg["custom_response"].strip():
                            rendered = await render_custom_command_response(
                                cfg["custom_response"], event, inferred_cmd
                            )
                            # Send custom response directly for informational/non-transactional commands
                            if inferred_cmd not in {
                                "cid", "ps", "sk", "tp", "uc", "shell",
                                "voucher_redeem", "pay", "verify", "adminverify",
                            }:
                                await event.respond(rendered)
                                return None

                return await func(event)

            self._client.add_event_handler(wrapped, builder)
            return func

        return decorator
