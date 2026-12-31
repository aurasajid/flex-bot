"""
═══════════════════════════════════════════════════════════
                    API KEY SYSTEM
      Admin-managed API keys for programmatic orders
═══════════════════════════════════════════════════════════
"""

import asyncio
import logging
import os
import secrets
from datetime import datetime, timezone
from typing import Optional

import database as db
from telethon import events

from config.settings import get_settings
logger = logging.getLogger(f"{get_settings().bot_name}.apikey")

# ── Helpers ────────────────────────────────────────────────────────────────

def _admin_ids() -> list[int]:
    raw = os.getenv("ADMIN_IDS", "").strip()
    try:
        return [int(x.strip()) for x in raw.split(",") if x.strip()]
    except ValueError:
        return []

def _is_admin(uid: int) -> bool:
    return uid in _admin_ids()

def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()

def _fmt_key(key: str) -> str:
    """Show first 8 and last 4 chars only."""
    if len(key) <= 16:
        return key[:4] + "****"
    return key[:8] + "..." + key[-4:]

# ── Key Manager ────────────────────────────────────────────────────────────

async def _generate_api_key(user_id: str, created_by: str) -> str:
    """Generate a secure API key and save to DB."""
    # Format: fl_ + 48 hex chars = 50 char key
    key = "fl_" + secrets.token_hex(24)

    await db.kv_set(f"apikey_{key}", {
        "user_id": str(user_id),
        "created_by": str(created_by),
        "created_at": _now_iso(),
        "last_used": None,
        "total_requests": 0,
        "is_active": True,
    })

    # Also save reverse lookup
    await db.kv_set(f"apikey_user_{user_id}", key)

    return key

async def _get_key_data(key: str) -> Optional[dict]:
    """Get API key metadata."""
    return await db.kv_get(f"apikey_{key}")

async def _get_user_api_key(user_id: str) -> Optional[str]:
    """Get active API key for a user."""
    key = await db.kv_get(f"apikey_user_{user_id}")
    if not key:
        return None
    data = await _get_key_data(key)
    if data and data.get("is_active"):
        return key
    return None

async def _revoke_key(key: str) -> bool:
    """Revoke an API key."""
    data = await _get_key_data(key)
    if not data:
        return False
    data["is_active"] = False
    data["revoked_at"] = _now_iso()
    await db.kv_set(f"apikey_{key}", data)

    # Remove reverse lookup
    user_id = data.get("user_id")
    if user_id:
        await db.kv_delete(f"apikey_user_{user_id}")
    return True

async def _increment_usage(key: str):
    """Increment request counter and update last_used."""
    data = await _get_key_data(key)
    if data:
        data["total_requests"] = data.get("total_requests", 0) + 1
        data["last_used"] = _now_iso()
        await db.kv_set(f"apikey_{key}", data)

# ═══════════════════════════════════════════════════════════
#  ADMIN COMMANDS
# ═══════════════════════════════════════════════════════════

