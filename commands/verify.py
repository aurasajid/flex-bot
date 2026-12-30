"""
Verify Invoice command - Users verify payment invoices with SMS verification
Thread-safe and handles multiple concurrent verifications
"""

import json
import logging
import re

import httpx

from config.settings import get_settings
from database.sqlite_db import add_transaction_sync
from firestoredb import (
    delete_user_latest_invoice,
    get_user,
    get_user_latest_invoice,
)
from services.bot_operations import adjust_user_balance
from services.templates import format_bd_time, render_transaction_message

logger = logging.getLogger("UCBot.verify")

# Dictionary to track users currently processing verification
# Key: user_id, Value: True
processing_users = {}

def detect_gateway_code(transaction_id):
    """
    Detect gateway code based on transaction ID pattern
    
    NAGAD: 8 characters (mixed numbers and uppercase letters)
    ROCKET: 10 digits (only numbers) - Gateway: 16216
    bKash: 10 characters (mixed numbers and uppercase letters)
    
    Returns: tuple (gateway_code_for_api, gateway_name_for_display) or (None, None) if pattern doesn't match
    """
    # Remove any whitespace
    transaction_id = transaction_id.strip()
    
    # ROCKET: Exactly 10 digits - Gateway Code: 16216
    if re.match(r'^\d{10}$', transaction_id):
        return ('16216', 'ROCKET')
    
    # NAGAD: Exactly 8 characters (alphanumeric uppercase)
    if re.match(r'^[A-Z0-9]{8}$', transaction_id):
        return ('NAGAD', 'NAGAD')
    
    # bKash: Exactly 10 characters (alphanumeric uppercase)
    if re.match(r'^[A-Z0-9]{10}$', transaction_id):
        return ('bKash', 'bKash')
    
    return (None, None)

