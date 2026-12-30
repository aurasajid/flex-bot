"""
Add Balance command - Admin adds or deducts balance on user accounts.
"""

from __future__ import annotations

import logging
from decimal import Decimal

from telethon import events

from config.settings import get_settings
from services.bot_operations import adjust_user_balance
from services.templates import format_bd_time, render_transaction_message

logger = logging.getLogger("UCBot.addbalance")


def register(client, prefix):
    """Register addbalance command."""

    @client.on(events.NewMessage(pattern=rf"^{prefix}addbalance\s+(.+)"))
    async def addbalance_handler(event):
        """Add or deduct balance command - Admin only."""
        admin_ids = get_settings().admin_ids
        if not admin_ids:
            await event.respond("✗ Nᴏ ᴀᴅᴍɪɴs ᴀʀᴇ ᴄᴏɴғɪɢᴜʀᴇᴅ. Cᴏɴᴛᴀᴄᴛ ᴅᴇᴠ!")
            return
        if event.sender_id not in admin_ids:
            await event.respond("✗Aᴄᴄᴇss ᴅᴇɴɪᴇᴅ! Yᴏᴜ ᴀʀᴇ ɴᴏᴛ ᴀɴ ᴀᴅᴍɪɴ.")
            return

        try:
            args = event.pattern_match.group(1).strip().split()
            if len(args) == 2:
                try:
                    amount = Decimal(args[0])
                    user_id = int(args[1])
                except Exception:
                    await event.respond(
                        f"✗Iɴᴠᴀʟɪᴅ ғᴏʀᴍᴀᴛ Usᴇ: `{prefix}addbalance <amount> <user_id>` ᴏʀ ʀᴇᴘʟʏ."
                    )
                    return
            elif len(args) == 1:
                if not event.is_reply:
                    await event.respond("❏ Pʟᴇᴀsᴇ ʀᴇᴘʟʏ ᴛᴏ ᴀ ᴜsᴇʀs ᴍᴇssᴀɢᴇ!")
                    return
                try:
                    amount = Decimal(args[0])
                except Exception:
                    await event.respond("✗ Iɴᴠᴀʟɪᴅ ᴀᴍᴏᴜɴᴛ ᴘʟᴇᴀsᴇ ᴇɴᴛᴇʀ ᴀ ᴠᴀʟɪᴅ ᴀᴍᴏᴜɴᴛ.")
                    return
                replied_msg = await event.get_reply_message()
                user_id = replied_msg.sender_id
            else:
                await event.respond("❏ Pʟᴇᴀsᴇ ʀᴇᴘʟʏ ᴛᴏ ᴀ ᴜsᴇʀs ᴍᴇssᴀɢᴇ!")
                return

            if amount == 0:
                await event.respond("✗ Aᴍᴏᴜɴᴛ ᴄᴀɴ'ᴛ ʙᴇ ᴢᴇʀᴏ!")
                return

            sender = await event.get_sender()
            op_name = getattr(sender, "first_name", None) or f"Admin({event.sender_id})"

            mode = "add" if amount > 0 else "deduct"
            res = adjust_user_balance(
                user_id,
                mode,
                abs(amount),
                operator=f"tg:{event.sender_id}",
                reason="Telegram admin adjustment",
                allow_negative=True,
            )
            if not res.get("ok"):
                await event.respond(f"✗ {res.get('error', 'Failed to update balance!')}")
                return

            tpl_key = "balance_addition" if amount > 0 else "balance_deduction"
            msg = render_transaction_message(
                tpl_key,
                {
                    "ordered_by": res["user_name"],
                    "user_id": str(user_id),
                    "operator": op_name,
                    "time": format_bd_time(),
                    "amount": abs(amount),
                    "previous_balance": res["previous_balance"],
                    "remaining_balance": res["new_balance"],
                    "reason": "Telegram admin adjustment",
                },
            )
            await event.respond(msg)
        except Exception as exc:
            logger.error("Error in addbalance command: %s", exc, exc_info=True)
            await event.respond(f"✗Eʀʀᴏʀ ᴏᴄᴄᴜʀᴇᴅ! {exc}")