def register(client, prefix: str) -> None:
    admins = _admin_ids()

    # ── Create API Key ─────────────────────────────────────────────────────
    @client.on(events.NewMessage(pattern=rf"^{prefix}createapikey\s+(.+)$"))
    async def create_key_handler(event):
        """Create API key for a user.
        Usage: .createapikey <user_id> [regenerate]
        """
        if not _is_admin(event.sender_id):
            return

        args = event.pattern_match.group(1).strip().split()
        if not args:
            await event.reply(
                "✗ **Usage:** `createapikey <user_id> [regenerate]`\n"
                "Example: `.createapikey 12345678`"
            )
            return

        target_uid = args[0].strip()
        regenerate = len(args) > 1 and args[1].lower() in ("regen", "regenerate", "new")

        # Check if user exists
        user_doc = await db.get_user(target_uid)
        if not user_doc:
            await event.reply(f"✗ User `{target_uid}` not found in database.")
            return

        # Check existing key
        existing = await _get_user_api_key(target_uid)
        if existing and not regenerate:
            await event.reply(
                f"⚠️ User `{target_uid}` already has an active API key.\n"
                f"Key: `{_fmt_key(existing)}`\n"
                f"Use `createapikey {target_uid} regenerate` to replace it."
            )
            return

        # Revoke old key if regenerating
        if existing and regenerate:
            await _revoke_key(existing)

        # Generate new key
        new_key = await _generate_api_key(target_uid, str(event.sender_id))
        user_name = user_doc.get("name", target_uid)

        await event.reply(
            f"✅ **API Key Created**\n"
            f"━━━━━━━━━━━━━━━━━━━\n"
            f"👤 User: `{user_name}` (`{target_uid}`)\n"
            f"🔑 Key: `{new_key}`\n"
            f"━━━━━━━━━━━━━━━━━━━\n"
            f"⚠️ **Share this key securely!** It will not be shown again."
        )

        # Log to admin channel if configured
        log_chat = os.getenv("ADMIN_LOG_CHAT", "")
        if log_chat:
            try:
                await client.send_message(
                    int(log_chat),
                    f"🔐 API Key created by admin `{event.sender_id}` for user `{target_uid}`"
                )
            except Exception:
                pass

    # ── Revoke API Key ─────────────────────────────────────────────────────
    @client.on(events.NewMessage(pattern=rf"^{prefix}revokeapikey\s+(.+)$"))
    async def revoke_key_handler(event):
        """Revoke a user's API key.
        Usage: .revokeapikey <user_id>
        """
        if not _is_admin(event.sender_id):
            return

        target_uid = event.pattern_match.group(1).strip()
        existing = await _get_user_api_key(target_uid)

        if not existing:
            await event.reply(f"✗ User `{target_uid}` has no active API key.")
            return

        await _revoke_key(existing)
        await event.reply(
            f"✅ **API Key Revoked**\n"
            f"User: `{target_uid}`\n"
            f"Key: `{_fmt_key(existing)}` is now inactive."
        )

    # ── View User's API Key (admin only) ───────────────────────────────────
    @client.on(events.NewMessage(pattern=rf"^{prefix}viewapikey\s+(.+)$"))
    async def view_key_handler(event):
        """View a user's API key (admin only).
        Usage: .viewapikey <user_id>
        """
        if not _is_admin(event.sender_id):
            return

        target_uid = event.pattern_match.group(1).strip()
        key = await _get_user_api_key(target_uid)

        if not key:
            await event.reply(f"✗ User `{target_uid}` has no active API key.")
            return

        data = await _get_key_data(key)
        created = data.get("created_at", "?")[:19] if data else "?"
        last_used = data.get("last_used")
        last_used = last_used[:19] if last_used else "Never"
        total_req = data.get("total_requests", 0) if data else 0

        await event.reply(
            f"🔑 **API Key for `{target_uid}`**\n"
            f"━━━━━━━━━━━━━━━━━━━\n"
            f"Key: `{key}`\n"
            f"Created: `{created}`\n"
            f"Last Used: `{last_used}`\n"
            f"Total Requests: `{total_req}`"
        )

    # ── List All API Keys ──────────────────────────────────────────────────
    @client.on(events.NewMessage(pattern=rf"^{prefix}apikeys$"))
    async def list_keys_handler(event):
        """List all active API keys."""
        if not _is_admin(event.sender_id):
            return

        # Scan all kv_store entries for apikey_ prefix
        # Note: This is a simple scan, for large scale use a proper collection
        all_keys = await db.kv_scan("apikey_")
        active_keys = []

        for key_name, data in all_keys.items():
            if not key_name.startswith("apikey_") or key_name.startswith("apikey_user_"):
                continue
            if isinstance(data, dict) and data.get("is_active"):
                active_keys.append({
                    "key": key_name.replace("apikey_", ""),
                    "user_id": data.get("user_id", "?"),
                    "created": data.get("created_at", "?")[:10],
                    "requests": data.get("total_requests", 0),
                })

        if not active_keys:
            await event.reply("📭 No active API keys found.")
            return

        lines = ["🔑 **Active API Keys**\n━━━━━━━━━━━━━━━━━━━"]
        for k in active_keys[:20]:  # Limit to 20
            lines.append(
                f"• `{k['user_id']}` — `{_fmt_key(k['key'])}` "
                f"(req: {k['requests']}, {k['created']})"
            )

        if len(active_keys) > 20:
            lines.append(f"\n... and {len(active_keys) - 20} more")

        await event.reply("\n".join(lines))

    # ── User: View My Key ──────────────────────────────────────────────────
    @client.on(events.NewMessage(pattern=rf"^{prefix}mykey$"))
    async def mykey_handler(event):
        """User views their own API key."""
        uid = str(event.sender_id)
        key = await _get_user_api_key(uid)

        if not key:
            await event.reply(
                "✗ You don't have an API key yet.\n"
                "Contact admin to get one."
            )
            return

        data = await _get_key_data(key)
        created = data.get("created_at", "?")[:19] if data else "?"
        last_used = data.get("last_used")
        last_used = last_used[:19] if last_used else "Never"
        total_req = data.get("total_requests", 0) if data else 0

        await event.reply(
            f"🔑 **Your API Key**\n"
            f"━━━━━━━━━━━━━━━━━━━\n"
            f"`{key}`\n"
            f"━━━━━━━━━━━━━━━━━━━\n"
            f"Created: `{created}`\n"
            f"Last Used: `{last_used}`\n"
            f"Total Requests: `{total_req}`\n"
            f"━━━━━━━━━━━━━━━━━━━\n"
            f"📖 **API Docs:** `POST /api/order` with header `X-API-Key: {key}`"
        )

    print(f"[apikey.py] ✅ API key commands registered  prefix='{prefix}'")
