"""
Alive command - Shows bot status with profile picture.
"""

from __future__ import annotations

import logging
from datetime import datetime

from zoneinfo import ZoneInfo
from telethon import events

from config.settings import get_settings
from services.runtime import runtime

logger = logging.getLogger("UCBot.alive")


def register(client, prefix):
    """Register alive command."""

    def get_uptime() -> str:
        uptime_seconds = int(runtime.uptime_seconds())
        hours = uptime_seconds // 3600
        minutes = (uptime_seconds % 3600) // 60
        seconds = uptime_seconds % 60
        return f"{hours}h {minutes}m {seconds}s"

    def get_bangladesh_datetime():
        bd_timezone = ZoneInfo("Asia/Dhaka")
        bd_time = datetime.now(bd_timezone)
        return bd_time.strftime("%d %B %Y"), bd_time.strftime("%I:%M:%S %p")

    @client.on(events.NewMessage(pattern=rf"^{prefix}alive$"))
    async def alive_handler(event):
        """Handler for alive command."""
        try:
            settings = get_settings()
            me = await client.get_me()
            bot_username = f"@{me.username}" if me.username else (me.first_name or settings.bot_name)
            bd_date, bd_time = get_bangladesh_datetime()
            photos = await client.get_profile_photos("me", limit=1)

            alive_message = f"""```「 🤖 𝗔𝗟𝗜𝗩𝗘 𝗦𝗧𝗔𝗧𝗨𝗦 」
✨ Bot Status      : ONLINE
⚡ Uptime          : {get_uptime()}
🚀 Performance     : Optimal
🧠 Intelligence    : Fully Active
🔐 Security        : Stable & Safe

💻 Server          : Connected
📡 Network         : Strong Signal

👑 Owner           : {bot_username}
🛠 Developer       : {settings.developer_credit}

📅 Date            : {bd_date}
⏰ Time            : {bd_time}

✅ Everything is working perfectly!```"""

            if photos:
                await event.respond(alive_message, file=photos[0])
            else:
                await event.respond(alive_message)

            try:
                await event.delete()
            except Exception:
                pass
        except Exception as exc:
            logger.error("Error in alive command: %s", exc)
            await event.respond(f"❌ Error: {exc}")
