"""
Sign Out - Admin removes user from the database by replying to their message.
"""

from __future__ import annotations

import logging

from telethon import events

from config.settings import get_settings
from services.bot_operations import signout_user

logger = logging.getLogger("UCBot.signout")


def register(client, prefix):
    """Register signout command."""

    @client.on(events.NewMessage(pattern=rf"^{prefix}signout$"))
    async def signout_handler(event):
        """Sign out user from database - Admin only."""
        if event.sender_id not in get_settings().admin_ids:
            await event.respond("✗ Tʜɪs Cᴏᴍᴍᴀɴᴅ Is Fᴏʀ Aᴅᴍɪɴs Oɴʟʏ!")
            return
        if not event.is_reply:
            await event.respond(
                "✗ Pʟᴇᴀsᴇ Rᴇᴘʟʏ Tᴏ A Usᴇʀ's Mᴇssᴀɢᴇ Tᴏ Sɪɢɴ Tʜᴇᴍ Oᴜᴛ!\n\n"
                f"**Usᴀɢᴇ:** Rᴇᴘʟʏ Tᴏ A Usᴇʀ Aɴᴅ Tʏᴘᴇ `{prefix}signout`"
            )
            return

        try:
            replied_msg = await event.get_reply_message()
            target_user_id = replied_msg.sender_id
            user = await replied_msg.get_sender()
            name = getattr(user, "first_name", None) or "Unknown"
            if getattr(user, "last_name", None):
                name += f" {user.last_name}"

            res = signout_user(target_user_id, operator=f"tg:{event.sender_id}")
            if res.get("not_found"):
                await event.respond(
                    f"✗ Usᴇʀ **{name}** (`{target_user_id}`) Is Nᴏᴛ Rᴇɢɪsᴛᴇʀᴇᴅ In Tʜᴇ Dᴀᴛᴀʙᴀsᴇ!"
                )
                return
            if not res.get("ok"):
                await event.respond(f"✗ {res.get('error', 'Failed to sign out user.')}")
                return

            removed = res["removed_user"]
            custom_prices = res.get("cleared_custom_prices", {})
            user_status = removed.get("status", "Regular")
            user_balance = removed.get("balance", 0.0)
            user_due = removed.get("due_balance", 0.0)

            special_info = ""
            if custom_prices:
                products_list = "\n".join(f"❏ {p}: {v:.2f}" for p, v in custom_prices.items())
                special_info = f"\n\n**Cʟᴇᴀʀᴇᴅ Cᴜsᴛᴏᴍ Rᴀᴛᴇs:** {len(custom_prices)} product(s)\n{products_list}"

            balance_info = ""
            if user_balance > 0 or user_due > 0:
                balance_info = f"\n❏ **Fɪɴᴀʟ Bᴀʟᴀɴᴄᴇ:** {user_balance:.2f}"
                if user_due > 0:
                    balance_info += f"\n❏ **Pᴇɴᴅɪɴɢ Dᴜᴇ:** {user_due:.2f}"

            response = f"""
✓ **Usᴇʀ Sɪɢɴᴇᴅ Oᴜᴛ Sᴜᴄᴄᴇssғᴜʟʟʏ!**

❏ **Usᴇʀ:** {removed.get('name', name)}
❏ **Usᴇʀ ID:** `{target_user_id}`
❏ **Sᴛᴀᴛᴜs:** {user_status}{balance_info}{special_info}

Usᴇʀ Aᴄᴄᴏᴜɴᴛ Hᴀs Bᴇᴇɴ Rᴇᴍᴏᴠᴇᴅ Fʀᴏᴍ Tʜᴇ Dᴀᴛᴀʙᴀsᴇ.
"""
            await event.respond(response)
        except Exception as exc:
            logger.error("Signout command error: %s", exc, exc_info=True)
            await event.respond(f"✗ Eʀʀᴏʀ Oᴄᴄᴜʀʀᴇᴅ: {exc}")
