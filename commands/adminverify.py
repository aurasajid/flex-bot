"""
Admin Verify Invoice command - Admins can check payment status
Does not interact with database, only queries ZiniPay API
"""

import logging
import os
from datetime import datetime

import httpx

logger = logging.getLogger("UCBot.adminverify")

def register(client, prefix):
    """Register adminverify command"""
    
    from telethon import events
    
    @client.on(events.NewMessage(pattern=rf'^{prefix}adminverify\s+(.+)$'))
    async def adminverify_handler(event):
        """Admin verify invoice command - Available only to admins"""
        
        try:
            # Get admin IDs from environment
            admin_ids_str = os.getenv('ADMIN_IDS', '').strip()
            
            if not admin_ids_str:
                await event.respond("✗ Aᴅᴍɪɴ Sʏsᴛᴇᴍ Nᴏᴛ Cᴏɴғɪɢᴜʀᴇᴅ!")
                print("❌ ERROR: ADMIN_IDS not set in environment")
                return
            
            # Parse admin IDs
            try:
                admin_ids = [int(id.strip()) for id in admin_ids_str.split(',') if id.strip()]
            except ValueError:
                await event.respond("✗ Iɴᴠᴀʟɪᴅ Aᴅᴍɪɴ Cᴏɴғɪɢᴜʀᴀᴛɪᴏɴ!")
                print("❌ ERROR: Invalid ADMIN_IDS format")
                return
            
            # Check if user is admin
            user_id = event.sender_id
            if user_id not in admin_ids:
                await event.respond("✗ Tʜɪs Cᴏᴍᴍᴀɴᴅ Is Oɴʟʏ Aᴠᴀɪʟᴀʙʟᴇ Tᴏ Aᴅᴍɪɴɪsᴛʀᴀᴛᴏʀs!")
                return
            
            # Extract invoice ID from command
            invoice_id = event.pattern_match.group(1).strip()
            
            if not invoice_id:
                await event.respond(
                    f"✗ Pʟᴇᴀsᴇ Pʀᴏᴠɪᴅᴇ Aɴ Iɴᴠᴏɪᴄᴇ ID!\n\n"
                    f"Usᴀɢᴇ: `{prefix}adminverify <invoice_id>`"
                )
                return
            
            # Send processing message
            processing_msg = await event.respond("⏳ Cʜᴇᴄᴋɪɴɢ Pᴀʏᴍᴇɴᴛ Sᴛᴀᴛᴜs... Pʟᴇᴀsᴇ Wᴀɪᴛ.")
            
            # Get API key from environment
            api_key = os.getenv('ZINIPAY_API_KEY', '').strip()
            
            if not api_key:
                await processing_msg.edit("✗ Pᴀʏᴍᴇɴᴛ Gᴀᴛᴇᴡᴀʏ Nᴏᴛ Cᴏɴғɪɢᴜʀᴇᴅ! Cᴏɴᴛᴀᴄᴛ Dᴇᴠᴇʟᴏᴘᴇʀ.")
                print("❌ ERROR: ZINIPAY_API_KEY not set in environment")
                return
            
            # Prepare verification request
            data = {
                'invoiceId': invoice_id
            }
            
            # API key in headers
            headers = {
                'zini-api-key': api_key,
                'Content-Type': 'application/json'
            }
            
            # Send verification request to ZiniPay API
            try:
                async with httpx.AsyncClient(timeout=30.0) as http_client:
                    response = await http_client.post(
                        "https://api.zinipay.com/v1/payment/verify",
                        json=data,
                        headers=headers,
                    )

                logger.info("Admin verify invoice=%s status=%s", invoice_id, response.status_code)
                
                # Check HTTP status code
                if response.status_code != 200:
                    await processing_msg.edit(
                        f"✗ Pᴀʏᴍᴇɴᴛ Vᴇʀɪғɪᴄᴀᴛɪᴏɴ Fᴀɪʟᴇᴅ!\n\n"
                        f"**Sᴛᴀᴛᴜs Cᴏᴅᴇ:** {response.status_code}\n"
                        f"**Iɴᴠᴏɪᴄᴇ ID:** `{invoice_id}`\n"
                        f"**Rᴇsᴘᴏɴsᴇ:** {response.text[:200]}"
                    )
                    print(f"❌ HTTP error {response.status_code}")
                    return
                
                # Parse API response
                payment_data = response.json()
                
                # Extract data from response
                cus_name = payment_data.get('cus_name', 'N/A')
                cus_email = payment_data.get('cus_email', 'N/A')
                amount = payment_data.get('amount', 0)
                invoice_id_resp = payment_data.get('invoice_id', invoice_id)
                val_id = payment_data.get('val_id', 'N/A')
                payment_method = payment_data.get('payment_method', 'N/A')
                provider = payment_data.get('provider', 'N/A')
                sender_number = payment_data.get('senderNumber', 'N/A')
                transaction_id = payment_data.get('transaction_id', 'N/A')
                status = payment_data.get('status', 'UNKNOWN')
                
                # Extract metadata
                metadata = payment_data.get('metadata', {})
                user_id = metadata.get('user_id', 'N/A')
                group_id = metadata.get('group_id', 'N/A')
                
                # Parse timestamps
                created_at = payment_data.get('createdAt', '')
                updated_at = payment_data.get('updatedAt', '')
                
                # Format timestamps
                def format_timestamp(timestamp_str):
                    if not timestamp_str:
                        return 'N/A'
                    try:
                        dt = datetime.fromisoformat(timestamp_str.replace('Z', '+00:00'))
                        return dt.strftime('%d %b %Y • %H:%M UTC')
                    except:
                        return timestamp_str
                
                created_formatted = format_timestamp(created_at)
                updated_formatted = format_timestamp(updated_at)
                
                # Format sender number with dash (01681953833 -> 01681-953833)
                def format_phone(phone):
                    if phone and phone != 'N/A' and len(phone) == 11:
                        return f"{phone[:5]}-{phone[5:]}"
                    return phone
                
                sender_number_formatted = format_phone(sender_number)
                
                # Determine status emoji
                status_emoji = {
                    'COMPLETED': '✓',
                    'PENDING': '⏳',
                    'CANCELLED': '✗',
                    'FAILED': '✗'
                }.get(status, '❓')
                
                # Format the response message
                response_message = f"""```
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
        💳 PᴀYMENT RᴇᴄᴇꞮᴘᴛ
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

👤 Cᴜsᴛᴏᴍᴇʀ Nᴀᴍᴇ   : {cus_name}
📧 Eᴍᴀɪʟ           : {cus_email}

💰 Aᴍᴏᴜɴᴛ Pᴀɪᴅ     : {amount} BDT
🏦 Pᴀʏᴍᴇɴᴛ Mᴇᴛʜᴏᴅ  : {payment_method}
🔌 Pʀᴏᴠɪᴅᴇʀ        : {provider}

📞 Sᴇɴᴅᴇʀ Nᴜᴍʙᴇʀ   : {sender_number_formatted}
🔁 Tʀᴀɴsᴀᴄᴛɪᴏɴ ID  : {transaction_id}

🧾 Iɴᴠᴏɪᴄᴇ ID      : {invoice_id_resp}
🔐 Vᴀʟɪᴅᴀᴛɪᴏɴ ID   : {val_id}

👥 Usᴇʀ ID         : {user_id}
👨‍👩‍👧‍👦 Gʀᴏᴜᴘ ID        : {group_id}

📅 Cʀᴇᴀᴛᴇᴅ Aᴛ      : {created_formatted}
🕒 Uᴘᴅᴀᴛᴇᴅ Aᴛ      : {updated_formatted}

{status_emoji} Pᴀʏᴍᴇɴᴛ Sᴛᴀᴛᴜs  : {status}
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
```"""
                
                # Send the formatted response
                await processing_msg.edit(response_message)
                
                # Success logging
                print(f"✅ Admin verification completed")
                print(f"   └─ Invoice: {invoice_id}")
                print(f"   └─ Status: {status}")
                print(f"   └─ Customer: {cus_name}")
                print(f"   └─ Amount: {amount} BDT")
                print(f"   └─ Transaction: {transaction_id}")
                
            except httpx.TimeoutException:
                await processing_msg.edit("✗ Pᴀʏᴍᴇɴᴛ Vᴇʀɪғɪᴄᴀᴛɪᴏɴ Tɪᴍᴇᴅ Oᴜᴛ. Pʟᴇᴀsᴇ Tʀʏ Aɢᴀɪɴ.")
                logger.warning("Timeout verifying invoice %s", invoice_id)

            except httpx.RequestError as req_error:
                await processing_msg.edit(f"✗ Nᴇᴛᴡᴏʀᴋ Eʀʀᴏʀ: {req_error}")
                logger.warning("Request error verifying invoice %s: %s", invoice_id, req_error)
                
            except json.JSONDecodeError as json_error:
                await processing_msg.edit(
                    f"✗ Iɴᴠᴀʟɪᴅ Rᴇsᴘᴏɴsᴇ Fʀᴏᴍ Pᴀʏᴍᴇɴᴛ Gᴀᴛᴇᴡᴀʏ.\n\n"
                    f"**Rᴇsᴘᴏɴsᴇ:** {response.text[:200]}"
                )
                print(f"❌ JSON decode error: {json_error}")
                print(f"❌ Response text: {response.text}")
                
            except KeyError as key_error:
                await processing_msg.edit(f"✗ Mɪssɪɴɢ Dᴀᴛᴀ Iɴ Rᴇsᴘᴏɴsᴇ: {str(key_error)}")
                print(f"❌ Key error: {key_error}")
                print(f"❌ Response data: {payment_data}")
                
        except Exception as e:
            await event.respond(f"✗ Uɴᴇxᴘᴇᴄᴛᴇᴅ Eʀʀᴏʀ: {str(e)}")
            print(f"❌ Error in adminverify command: {e}")
            import traceback
            traceback.print_exc()
