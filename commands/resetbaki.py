"""
Reset Baki (Due) command - Pay off due balance using available balance.
"""

from __future__ import annotations

import logging

from telethon import events

from firestoredb import get_user
from services.bot_operations import reset_user_baki_from_balance

logger = logging.getLogger("UCBot.resetbaki")


def register(client, prefix):
    """Register resetbaki command."""

    @client.on(events.NewMessage(pattern=rf"^{prefix}resetbaki$"))
    async def resetbaki_handler(event):
        user_id = event.sender_id
        try:
            user_data = get_user(user_id)
            if not user_data:
                await event.respond(
                    "✗ **Usᴇʀ Nᴏᴛ Fᴏᴜɴᴅ**\n\n"
                    "Yᴏᴜ ᴀʀᴇ ɴᴏᴛ ʀᴇɢɪsᴛᴇʀᴇᴅ ɪɴ ᴛʜᴇ ᴅᴀᴛᴀʙᴀsᴇ."
                )
                return

            res = reset_user_baki_from_balance(user_id, operator=f"tg:{user_id}")
            if not res.get("ok"):
                await event.respond(f"✗ **{res.get('error', 'Unable to reset baki')}**")
                return

            success_message = f"""```
✓ Dᴜᴇ Rᴇsᴇᴛ Sᴜᴄᴄᴇssғᴜʟʟʏ
━━━━━━━━━━━━━━━━━━━━━━━━━
❏ Nᴀᴍᴇ    : {res['name']}
❏ Usᴇʀ ID : {user_id}

▢ PAYMENT DETAILS
━━━━━━━━━━━━━━━━━━━━━━━━━
❏ Pʀᴇᴠɪᴏᴜs Bᴀʟᴀɴᴄᴇ : {res['previous_balance']:,.2f} BDT
❏ Pʀᴇᴠɪᴏᴜs Dᴜᴇ Bᴀʟᴀɴᴄᴇ : {res['previous_due']:,.2f} BDT
❏ Pᴀʏᴍᴇɴᴛ Aᴍᴏᴜɴᴛ : {res['payment_amount']:,.2f} BDT

▢ UPDATED BALANCES
━━━━━━━━━━━━━━━━━━━━━━━━━
❏ Nᴇᴡ Bᴀʟᴀɴᴄᴇ : {res['new_balance']:,.2f} BDT
❏ Nᴇᴡ Dᴜᴇ Bᴀʟᴀɴᴄᴇ : {res['new_due']:,.2f} BDT
━━━━━━━━━━━━━━━━━━━━━━━━━
```"""
            await event.respond(success_message)
        except Exception as exc:
            logger.error("Error in resetbaki command: %s", exc, exc_info=True)
            await event.respond(f"✗ Eʀʀᴏʀ ᴏᴄᴄᴜʀʀᴇᴅ: {exc}")
