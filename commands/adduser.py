"""
Signup command - Admin adds users by replying to their message.
"""

from __future__ import annotations

import logging

from telethon import events

from config.settings import get_settings
from services.bot_operations import signup_user

logger = logging.getLogger("UCBot.signup")


def register(client, prefix):
    """Register signup command."""

    @client.on(events.NewMessage(pattern=rf"^{prefix}signup$"))
    async def signup_handler(event):
        """Signup command - Admin only."""
        admin_ids = get_settings().admin_ids
        if not admin_ids:
            await event.respond("✗ Nᴏ Aᴅᴍɪɴs Cᴏɴғɪɢᴜʀᴇᴅ!")
            return
        if event.sender_id not in admin_ids:
            await event.respond("✗ Tʜɪs Cᴏᴍᴍᴀɴᴅ Is Fᴏʀ Aᴅᴍɪɴs Oɴʟʏ!")
            return
        if not event.is_reply:
            await event.respond("✗ Pʟᴇᴀsᴇ Rᴇᴘʟʏ Tᴏ A Usᴇʀ's Mᴇssᴀɢᴇ Tᴏ Aᴅᴅ Tʜᴇᴍ!")
            return

        try:
            replied_msg = await event.get_reply_message()
            user_id = replied_msg.sender_id
            user = await replied_msg.get_sender()

            if hasattr(user, "first_name"):
                name = user.first_name or "Unknown"
                if getattr(user, "last_name", None):
                    name += f" {user.last_name}"
            else:
                name = "Unknown User"
            username = getattr(user, "username", "") or ""
            group_id = str(event.chat_id)

            res = signup_user(
                user_id=user_id,
                name=name,
                username=username,
                group_id=group_id,
                operator=f"tg:{event.sender_id}",
            )
            if res.get("exists"):
                await event.respond(f"▣ Usᴇʀ **{name}** (`{user_id}`) Aʟʀᴇᴀᴅʏ Exɪsᴛs Iɴ Tʜᴇ Dᴀᴛᴀʙᴀsᴇ!")
                return
            if not res.get("ok"):
                await event.respond(f"✗ {res.get('error', 'Failed to add user!')}")
                return

            response = f"""
✓ Usᴇʀ Sᴜᴄᴄᴇssғᴜʟʟʏ Sɪɢɴᴇᴅ Uᴘ Tᴏ Tʜᴇ Bᴏᴛ
Gʀᴏᴜᴘ Lᴏᴄᴋᴇᴅ Iɴ:- `{group_id}`
▪ **Nᴀᴍᴇ:** {name}
▪ **Usᴇʀ ID:** `{user_id}`
▪ **Gʀᴏᴜᴘ ID:** `{group_id}`
▪ **Bᴀʟᴀɴᴄᴇ:** 0.0
▪ **Sᴛᴀᴛᴜs:** Regular
"""
            await event.respond(response)
        except Exception as exc:
            logger.error("Signup command error: %s", exc, exc_info=True)
            await event.respond(f"✗ Eʀʀᴏʀ Oᴄᴄᴜʀʀᴇᴅ: {exc}")
