"""
Special Users command - Display all users with Special status
"""

import os
from firestoredb import get_users_by_status

def register(client, prefix):
    """Register specialusers command"""
    
    from telethon import events
    
    @client.on(events.NewMessage(pattern=rf'^{prefix}specialusers$'))
    async def specialusers_handler(event):
        """Get all special users command - Admin only"""
        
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
            processing_msg = await event.respond("➤ Fᴇᴛᴄʜɪɴɢ Sᴘᴇᴄɪᴀʟ Usᴇʀs Dᴀᴛᴀ...")
            
            # Get all users with Special status
            special_users = get_users_by_status("Special")
            
            if not special_users:
                await processing_msg.edit("✗ Nᴏ Sᴘᴇᴄɪᴀʟ Usᴇʀs Fᴏᴜɴᴅ Iɴ Dᴀᴛᴀʙᴀsᴇ!")
                return
            
            # Count total special users
            total_special = len(special_users)
            
            # Get sender's name for personalization
            sender = await event.get_sender()
            sender_name = sender.first_name or "Admin"
            
            # Build special users list with line gaps
            user_lines = []
            for user in special_users:
                user_id = user.get('user_id', 'N/A')
                name = user.get('name', 'Unknown')
                balance = user.get('balance', 0.0)
                
                # Format: Name, ID, Balance (no brackets)
                user_lines.append(f"{name}, {user_id}, {balance:.2f}")
            
            # Join with double newlines for line gaps
            user_list = "\n\n".join(user_lines)
            
            # Build response message without code block
            from config.settings import get_settings
            response = f"""Dᴇᴀʀ {sender_name},

Hᴇʀᴇ Is Yᴏᴜʀ Sᴘᴇᴄɪᴀʟ Usᴇʀs Lɪsᴛ.

❏ **Tᴏᴛᴀʟ Sᴘᴇᴄɪᴀʟ Usᴇʀs:** {total_special}

{user_list}

Pᴏᴡᴇʀᴇᴅ Bʏ : {get_settings().bot_name}"""
            
            # Edit the processing message with results
            await processing_msg.edit(response)
            
        except Exception as e:
            await event.respond(f"✗ Eʀʀᴏʀ Oᴄᴄᴜʀʀᴇᴅ: {str(e)}")
            print(f"✗ Eʀʀᴏʀ Iɴ Sᴘᴇᴄɪᴀʟᴜsᴇʀs Cᴏᴍᴍᴀɴᴅ: {e}")
