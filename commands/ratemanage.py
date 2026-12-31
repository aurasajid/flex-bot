"""
commands/rates.py
═══════════════════════════════════════════════════════════
  Product rate management — global & per-user (special)
═══════════════════════════════════════════════════════════

ADMIN COMMANDS:
  {p}setrate         <product> <price>  — set global BDT price
  {p}setusdrate      <product> <price>  — set global USDT price
  {p}setspecialrate  <product> <price>  — set custom BDT for replied user
  {p}setspecialusdrate <product> <price>— set custom USDT for replied user
  {p}removespecialrate <product>        — remove one custom BDT price
  {p}removespecialusdrate <product>     — remove one custom USDT price

PRODUCT SHORTCUTS  (case-insensitive):
  UC    : 20 36 80 160 161 405 800 810 1625 2000
  SG    : 50sg 100sg 250sg 320sg 1000sg
  Indo  : 33indo 66indo 165indo 330indo
  MY    : 65my 130my 260my 390my 650my 1300my 2600my
  Misc  : lite evo3 evo7 evo30 lvl6 lvl10 lvl15 lvl20 lvl25 lvl30

  Or use the exact DB name: 20UC, 50Sgshell, Evo3, etc.
═══════════════════════════════════════════════════════════
"""

from services.bot_operations import (
    remove_special_product_price,
    set_global_product_price,
    set_special_product_price,
)
import logging
import os

from telethon import events

import database as db

from config.settings import get_settings
logger = logging.getLogger(f"{get_settings().bot_name}.ratemanage")

# ═══════════════════════════════════════════════════════════
#  PRODUCT SHORTCUT MAP  →  exact DB product_name
# ═══════════════════════════════════════════════════════════

_MAP: dict[str, str] = {
    # UC
    "20": "20UC", "36": "36UC", "80": "80UC",
    "160": "160UC", "161": "161UC", "405": "405UC",
    "800": "800UC", "810": "810UC", "1625": "1625UC", "2000": "2000UC",

    # Singapore shells
    "50sg": "50Sgshell", "100sg": "100Sgshell",
    "250sg": "250Sgshell", "320sg": "320Sgshell", "1000sg": "1000Sgshell",
    "50": "50Sgshell", "100": "100Sgshell", "250": "250Sgshell",
    "320": "320Sgshell", "1000": "1000Sgshell",

    # Indonesia shells
    "33indo": "33Indonesiashell", "66indo": "66Indonesiashell",
    "165indo": "165Indonesiashell", "330indo": "330Indonesiashell",
    "33": "33Indonesiashell", "66": "66Indonesiashell",
    "165": "165Indonesiashell", "330": "330Indonesiashell",

    # Malaysia shells
    "65my": "65Myshell", "130my": "130Myshell", "260my": "260Myshell",
    "390my": "390Myshell", "650my": "650Myshell",
    "1300my": "1300Myshell", "2600my": "2600Myshell",
    "65": "65Myshell", "130": "130Myshell", "260": "260Myshell",
    "390": "390Myshell", "650": "650Myshell",
    "1300": "1300Myshell", "2600": "2600Myshell",

    # Diamond products
    "25": "25Diamond", "50d": "50Diamond", "115": "115Diamond",
    "240": "240Diamond", "610": "610Diamond",
    "weekly": "WeeklyDiamond", "monthly": "MonthlyDiamond",
    "1240": "1240Diamond", "2530": "2530Diamond",

    # Special items
    "lite": "Weeklylite",
    "evo3": "Evo3day", "evo7": "Evo7day", "evo30": "Evo30day",
    "lvl6": "Levelup6", "lvl10": "Levelup10", "lvl15": "Levelup15",
    "lvl20": "Levelup20", "lvl25": "Levelup25", "lvl30": "Levelup30",
}


def _resolve_product(raw: str) -> str:
    """Map shortcut → DB name, or return raw as-is."""
    return _MAP.get(raw.lower(), raw)


# ═══════════════════════════════════════════════════════════
#  HELPERS
# ═══════════════════════════════════════════════════════════

def _admin_ids() -> list[int]:
    raw = os.getenv("ADMIN_IDS", "").strip()
    try:
        return [int(x.strip()) for x in raw.split(",") if x.strip()]
    except ValueError:
        return []


def _is_admin(uid: int) -> bool:
    return uid in _admin_ids()


