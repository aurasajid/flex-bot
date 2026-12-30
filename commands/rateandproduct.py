"""
Combined Rate Module
- {prefix}loadallproduct      → Admin: bulk-insert ALL default products into DB
                                (UC, Special Items, Evo, Shells, Diamond Voucher)
- {prefix}rate                → Everyone (must exist in DB): show price list (live, no cache)
                                Special users see their custom prices with ⭐
- {prefix}rate admin          → Admin (reply to user): show that user's price list
- {prefix}specialrate admin   → Admin (reply to user): same as above (alias)
- {prefix}addproduct          → Admin: add a single product
"""

import os
from firestoredb import (
    get_all_products,
    get_all_user_product_prices,
    user_exists,
    get_user,
    create_product,
    product_exists,
    get_setting,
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
PRODUCT_MAPPING = {
    # ── Unipin Voucher ──────────────────────────
    "20UC":    "20UC",
    "36UC":    "36UC",
    "80UC":    "80UC",
    "160UC":   "160UC",
    "161UC":   "161UC",
    "405UC":   "405UC",
    "800UC":   "800UC",
    "810UC":   "810UC",
    "1625UC":  "1625UC",
    "2000UC":  "2000UC",
    # ── Special Items ───────────────────────────
    "Weekly Lite":  "Weeklylite",
    "Level Up-6":   "Levelup6",
    "Level Up-10":  "Levelup10",
    "Level Up-15":  "Levelup15",
    "Level Up-20":  "Levelup20",
    "Level Up-25":  "Levelup25",
    "Level Up-30":  "Levelup30",
    # ── Evo Access ──────────────────────────────
    "Evo 3 Day":  "Evo3day",
    "Evo 7 Day":  "Evo7day",
    "Evo 30 Day": "Evo30day",
    # ── Singapore Shell ─────────────────────────
    "50 Sg Shell":   "50Sgshell",
    "100 Sg Shell":  "100Sgshell",
    "250 Sg Shell":  "250Sgshell",
    "320 Sg Shell":  "320Sgshell",
    "1000 Sg Shell": "1000Sgshell",
    # ── Indonesia Shell ─────────────────────────
    "33 Indo Shell":  "33Indonesiashell",
    "66 Indo Shell":  "66Indonesiashell",
    "165 Indo Shell": "165Indonesiashell",
    "330 Indo Shell": "330Indonesiashell",
    # ── Malaysia Shell ──────────────────────────
    "65 My Shell":   "65Myshell",
    "130 My Shell":  "130Myshell",
    "260 My Shell":  "260Myshell",
    "390 My Shell":  "390Myshell",
    "650 My Shell":  "650Myshell",
    "1300 My Shell": "1300Myshell",
    "2600 My Shell": "2600Myshell",
}

# Default prices used by loadallproduct
DEFAULT_PRICES = {
    # ── Unipin UC ───────────────────────────────
    "20UC":   19,   "36UC":  34,   "80UC":   74,  "160UC":  147,
    "161UC":  148,  "405UC": 372,  "800UC":  733, "810UC":  743,
    "1625UC": 1490, "2000UC": 1853,
    # ── Special Items ───────────────────────────
    "Weeklylite": 36,
    "Levelup6":  37,  "Levelup10": 62,  "Levelup15": 62,
    "Levelup20": 62,  "Levelup25": 62,  "Levelup30": 88,
    # ── Evo Access ──────────────────────────────
    "Evo3day": 66,  "Evo7day": 100, "Evo30day": 290,
    # ── Singapore Shell ─────────────────────────
    "50Sgshell":   125,  "100Sgshell":  255,  "250Sgshell": 610,
    "320Sgshell":  760,  "1000Sgshell": 2415,
    # ── Indonesia Shell ─────────────────────────
    "33Indonesiashell": 80,  "66Indonesiashell":  143,
    "165Indonesiashell": 370, "330Indonesiashell": 680,
    # ── Malaysia Shell ──────────────────────────
    "65Myshell":   100000, "130Myshell": 999999, "260Myshell": 999999,
    "390Myshell":  99999,  "650Myshell": 99999,  "1300Myshell": 99999,
    "2600Myshell": 5785,
    # ── Diamond Voucher ─────────────────────────
    "25Diamond":   20,  "50Diamond":   36,  "115Diamond":  76,
    "240Diamond":  150, "WeeklyDiamond": 151, "610Diamond": 378,
    "MonthlyDiamond": 740, "1240Diamond": 750, "2530Diamond": 1500,
}


def _build_price_message(default_prices: dict, custom_prices: dict = None) -> str:
    """
    Assemble the formatted price-list message.
    If custom_prices is provided (non-empty), custom values override defaults
    and get a ⭐ marker.
    """
    custom_prices = custom_prices or {}
    has_custom = bool(custom_prices)

    def price_of(display_name: str) -> str:
        db_name = PRODUCT_MAPPING[display_name]
        if db_name in custom_prices:
            val = custom_prices[db_name]
            return f"{val:.0f}⭐" if isinstance(val, (int, float)) else str(val)
        val = default_prices.get(db_name, "N/A")
        return f"{val:.0f}" if isinstance(val, (int, float)) else str(val)

    p = price_of   # short alias

    msg = f"""💳 ᑌᑎᎥᑭᎥᑎ ᐯOᑌᑕᕼᗴᖇ - Pʀɪᴄᴇ Lɪsᴛ
━━━━━━━━━━━━━━
☞ 20   🆄🅲  ➪  {p('20UC')} 𝐁𝐃𝐓
☞ 36   🆄🅲  ➪  {p('36UC')} 𝐁𝐃𝐓
☞ 80   🆄🅲  ➪  {p('80UC')} 𝐁𝐃𝐓
☞ 160  🆄🅲  ➪  {p('160UC')} 𝐁𝐃𝐓
☞ 161  🆄🅲  ➪  {p('161UC')} 𝐁𝐃𝐓
☞ 405  🆄🅲  ➪  {p('405UC')} 𝐁𝐃𝐓
☞ 800  🆄🅲  ➪  {p('800UC')} 𝐁𝐃𝐓
☞ 810  🆄🅲  ➪  {p('810UC')} 𝐁𝐃𝐓
☞ 1625 🆄🅲  ➪  {p('1625UC')} 𝐁𝐃𝐓
☞ 2000 🆄🅲  ➪  {p('2000UC')} 𝐁𝐃𝐓
━━━━━━━━━━━━━━

🛍️ Sᴘᴇᴄɪᴀʟ Iᴛᴇᴍ
┏━━━━━━━━━━━━━━━┓
┃ 🎟️ Wᴇᴇᴋʟʏ Lɪᴛᴇ ➪ {p('Weekly Lite')} 𝐁𝐃𝐓
┗━━━━━━━━━━━━━━━┛
☞ Lᴇᴠᴇʟ Uᴘ-6   ➪ {p('Level Up-6')} 𝐁𝐃𝐓
☞ Lᴇᴠᴇʟ Uᴘ-10 ➪ {p('Level Up-10')} 𝐁𝐃𝐓
☞ Lᴇᴠᴇʟ Uᴘ-15 ➪ {p('Level Up-15')} 𝐁𝐃𝐓
☞ Lᴇᴠᴇʟ Uᴘ-20 ➪ {p('Level Up-20')} 𝐁𝐃𝐓
☞ Lᴇᴠᴇʟ Uᴘ-25 ➪ {p('Level Up-25')} 𝐁𝐃𝐓
☞ Lᴇᴠᴇʟ Uᴘ-30 ➪ {p('Level Up-30')} 𝐁𝐃𝐓
━━━━━━━━━━━━━━

🌟 Eᴠᴏ Aᴄᴄᴇss:
☞ Eᴠᴏ 3 Dᴀʏ  ➪ {p('Evo 3 Day')} 𝐁𝐃𝐓
☞ Eᴠᴏ 7 Dᴀʏ  ➪ {p('Evo 7 Day')} 𝐁𝐃𝐓
☞ Eᴠᴏ 30 Dᴀʏ ➪ {p('Evo 30 Day')} 𝐁𝐃𝐓
━━━━━━━━━━━━━━

╭─❖ 𝐆𝐚𝐫𝐞𝐧𝐚 𝐒𝐢𝐧𝐠𝐚𝐩𝐨𝐫𝐞 Տᕼᗴᒪᒪ ❖─╮
│ 🎏 50 Sɢ Sʜᴇʟʟ    ➪ {p('50 Sg Shell')} 𝐁𝐃𝐓
│ 🎏 100 Sɢ Sʜᴇʟʟ   ➪ {p('100 Sg Shell')} 𝐁𝐃𝐓
│ 🎏 250 Sɢ Sʜᴇʟʟ   ➪ {p('250 Sg Shell')} 𝐁𝐃𝐓
│ 🎏 320 Sɢ Sʜᴇʟʟ   ➪ {p('320 Sg Shell')} 𝐁𝐃𝐓
│ 🎏 1000 Sɢ Sʜᴇʟʟ  ➪ {p('1000 Sg Shell')} 𝐁𝐃𝐓
╰─────────────────────╯

╭─❖ 𝐆𝐚𝐫𝐞𝐧𝐚 𝐈𝐧𝐝𝐨𝐧𝐞𝐬𝐢𝐚 Տᕼᗴᒪᒪ ❖─╮
│ 🔮 33 Iɴᴅᴏ Sʜᴇʟʟ   ➪ {p('33 Indo Shell')} 𝐁𝐃𝐓
│ 🔮 66 Iɴᴅᴏ Sʜᴇʟʟ   ➪ {p('66 Indo Shell')} 𝐁𝐃𝐓
│ 🔮 165 Iɴᴅᴏ Sʜᴇʟʟ  ➪ {p('165 Indo Shell')} 𝐁𝐃𝐓
│ 🔮 330 Iɴᴅᴏ Sʜᴇʟʟ  ➪ {p('330 Indo Shell')} 𝐁𝐃𝐓
╰─────────────────────╯

╭─❖ 𝐆𝐚𝐫𝐞𝐧𝐚 𝐌𝐚𝐥𝐚𝐲𝐬𝐢𝐚 Տᕼᗴᒪᒪ ❖─╮
│ 🟢 65 Mʏ Sʜᴇʟʟ    ➪ {p('65 My Shell')} 𝐁𝐃𝐓
│ 🟢 130 Mʏ Sʜᴇʟʟ   ➪ {p('130 My Shell')} 𝐁𝐃𝐓
│ 🟢 260 Mʏ Sʜᴇʟʟ   ➪ {p('260 My Shell')} 𝐁𝐃𝐓
│ 🟢 390 Mʏ Sʜᴇʟʟ   ➪ {p('390 My Shell')} 𝐁𝐃𝐓
│ 🟢 650 Mʏ Sʜᴇʟʟ   ➪ {p('650 My Shell')} 𝐁𝐃𝐓
│ 🟢 1300 Mʏ Sʜᴇʟʟ  ➪ {p('1300 My Shell')} 𝐁𝐃𝐓
│ 🟢 2600 Mʏ Sʜᴇʟʟ  ➪ {p('2600 My Shell')} 𝐁𝐃𝐓
╰─────────────────────╯

☞︎︎︎ SM Pᴀʏᴍᴇɴᴛ ➪ +0.00%"""

    if has_custom:
        msg += "\n\n⭐ = Sᴘᴇᴄɪᴀʟ Rᴀᴛᴇ"

    return msg


# ──────────────────────────────────────────────
# register()  — all handlers live here
# ──────────────────────────────────────────────

def register(client, prefix):
    from telethon import events

    # ── 1. {prefix}loadallproduct ──────────────
    @client.on(events.NewMessage(pattern=rf"^{prefix}loadallproduct$"))
    async def loadallproduct_handler(event):
        """Admin: bulk-insert every product with its default price."""

        if not _is_admin(event.sender_id):
            await event.respond("✗ Tʜɪs Cᴏᴍᴍᴀɴᴅ Is Fᴏʀ Aᴅᴍɪɴs Oɴʟʏ!")
            return

        added, skipped, failed = [], [], []

        for db_name, default_price in DEFAULT_PRICES.items():
            try:
                if product_exists(db_name):
                    skipped.append(db_name)
                else:
                    ok = create_product(product_name=db_name, price=default_price)
                    (added if ok else failed).append(db_name)
            except Exception as exc:
                failed.append(db_name)
                print(f"✗ loadallproduct error [{db_name}]: {exc}")

        lines = ["✓ **Lᴏᴀᴅ Aʟʟ Pʀᴏᴅᴜᴄᴛs Cᴏᴍᴘʟᴇᴛᴇ**\n"]
        lines.append(f"▢ Aᴅᴅᴇᴅ  : **{len(added)}** ᴘʀᴏᴅᴜᴄᴛs")
        lines.append(f"▢ Sᴋɪᴘᴘᴇᴅ: **{len(skipped)}** (ᴀʟʀᴇᴀᴅʏ ᴇxɪsᴛ)")
        if failed:
            lines.append(f"▢ Fᴀɪʟᴇᴅ : **{len(failed)}** — {', '.join(failed)}")
        if added:
            lines.append("\n**Nᴇᴡʟʏ Aᴅᴅᴇᴅ:**\n" +
                         "\n".join(f"  ✓ {n}  →  {DEFAULT_PRICES[n]}" for n in added))

        await event.respond("\n".join(lines))

    # ── shared helper: fetch live default prices from DB ──────────────
    async def _fetch_default_prices() -> dict:
        all_products = get_all_products()
        return {
            p["product_name"]: p["price"]
            for p in all_products
            if "product_name" in p and "price" in p
        }

    # ── 2a. {prefix}rate  (regular — sender must exist in DB) ─────────
    @client.on(events.NewMessage(pattern=rf"^{prefix}rate$"))
    async def rate_handler(event):
        """
        Show price list — always fetches live from DB (no cache).
        Sender must be registered. Special users see ⭐ custom prices.
        """
        try:
            user_id = event.sender_id

            # Must be registered
            if not user_exists(user_id):
                await event.respond(
                    "✗ Yᴏᴜ Aʀᴇ Nᴏᴛ Rᴇɢɪsᴛᴇʀᴇᴅ Iɴ Tʜᴇ Sʏsᴛᴇᴍ!\n"
                    "Pʟᴇᴀsᴇ Cᴏɴᴛᴀᴄᴛ Aɴ Aᴅᴍɪɴ Tᴏ Aᴅᴅ Yᴏᴜ Tᴏ Tʜᴇ Dᴀᴛᴀʙᴀsᴇ."
                )
                return

            special_enabled = bool(get_setting("special_pricing_enabled", True))
            user_data = get_user(user_id) or {}
            is_special = special_enabled and str(user_data.get("status", "")).lower() == "special"
            custom_prices = (get_all_user_product_prices(user_id) or {}) if special_enabled else {}

            try:
                from services.catalog_manager import build_dynamic_rate_message
                msg = build_dynamic_rate_message(is_special_user=is_special, custom_prices=custom_prices, html_mode=True)
                await event.respond(msg, parse_mode="html")
            except Exception:
                default_prices = await _fetch_default_prices()
                await event.respond(_build_price_message(default_prices, custom_prices))

        except Exception as e:
            await event.respond(f"✗ Eʀʀᴏʀ Oᴄᴄᴜʀʀᴇᴅ: {e}")
            print(f"✗ Error in rate command: {e}")

    # ── 2b. {prefix}rate admin  (reply to a user → show their rates) ──
    @client.on(events.NewMessage(pattern=rf"^{prefix}rate\s+admin$"))
    async def rate_admin_handler(event):
        """Admin: reply to any message → show that user's price list."""
        try:
            if not _is_admin(event.sender_id):
                await event.respond("✗ Tʜɪs Cᴏᴍᴍᴀɴᴅ Is Fᴏʀ Aᴅᴍɪɴs Oɴʟʏ!")
                return

            if not event.is_reply:
                await event.respond(
                    "✗ Pʟᴇᴀsᴇ Rᴇᴘʟʏ Tᴏ A Usᴇʀ's Mᴇssᴀɢᴇ!\n\n"
                    f"**Usᴀɢᴇ:** Rᴇᴘʟʏ Tᴏ A Usᴇʀ ᴀɴᴅ Tʏᴘᴇ `{prefix}rate admin`"
                )
                return

            replied_msg    = await event.get_reply_message()
            target_id      = replied_msg.sender_id
            target_sender  = await replied_msg.get_sender()

            # Build display name
            name = getattr(target_sender, "first_name", None) or "Unknown"
            if getattr(target_sender, "last_name", None):
                name += f" {target_sender.last_name}"

            if not user_exists(target_id):
                await event.respond(
                    f"✗ Usᴇʀ **{name}** (`{target_id}`) ɪs Nᴏᴛ Rᴇɢɪsᴛᴇʀᴇᴅ Iɴ Tʜᴇ Dᴀᴛᴀʙᴀsᴇ!"
                )
                return

            special_enabled = bool(get_setting("special_pricing_enabled", True))
            user_data = get_user(target_id) or {}
            user_status = user_data.get("status", "Regular")
            is_special = special_enabled and str(user_status).lower() == "special"
            custom_prices = (get_all_user_product_prices(target_id) or {}) if special_enabled else {}

            try:
                import html as _html
                from services.catalog_manager import build_dynamic_rate_message
                msg = build_dynamic_rate_message(is_special_user=is_special, custom_prices=custom_prices, html_mode=True)
                msg = (
                    f"👤 <b>Usᴇʀ:</b> {_html.escape(name)} (<code>{target_id}</code>)\n"
                    f"▢ <b>Sᴛᴀᴛᴜs:</b> {_html.escape(str(user_status))}\n"
                    "━━━━━━━━━━━━━━\n"
                ) + msg
                await event.respond(msg, parse_mode="html")
            except Exception:
                default_prices = await _fetch_default_prices()
                msg = _build_price_message(default_prices, custom_prices)
                msg = (
                    f"👤 **Usᴇʀ:** {name} (`{target_id}`)\n"
                    f"▢ **Sᴛᴀᴛᴜs:** {user_status}\n"
                    "━━━━━━━━━━━━━━\n"
                ) + msg
                await event.respond(msg)

        except Exception as e:
            await event.respond(f"✗ Eʀʀᴏʀ Oᴄᴄᴜʀʀᴇᴅ: {e}")
            print(f"✗ Error in rate admin command: {e}")

    # ── 2c. {prefix}refreshrate (compatibility acknowledgement) ───────
    @client.on(events.NewMessage(pattern=rf"^{prefix}refreshrate$"))
    async def refreshrate_handler(event):
        if not _is_admin(event.sender_id):
            await event.respond("✗ Tʜɪs Cᴏᴍᴍᴀɴᴅ Is Fᴏʀ Aᴅᴍɪɴs Oɴʟʏ!")
            return
        await event.respond("✓ **Rᴀᴛᴇs Aʀᴇ Lɪᴠᴇ!**\n\nPʀɪᴄᴇs ᴀʀᴇ ꜰᴇᴛᴄʜᴇᴅ ᴅɪʀᴇᴄᴛʟʏ ꜰʀᴏᴍ ᴛʜᴇ ᴅᴀᴛᴀʙᴀsᴇ ᴏɴ ᴇᴠᴇʀʏ request.")

    # ── 3. {prefix}uctodiamond (copyable code block) ───────────────────
    @client.on(events.NewMessage(pattern=rf"^{prefix}uctodiamond$"))
    async def uctodiamond_handler(event):
        from services.catalog_manager import build_uc_to_diamond_message
        await event.respond(build_uc_to_diamond_message())
