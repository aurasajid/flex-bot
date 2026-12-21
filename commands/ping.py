"""
Ping command - Shows bot response time and uptime.
"""

from __future__ import annotations

import time
from telethon import events

from config.settings import get_settings
from services.runtime import runtime


def register(client, prefix):
    """Register ping command."""

    def get_uptime() -> str:
        uptime_seconds = int(runtime.uptime_seconds())
        days = uptime_seconds // 86400
        hours = (uptime_seconds % 86400) // 3600
        minutes = (uptime_seconds % 3600) // 60
        seconds = uptime_seconds % 60
        if days > 0:
            return f"{days}d {hours}h {minutes}m {seconds}s"
        if hours > 0:
            return f"{hours}h {minutes}m {seconds}s"
        if minutes > 0:
            return f"{minutes}m {seconds}s"
        return f"{seconds}s"

    @client.on(events.NewMessage(pattern=rf"^{prefix}ping$"))
    async def ping_handler(event):
        """Handler for ping command."""
        try:
            start = time.time()
            msg = await event.respond("🏓 Cᴀʟᴄᴜʟᴀᴛɪɴɢ Pɪɴɢ...")
            ping_time = round((time.time() - start) * 1000)
            credit = get_settings().developer_credit

            ping_message = f"""```⌜ ʙᴏᴛ ꜱᴛᴀᴛᴜꜱ ⌟
────────────────
│ 🟢 ᴏɴʟɪɴᴇ
│ ⚡ ᴘɪɴɢ   : {ping_time} ᴍꜱ
│ ⏱ ᴜᴘᴛɪᴍᴇ : {get_uptime()}
│ 🛠 ᴅᴇᴠ    : {credit}```"""
            await msg.edit(ping_message)
        except Exception as exc:
            await event.respond(f"✗ Eʀʀᴏʀ: {exc}")
