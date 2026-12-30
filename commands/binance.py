"""
Binance command - Shows active Binance ID.
"""

from __future__ import annotations

from telethon import events

from services.bot_operations import get_active_payment_numbers


def register(client, prefix):
    """Register binance command."""

    @client.on(events.NewMessage(pattern=rf"^{prefix}binance$"))
    async def binance_handler(event):
        try:
            me = await client.get_me()
            bot_name = me.first_name if me and me.first_name else "Bot"
            binance_id = get_active_payment_numbers()["binance"]

            binance_message = f"""**{bot_name}'s**

🟡 **Bɪɴᴀɴᴄᴇ ID:-**

`{binance_id}`"""
            await event.respond(binance_message)
        except Exception as exc:
            await event.respond(f"❌ Error: {exc}")
