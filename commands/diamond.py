"""
Combined Diamond Module
- {prefix}diamond             → Everyone (must exist in DB): show diamond price list (live, no cache)
                                Special users see their custom prices with ⭐
- {prefix}diamond admin       → Admin (reply to user): show that user's diamond price list
- {prefix}diamondspecial admin → Admin (reply to user): alias of diamond admin
"""

import os
from firestoredb import (
    get_all_products,
    get_all_user_product_prices,
    user_exists,
    get_user,
)


# ──────────────────────────────────────────────
# Shared helpers
# ──────────────────────────────────────────────

def _get_admin_ids():
    """Return list of admin user IDs from env, or None if not configured."""
    raw = os.getenv("ADMIN_IDS", "").strip()
    if not raw:
        return None
    try:
        return [int(x.strip()) for x in raw.split(",") if x.strip()]
    except ValueError:
        return None


def _is_admin(user_id):
    ids = _get_admin_ids()
    return ids is not None and user_id in ids


# Display-name  →  database product_name
DIAMOND_MAPPING = {
    "25":      "25Diamond",
    "50":      "50Diamond",
    "115":     "115Diamond",
    "240":     "240Diamond",
    "Weekly":  "WeeklyDiamond",
    "610":     "610Diamond",
    "Monthly": "MonthlyDiamond",
    "1240":    "1240Diamond",
    "2530":    "2530Diamond",
}

DIAMOND_DB_NAMES = list(DIAMOND_MAPPING.values())


def _build_diamond_message(default_prices: dict, custom_prices: dict = None,
                            bot_name: str = "Bot") -> str:
    """
    Assemble the formatted diamond price-list message.
    Custom prices override defaults and get a ⭐ marker.
    """
    custom_prices = custom_prices or {}
    has_custom    = any(db in custom_prices for db in DIAMOND_DB_NAMES)

    def price_of(display_name: str) -> str:
        db_name = DIAMOND_MAPPING[display_name]
        if db_name in custom_prices:
            val = custom_prices[db_name]
            return f"{val:.0f} BDT⭐" if isinstance(val, (int, float)) else str(val)
        val = default_prices.get(db_name, "N/A")
        return f"{val:.0f} BDT" if isinstance(val, (int, float)) else str(val)

    p = price_of

    msg = f"""```
━━━━━━━━━━━━━━━━━━━━━━━
▢ Dᴀɪᴍᴏɴᴅ Vᴏᴜᴄʜᴇʀ → 𝗗𝗶𝗮𝗺𝗼𝗻𝗱 𝗪𝗼𝗿𝘁𝗵
━━━━━━━━━━━━━━━━━━━━━━━
➜ 25 💎     —  {p('25')}
➜ 50 💎     —  {p('50')}
➜ 115 💎    —  {p('115')}
➜ 240 💎    —  {p('240')}
➜ Weekly 💎 —  {p('Weekly')}
➜ 610 💎    —  {p('610')}
➜ Monthly 💎 — {p('Monthly')}
➜ 1240 💎   —  {p('1240')}
➜ 2530 💎   —  {p('2530')}
━━━━━━━━━━━━━━━━━━━━━━━
▢ Uᴘᴅᴀᴛᴇᴅ Bʏ: {bot_name}
━━━━━━━━━━━━━━━━━━━━━━━
✓ Tᴀᴘ & Hᴏʟᴅ Tᴏ Cᴏᴘʏ!```"""

    if has_custom:
        msg += "\n\n⭐ = Sᴘᴇᴄɪᴀʟ Rᴀᴛᴇ"

    return msg


# ──────────────────────────────────────────────
# register()  — all handlers live here
# ──────────────────────────────────────────────

