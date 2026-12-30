"""
Duplicate Check command - Admin detects and removes duplicate Unipin codes safely.
"""

from __future__ import annotations

import logging

from telethon import events

from config.settings import get_settings
from services.bot_operations import cleanup_duplicate_codes

logger = logging.getLogger("UCBot.duplicatecheck")


def register(client, prefix):
    """Register duplicatecheck command."""

    @client.on(events.NewMessage(pattern=rf"^{prefix}duplicatecheck$"))
    async def duplicatecheck_handler(event):
        if event.sender_id not in get_settings().admin_ids:
            await event.respond("✗ Tʜɪs Cᴏᴍᴍᴀɴᴅ Is Fᴏʀ Aᴅᴍɪɴs Oɴʟʏ!")
            return

        status_msg = await event.respond("❒ **Sᴛᴀʀᴛɪɴɢ Dᴜᴘʟɪᴄᴀᴛᴇ Cʜᴇᴄᴋ...**")
        try:
            res = cleanup_duplicate_codes(category="unipin_uc", operator=f"tg:{event.sender_id}")
            removed = res.get("removed_count", 0)
            affected = res.get("affected_products", {})

            if removed > 0:
                lines = [
                    "✓ **DUPLICATE CHECK COMPLETED**",
                    "━━━━━━━━━━━━━━━━━━━━",
                    f"❒ **Tᴏᴛᴀʟ Dᴜᴘʟɪᴄᴀᴛᴇs Rᴇᴍᴏᴠᴇᴅ:** `{removed}`",
                    f"❒ **Pʀᴏᴅᴜᴄᴛs Aғғᴇᴄᴛᴇᴅ:** `{len(affected)}`",
                    "",
                ]
                for pname, cnt in sorted(affected.items()):
                    lines.append(f"❒ **{pname}:** `{cnt}` duplicate(s) removed")
                await status_msg.edit("\n".join(lines))
            else:
                await status_msg.edit(
                    "✓ **DUPLICATE CHECK COMPLETED**\n"
                    "━━━━━━━━━━━━━━━━━━━━\n\n"
                    "❒ **Nᴏ Dᴜᴘʟɪᴄᴀᴛᴇs Fᴏᴜɴᴅ!**\n"
                    "Aʟʟ Pʀᴏᴅᴜᴄᴛ Cᴏᴅᴇs Aʀᴇ Uɴɪǫᴜᴇ."
                )
        except Exception as exc:
            logger.error("Error in duplicatecheck command: %s", exc, exc_info=True)
            await status_msg.edit(f"✗ **Eʀʀᴏʀ:** `{exc}`")
