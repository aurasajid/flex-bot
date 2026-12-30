"""
Add Due Balance command - Admin adds/reduces due balance on user accounts.
"""

from __future__ import annotations

import logging
from decimal import Decimal

from telethon import events

from config.settings import get_settings
from services.bot_operations import adjust_user_due

logger = logging.getLogger("UCBot.baki")


def register(client, prefix):
    """Register baki command."""

    @client.on(events.NewMessage(pattern=rf"^{prefix}baki\s+(.+)"))
    async def baki_handler(event):
        if event.sender_id not in get_settings().admin_ids:
            await event.respond("✗ Tʜɪs Cᴏᴍᴍᴀɴᴅ Is Fᴏʀ Aᴅᴍɪɴs Oɴʟʏ!")
            return

        try:
            args = event.pattern_match.group(1).strip().split()
            if len(args) == 2:
                amount = Decimal(args[0])
                user_id = int(args[1])
            elif len(args) == 1:
                if not event.is_reply:
                    await event.respond("✗ Pʟᴇᴀsᴇ Rᴇᴘʟʏ Tᴏ A Usᴇʀ's Mᴇssᴀɢᴇ Oʀ Pʀᴏᴠɪᴅᴇ Usᴇʀ ID!")
                    return
                amount = Decimal(args[0])
                replied_msg = await event.get_reply_message()
                user_id = replied_msg.sender_id
            else:
                await event.respond(f"✗ Usᴀɢᴇ: `{prefix}baki <amount> [user_id]`")
                return

            if amount == 0:
                await event.respond("✗ Aᴍᴏᴜɴᴛ Cᴀɴɴᴏᴛ Bᴇ Zᴇʀᴏ!")
                return

            res = adjust_user_due(
                user_id,
                "add",
                amount,
                operator=f"tg:{event.sender_id}",
                reason="Telegram baki adjustment",
            )
            if not res.get("ok"):
                await event.respond(f"✗ {res.get('error', 'Failed to update due balance.')}")
                return

            amount_text = f"+{amount}" if amount > 0 else str(amount)
            response = f"""
✓ Dᴜᴇ Bᴀʟᴀɴᴄᴇ Uᴘᴅᴀᴛᴇᴅ
▢ Dᴜᴇ Bᴀʟᴀɴᴄᴇ Aᴅᴅᴇᴅ    : {amount_text}
▢ Pʀᴇᴠɪᴏᴜs Dᴜᴇ Bᴀʟᴀɴᴄᴇ: {res['previous_due']:.2f}
▢ Nᴇᴡ Dᴜᴇ Bᴀʟᴀɴᴄᴇ     : {res['new_due']:.2f}
"""
            await event.respond(response)
        except Exception as exc:
            logger.error("Error in baki command: %s", exc, exc_info=True)
            await event.respond(f"✗ Eʀʀᴏʀ Oᴄᴄᴜʀʀᴇᴅ: {exc}")