def register(client, prefix):
    """Register verify command"""
    
    from telethon import events
    
    @client.on(events.NewMessage(pattern=rf'^{prefix}verify\s+(.+)$'))
    async def verify_handler(event):
        """Verify invoice command - Available to all users"""
        
        user_id = event.sender_id
        
        try:
            # ✅ CHECK: Verify user is sending from their registered group
            user_data = get_user(user_id)
            
            if not user_data:
                await event.respond(
                    "✗ **Usᴇʀ Nᴏᴛ Rᴇɢɪsᴛᴇʀᴇᴅ!**\n\n"
                    "Yᴏᴜ ᴀʀᴇ ɴᴏᴛ ʀᴇɢɪsᴛᴇʀᴇᴅ ɪɴ ᴛʜᴇ sʏsᴛᴇᴍ.\n"
                    "Pʟᴇᴀsᴇ ᴄᴏɴᴛᴀᴄᴛ ᴀᴅᴍɪɴ ᴛᴏ ʀᴇɢɪsᴛᴇʀ ʏᴏᴜʀ ᴀᴄᴄᴏᴜɴᴛ."
                )
                print(f"❌ Unregistered user {user_id} attempted to verify")
                return
            
            # Get user's registered group_id
            registered_group_id = user_data.get('group_id', '').strip()
            
            # Get the chat/group where command was sent
            current_chat_id = str(event.chat_id)
            
            # Check if command is from the registered group
            if registered_group_id and current_chat_id != registered_group_id:
                await event.respond(
                    "✗ **Uɴᴀᴜᴛʜᴏʀɪᴢᴇᴅ Gʀᴏᴜᴘ!**\n\n"
                    "Yᴏᴜ ᴄᴀɴ ᴏɴʟʏ ᴠᴇʀɪғʏ ɪɴᴠᴏɪᴄᴇs ғʀᴏᴍ ʏᴏᴜʀ ʀᴇɢɪsᴛᴇʀᴇᴅ ɢʀᴏᴜᴘ.\n\n"
                    f"**Yᴏᴜʀ Rᴇɢɪsᴛᴇʀᴇᴅ Gʀᴏᴜᴘ ID:** `{registered_group_id}`\n"
                    f"**Cᴜʀʀᴇɴᴛ Cʜᴀᴛ ID:** `{current_chat_id}`"
                )
                print(f"❌ User {user_id} tried to verify from wrong group")
                print(f"   └─ Registered Group: {registered_group_id}")
                print(f"   └─ Current Chat: {current_chat_id}")
                return
            
            # ✅ CHECK: Is this user already processing a verification?
            if user_id in processing_users:
                await event.respond(
                    "▣ **Vᴇʀɪғɪᴄᴀᴛɪᴏɴ Iɴ Pʀᴏɢʀᴇss!**\n\n"
                    "Yᴏᴜ ᴀʟʀᴇᴀᴅʏ ʜᴀᴠᴇ ᴀ ᴠᴇʀɪғɪᴄᴀᴛɪᴏɴ ʀᴇǫᴜᴇsᴛ ʙᴇɪɴɢ ᴘʀᴏᴄᴇssᴇᴅ.\n"
                    "Pʟᴇᴀsᴇ ᴡᴀɪᴛ ғᴏʀ ɪᴛ ᴛᴏ ᴄᴏᴍᴘʟᴇᴛᴇ ʙᴇғᴏʀᴇ sᴜʙᴍɪᴛᴛɪɴɢ ᴀɴᴏᴛʜᴇʀ."
                )
                print(f"⚠️ User {user_id} tried to verify while already processing")
                return
            
            # Extract transaction ID from command
            transaction_id = event.pattern_match.group(1).strip()
            
            if not transaction_id:
                await event.respond(
                    "✗ Tʀᴀɴsᴀᴄᴛɪᴏɴ ID ᴄᴀɴɴᴏᴛ ʙᴇ ᴇᴍᴘᴛʏ!\n\n"
                    "**Usᴀɢᴇ:** `/verify <transactionId>`\n\n"
                    "**Exᴀᴍᴘʟᴇ:** `/verify CLR7HVCB3X`"
                )
                return
            
            # Check unclaimed manual MFS TRX pool FIRST (any registered customer can use a TRX ID once)
            try:
                from services.manual_tx import claim_manual_transaction, find_duplicate_trx
                manual_match = find_duplicate_trx(transaction_id)
                if manual_match:
                    claim_res = claim_manual_transaction(transaction_id, user_id, operator="telegram_verify")
                    if claim_res.get("ok"):
                        await event.respond(claim_res["receipt"])
                        return
                    if claim_res.get("already_used"):
                        dup_msg = render_transaction_message(
                            "duplicate_trx_warning",
                            {"transaction_id": transaction_id},
                        )
                        await event.respond(dup_msg)
                        return
                    await event.respond(f"✗ {claim_res.get('error', 'Transaction ID is not available.')}")
                    return
            except Exception as manual_exc:
                logger.warning("Manual TRX pool lookup error for %s: %s", transaction_id, manual_exc)

            # Detect gateway code from transaction ID pattern
            gateway_result = detect_gateway_code(transaction_id)
            gateway_code, gateway_name = gateway_result
            
            if not gateway_code:
                await event.respond(
                    f"✗ Iɴᴠᴀʟɪᴅ ᴛʀᴀɴsᴀᴄᴛɪᴏɴ ID ғᴏʀᴍᴀᴛ: `{transaction_id}`\n\n"
                    "**Sᴜᴘᴘᴏʀᴛᴇᴅ ғᴏʀᴍᴀᴛs:**\n"
                    "• **NAGAD:** 8 ᴄʜᴀʀᴀᴄᴛᴇʀs (ᴇ.ɢ., 74QMZUNS)\n"
                    "• **ROCKET:** 10 ᴅɪɢɪᴛs (ᴇ.ɢ., 6020344003)\n"
                    "• **bKash:** 10 ᴄʜᴀʀᴀᴄᴛᴇʀs (ᴇ.ɢ., CLL3BPFKW5)"
                )
                return
            
            # ✅ LOCK: Mark this user as processing
            processing_users[user_id] = True
            print(f"🔒 User {user_id} verification locked")
            
            # Get the latest invoice ID for this user
            invoice_id = get_user_latest_invoice(user_id)
            
            if not invoice_id:
                await event.respond(
                    "✗ **Nᴏ Pᴇɴᴅɪɴɢ Iɴᴠᴏɪᴄᴇ Fᴏᴜɴᴅ!**\n\n"
                    "Yᴏᴜ ᴅᴏɴ'ᴛ ʜᴀᴠᴇ ᴀɴʏ ᴘᴇɴᴅɪɴɢ ɪɴᴠᴏɪᴄᴇ ᴛᴏ ᴠᴇʀɪғʏ.\n"
                    "Pʟᴇᴀsᴇ ᴄʀᴇᴀᴛᴇ ᴀ ᴘᴀʏᴍᴇɴᴛ ғɪʀsᴛ."
                )
                print(f"❌ User {user_id} has no latest invoice")
                return
            
            # Send processing message
            processing_msg = await event.respond(
                f"⏳ Vᴇʀɪғʏɪɴɢ SMS ᴛʀᴀɴsᴀᴄᴛɪᴏɴ...\n\n"
                f"**Gᴀᴛᴇᴡᴀʏ:** {gateway_name}\n"
                f"**Tʀᴀɴsᴀᴄᴛɪᴏɴ ID:** `{transaction_id}`\n"
                f"**Iɴᴠᴏɪᴄᴇ ID:** `{invoice_id}`"
            )
            
            # STEP 1: Verify SMS transaction first
            try:
                sms_verify_data = {
                    'transactionId': transaction_id,
                    'gatewayCode': gateway_code,
                    'invoiceId': invoice_id
                }
                
                sms_verify_headers = {
                    'Content-Type': 'application/json',
                    'Accept': 'application/json, text/plain, */*'
                }
                
                logger.info("SMS verification request user=%s gateway=%s invoice=%s", user_id, gateway_code, invoice_id)

                async with httpx.AsyncClient(timeout=30.0) as http_client:
                    sms_response = await http_client.post(
                        "https://api.zinipay.com/v1/manual/verifySms",
                        json=sms_verify_data,
                        headers=sms_verify_headers,
                    )

                logger.info("SMS verification response status=%s", sms_response.status_code)
                sms_result = sms_response.json()
                
                # Check if SMS verification was successful
                if not sms_result.get('success', False):
                    error_message = sms_result.get('message', 'Unknown error')
                    
                    # Handle different error messages (DO NOT DELETE INVOICE)
                    if 'already used' in error_message.lower():
                        await processing_msg.edit(
                            f"✗ **Tʀᴀɴsᴀᴄᴛɪᴏɴ Aʟʀᴇᴀᴅʏ Usᴇᴅ!**\n\n"
                            f"Tʜɪs ᴛʀᴀɴsᴀᴄᴛɪᴏɴ ID ʜᴀs ᴀʟʀᴇᴀᴅʏ ʙᴇᴇɴ ᴠᴇʀɪғɪᴇᴅ.\n\n"
                            f"**Tʀᴀɴsᴀᴄᴛɪᴏɴ ID:** `{transaction_id}`\n"
                            f"**Gᴀᴛᴇᴡᴀʏ:** {gateway_name}\n\n"
                            f"▪ Yᴏᴜʀ ɪɴᴠᴏɪᴄᴇ ɪs sᴛɪʟʟ ᴀᴄᴛɪᴠᴇ. Usᴇ ᴀ ᴅɪғғᴇʀᴇɴᴛ ᴛʀᴀɴsᴀᴄᴛɪᴏɴ ID."
                        )
                    elif 'not matched' in error_message.lower() or 'not found' in error_message.lower():
                        await processing_msg.edit(
                            f"✗ **Tʀᴀɴsᴀᴄᴛɪᴏɴ Nᴏᴛ Mᴀᴛᴄʜᴇᴅ!**\n\n"
                            f"Tʜᴇ ᴛʀᴀɴsᴀᴄᴛɪᴏɴ ID ᴅᴏᴇs ɴᴏᴛ ᴍᴀᴛᴄʜ ᴏᴜʀ ʀᴇᴄᴏʀᴅs.\n\n"
                            f"**Tʀᴀɴsᴀᴄᴛɪᴏɴ ID:** `{transaction_id}`\n"
                            f"**Gᴀᴛᴇᴡᴀʏ:** {gateway_name}\n\n"
                            f"▪ Pʟᴇᴀsᴇ ᴄʜᴇᴄᴋ ʏᴏᴜʀ ᴛʀᴀɴsᴀᴄᴛɪᴏɴ ID ᴀɴᴅ ᴛʀʏ ᴀɢᴀɪɴ."
                        )
                    else:
                        await processing_msg.edit(
                            f"✗ **SMS Vᴇʀɪғɪᴄᴀᴛɪᴏɴ Fᴀɪʟᴇᴅ!**\n\n"
                            f"**Eʀʀᴏʀ:** {error_message}\n\n"
                            f"**Tʀᴀɴsᴀᴄᴛɪᴏɴ ID:** `{transaction_id}`\n"
                            f"**Gᴀᴛᴇᴡᴀʏ:** {gateway_name}\n\n"
                            f"▪ Yᴏᴜʀ ɪɴᴠᴏɪᴄᴇ ɪs sᴛɪʟʟ ᴀᴄᴛɪᴠᴇ. Pʟᴇᴀsᴇ ᴛʀʏ ᴀɢᴀɪɴ."
                        )
                    
                    print(f"❌ SMS verification failed: {error_message}")
                    print(f"   └─ Invoice NOT deleted (error case)")
                    return
                
                print(f"✅ SMS verification successful!")
                
            except httpx.TimeoutException:
                await processing_msg.edit(
                    "✗ SMS ᴠᴇʀɪғɪᴄᴀᴛɪᴏɴ ᴛɪᴍᴇᴅ ᴏᴜᴛ. Pʟᴇᴀsᴇ ᴛʀʏ ᴀɢᴀɪɴ.\n\n"
                    "▪ Yᴏᴜʀ ɪɴᴠᴏɪᴄᴇ ɪs sᴛɪʟʟ ᴀᴄᴛɪᴠᴇ."
                )
                logger.warning("Timeout during SMS verification user=%s", user_id)
                return

            except httpx.RequestError as req_error:
                await processing_msg.edit(
                    f"✗ Nᴇᴛᴡᴏʀᴋ ᴇʀʀᴏʀ ᴅᴜʀɪɴɢ SMS ᴠᴇʀɪғɪᴄᴀᴛɪᴏɴ: {req_error}\n\n"
                    f"▪ Yᴏᴜʀ ɪɴᴠᴏɪᴄᴇ ɪs sᴛɪʟʟ ᴀᴄᴛɪᴠᴇ."
                )
                logger.warning("Request error during SMS verification: %s", req_error)
                return

            except (json.JSONDecodeError, ValueError) as json_error:
                await processing_msg.edit(
                    "✗ Iɴᴠᴀʟɪᴅ ʀᴇsᴘᴏɴsᴇ ғʀᴏᴍ SMS ᴠᴇʀɪғɪᴄᴀᴛɪᴏɴ ɢᴀᴛᴇᴡᴀʏ.\n\n"
                    "▪ Yᴏᴜʀ ɪɴᴠᴏɪᴄᴇ ɪs sᴛɪʟʟ ᴀᴄᴛɪᴠᴇ."
                )
                logger.error("JSON decode error in SMS verification: %s", json_error)
                return
            
            # STEP 2: Delete invoice immediately after SMS verification success
            await processing_msg.edit("⏳ Pʀᴏᴄᴇssɪɴɢ ᴘᴀʏᴍᴇɴᴛ ᴠᴇʀɪғɪᴄᴀᴛɪᴏɴ...")
            
            if not delete_user_latest_invoice(user_id):
                await processing_msg.edit(
                    "✗ Fᴀɪʟᴇᴅ ᴛᴏ ᴘʀᴏᴄᴇss ɪɴᴠᴏɪᴄᴇ! Pʟᴇᴀsᴇ ᴄᴏɴᴛᴀᴄᴛ ᴀᴅᴍɪɴ.\n\n"
                    f"**Iɴᴠᴏɪᴄᴇ ID:** `{invoice_id}`"
                )
                print(f"❌ Failed to delete latest invoice for user {user_id}")
                return
            
            print(f"✅ Invoice {invoice_id} deleted for user {user_id}")
            
            # STEP 3: Verify payment details via main verification endpoint
            await processing_msg.edit("⏳ Vᴇʀɪғʏɪɴɢ ᴘᴀʏᴍᴇɴᴛ ᴅᴇᴛᴀɪʟs... Pʟᴇᴀsᴇ ᴡᴀɪᴛ.")
            
            # Get API key from centralized settings
            api_key = get_settings().zinipay_api_key
            
            if not api_key:
                await processing_msg.edit(
                    "✗ Pᴀʏᴍᴇɴᴛ ɢᴀᴛᴇᴡᴀʏ ɴᴏᴛ ᴄᴏɴғɪɢᴜʀᴇᴅ! Cᴏɴᴛᴀᴄᴛ ᴀᴅᴍɪɴ."
                )
                logger.error("ZINIPAY_API_KEY not set in environment")
                return
            
            # Prepare verification request
            verify_data = {
                'invoiceId': invoice_id
            }
            
            verify_headers = {
                'zini-api-key': api_key,
                'Content-Type': 'application/json'
            }
            
            # Send verification request to ZiniPay API
            try:
                async with httpx.AsyncClient(timeout=30.0) as http_client:
                    verify_response = await http_client.post(
                        "https://api.zinipay.com/v1/payment/verify",
                        json=verify_data,
                        headers=verify_headers,
                    )

                logger.info("Payment verify invoice=%s status=%s", invoice_id, verify_response.status_code)
                
                # Check HTTP status code
                if verify_response.status_code != 200:
                    await processing_msg.edit(
                        f"✗ Pᴀʏᴍᴇɴᴛ ᴠᴇʀɪғɪᴄᴀᴛɪᴏɴ ғᴀɪʟᴇᴅ!\n\n"
                        f"**Sᴛᴀᴛᴜs Cᴏᴅᴇ:** {verify_response.status_code}\n"
                        f"**Iɴᴠᴏɪᴄᴇ ID:** `{invoice_id}`\n\n"
                        f"▣ Yᴏᴜʀ ɪɴᴠᴏɪᴄᴇ ʜᴀs ʙᴇᴇɴ ᴜsᴇᴅ. Cᴏɴᴛᴀᴄᴛ ᴀᴅᴍɪɴ ɪғ ᴘᴀʏᴍᴇɴᴛ ᴡᴀs ᴍᴀᴅᴇ."
                    )
                    print(f"❌ HTTP error {verify_response.status_code}")
                    return
                
                # Parse API response
                payment_data = verify_response.json()
                
                # Check payment status
                payment_status = payment_data.get('status')
                
                if not payment_status:
                    await processing_msg.edit(
                        f"✗ Iɴᴠᴀʟɪᴅ ʀᴇsᴘᴏɴsᴇ ғʀᴏᴍ ᴘᴀʏᴍᴇɴᴛ ɢᴀᴛᴇᴡᴀʏ!\n\n"
                        f"**Iɴᴠᴏɪᴄᴇ ID:** `{invoice_id}`\n\n"
                        f"▣ Yᴏᴜʀ ɪɴᴠᴏɪᴄᴇ ʜᴀs ʙᴇᴇɴ ᴜsᴇᴅ. Cᴏɴᴛᴀᴄᴛ ᴀᴅᴍɪɴ ɪғ ᴘᴀʏᴍᴇɴᴛ ᴡᴀs ᴍᴀᴅᴇ."
                    )
                    print(f"❌ No status in response: {payment_data}")
                    return
                
                if payment_status != 'COMPLETED':
                    await processing_msg.edit(
                        f"▣ Pᴀʏᴍᴇɴᴛ ɴᴏᴛ ᴄᴏᴍᴘʟᴇᴛᴇᴅ!\n\n"
                        f"**Sᴛᴀᴛᴜs:** {payment_status}\n"
                        f"**Iɴᴠᴏɪᴄᴇ ID:** `{invoice_id}`\n\n"
                        f"▣ Yᴏᴜʀ ɪɴᴠᴏɪᴄᴇ ʜᴀs ʙᴇᴇɴ ᴜsᴇᴅ. Cᴏɴᴛᴀᴄᴛ ᴀᴅᴍɪɴ ɪғ ᴘᴀʏᴍᴇɴᴛ ᴡᴀs ᴍᴀᴅᴇ."
                    )
                    print(f"⚠️ Payment status: {payment_status} for invoice {invoice_id}")
                    return
                
                # Extract required data from ZiniPay response
                amount = float(payment_data.get('amount', 0.0))
                payment_method = payment_data.get('payment_method', gateway_name)
                metadata = payment_data.get('metadata', {})
                
                # Extract user_id from metadata
                metadata_user_id = metadata.get('user_id')
                
                if not metadata_user_id:
                    await processing_msg.edit(
                        "✗ Iɴᴠᴀʟɪᴅ ᴘᴀʏᴍᴇɴᴛ ᴍᴇᴛᴀᴅᴀᴛᴀ! Mɪssɪɴɢ ᴜsᴇʀ ɪɴғᴏʀᴍᴀᴛɪᴏɴ.\n\n"
                        "▣ Cᴏɴᴛᴀᴄᴛ ᴀᴅᴍɪɴ ᴡɪᴛʜ ᴛʜɪs ɪɴᴠᴏɪᴄᴇ ID."
                    )
                    print(f"❌ Missing user_id in metadata")
                    return
                
                # Convert user_id to integer for database operations
                try:
                    payment_user_id = int(metadata_user_id)
                except (ValueError, TypeError):
                    await processing_msg.edit(
                        f"✗ Iɴᴠᴀʟɪᴅ ᴜsᴇʀ ID: {metadata_user_id}\n\n"
                        f"▣ Cᴏɴᴛᴀᴄᴛ ᴀᴅᴍɪɴ ᴡɪᴛʜ ᴛʜɪs ɪɴᴠᴏɪᴄᴇ ID."
                    )
                    print(f"❌ Invalid user ID format: {metadata_user_id}")
                    return
                
                # Verify that the payment belongs to the requesting user
                if payment_user_id != user_id:
                    await processing_msg.edit(
                        f"✗ **Pᴀʏᴍᴇɴᴛ Mɪsᴍᴀᴛᴄʜ!**\n\n"
                        f"Tʜɪs ᴘᴀʏᴍᴇɴᴛ ʙᴇʟᴏɴɢs ᴛᴏ ᴀ ᴅɪғғᴇʀᴇɴᴛ ᴜsᴇʀ.\n\n"
                        f"**Iɴᴠᴏɪᴄᴇ Usᴇʀ ID:** `{payment_user_id}`\n"
                        f"**Yᴏᴜʀ Usᴇʀ ID:** `{user_id}`"
                    )
                    print(f"❌ Payment user mismatch: Invoice={payment_user_id}, Requester={user_id}")
                    return
                
                # Get user data BEFORE updating balance
                payment_user_data = get_user(payment_user_id)
                
                if not payment_user_data:
                    await processing_msg.edit(
                        f"✗ Usᴇʀ ɴᴏᴛ ғᴏᴜɴᴅ ɪɴ ᴅᴀᴛᴀʙᴀsᴇ!\n\n"
                        f"**Usᴇʀ ID:** `{metadata_user_id}`"
                    )
                    print(f"❌ User {metadata_user_id} not found in database")
                    return
                
                # Extract user details
                user_name = payment_user_data.get('name', 'Unknown')
                user_username = payment_user_data.get('username', '')
                previous_balance = float(payment_user_data.get('balance', 0.0))

                # Update balance atomically with auditable history
                logger.info("Adding %.2f to user %s balance via invoice %s", amount, payment_user_id, invoice_id)
                bal_res = adjust_user_balance(
                    payment_user_id,
                    "add",
                    amount,
                    operator="gateway:zinipay",
                    reason=f"Payment {payment_method} ({transaction_id})",
                    order_id=invoice_id,
                )

                if not bal_res.get("ok"):
                    await processing_msg.edit(
                        "✗ Fᴀɪʟᴇᴅ ᴛᴏ ᴜᴘᴅᴀᴛᴇ ʙᴀʟᴀɴᴄᴇ ɪɴ ᴅᴀᴛᴀʙᴀsᴇ! Pʟᴇᴀsᴇ ᴄᴏɴᴛᴀᴄᴛ ᴀᴅᴍɪɴ.\n\n"
                        f"Yᴏᴜʀ ᴘᴀʏᴍᴇɴᴛ ᴡᴀs ᴠᴇʀɪғɪᴇᴅ ʙᴜᴛ ʙᴀʟᴀɴᴄᴇ ᴜᴘᴅᴀᴛᴇ ғᴀɪʟᴇᴅ.\n"
                        f"**Tʀᴀɴsᴀᴄᴛɪᴏɴ ID:** `{transaction_id}`"
                    )
                    logger.error("Failed to add balance for user %s", payment_user_id)
                    return

                updated_balance = bal_res["new_balance"]
                previous_balance = bal_res["previous_balance"]

                add_transaction_sync(
                    trxid=invoice_id,
                    amount=amount,
                    gateway=payment_method,
                    subtype="Balance Recharge",
                    user_id=payment_user_id,
                    username=user_username,
                    operator="ZiniPay",
                    status="success",
                    previous_balance=previous_balance,
                    remaining_balance=updated_balance,
                    package_name=f"Deposit ({payment_method})",
                )

                response_message = render_transaction_message(
                    "payment_success",
                    {
                        "ordered_by": user_name,
                        "username": user_username,
                        "user_id": str(payment_user_id),
                        "time": format_bd_time(),
                        "payment_method": payment_method,
                        "invoice_id": invoice_id,
                        "transaction_id": transaction_id,
                        "amount": amount,
                        "previous_balance": previous_balance,
                        "remaining_balance": updated_balance,
                    },
                )
                await processing_msg.edit(response_message)
                logger.info("Payment verified user=%s invoice=%s amount=%.2f", payment_user_id, invoice_id, amount)
                
            except httpx.TimeoutException:
                await processing_msg.edit(
                    "✗ Pᴀʏᴍᴇɴᴛ ᴠᴇʀɪғɪᴄᴀᴛɪᴏɴ ᴛɪᴍᴇᴅ ᴏᴜᴛ.\n\n"
                    "▣ Yᴏᴜʀ ɪɴᴠᴏɪᴄᴇ ʜᴀs ʙᴇᴇɴ ᴜsᴇᴅ. Cᴏɴᴛᴀᴄᴛ ᴀᴅᴍɪɴ ɪғ ᴘᴀʏᴍᴇɴᴛ ᴡᴀs ᴍᴀᴅᴇ."
                )
                logger.warning("Timeout verifying invoice %s", invoice_id)

            except httpx.RequestError as req_error:
                await processing_msg.edit(
                    f"✗ Nᴇᴛᴡᴏʀᴋ ᴇʀʀᴏʀ: {req_error}\n\n"
                    f"▣ Yᴏᴜʀ ɪɴᴠᴏɪᴄᴇ ʜᴀs ʙᴇᴇɴ ᴜsᴇᴅ. Cᴏɴᴛᴀᴄᴛ ᴀᴅᴍɪɴ ɪғ ᴘᴀʏᴍᴇɴᴛ ᴡᴀs ᴍᴀᴅᴇ."
                )
                logger.warning("Request error verifying invoice %s: %s", invoice_id, req_error)

            except json.JSONDecodeError as json_error:
                await processing_msg.edit(
                    "✗ Iɴᴠᴀʟɪᴅ ʀᴇsᴘᴏɴsᴇ ғʀᴏᴍ ᴘᴀʏᴍᴇɴᴛ ɢᴀᴛᴇᴡᴀʏ.\n\n"
                    "▣ Yᴏᴜʀ ɪɴᴠᴏɪᴄᴇ ʜᴀs ʙᴇᴇɴ ᴜsᴇᴅ. Cᴏɴᴛᴀᴄᴛ ᴀᴅᴍɪɴ ɪғ ᴘᴀʏᴍᴇɴᴛ ᴡᴀs ᴍᴀᴅᴇ."
                )
                logger.error("JSON decode error verifying invoice %s: %s", invoice_id, json_error)
                
            except ValueError as val_error:
                await processing_msg.edit(
                    f"✗ Iɴᴠᴀʟɪᴅ ᴅᴀᴛᴀ ғᴏʀᴍᴀᴛ: {str(val_error)}\n\n"
                    f"▣ Yᴏᴜʀ ɪɴᴠᴏɪᴄᴇ ʜᴀs ʙᴇᴇɴ ᴜsᴇᴅ. Cᴏɴᴛᴀᴄᴛ ᴀᴅᴍɪɴ ɪғ ᴘᴀʏᴍᴇɴᴛ ᴡᴀs ᴍᴀᴅᴇ."
                )
                print(f"❌ Value error: {val_error}")
                
        except Exception as e:
            await event.respond(f"✗ Uɴᴇxᴘᴇᴄᴛᴇᴅ ᴇʀʀᴏʀ: {str(e)}")
            print(f"❌ Error in verify command: {e}")
            import traceback
            traceback.print_exc()
            
        finally:
            # ✅ UNLOCK: Always remove the user from processing_users
            if user_id in processing_users:
                del processing_users[user_id]
                print(f"🔓 User {user_id} verification unlocked")