def _get_name(user) -> str:
    if not hasattr(user, "first_name"):
        return "Unknown"
    name = user.first_name or "Unknown"
    if getattr(user, "last_name", None):
        name += f" {user.last_name}"
    return name


def _fmt(val, dec: int = 2) -> str:
    try:
        return f"{float(val):,.{dec}f}"
    except Exception:
        return "0.00"


async def _get_reply_target(event) -> tuple[int, str]:
    replied = await event.get_reply_message()
    sender  = await replied.get_sender()
    return replied.sender_id, _get_name(sender)


def _parse_args(raw: str) -> tuple[str, str] | None:
    """
    Split 'product price' — product may be multi-word, price is always last token.
    Returns (product_raw, price_str) or None if fewer than 2 tokens.
    """
    parts = raw.strip().split()
    if len(parts) < 2:
        return None
    return " ".join(parts[:-1]), parts[-1]


# ═══════════════════════════════════════════════════════════
#  REGISTER
# ═══════════════════════════════════════════════════════════

def register(client, prefix: str):

    # ─────────────────────────────────────────────────────
    #  setrate  — update global BDT price
    # ─────────────────────────────────────────────────────
    @client.on(events.NewMessage(pattern=rf"^{prefix}setrate\s+(.+)"))
    async def setrate_handler(event):
        if not _is_admin(event.sender_id): return
        try:
            parsed = _parse_args(event.pattern_match.group(1))
            if not parsed:
                await event.respond(
                    f"✗ Usᴀɢᴇ: `{prefix}setrate <product> <price>`\n"
                    f"Exᴀᴍᴘʟᴇ: `{prefix}setrate 20 18`"
                )
                return

            product_raw, price_str = parsed
            product_name = _resolve_product(product_raw)

            try:
                price = float(price_str)
                if price < 0:
                    await event.respond("✗ Pʀɪᴄᴇ ᴄᴀɴɴᴏᴛ ʙᴇ ɴᴇɢᴀᴛɪᴠᴇ!")
                    return
            except ValueError:
                await event.respond(f"✗ Iɴᴠᴀʟɪᴅ ᴘʀɪᴄᴇ: `{price_str}`")
                return

            if not await db.product_exists(product_name):
                await event.respond(f"✗ Pʀᴏᴅᴜᴄᴛ `{product_name}` ɴᴏᴛ ғᴏᴜɴᴅ ɪɴ ᴅᴀᴛᴀʙᴀsᴇ!")
                return

            old = await db.get_product(product_name)
            old_price = old.get("bdt_price", 0.0) if old else 0.0

            res = set_global_product_price(product_name, price, currency="bdt", operator=f"tg:{event.sender_id}")
            if not res.get("ok"):
                await event.respond(f"✗ {res.get('error', 'Failed to update rate')}")
                return

            await event.respond(
                f"✓ BDT Rᴀᴛᴇ Uᴘᴅᴀᴛᴇᴅ\n"
                f"━━━━━━━━━━━━━━━━━━━\n"
                f"▢ Pʀᴏᴅᴜᴄᴛ  : {product_name}\n"
                f"▢ Oʟᴅ Pʀɪᴄᴇ: {_fmt(old_price)} Bank\n"
                f"▢ Nᴇᴡ Pʀɪᴄᴇ: {_fmt(price)} Bank"
            )
        except Exception as e:
            await event.respond(f"✗ Eʀʀᴏʀ: {e}")
            logger.error(f"[setrate] {e}", exc_info=True)

    # ─────────────────────────────────────────────────────
    #  setusdrate  — update global USDT price
    # ─────────────────────────────────────────────────────
    @client.on(events.NewMessage(pattern=rf"^{prefix}setusdrate\s+(.+)"))
    async def setusdrate_handler(event):
        if not _is_admin(event.sender_id): return
        try:
            parsed = _parse_args(event.pattern_match.group(1))
            if not parsed:
                await event.respond(
                    f"✗ Usᴀɢᴇ: `{prefix}setusdrate <product> <price>`\n"
                    f"Exᴀᴍᴘʟᴇ: `{prefix}setusdrate 20 0.14`"
                )
                return

            product_raw, price_str = parsed
            product_name = _resolve_product(product_raw)

            try:
                price = float(price_str)
                if price < 0:
                    await event.respond("✗ Pʀɪᴄᴇ ᴄᴀɴɴᴏᴛ ʙᴇ ɴᴇɢᴀᴛɪᴠᴇ!")
                    return
            except ValueError:
                await event.respond(f"✗ Iɴᴠᴀʟɪᴅ ᴘʀɪᴄᴇ: `{price_str}`")
                return

            if not await db.product_exists(product_name):
                await event.respond(f"✗ Pʀᴏᴅᴜᴄᴛ `{product_name}` ɴᴏᴛ ғᴏᴜɴᴅ ɪɴ ᴅᴀᴛᴀʙᴀsᴇ!")
                return

            old = await db.get_product(product_name)
            old_price = old.get("usdt_price", 0.0) if old else 0.0

            res = set_global_product_price(product_name, price, currency="usdt", operator=f"tg:{event.sender_id}")
            if not res.get("ok"):
                await event.respond(f"✗ {res.get('error', 'Failed to update rate')}")
                return

            await event.respond(
                f"✓ USDT Rᴀᴛᴇ Uᴘᴅᴀᴛᴇᴅ\n"
                f"━━━━━━━━━━━━━━━━━━━\n"
                f"▢ Pʀᴏᴅᴜᴄᴛ  : {product_name}\n"
                f"▢ Oʟᴅ Pʀɪᴄᴇ: {_fmt(old_price, 4)} USDT\n"
                f"▢ Nᴇᴡ Pʀɪᴄᴇ: {_fmt(price, 4)} USDT"
            )
        except Exception as e:
            await event.respond(f"✗ Eʀʀᴏʀ: {e}")
            logger.error(f"[setusdrate] {e}", exc_info=True)

    # ─────────────────────────────────────────────────────
    #  setspecialrate  — custom BDT price for a user (reply)
    # ─────────────────────────────────────────────────────
    @client.on(events.NewMessage(pattern=rf"^{prefix}setspecialrate\s+(.+)"))
    async def setspecialrate_handler(event):
        if not _is_admin(event.sender_id): return
        if not event.is_reply:
            await event.respond(
                f"✗ Rᴇᴘʟʏ ᴛᴏ ᴀ ᴜsᴇʀ's ᴍᴇssᴀɢᴇ!\n"
                f"Usᴀɢᴇ: `{prefix}setspecialrate <product> <price>`"
            )
            return
        try:
            parsed = _parse_args(event.pattern_match.group(1))
            if not parsed:
                await event.respond(f"✗ Usᴀɢᴇ: `{prefix}setspecialrate <product> <price>`")
                return

            product_raw, price_str = parsed
            product_name = _resolve_product(product_raw)

            try:
                price = float(price_str)
                if price < 0:
                    await event.respond("✗ Pʀɪᴄᴇ ᴄᴀɴɴᴏᴛ ʙᴇ ɴᴇɢᴀᴛɪᴠᴇ!")
                    return
            except ValueError:
                await event.respond(f"✗ Iɴᴠᴀʟɪᴅ ᴘʀɪᴄᴇ: `{price_str}`")
                return

            uid, name = await _get_reply_target(event)
            user_doc = await db.get_user(uid)

            if not user_doc:
                await event.respond(f"✗ **{name}** ɪs ɴᴏᴛ ʀᴇɢɪsᴛᴇʀᴇᴅ!")
                return

            if user_doc.get("status") != "Special":
                await event.respond(
                    f"✗ **{name}** ɪs ɴᴏᴛ ᴀ Sᴘᴇᴄɪᴀʟ ᴜsᴇʀ!\n"
                    f"Usᴇ `{prefix}setspecialuser` ғɪʀsᴛ."
                )
                return

            if not await db.product_exists(product_name):
                await event.respond(f"✗ Pʀᴏᴅᴜᴄᴛ `{product_name}` ɴᴏᴛ ғᴏᴜɴᴅ!")
                return

            # Get default price for comparison
            prod      = await db.get_product(product_name)
            def_price = prod.get("bdt_price", 0.0) if prod else 0.0

            # Check if updating or setting fresh
            existing = user_doc.get("product_prices", {}).get(product_name, {})
            is_update = bool(existing.get("bdt_price") is not None)

            set_special_product_price(uid, product_name, price, currency="bdt", operator=f"tg:{event.sender_id}")

            diff      = abs(def_price - price)
            diff_note = f"▢ Dɪsᴄᴏᴜɴᴛ  : {_fmt(diff)} Bank" if price < def_price else \
                        f"▢ Pʀᴇᴍɪᴜᴍ   : +{_fmt(diff)} Bank"

            await event.respond(
                f"✓ Sᴘᴇᴄɪᴀʟ BDT Rᴀᴛᴇ {'Uᴘᴅᴀᴛᴇᴅ' if is_update else 'Sᴇᴛ'}\n"
                f"━━━━━━━━━━━━━━━━━━━\n"
                f"▢ Usᴇʀ      : {name}\n"
                f"▢ Usᴇʀ ID   : `{uid}`\n"
                f"▢ Pʀᴏᴅᴜᴄᴛ  : {product_name}\n"
                f"▢ Dᴇғ Pʀɪᴄᴇ: {_fmt(def_price)} Bank\n"
                f"▢ Sᴘᴄ Pʀɪᴄᴇ: {_fmt(price)} Bank\n"
                f"{diff_note}"
            )
        except Exception as e:
            await event.respond(f"✗ Eʀʀᴏʀ: {e}")
            logger.error(f"[setspecialrate] {e}", exc_info=True)

    # ─────────────────────────────────────────────────────
    #  setspecialusdrate  — custom USDT price for a user (reply)
    # ─────────────────────────────────────────────────────
    @client.on(events.NewMessage(pattern=rf"^{prefix}setspecialusdrate\s+(.+)"))
    async def setspecialusdrate_handler(event):
        if not _is_admin(event.sender_id): return
        if not event.is_reply:
            await event.respond(
                f"✗ Rᴇᴘʟʏ ᴛᴏ ᴀ ᴜsᴇʀ's ᴍᴇssᴀɢᴇ!\n"
                f"Usᴀɢᴇ: `{prefix}setspecialusdrate <product> <price>`"
            )
            return
        try:
            parsed = _parse_args(event.pattern_match.group(1))
            if not parsed:
                await event.respond(f"✗ Usᴀɢᴇ: `{prefix}setspecialusdrate <product> <price>`")
                return

            product_raw, price_str = parsed
            product_name = _resolve_product(product_raw)

            try:
                price = float(price_str)
                if price < 0:
                    await event.respond("✗ Pʀɪᴄᴇ ᴄᴀɴɴᴏᴛ ʙᴇ ɴᴇɢᴀᴛɪᴠᴇ!")
                    return
            except ValueError:
                await event.respond(f"✗ Iɴᴠᴀʟɪᴅ ᴘʀɪᴄᴇ: `{price_str}`")
                return

            uid, name = await _get_reply_target(event)
            user_doc  = await db.get_user(uid)

            if not user_doc:
                await event.respond(f"✗ **{name}** ɪs ɴᴏᴛ ʀᴇɢɪsᴛᴇʀᴇᴅ!")
                return

            if user_doc.get("status") != "Special":
                await event.respond(
                    f"✗ **{name}** ɪs ɴᴏᴛ ᴀ Sᴘᴇᴄɪᴀʟ ᴜsᴇʀ!\n"
                    f"Usᴇ `{prefix}setspecialuser` ғɪʀsᴛ."
                )
                return

            if user_doc.get("usdt_status") != "active":
                await event.respond(
                    f"✗ **{name}** ᴅᴏᴇs ɴᴏᴛ ʜᴀᴠᴇ USDT ᴀᴄᴛɪᴠᴇ!\n"
                    f"Usᴇ `{prefix}usdsignup` ғɪʀsᴛ."
                )
                return

            if not await db.product_exists(product_name):
                await event.respond(f"✗ Pʀᴏᴅᴜᴄᴛ `{product_name}` ɴᴏᴛ ғᴏᴜɴᴅ!")
                return

            prod      = await db.get_product(product_name)
            def_price = prod.get("usdt_price", 0.0) if prod else 0.0

            existing  = user_doc.get("product_prices", {}).get(product_name, {})
            is_update = bool(existing.get("usdt_price") is not None)

            set_special_product_price(uid, product_name, price, currency="usdt", operator=f"tg:{event.sender_id}")

            diff      = abs(def_price - price)
            diff_note = f"▢ Dɪsᴄᴏᴜɴᴛ  : {_fmt(diff, 4)} USDT" if price < def_price else \
                        f"▢ Pʀᴇᴍɪᴜᴍ   : +{_fmt(diff, 4)} USDT"

            await event.respond(
                f"✓ Sᴘᴇᴄɪᴀʟ USDT Rᴀᴛᴇ {'Uᴘᴅᴀᴛᴇᴅ' if is_update else 'Sᴇᴛ'}\n"
                f"━━━━━━━━━━━━━━━━━━━\n"
                f"▢ Usᴇʀ      : {name}\n"
                f"▢ Usᴇʀ ID   : `{uid}`\n"
                f"▢ Pʀᴏᴅᴜᴄᴛ  : {product_name}\n"
                f"▢ Dᴇғ Pʀɪᴄᴇ: {_fmt(def_price, 4)} USDT\n"
                f"▢ Sᴘᴄ Pʀɪᴄᴇ: {_fmt(price, 4)} USDT\n"
                f"{diff_note}"
            )
        except Exception as e:
            await event.respond(f"✗ Eʀʀᴏʀ: {e}")
            logger.error(f"[setspecialusdrate] {e}", exc_info=True)

    # ─────────────────────────────────────────────────────
    #  removespecialrate  — remove custom BDT price (reply)
    # ─────────────────────────────────────────────────────
    @client.on(events.NewMessage(pattern=rf"^{prefix}removespecialrate\s+(.+)"))
    async def removespecialrate_handler(event):
        if not _is_admin(event.sender_id): return
        if not event.is_reply:
            await event.respond(
                f"✗ Rᴇᴘʟʏ ᴛᴏ ᴀ ᴜsᴇʀ's ᴍᴇssᴀɢᴇ!\n"
                f"Usᴀɢᴇ: `{prefix}removespecialrate <product>`"
            )
            return
        try:
            product_name = _resolve_product(event.pattern_match.group(1).strip())
            uid, name    = await _get_reply_target(event)
            user_doc     = await db.get_user(uid)

            if not user_doc:
                await event.respond(f"✗ **{name}** ɪs ɴᴏᴛ ʀᴇɢɪsᴛᴇʀᴇᴅ!")
                return

            custom = user_doc.get("product_prices", {}).get(product_name, {})
            if custom.get("bdt_price") is None:
                await event.respond(
                    f"❒ **{name}** ʜᴀs ɴᴏ ᴄᴜsᴛᴏᴍ BDT ᴘʀɪᴄᴇ ғᴏʀ `{product_name}`."
                )
                return

            remove_special_product_price(uid, product_name, operator=f"tg:{event.sender_id}")

            prod      = await db.get_product(product_name)
            def_price = prod.get("bdt_price", 0.0) if prod else 0.0

            await event.respond(
                f"✓ Sᴘᴇᴄɪᴀʟ BDT Rᴀᴛᴇ Rᴇᴍᴏᴠᴇᴅ\n"
                f"━━━━━━━━━━━━━━━━━━━\n"
                f"▢ Usᴇʀ      : {name}\n"
                f"▢ Pʀᴏᴅᴜᴄᴛ  : {product_name}\n"
                f"▢ Dᴇғ Pʀɪᴄᴇ: {_fmt(def_price)} Bank\n"
                f"▢ Sᴛᴀᴛᴜs   : Rᴇᴠᴇʀᴛᴇᴅ ᴛᴏ ᴅᴇғᴀᴜʟᴛ"
            )
        except Exception as e:
            await event.respond(f"✗ Eʀʀᴏʀ: {e}")
            logger.error(f"[removespecialrate] {e}", exc_info=True)

    # ─────────────────────────────────────────────────────
    #  removespecialusdrate  — remove custom USDT price (reply)
    # ─────────────────────────────────────────────────────
    @client.on(events.NewMessage(pattern=rf"^{prefix}removespecialusdrate\s+(.+)"))
    async def removespecialusdrate_handler(event):
        if not _is_admin(event.sender_id): return
        if not event.is_reply:
            await event.respond(
                f"✗ Rᴇᴘʟʏ ᴛᴏ ᴀ ᴜsᴇʀ's ᴍᴇssᴀɢᴇ!\n"
                f"Usᴀɢᴇ: `{prefix}removespecialusdrate <product>`"
            )
            return
        try:
            product_name = _resolve_product(event.pattern_match.group(1).strip())
            uid, name    = await _get_reply_target(event)
            user_doc     = await db.get_user(uid)

            if not user_doc:
                await event.respond(f"✗ **{name}** ɪs ɴᴏᴛ ʀᴇɢɪsᴛᴇʀᴇᴅ!")
                return

            custom = user_doc.get("product_prices", {}).get(product_name, {})
            if custom.get("usdt_price") is None:
                await event.respond(
                    f"❒ **{name}** ʜᴀs ɴᴏ ᴄᴜsᴛᴏᴍ USDT ᴘʀɪᴄᴇ ғᴏʀ `{product_name}`."
                )
                return

            remove_special_product_price(uid, product_name, operator=f"tg:{event.sender_id}")

            prod      = await db.get_product(product_name)
            def_price = prod.get("usdt_price", 0.0) if prod else 0.0

            await event.respond(
                f"✓ Sᴘᴇᴄɪᴀʟ USDT Rᴀᴛᴇ Rᴇᴍᴏᴠᴇᴅ\n"
                f"━━━━━━━━━━━━━━━━━━━\n"
                f"▢ Usᴇʀ      : {name}\n"
                f"▢ Pʀᴏᴅᴜᴄᴛ  : {product_name}\n"
                f"▢ Dᴇғ Pʀɪᴄᴇ: {_fmt(def_price, 4)} USDT\n"
                f"▢ Sᴛᴀᴛᴜs   : Rᴇᴠᴇʀᴛᴇᴅ ᴛᴏ ᴅᴇғᴀᴜʟᴛ"
            )
        except Exception as e:
            await event.respond(f"✗ Eʀʀᴏʀ: {e}")
            logger.error(f"[removespecialusdrate] {e}", exc_info=True)

    # ─────────────────────────────────────────────────────
    #  removeallspecialrate  — wipe ALL custom prices (reply)
    # ─────────────────────────────────────────────────────
    @client.on(events.NewMessage(pattern=rf"^{prefix}removeallspecialrate$"))
    async def removeallspecialrate_handler(event):
        if not _is_admin(event.sender_id): return
        if not event.is_reply:
            await event.respond(f"✗ Rᴇᴘʟʏ ᴛᴏ ᴀ ᴜsᴇʀ ᴛᴏ ᴄʟᴇᴀʀ ᴀʟʟ ᴛʜᴇɪʀ ᴄᴜsᴛᴏᴍ ʀᴀᴛᴇs!")
            return
        try:
            uid, name = await _get_reply_target(event)
            user_doc  = await db.get_user(uid)

            if not user_doc:
                await event.respond(f"✗ **{name}** ɪs ɴᴏᴛ ʀᴇɢɪsᴛᴇʀᴇᴅ!")
                return

            custom = user_doc.get("product_prices", {})
            if not custom:
                await event.respond(f"❒ **{name}** ʜᴀs ɴᴏ ᴄᴜsᴛᴏᴍ ʀᴀᴛᴇs ᴛᴏ ᴄʟᴇᴀʀ.")
                return

            await db.clear_user_product_prices(uid)

            removed = "\n".join(f"  ▢ {k}" for k in custom)
            await event.respond(
                f"✓ Aʟʟ Cᴜsᴛᴏᴍ Rᴀᴛᴇs Cʟᴇᴀʀᴇᴅ\n"
                f"━━━━━━━━━━━━━━━━━━━\n"
                f"▢ Usᴇʀ    : {name}\n"
                f"▢ Usᴇʀ ID : `{uid}`\n"
                f"▢ Sᴛᴀᴛᴜs  : {user_doc.get('status', 'Regular')}\n"
                f"▢ Cʟᴇᴀʀᴇᴅ : {len(custom)} product(s)\n"
                f"━━━━━━━━━━━━━━━━━━━\n"
                f"{removed}\n"
                f"━━━━━━━━━━━━━━━━━━━\n"
                f"Usᴇʀ ɴᴏᴡ ᴜsᴇs ᴅᴇғᴀᴜʟᴛ ᴘʀɪᴄɪɴɢ ғᴏʀ ᴀʟʟ ᴘʀᴏᴅᴜᴄᴛs."
            )
        except Exception as e:
            await event.respond(f"✗ Eʀʀᴏʀ: {e}")
            logger.error(f"[removeallspecialrate] {e}", exc_info=True)

    print(f"[rates.py] ✅ Rate commands registered with prefix '{prefix}'")
