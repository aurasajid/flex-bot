"""
Advance Users command - Display users with balance more than 100
"""

import os
from firestoredb import get_all_users

def register(client, prefix):
    """Register advance users command"""
    
    from telethon import events
    import asyncio
    
    @client.on(events.NewMessage(pattern=rf'^{prefix}advanceuser$'))
    async def advance_users_handler(event):
        """Get all advance users (balance > 100) command - Admin only"""
        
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
            processing_msg = await event.respond("⏳ Fᴇᴛᴄʜɪɴɢ Aᴅᴠᴀɴᴄᴇ Usᴇʀ Dᴀᴛᴀ...")
            
            # Get all users
            all_users = get_all_users()
            
            if not all_users:
                await processing_msg.edit("✗ Nᴏ Usᴇʀs Fᴏᴜɴᴅ Iɴ Dᴀᴛᴀʙᴀsᴇ!")
                return
            
            # Filter users with balance > 100
            advance_users = [user for user in all_users if user.get('balance', 0.0) > 100]
            
            if not advance_users:
                await processing_msg.edit("✗ Nᴏ Aᴅᴠᴀɴᴄᴇ Usᴇʀs (Bᴀʟᴀɴᴄᴇ > 100) Fᴏᴜɴᴅ!")
                return
            
            # Count advance users
            total_advance_users = len(advance_users)
            
            # Get sender's name for personalization
            sender = await event.get_sender()
            sender_name = sender.first_name or "Admin"
            
            # Build advance user list with line gaps
            customer_lines = []
            for user in advance_users:
                user_id = user.get('user_id', 'N/A')
                name = user.get('name', 'Unknown')
                balance = user.get('balance', 0.0)
                
                # Format: Name, ID, Balance
                customer_lines.append(f"{name}, {user_id}, {balance:.2f}")
            
            # Telegram message limit is 4096 characters
            MAX_MESSAGE_LENGTH = 4000  # Leave some buffer
            
            # Header and footer templates
            header_template = f"""Dᴇᴀʀ {sender_name},

Hᴇʀᴇ Is Yᴏᴜʀ Aᴅᴠᴀɴᴄᴇ Usᴇʀ Lɪsᴛ (Bᴀʟᴀɴᴄᴇ > 100).

▢ **Tᴏᴛᴀʟ Aᴅᴠᴀɴᴄᴇ Usᴇʀs:** {total_advance_users}

"""
            
            from config.settings import get_settings
            footer_template = f"""
Pᴏᴡᴇʀᴇᴅ Bʏ : {get_settings().bot_name}"""
            
            # Split customers into chunks that fit within message limit
            messages_to_send = []
            current_message = header_template
            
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

Aᴅᴠᴀɴᴄᴇ Usᴇʀ Lɪsᴛ (Cᴏɴᴛɪɴᴜᴇᴅ)...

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
            print(f"✗ Eʀʀᴏʀ Iɴ Aᴅᴠᴀɴᴄᴇ Usᴇʀs Cᴏᴍᴍᴀɴᴅ: {e}")
