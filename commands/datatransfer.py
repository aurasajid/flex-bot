"""
commands/migrate_to_mongo.py
═══════════════════════════════════════════════════════════
  Migrate users from Firestore → Target MongoDB
  ─────────────────────────────
  Add this to OLD bot's commands/ folder.

  Add to old bot's .env:
    TARGET_MONGO_URI     = mongodb://your-uri
    TARGET_MONGO_DB_NAME = new_bot_db_name

  Usage:
    (prefix)migrateusers   — migrate all users to MongoDB
═══════════════════════════════════════════════════════════
"""

import os
import time
import logging
from datetime import datetime, timezone
from typing import Optional

from telethon import events
from firestoredb import get_all_users, get_user

logger = logging.getLogger(__name__)


def _admin_ids() -> list[int]:
    raw = os.getenv("ADMIN_IDS", "").strip()
    try:
        return [int(x.strip()) for x in raw.split(",") if x.strip()]
    except ValueError:
        return []


def _f(val, default: float = 0.0) -> float:
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _map_user(raw: dict) -> Optional[dict]:
    uid = str(raw.get("user_id", "")).strip()
    if not uid:
        return None
    return {
        "user_id":          uid,
        "name":             str(raw.get("name") or raw.get("username") or "Unknown"),
        "group_id":         str(raw.get("group_id", "") or ""),
        "balance":          _f(raw.get("balance", 0)),
        "due_balance":      _f(raw.get("due_balance", 0)),
        "due_limit":        _f(raw.get("due_limit", 0)),
        "usdt_balance":     _f(raw.get("usdt_balance", 0)),
        "usdt_due_balance": _f(raw.get("usdt_due_balance", 0)),
        "usdt_due_limit":   _f(raw.get("usdt_due_limit", 0)),
        "status":           str(raw.get("status", "Regular")),
        "usdt_status":      "inactive",
        "created_at":       _now_iso(),
        "updated_at":       _now_iso(),
    }


def register(client, prefix: str) -> None:
    admins = _admin_ids()

    @client.on(events.NewMessage(pattern=rf"^{prefix}migrateusers$"))
    async def migrate_handler(event):
        if event.sender_id not in admins:
            return

        target_uri = os.getenv("TARGET_MONGO_URI", "").strip()
        target_db  = os.getenv("TARGET_MONGO_DB_NAME", "").strip()

        if not target_uri or not target_db:
            await event.respond(
                "✗ Mɪssɪɴɢ .ᴇɴᴠ ᴠᴀʟᴜᴇs\n\n"
                "TARGET_MONGO_URI\nTARGET_MONGO_DB_NAME"
            )
            return

        proc = await event.respond("⏳ Cᴏɴɴᴇᴄᴛɪɴɢ ᴛᴏ MᴏɴɢᴏDB...")

        # ── Connect to target MongoDB ─────────────────────────────────────
        try:
            from motor.motor_asyncio import AsyncIOMotorClient
            mongo_client = AsyncIOMotorClient(target_uri, serverSelectionTimeoutMS=10000)
            await mongo_client.admin.command("ping")
            col = mongo_client[target_db]["users"]
            await col.create_index("user_id", unique=True)
        except Exception as e:
            await proc.edit(f"✗ MᴏɴɢᴏDB Cᴏɴɴᴇᴄᴛɪᴏɴ Fᴀɪʟᴇᴅ\n{e}")
            return

        # ── Fetch all users from Firestore ────────────────────────────────
        await proc.edit("⏳ Fᴇᴛᴄʜɪɴɢ ᴜsᴇʀs ꜰʀᴏᴍ Fɪʀᴇsᴛᴏʀᴇ...")
        try:
            all_users = get_all_users()
        except Exception as e:
            await proc.edit(f"✗ Fɪʀᴇsᴛᴏʀᴇ Eʀʀᴏʀ\n{e}")
            return

        total = len(all_users)
        if total == 0:
            await proc.edit("✗ Nᴏ ᴜsᴇʀs ꜰᴏᴜɴᴅ ɪɴ Fɪʀᴇsᴛᴏʀᴇ")
            return

        await proc.edit(f"⏳ Mɪɢʀᴀᴛɪɴɢ {total} ᴜsᴇʀs...")

        # ── Migrate loop ──────────────────────────────────────────────────
        created = skipped = failed = 0
        last_edit = 0.0

        for i, basic in enumerate(all_users, 1):
            try:
                uid  = basic.get("user_id")
                full = get_user(uid) if uid else None
                raw  = full if full else basic

                doc = _map_user(raw)
                if not doc:
                    failed += 1
                    continue

                try:
                    await col.insert_one(doc)
                    created += 1
                except Exception:
                    # DuplicateKeyError = already exists
                    skipped += 1

            except Exception as e:
                logger.warning(f"[migrateusers] {basic.get('user_id')}: {e}")
                failed += 1

            now = time.time()
            if i % 20 == 0 and now - last_edit >= 2:
                await proc.edit(
                    f"⏳ {i}/{total} ᴜsᴇʀs...\n"
                    f"✅ Cʀᴇᴀᴛᴇᴅ: {created}  "
                    f"⏭ Sᴋɪᴘᴘᴇᴅ: {skipped}  "
                    f"❌ Fᴀɪʟᴇᴅ: {failed}"
                )
                last_edit = now

        mongo_client.close()

        await proc.edit(
            f"✓ Mɪɢʀᴀᴛɪᴏɴ Cᴏᴍᴘʟᴇᴛᴇ\n"
            f"━━━━━━━━━━━━━━━━━━━\n"
            f"▢ Tᴏᴛᴀʟ   : {total}\n"
            f"▢ Cʀᴇᴀᴛᴇᴅ : {created}\n"
            f"▢ Sᴋɪᴘᴘᴇᴅ : {skipped}  (ᴀʟʀᴇᴀᴅʏ ᴇxɪsᴛs)\n"
            f"▢ Fᴀɪʟᴇᴅ  : {failed}\n"
            f"━━━━━━━━━━━━━━━━━━━\n"
            f"🔒 USDT sᴛᴀᴛᴜs → ɪɴᴀᴄᴛɪᴠᴇ ꜰᴏʀ ᴀʟʟ\n"
            f"🗄 DB: {target_db}"
        )

    print(f"[migrate_to_mongo.py] ✅ migrateusers registered  prefix='{prefix}'")
