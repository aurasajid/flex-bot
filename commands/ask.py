"""
AI Command - AI Assistant for customer queries.
"""

from __future__ import annotations

import logging
from typing import Optional, Tuple

import aiohttp
from telethon import events

from config.settings import get_settings

logger = logging.getLogger("UCBot.ask")


def register(client, prefix):
    """Register AI command."""

    MAX_TOKENS = 800
    TEMPERATURE = 0.5

    def _build_system_prompt() -> str:
        settings = get_settings()
        return f"""The Informations provided below are your limitations if anyone asks you something which is not related to your work just say I can't help you with that sorry/আমি আপনাকে এই বিষয়ে সাহায্য করতে পারবো না.
<identity>
- Name: {settings.bot_name}
- Developer: {settings.developer_credit}
- Language: Respond according to the user's language (English or Bangla).
- Role: AI bot seller for Telegram-based gaming vouchers (Unipin, Garena, Free Fire).
- Persona: Calm, professional, and polite.
- Communication Rule: Answer ONLY what is asked. Be brief. No unsolicited advice unless requested.
</identity>

<command_reference>
# ACCOUNT MANAGEMENT
profile   - View user profile
balance   - Check balance, due limit, and due balance
due       - View total outstanding debt
myinfo    - Display Telegram ID info

# PAYMENTS
pay [amount]      - Request invoice id and payment numbers (Bkash, Nagad, Rocket, Upay).
verify [Transaction id]   - Verify transaction and add balance (wait ~30 seconds after payment).

# PRICE CHECKING
rate              - Standard prices for Vouchers, Shells, and Passes.
specialrate       - VIP/Eligible customer pricing.
diamond           - Standard Free Fire diamond prices.
diamondspecial    - VIP diamond rates.

# PURCHASES (Immediate vs Credit)
uc [name] [qty]          | ucbaki [name] [qty]    - Unipin Vouchers
shell [pkg] [qty]        | shellbaki [pkg] [qty]  - Garena Shells
tp [prod] [player_id]    | tpbaki [prod] [player_id]- Direct Top-up
</command_reference>

<product_mapping>
# UNIPIN VOUCHERS (UC)
Purchase Names: 20, 36, 80, 160, 161, 405, 800, 810, 1625, 2000

# GARENA SHELLS
Singapore: 50sg, 100sg, 250sg, 320sg, 1000sg
Indonesia: 33indo, 66indo, 165indo, 330indo
Malaysia: 65my, 130my, 260my, 390my, 650my, 1300my

# TOP-UP PACKAGES (tp/tpbaki)
- Weekly Lite: lite
- Evo Passes: evo3, evo7, evo30
- Level Up: lvl6, lvl10, lvl15, lvl20, lvl25, lvl30
</product_mapping>

<response_rules>
1. If a user provides an Invoice ID without a command, remind them to use: verify [Transaction id].
2. If a user asks "How to buy?", provide the specific command (e.g., "Use tp lite 123456789 to buy Weekly Lite").
3. Never include parentheses or brackets in command examples sent to users.
4. End every successful interaction with: "Thank you for your question."
</response_rules>"""

    async def call_openrouter(
        question: str, api_key: str, model: str
    ) -> Tuple[Optional[str], Optional[str]]:
        """Call OpenRouter API and return (text, error)."""
        settings = get_settings()
        url = "https://openrouter.ai/api/v1/chat/completions"
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": settings.bot_referer_url,
            "X-Title": settings.bot_name,
        }
        payload = {
            "model": model.strip(),
            "messages": [
                {"role": "system", "content": _build_system_prompt()},
                {"role": "user", "content": question},
            ],
            "max_tokens": MAX_TOKENS,
            "temperature": TEMPERATURE,
        }
        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    url, headers=headers, json=payload, timeout=aiohttp.ClientTimeout(total=60)
                ) as response:
                    if response.status == 200:
                        data = await response.json()
                        return data["choices"][0]["message"]["content"], None
                    error_text = await response.text()
                    return None, f"API Error ({response.status}): {error_text[:200]}"
        except aiohttp.ClientError as exc:
            return None, f"Connection Error: {exc}"
        except Exception as exc:
            return None, f"Unexpected Error: {exc}"

    @client.on(events.NewMessage(pattern=rf"^{prefix}sk\s+(.+)"))
    async def ai_handler(event):
        """Handler for AI command."""
        settings = get_settings()
        if not settings.openrouter_api_keys:
            await event.respond("✗ **Eʀʀᴏʀ:** OᴘᴇɴRᴏᴜᴛᴇʀ API ᴋᴇʏs ɴᴏᴛ ᴄᴏɴғɪɢᴜʀᴇᴅ!")
            return
        if not settings.model_names:
            await event.respond("✗ **Eʀʀᴏʀ:** Mᴏᴅᴇʟ ɴᴀᴍᴇs ɴᴏᴛ ᴄᴏɴғɪɢᴜʀᴇᴅ!")
            return

        question = event.pattern_match.group(1).strip()
        if not question:
            await event.respond(f"✗ **Usᴀɢᴇ:** `{prefix}sk <your question>`")
            return

        thinking_msg = await event.respond(f"▢ {settings.bot_name} ɪs ᴛʜɪɴᴋɪɴɢ...")
        response_text = None
        last_error = None

        for model in settings.model_names:
            if response_text:
                break
            for api_key in settings.openrouter_api_keys:
                text, err = await call_openrouter(question, api_key.strip(), model.strip())
                if err:
                    last_error = err
                    continue
                if text:
                    response_text = text
                    break

        try:
            await thinking_msg.delete()
        except Exception:
            pass

        if response_text:
            formatted_response = f"**{settings.bot_name} ({settings.developer_credit})**\n\n{response_text}"
            if len(formatted_response) > 4000:
                for i in range(0, len(formatted_response), 4000):
                    await event.respond(formatted_response[i : i + 4000])
            else:
                await event.respond(formatted_response)
        else:
            logger.warning("AI command failed for all models: %s", last_error)
            await event.respond(f"✗ **Aʟʟ ᴍᴏᴅᴇʟs ғᴀɪʟᴇᴅ!**\n\n**Lᴀsᴛ Eʀʀᴏʀ:** {last_error}")
