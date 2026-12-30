"""
Bakiclear command - Admin clears user's due balance.
"""

from __future__ import annotations

import logging

from telethon import events

from config.settings import get_settings
from firestoredb import get_user
from services.bot_operations import adjust_user_due
from services.templates import format_bd_time, format_unicode_money, render_transaction_message

logger = logging.getLogger("UCBot.bakiclear")


def register(client, prefix):
    """Register bakiclear command."""

    @client.on(events.NewMessage(pattern=rf"^{prefix}bakiclear$"))
    async def bakiclear_handler(event):
        if event.sender_id not in get_settings().admin_ids:
            await event.respond("✗ Tʜɪs Cᴏᴍᴍᴀɴᴅ Is Fᴏʀ Aᴅᴍɪɴs Oɴʟʏ!")
            return
        if not event.is_reply:
            await event.respond("✗ Pʟᴇᴀsᴇ Rᴇᴘʟʏ Tᴏ A Usᴇʀ's Mᴇssᴀɢᴇ Tᴏ Cʟᴇᴀʀ Tʜᴇɪʀ Dᴜᴇ Bᴀʟᴀɴᴄᴇ!")
            return

        try:
            replied_msg = await event.get_reply_message()
            target_user_id = replied_msg.sender_id
            user_data = get_user(target_user_id)
            if not user_data:
                await event.respond(f"✗ Usᴇʀ `{target_user_id}` ɪs ɴᴏᴛ ʀᴇɢɪsᴛᴇʀᴇᴅ ɪɴ ᴛʜᴇ ᴅᴀᴛᴀʙᴀsᴇ.")
                return

            if float(user_data.get("due_balance", 0.0)) <= 0:
                await event.respond(f"▣ **{user_data.get('name', 'Unknown')}** ʜᴀs ɴᴏ ᴅᴜᴇ ʙᴀʟᴀɴᴄᴇ ᴛᴏ ᴄʟᴇᴀʀ.")
                return

            res = adjust_user_due(
                target_user_id,
                "clear",
                0,
                operator=f"tg:{event.sender_id}",
                reason="Cleared via bakiclear command",
            )
            if not res.get("ok"):
                await event.respond(f"✗ {res.get('error', 'Failed to clear due balance.')}")
                return

            admin_user = await event.get_sender()
            admin_name = getattr(admin_user, "first_name", None) or "Admin"
            if getattr(admin_user, "last_name", None):
                admin_name += f" {admin_user.last_name}"

            msg = render_transaction_message(
                "due_cleared",
                {
                    "ordered_by": res["user_name"],
                    "user_id": str(target_user_id),
                    "operator": admin_name,
                    "time": format_bd_time(),
                    "amount": res["cleared_amount"],
                    "balance_information": f"{format_unicode_money(0)} ʙᴅᴛ ᴅᴜᴇ ʀᴇᴍᴀɪɴɪɴɢ",
                },
            )
            await event.respond(msg)
        except Exception as exc:
            logger.error("Error in bakiclear command: %s", exc, exc_info=True)
            await event.respond(f"✗ Eʀʀᴏʀ Oᴄᴄᴜʀʀᴇᴅ: {exc}")
