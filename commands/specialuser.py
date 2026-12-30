"""
Set Special User command - Admin sets user status to Special.
"""

from __future__ import annotations

import logging

from telethon import events

from config.settings import get_settings
from firestoredb import get_user
from services.bot_operations import set_special_status

logger = logging.getLogger("UCBot.specialuser")


def register(client, prefix):
    """Register setspecialuser command."""

    @client.on(events.NewMessage(pattern=rf"^{prefix}setspecialuser$"))
    async def setspecialuser_handler(event):
        if event.sender_id not in get_settings().admin_ids:
            await event.respond("✗ Tʜɪs Cᴏᴍᴍᴀɴᴅ Is Fᴏʀ Aᴅᴍɪɴs Oɴʟʏ!")
            return
        if not event.is_reply:
            await event.respond("✗ Pʟᴇᴀsᴇ Rᴇᴘʟʏ Tᴏ A Usᴇʀ's Mᴇssᴀɢᴇ Tᴏ Sᴇᴛ Tʜᴇᴍ As Sᴘᴇᴄɪᴀʟ!")
            return

        try:
            replied_msg = await event.get_reply_message()
            user_id = replied_msg.sender_id
            user_data = get_user(user_id)
            if not user_data:
                await event.respond(f"✗ Usᴇʀ `{user_id}` Dᴏᴇs Nᴏᴛ Exɪsᴛ Iɴ Tʜᴇ Dᴀᴛᴀʙᴀsᴇ!")
                return
            if user_data.get("status") == "Special":
                await event.respond(f"▣ Usᴇʀ **{user_data.get('name')}** (`{user_id}`) Aʟʀᴇᴀᴅʏ Hᴀs **Sᴘᴇᴄɪᴀʟ** Sᴛᴀᴛᴜs!")
                return

            res = set_special_status(user_id, True, operator=f"tg:{event.sender_id}")
            if not res.get("ok"):
                await event.respond(f"✗ {res.get('error', 'Failed to update status.')}")
                return

            response = f"""
Usᴇʀ Sᴛᴀᴛᴜs Uᴘᴅᴀᴛᴇᴅ ✓

❑ **Nᴀᴍᴇ:** {user_data.get('name', 'Unknown')}
❑ **Usᴇʀ ID:** `{user_id}`
❑ **Pʀᴇᴠɪᴏᴜs Sᴛᴀᴛᴜs:** {res['previous_status']}
❑ **Nᴇᴡ Sᴛᴀᴛᴜs:** Special
"""
            await event.respond(response)
        except Exception as exc:
            logger.error("Error in setspecialuser command: %s", exc, exc_info=True)
            await event.respond(f"✗ Eʀʀᴏʀ Oᴄᴄᴜʀʀᴇᴅ: {exc}")
