"""
Auto Load Codes command - Admin replies to a message with Unipin codes to auto-load them
with automatic duplicate detection and prevention.
"""

from __future__ import annotations

import logging

from telethon import events

from config.settings import get_settings
from database.sqlite_db import get_code_count, product_exists
from services.bot_operations import import_stock_codes, parse_unipin_text

logger = logging.getLogger("UCBot.autoload")


def register(client, prefix):
    """Register autoload command."""

    @client.on(events.NewMessage(pattern=rf"^{prefix}autoload$"))
    async def autoload_handler(event):
        if event.sender_id not in get_settings().admin_ids:
            await event.respond("✗ Tʜɪs Cᴏᴍᴍᴀɴᴅ Is Fᴏʀ Aᴅᴍɪɴs Oɴʟʏ!")
            return
        if not event.is_reply:
            await event.respond("✗ Pʟᴇᴀsᴇ Rᴇᴘʟʏ Tᴏ A Mᴇssᴀɢᴇ Cᴏɴᴛᴀɪɴɪɴɢ Cᴏᴅᴇs!")
            return

        try:
            replied_msg = await event.get_reply_message()
            message_text = replied_msg.raw_text if replied_msg else ""
            if not message_text:
                await event.respond("✗ Tʜᴇ Rᴇᴘʟɪᴇᴅ Mᴇssᴀɢᴇ Dᴏᴇsɴ'ᴛ Cᴏɴᴛᴀɪɴ Aɴʏ Tᴇxᴛ!")
                return

            processing_msg = await event.respond("⇄ **Pʀᴏᴄᴇssɪɴɢ Cᴏᴅᴇs...**")
            parsed = parse_unipin_text(message_text)
            grouped = parsed["grouped"]
            unrecognized = parsed["unrecognized"]

            if not grouped and not unrecognized:
                await processing_msg.edit("✗ Nᴏ Vᴀʟɪᴅ Cᴏᴅᴇs Fᴏᴜɴᴅ Iɴ Tʜᴇ Mᴇssᴀɢᴇ!")
                return

            before_counts = {name: (get_code_count(name) or 0) for name in grouped if product_exists(name)}
            res = import_stock_codes(message_text, auto_detect=True, operator=f"tg:{event.sender_id}")
            if not res.get("ok"):
                await processing_msg.edit(f"✗ {res.get('error', 'Failed to import codes.')}")
                return

            lines = ["═══════════════════════\n**▢ Aᴜᴛᴏ-Lᴏᴀᴅ Cᴏᴍᴘʟᴇᴛᴇ**\n═══════════════════════\n"]
            for name, info in sorted(res.get("details", {}).items()):
                before = before_counts.get(name, 0)
                after = get_code_count(name) or 0
                lines.append(
                    f"✓ **{name}**: Added {info['added']}, Skipped {info['duplicates_skipped']} duplicate(s)\n"
                    f"   └ Sᴛᴏᴄᴋ: {before} → {after}"
                )

            if unrecognized:
                lines.append(f"\n▣ **Uɴʀᴇᴄᴏɢɴɪᴢᴇᴅ Cᴏᴅᴇs:** {len(unrecognized)}")

            lines.append("\n▰ **Sᴜᴍᴍᴀʀʏ:**")
            lines.append(f"✓ Tᴏᴛᴀʟ Lᴏᴀᴅᴇᴅ: {res['total_added']}")
            lines.append(f"♻ Dᴜᴘʟɪᴄᴀᴛᴇs Sᴋɪᴘᴘᴇᴅ: {res['duplicates_skipped']}")

            await processing_msg.edit("\n".join(lines))
        except Exception as exc:
            logger.error("Error in autoload command: %s", exc, exc_info=True)
            await event.respond(f"✗ Eʀʀᴏʀ Oᴄᴄᴜʀʀᴇᴅ: {exc}")
