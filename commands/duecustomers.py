"""
Due Customers command - Display all users with due balance
"""

import os
from firestoredb import get_users_with_due, get_user

def register(client, prefix):
    """Register due customers command"""
    
    from telethon import events
    import asyncio
    
    @client.on(events.NewMessage(pattern=rf'^{prefix}bakicustomers$'))
    async def due_customers_handler(event):
        """Get all due customers command - Admin only"""
        
        # Get admin IDs from environment variable
        admin_ids_str = os.getenv('ADMIN_IDS', '')
        if not admin_ids_str:
            await event.respond("✗ Nᴏ Aᴅᴍɪɴs Cᴏɴғɪɢᴜʀᴇᴅ!")
            return
        
        # Convert comma-separated string to list of integers
        try:
            ADMIN_IDS = [int(id.strip()) for id in admin_ids_str.split(',') if id.strip()]
        except ValueError:
            await event.respond("✗ Iɴᴠᴀʟɪᴅ Aᴅᴍɪɴ Cᴏɴғɪɢᴜʀᴀᴛɪᴏɴ!")
            return
        
        # Check if user is admin
        sender_id = event.sender_id
        if sender_id not in ADMIN_IDS:
            await event.respond("✗ Tʜɪs Cᴏᴍᴍᴀɴᴅ Is Fᴏʀ Aᴅᴍɪɴs Oɴʟʏ!")
            return
        
        try:
            # Send processing message
            processing_msg = await event.respond("▢ Fᴇᴛᴄʜɪɴɢ Dᴜᴇ Cᴜsᴛᴏᴍᴇʀ Dᴀᴛᴀ...")
            
            # Get all users with due balance
            due_users = get_users_with_due()
            
            if not due_users:
                await processing_msg.edit("✗ Nᴏ Cᴜsᴛᴏᴍᴇʀs Wɪᴛʜ Dᴜᴇ Bᴀʟᴀɴᴄᴇ Fᴏᴜɴᴅ!")
                return
            
            # Count total due users
            total_due_users = len(due_users)
            
            # Get sender's name for personalization
            sender = await event.get_sender()
            sender_name = sender.first_name or "Admin"
            
            # Build customer list and calculate total due
            customer_lines = []
            total_due_amount = 0.0
            
            for user in due_users:
                user_id = user.get('user_id', 'N/A')
                name = user.get('name', 'Unknown')
                due_balance = user.get('due_balance', 0.0)
                
                # Add to total due
                total_due_amount += due_balance
                
                # Format: Name, ID, Due Balance
                customer_lines.append(f"{name}, {user_id}, {due_balance:.2f}")
            
            # Telegram message limit is 4096 characters
            MAX_MESSAGE_LENGTH = 4000  # Leave some buffer
            
            # Header and footer templates
            header_template = f"""Dᴇᴀʀ {sender_name},

Hᴇʀᴇ Is Yᴏᴜʀ Dᴜᴇ Cᴜsᴛᴏᴍᴇʀ's Lɪsᴛ."""
            
            from config.settings import get_settings
            footer_template = f"""
Tᴏᴛᴀʟ Dᴜᴇ: {total_due_amount:.2f}
Pᴏᴡᴇʀᴇᴅ Bʏ : {get_settings().bot_name}"""
            
            # Split customers into chunks that fit within message limit
            messages_to_send = []
            current_message = header_template + "\n\n"
            current_customers = []
            
            for i, line in enumerate(customer_lines):
                test_message = current_message + line + "\n\n"
                
                # Check if adding footer would exceed limit
                if len(test_message + footer_template) > MAX_MESSAGE_LENGTH:
                    # Save current message and start new one
                    page_num = len(messages_to_send) + 1
                    final_message = current_message.rstrip() + f"\n\n[Pᴀɢᴇ {page_num}]"
                    messages_to_send.append(final_message)
                    
                    # Start new message with continuation header
                    current_message = f"""Dᴇᴀʀ {sender_name},

Dᴜᴇ Cᴜsᴛᴏᴍᴇʀ's Lɪsᴛ (Cᴏɴᴛɪɴᴜᴇᴅ)...

{line}\n\n"""
                else:
                    current_message = test_message
            
            # Add the last message with footer
            if current_message.strip():
                page_num = len(messages_to_send) + 1
                if len(messages_to_send) > 0:
                    current_message += f"[Pᴀɢᴇ {page_num}]\n"
                current_message += footer_template
                messages_to_send.append(current_message)
            
            # Delete processing message
            await processing_msg.delete()
            
            # Send all messages with a small delay to avoid spam detection
            for i, msg in enumerate(messages_to_send):
                await event.respond(msg)
                # Add delay between messages (except for the last one)
                if i < len(messages_to_send) - 1:
                    await asyncio.sleep(0.5)  # 500ms delay between messages
            
        except Exception as e:
            await event.respond(f"✗ Eʀʀᴏʀ Oᴄᴄᴜʀʀᴇᴅ: {str(e)}")
            print(f"✗ Eʀʀᴏʀ ɪɴ ᴅᴜᴇ ᴄᴜsᴛᴏᴍᴇʀs ᴄᴏᴍᴍᴀɴᴅ: {e}")
