"""
Bank command - Shows active bank account details.
"""

from __future__ import annotations

from telethon import events

from services.bot_operations import get_active_payment_numbers


def register(client, prefix):
    """Register bank command."""

    @client.on(events.NewMessage(pattern=rf"^{prefix}bank$"))
    async def bank_handler(event):
        try:
            me = await client.get_me()
            bot_name = me.first_name if me and me.first_name else "Bot"
            bank_details = get_active_payment_numbers()["bank"]

            bank_message = f"""**{bot_name}'s**

🏦 **Bᴀɴᴋ Aᴄᴄᴏᴜɴᴛ Dᴇᴛᴀɪʟs:-**

{bank_details}"""
            await event.respond(bank_message)
        except Exception as exc:
            await event.respond(f"❌ Error: {exc}")
