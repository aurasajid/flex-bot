"""
Set Due Limit command - Admin sets due limit for user accounts.
"""

from __future__ import annotations

import logging
from decimal import Decimal

from telethon import events

from config.settings import get_settings
from services.bot_operations import set_user_baki_limit

logger = logging.getLogger("UCBot.bakilimit")


def register(client, prefix):
    """Register bakilimit command."""

    @client.on(events.NewMessage(pattern=rf"^{prefix}bakilimit\s+(.+)"))
    async def bakilimit_handler(event):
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
                await event.respond(f"✗ Usᴀɢᴇ: `{prefix}bakilimit <amount> [user_id]`")
                return

            if amount < 0:
                await event.respond("✗ Dᴜᴇ Lɪᴍɪᴛ Cᴀɴɴᴏᴛ Bᴇ Nᴇɢᴀᴛɪᴠᴇ!")
                return

            res = set_user_baki_limit(
                user_id,
                amount,
                operator=f"tg:{event.sender_id}",
                reason="Telegram bakilimit command",
            )
            if not res.get("ok"):
                await event.respond(f"✗ {res.get('error', 'Failed to update due limit.')}")
                return

            response = f"""```
✓ Dᴜᴇ Lɪᴍɪᴛ Uᴘᴅᴀᴛᴇᴅ
▢ Pʀᴇᴠɪᴏᴜs Lɪᴍɪᴛ  : {res['previous_limit']:.2f}
▢ Cᴜʀʀᴇɴᴛ Dᴜᴇ Lɪᴍɪᴛ: {res['new_limit']:.2f}```"""
            await event.respond(response)
        except Exception as exc:
            logger.error("Error in bakilimit command: %s", exc, exc_info=True)
            await event.respond(f"✗ Eʀʀᴏʀ Oᴄᴄᴜʀʀᴇᴅ: {exc}")
