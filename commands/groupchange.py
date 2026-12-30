"""
Group Change command - Admin updates user's group ID.
"""

from __future__ import annotations

import logging

from telethon import events

from config.settings import get_settings
from services.bot_operations import change_user_group

logger = logging.getLogger("UCBot.groupchange")


def register(client, prefix):
    """Register groupchange command."""

    @client.on(events.NewMessage(pattern=rf"^{prefix}groupchange(?:\s+(-?\d+))?$"))
    async def groupchange_handler(event):
        if event.sender_id not in get_settings().admin_ids:
            await event.respond("✗ Tʜɪs Cᴏᴍᴍᴀɴᴅ Is Fᴏʀ Aᴅᴍɪɴs Oɴʟʏ!")
            return
        if not event.is_reply:
            await event.respond("✗ Pʟᴇᴀsᴇ Rᴇᴘʟʏ Tᴏ A Usᴇʀ's Mᴇssᴀɢᴇ Tᴏ Uᴘᴅᴀᴛᴇ Tʜᴇɪʀ Gʀᴏᴜᴘ!")
            return

        try:
            replied_msg = await event.get_reply_message()
            user_id = replied_msg.sender_id
            if not user_id:
                await event.respond("✗ Cᴏᴜʟᴅ Nᴏᴛ Rᴇᴛʀɪᴇᴠᴇ Usᴇʀ ID!")
                return

            match = event.pattern_match
            new_group_id = match.group(1) if match.group(1) else str(event.chat_id)
            res = change_user_group(user_id, new_group_id, operator=f"tg:{event.sender_id}")
            if not res.get("ok"):
                await event.respond(f"▣ {res.get('error', 'Failed to update group.')}")
                return

            user = res["user"]
            response = f"""
Gʀᴏᴜᴘ Uᴘᴅᴀᴛᴇᴅ Sᴜᴄᴄᴇssғᴜʟʟʏ ✓
Cᴜʀʀᴇɴᴛʟʏ Lᴏᴄᴋᴇᴅ ɪɴ : `{res['new_group']}`

❒ **Nᴀᴍᴇ:** {user.get('name', 'Unknown')}
❒ **Usᴇʀ ID:** `{user_id}`
❒ **Pʀᴇᴠɪᴏᴜs Gʀᴏᴜᴘ:** `{res['previous_group']}`
❒ **Nᴇᴡ Gʀᴏᴜᴘ:** `{res['new_group']}`
"""
            await event.respond(response)
        except Exception as exc:
            logger.error("Error in groupchange command: %s", exc, exc_info=True)
            await event.respond(f"✗ Eʀʀᴏʀ Oᴄᴄᴜʀʀᴇᴅ: {exc}")