def register(client, prefix):
    from telethon import events

    # ── shared: fetch live default prices + bot name ──────────────────
    async def _fetch_defaults() -> dict:
        all_products = get_all_products()
        return {
            p["product_name"]: p["price"]
            for p in all_products
            if "product_name" in p and "price" in p
        }

    async def _bot_name() -> str:
        me = await client.get_me()
        return (me.first_name or "Bot") if me else "Bot"

    # ── 1. {prefix}diamond  (regular — sender must exist in DB) ───────
    @client.on(events.NewMessage(pattern=rf"^{prefix}diamond$"))
    async def diamond_handler(event):
        """
        Show diamond price list — always fetches live from DB (no cache).
        Sender must be registered. Special users see ⭐ custom prices.
        """
        try:
            user_id = event.sender_id

            if not user_exists(user_id):
                await event.respond(
                    "✗ Yᴏᴜ Aʀᴇ Nᴏᴛ Rᴇɢɪsᴛᴇʀᴇᴅ Iɴ Tʜᴇ Sʏsᴛᴇᴍ!\n"
                    "Pʟᴇᴀsᴇ Cᴏɴᴛᴀᴄᴛ Aɴ Aᴅᴍɪɴ Tᴏ Aᴅᴅ Yᴏᴜ Tᴏ Tʜᴇ Dᴀᴛᴀʙᴀsᴇ."
                )
                return

            default_prices = await _fetch_defaults()
            custom_prices  = get_all_user_product_prices(user_id) or {}
            bot            = await _bot_name()

            await event.respond(
                _build_diamond_message(default_prices, custom_prices, bot)
            )

        except Exception as e:
            await event.respond(f"✗ Eʀʀᴏʀ Oᴄᴄᴜʀʀᴇᴅ: {e}")
            print(f"✗ Error in diamond command: {e}")

    # ── 2. {prefix}diamond admin  (reply → show target user's rates) ──
    @client.on(events.NewMessage(pattern=rf"^{prefix}diamond\s+admin$"))
    async def diamond_admin_handler(event):
        """Admin: reply to any message → show that user's diamond price list."""
        try:
            if not _is_admin(event.sender_id):
                await event.respond("✗ Tʜɪs Cᴏᴍᴍᴀɴᴅ Is Fᴏʀ Aᴅᴍɪɴs Oɴʟʏ!")
                return

            if not event.is_reply:
                await event.respond(
                    "✗ Pʟᴇᴀsᴇ Rᴇᴘʟʏ Tᴏ A Usᴇʀ's Mᴇssᴀɢᴇ!\n\n"
                    f"**Usᴀɢᴇ:** Rᴇᴘʟʏ Tᴏ A Usᴇʀ ᴀɴᴅ Tʏᴘᴇ `{prefix}diamond admin`"
                )
                return

            replied_msg   = await event.get_reply_message()
            target_id     = replied_msg.sender_id
            target_sender = await replied_msg.get_sender()

            name = getattr(target_sender, "first_name", None) or "Unknown"
            if getattr(target_sender, "last_name", None):
                name += f" {target_sender.last_name}"

            if not user_exists(target_id):
                await event.respond(
                    f"✗ Usᴇʀ **{name}** (`{target_id}`) ɪs Nᴏᴛ Rᴇɢɪsᴛᴇʀᴇᴅ Iɴ Tʜᴇ Dᴀᴛᴀʙᴀsᴇ!"
                )
                return

            default_prices = await _fetch_defaults()
            custom_prices  = get_all_user_product_prices(target_id) or {}
            bot            = await _bot_name()

            user_data   = get_user(target_id) or {}
            user_status = user_data.get("status", "Regular")

            msg = _build_diamond_message(default_prices, custom_prices, bot)
            msg = (
                f"👤 **Usᴇʀ:** {name} (`{target_id}`)\n"
                f"▢ **Sᴛᴀᴛᴜs:** {user_status}\n"
                "━━━━━━━━━━━━━━\n"
            ) + msg

            await event.respond(msg)

        except Exception as e:
            await event.respond(f"✗ Eʀʀᴏʀ Oᴄᴄᴜʀʀᴇᴅ: {e}")
            print(f"✗ Error in diamond admin command: {e}")

    # ── 3. {prefix}diamondspecial admin  (alias of diamond admin) ─────
    @client.on(events.NewMessage(pattern=rf"^{prefix}diamondspecial\s+admin$"))
    async def diamondspecial_admin_handler(event):
        """Admin: reply → show target user's diamond rates. Alias of diamond admin."""
        try:
            if not _is_admin(event.sender_id):
                await event.respond("✗ Tʜɪs Cᴏᴍᴍᴀɴᴅ Is Fᴏʀ Aᴅᴍɪɴs Oɴʟʏ!")
                return

            if not event.is_reply:
                await event.respond(
                    "✗ Pʟᴇᴀsᴇ Rᴇᴘʟʏ Tᴏ A Usᴇʀ's Mᴇssᴀɢᴇ!\n\n"
                    f"**Usᴀɢᴇ:** Rᴇᴘʟʏ Tᴏ A Usᴇʀ ᴀɴᴅ Tʏᴘᴇ `{prefix}diamondspecial admin`"
                )
                return

            replied_msg   = await event.get_reply_message()
            target_id     = replied_msg.sender_id
            target_sender = await replied_msg.get_sender()

            name = getattr(target_sender, "first_name", None) or "Unknown"
            if getattr(target_sender, "last_name", None):
                name += f" {target_sender.last_name}"

            if not user_exists(target_id):
                await event.respond(
                    f"✗ Usᴇʀ **{name}** (`{target_id}`) ɪs Nᴏᴛ Rᴇɢɪsᴛᴇʀᴇᴅ Iɴ Tʜᴇ Dᴀᴛᴀʙᴀsᴇ!"
                )
                return

            default_prices = await _fetch_defaults()
            custom_prices  = get_all_user_product_prices(target_id) or {}
            bot            = await _bot_name()

            user_data    = get_user(target_id) or {}
            user_status  = user_data.get("status", "Regular")
            has_custom   = any(db in custom_prices for db in DIAMOND_DB_NAMES)
            custom_count = sum(1 for db in DIAMOND_DB_NAMES if db in custom_prices)

            msg = _build_diamond_message(default_prices, custom_prices, bot)
            msg = (
                f"⭐ **Sᴘᴇᴄɪᴀʟ Rᴀᴛᴇ Vɪᴇᴡ**\n"
                f"👤 **Usᴇʀ:** {name} (`{target_id}`)\n"
                f"▢ **Sᴛᴀᴛᴜs:** {user_status}\n"
                f"▢ **Cᴜsᴛᴏᴍ Pʀɪᴄᴇs:** {'**' + str(custom_count) + '** ᴘʀᴏᴅᴜᴄᴛs' if has_custom else 'Nᴏɴᴇ (sʜᴏᴡɪɴɢ ᴅᴇꜰᴀᴜʟᴛs)'}\n"
                "━━━━━━━━━━━━━━\n"
            ) + msg

            await event.respond(msg)

        except Exception as e:
            await event.respond(f"✗ Eʀʀᴏʀ Oᴄᴄᴜʀʀᴇᴅ: {e}")
            print(f"✗ Error in diamondspecial admin command: {e}")
