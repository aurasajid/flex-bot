"""
Group Change command - Admin updates user's group ID
"""

import os
from firestoredb import user_exists, update_user, get_user

def register(client, prefix):
    """Register groupchange command"""
    
    from telethon import events
    
    @client.on(events.NewMessage(pattern=rf'^{prefix}groupchange(?:\s+(-?\d+))?$'))
    async def groupchange_handler(event):
        """Update user's group ID - Admin only"""
        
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
        
        # Check if message is a reply
        if not event.is_reply:
            await event.respond("✗ Pʟᴇᴀsᴇ Rᴇᴘʟʏ Tᴏ A Usᴇʀ's Mᴇssᴀɢᴇ Tᴏ Uᴘᴅᴀᴛᴇ Tʜᴇɪʀ Gʀᴏᴜᴘ!")
            return
        
        try:
            # Get the replied message
            replied_msg = await event.get_reply_message()
            
            # Extract user details
            user_id = replied_msg.sender_id
            
            # Validate user_id
            if not user_id:
                await event.respond("✗ Cᴏᴜʟᴅ Nᴏᴛ Rᴇᴛʀɪᴇᴠᴇ Usᴇʀ ID Fʀᴏᴍ Tʜᴇ Rᴇᴘʟɪᴇᴅ Mᴇssᴀɢᴇ!")
                return
            
            # Check if user exists in database
            if not user_exists(user_id):
                await event.respond(f"✗ Usᴇʀ Wɪᴛʜ ID `{user_id}` Dᴏᴇs Nᴏᴛ Exɪsᴛ Iɴ Tʜᴇ Dᴀᴛᴀʙᴀsᴇ!\n\n▪ Pʟᴇᴀsᴇ Aᴅᴅ Tʜᴇ Usᴇʀ Fɪʀsᴛ Usɪɴɢ Tʜᴇ Aᴅᴅᴜsᴇʀ Cᴏᴍᴍᴀɴᴅ.")
                return
            
            # Get current user data
            user_data = get_user(user_id)
            if not user_data:
                await event.respond(f"✗ Fᴀɪʟᴇᴅ Tᴏ Rᴇᴛʀɪᴇᴠᴇ Usᴇʀ Dᴀᴛᴀ Fᴏʀ ID `{user_id}`!")
                return
            
            # Get user's name and current group
            user_name = user_data.get('name', 'Unknown User')
            current_group_id = user_data.get('group_id', 'Not Set')
            
            # Extract group_id from command or use current chat
            match = event.pattern_match
            new_group_id = match.group(1) if match.group(1) else str(event.chat_id)
            
            # Check if group ID is the same
            if str(current_group_id) == str(new_group_id):
                await event.respond(f"▣ Usᴇʀ **{user_name}** (`{user_id}`) Is Aʟʀᴇᴀᴅʏ Iɴ Gʀᴏᴜᴘ `{new_group_id}`!")
                return
            
            # Update user's group_id
            success = update_user(user_id, group_id=new_group_id)
            
            if success:
                response = f"""
Gʀᴏᴜᴘ Uᴘᴅᴀᴛᴇᴅ Sᴜᴄᴄᴇssғᴜʟʟʏ ✓
Cᴜʀʀᴇɴᴛʟʏ Lᴏᴄᴋᴇᴅ ɪɴ : `{new_group_id}`

❒ **Nᴀᴍᴇ:** {user_name}
❒ **Usᴇʀ ID:** `{user_id}`
❒ **Pʀᴇᴠɪᴏᴜs Gʀᴏᴜᴘ:** `{current_group_id}`
❒ **Nᴇᴡ Gʀᴏᴜᴘ:** `{new_group_id}`
"""
                await event.respond(response)
            else:
                await event.respond(f"✗ Fᴀɪʟᴇᴅ Tᴏ Uᴘᴅᴀᴛᴇ Gʀᴏᴜᴘ Fᴏʀ Usᴇʀ **{user_name}** (`{user_id}`). Pʟᴇᴀsᴇ Tʀʏ Aɢᴀɪɴ!")
                
        except AttributeError as e:
            await event.respond("✗ Cᴏᴜʟᴅ Nᴏᴛ Rᴇᴛʀɪᴇᴠᴇ Rᴇᴘʟɪᴇᴅ Mᴇssᴀɢᴇ Iɴғᴏʀᴍᴀᴛɪᴏɴ. Pʟᴇᴀsᴇ Tʀʏ Aɢᴀɪɴ!")
            print(f"❌ AttributeError in groupchange command: {e}")
        except Exception as e:
            await event.respond(f"✗ Aɴ Uɴᴇxᴘᴇᴄᴛᴇᴅ Eʀʀᴏʀ Oᴄᴄᴜʀʀᴇᴅ: {str(e)}")
            print(f"❌ Error in groupchange command: {e}")
