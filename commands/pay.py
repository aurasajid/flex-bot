"""
Pay command - Users can generate payment links to recharge their balance.
"""

from __future__ import annotations

import logging

import httpx
from telethon import events

from config.settings import get_settings
from firestoredb import get_user, set_user_latest_invoice

logger = logging.getLogger("UCBot.pay")


def register(client, prefix):
    """Register pay command."""

    @client.on(events.NewMessage(pattern=rf"^{prefix}pay\s+(.+)$"))
    async def pay_handler(event):
        """Pay command - Generate payment link for recharge."""
        try:
            amount_str = event.pattern_match.group(1).strip()
            try:
                amount = float(amount_str)
                if amount <= 0:
                    await event.respond("✗ Aᴍᴏᴜɴᴛ ᴍᴜsᴛ ʙᴇ ɢʀᴇᴀᴛᴇʀ ᴛʜᴀɴ 0!")
                    return
            except ValueError:
                await event.respond(
                    f"✗ Iɴᴠᴀʟɪᴅ ᴀᴍᴏᴜɴᴛ! Pʟᴇᴀsᴇ ᴇɴᴛᴇʀ ᴀ ᴠᴀʟɪᴅ ɴᴜᴍʙᴇʀ.\n\nExᴀᴍᴘʟᴇ: `{prefix}pay 100`"
                )
                return

            sender_id = event.sender_id
            sender = await event.get_sender()
            if hasattr(sender, "first_name"):
                name = sender.first_name or "Unknown"
                if getattr(sender, "last_name", None):
                    name += f" {sender.last_name}"
            else:
                name = "Unknown User"

            chat = await event.get_chat()
            group_name = getattr(chat, "title", "Unknown Group")
            current_group_id = str(event.chat_id)

            user_data = get_user(sender_id)
            if not user_data:
                await event.respond("✗ Yᴏᴜ ᴀʀᴇ ɴᴏᴛ ʀᴇɢɪsᴛᴇʀᴇᴅ! Pʟᴇᴀsᴇ ᴄᴏɴᴛᴀᴄᴛ ᴀɴ ᴀᴅᴍɪɴ ᴛᴏ ᴀᴅᴅ ʏᴏᴜ.")
                return

            if user_data.get("group_id", "") != current_group_id:
                await event.respond("Pʟᴇᴀsᴇ ɢᴏ ᴛᴏ ᴛʜᴇ ɢʀᴏᴜᴘ ʏᴏᴜ ᴀʀᴇ ᴀᴜᴛʜᴏʀɪᴢᴇᴅ ɪɴ!")
                return

            settings = get_settings()
            if not settings.zinipay_api_key:
                await event.respond("✗ Pᴀʏᴍᴇɴᴛ sʏsᴛᴇᴍ ɪs ɴᴏᴛ ᴄᴏɴғɪɢᴜʀᴇᴅ! Pʟᴇᴀsᴇ ᴄᴏɴᴛᴀᴄᴛ ᴀɴ ᴀᴅᴍɪɴ.")
                return

            from services.bot_operations import get_active_payment_numbers
            nums = get_active_payment_numbers()

            payload = {
                "cus_name": f"({group_name}) ({name})",
                "cus_email": settings.zinipay_cus_email,
                "amount": str(amount),
                "redirect_url": settings.zinipay_redirect_url,
                "cancel_url": settings.zinipay_cancel_url,
                "webhook_url": settings.zinipay_webhook_url,
                "metadata": {
                    "user_id": str(sender_id),
                    "group_id": current_group_id,
                },
            }
            headers = {
                "zini-api-key": settings.zinipay_api_key,
                "Content-Type": "application/json",
            }

            async with httpx.AsyncClient(timeout=30.0) as http_client:
                response = await http_client.post(
                    "https://api.zinipay.com/v1/payment/create",
                    json=payload,
                    headers=headers,
                )
                response_data = response.json()

            if response_data.get("status") and response_data.get("payment_url"):
                payment_url = response_data["payment_url"]
                invoice_id = payment_url.split("/")[-1]

                if not set_user_latest_invoice(sender_id, invoice_id):
                    await event.respond(
                        "▣ Pᴀʏᴍᴇɴᴛ ʟɪɴᴋ ᴄʀᴇᴀᴛᴇᴅ ʙᴜᴛ ғᴀɪʟᴇᴅ ᴛᴏ sᴛᴏʀᴇ ɪɴᴠᴏɪᴄᴇ. Pʟᴇᴀsᴇ ᴄᴏɴᴛᴀᴄᴛ ᴀᴅᴍɪɴ."
                    )
                    return

                response_msg = f"""☑ Iᴠᴏɪᴄᴇ Dᴇᴛᴀɪʟs
━━━━━━━━━━━━━━━
➤ Iɴᴠᴏɪᴄᴇ Iᴅ : `{invoice_id}`
➤ Aᴍᴏᴜɴᴛ     : {amount} BDT

▢ Pᴀʏᴍᴇɴᴛ Mᴇᴛʜᴏᴅ
━━━━━━━━━━━━━━━
➭ Bᴋᴀsʜ : {nums['bkash']}❑
➭ Nᴀɢᴀᴅ : {nums['nagad']}❑
➭ Rᴏᴄᴋᴇᴛ : {nums['rocket']}❑
➭ Uᴘᴀʏ : {nums['upay']}❑

▣ Nᴏᴛᴇ:-
Aғᴛᴇʀ Sᴇɴᴅ ᴍᴏɴᴇʏ/Cᴀsʜ ɪɴ,ᴡᴀɪᴛ ᴀᴛʟᴇᴀsᴛ 20 sᴇᴄᴏɴᴅs,Bᴇғᴏʀᴇ sᴇɴᴅɪɴɢ ᴛʜᴇ ᴠᴇʀɪғʏ ᴄᴏᴍᴍᴀɴᴅ.
```Exᴀᴍᴘʟᴇ : {prefix}verify (Transaction id)```"""
                await event.respond(response_msg)
            else:
                error_msg = response_data.get("message", "Unknown error occurred")
                await event.respond(f"✗ Fᴀɪʟᴇᴅ ᴛᴏ ɢᴇɴᴇʀᴀᴛᴇ ᴘᴀʏᴍᴇɴᴛ ʟɪɴᴋ!\n\n**Eʀʀᴏʀ:** {error_msg}")
                logger.warning("ZiniPay create failed for user=%s: %s", sender_id, error_msg)

        except httpx.TimeoutException:
            await event.respond("✗ Pᴀʏᴍᴇɴᴛ ʀᴇǫᴜᴇsᴛ ᴛɪᴍᴇᴅ ᴏᴜᴛ! Pʟᴇᴀsᴇ ᴛʀʏ ᴀɢᴀɪɴ.")
        except httpx.RequestError as exc:
            logger.error("Network error in pay command: %s", exc)
            await event.respond("✗ Nᴇᴛᴡᴏʀᴋ ᴇʀʀᴏʀ ᴏᴄᴄᴜʀʀᴇᴅ! Pʟᴇᴀsᴇ ᴛʀʏ ᴀɢᴀɪɴ ʟᴀᴛᴇʀ.")
        except Exception as exc:
            logger.error("Error in pay command: %s", exc, exc_info=True)
            await event.respond(f"✗ Eʀʀᴏʀ ᴏᴄᴄᴜʀʀᴇᴅ: {exc}")
