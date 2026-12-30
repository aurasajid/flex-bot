"""
Number command - Shows all active payment gateway numbers.
"""

from __future__ import annotations

from telethon import events

from services.bot_operations import get_active_payment_numbers


def register(client, prefix):
    """Register number command."""

    @client.on(events.NewMessage(pattern=rf"^{prefix}number$"))
    async def number_handler(event):
        """Handler for number command (access controlled by Admin Panel required_permission)."""
        try:
            nums = get_active_payment_numbers()
            numbers_message = f"""
Bᴋᴀsʜ
━━━━━━━━━━━━━━
➤ {nums['bkash']}

Nᴀɢᴀᴅ
━━━━━━━━━━━━━━
➤ {nums['nagad']}

Rᴏᴄᴋᴇᴛ
━━━━━━━━━━━━━━
➤ {nums['rocket']}

Uᴘᴀʏ
━━━━━━━━━━━━━━
➤ {nums['upay']}

Bɪɴᴀɴᴄᴇ
━━━━━━━━━━━━━━
➤ `{nums['binance']}`"""

            await event.respond(numbers_message)
            try:
                await event.delete()
            except Exception:
                pass
        except Exception as exc:
            await event.respond(f"✗ Eʀʀᴏʀ: {exc}")
