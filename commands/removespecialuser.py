"""
Remove Special User Status - Admin removes special status and clears all custom rates.
"""

from __future__ import annotations

import logging

from telethon import events

from config.settings import get_settings
from firestoredb import get_user
from services.bot_operations import set_special_status

logger = logging.getLogger("UCBot.removespecialuser")


def register(client, prefix):
    """Register remove special user command."""

    @client.on(events.NewMessage(pattern=rf"^{prefix}removespecialuser$"))
    async def removespecialuser_handler(event):
        if event.sender_id not in get_settings().admin_ids:
            await event.respond("✗ Tʜɪs Cᴏᴍᴍᴀɴᴅ Is Fᴏʀ Aᴅᴍɪɴs Oɴʟʏ!")
            return
        if not event.is_reply:
            await event.respond(
                f"✗ Pʟᴇᴀsᴇ Rᴇᴘʟʏ Tᴏ A Usᴇʀ's Mᴇssᴀɢᴇ!\n\n**Usᴀɢᴇ:** `{prefix}removespecialuser`"
            )
            return

        try:
            replied_msg = await event.get_reply_message()
            user_id = replied_msg.sender_id
            user_data = get_user(user_id)
            if not user_data:
                await event.respond(f"✗ Usᴇʀ `{user_id}` Is Nᴏᴛ Rᴇɢɪsᴛᴇʀᴇᴅ In Tʜᴇ Dᴀᴛᴀʙᴀsᴇ!")
                return
            if user_data.get("status") != "Special":
                await event.respond(f"▣ Usᴇʀ **{user_data.get('name')}** Is Nᴏᴛ A Sᴘᴇᴄɪᴀʟ Usᴇʀ!")
                return

            res = set_special_status(user_id, False, operator=f"tg:{event.sender_id}")
            if not res.get("ok"):
                await event.respond(f"✗ {res.get('error', 'Failed to remove special status.')}")
                return

            cleared = res.get("cleared_rates", {})
            products_list = ""
            if cleared:
                products_list = "\n**Rᴇᴍᴏᴠᴇᴅ Cᴜsᴛᴏᴍ Rᴀᴛᴇs:**\n" + "\n".join(
                    f"❏ {p}: {v:.2f}" for p, v in cleared.items()
                )

            response = f"""
✓ **Sᴘᴇᴄɪᴀʟ Usᴇʀ Sᴛᴀᴛᴜs Rᴇᴍᴏᴠᴇᴅ Sᴜᴄᴄᴇssғᴜʟʟʏ!**

❏ **Usᴇʀ:** {user_data.get('name', 'Unknown')}
❏ **Usᴇʀ ID:** `{user_id}`
❏ **Sᴛᴀᴛᴜs Cʜᴀɴɢᴇᴅ:** Special → Regular
**⇄** **Cᴜsᴛᴏᴍ Rᴀᴛᴇs Cʟᴇᴀʀᴇᴅ:** {len(cleared)} product(s)
{products_list}

Usᴇʀ Nᴏᴡ Hᴀs Rᴇɢᴜʟᴀʀ Sᴛᴀᴛᴜs Aɴᴅ Usᴇs Dᴇғᴀᴜʟᴛ Pʀɪᴄɪɴɢ Fᴏʀ Aʟʟ Pʀᴏᴅᴜᴄᴛs.
"""
            await event.respond(response)
        except Exception as exc:
            logger.error("Error in removespecialuser command: %s", exc, exc_info=True)
            await event.respond(f"✗ Eʀʀᴏʀ Oᴄᴄᴜʀʀᴇᴅ: {exc}")
