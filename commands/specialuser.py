"""
Set Special User command - Admin sets user status to Special by replying to their message
"""

import os
from firestoredb import user_exists, update_user, get_user

def register(client, prefix):
    """Register setspecialuser command"""
    
    from telethon import events
    
    @client.on(events.NewMessage(pattern=rf'^{prefix}setspecialuser$'))
    async def setspecialuser_handler(event):
        """Set user status to Special - Admin only"""
        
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
            await event.respond("✗ Pʟᴇᴀsᴇ Rᴇᴘʟʏ Tᴏ A Usᴇʀ's Mᴇssᴀɢᴇ Tᴏ Sᴇᴛ Tʜᴇᴍ As Sᴘᴇᴄɪᴀʟ!")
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
                await event.respond(f"✗ Usᴇʀ Wɪᴛʜ ID `{user_id}` Dᴏᴇs Nᴏᴛ Exɪsᴛ Iɴ Tʜᴇ Dᴀᴛᴀʙᴀsᴇ!\n\n▢ Pʟᴇᴀsᴇ Aᴅᴅ Tʜᴇ Usᴇʀ Fɪʀsᴛ Usɪɴɢ Tʜᴇ Aᴅᴅᴜsᴇʀ Cᴏᴍᴍᴀɴᴅ.")
                return
            
            # Get current user data
            user_data = get_user(user_id)
            if not user_data:
                await event.respond(f"✗ Fᴀɪʟᴇᴅ Tᴏ Rᴇᴛʀɪᴇᴠᴇ Usᴇʀ Dᴀᴛᴀ Fᴏʀ ID `{user_id}`!")
                return
            
            # Get user's name
            user_name = user_data.get('name', 'Unknown User')
            current_status = user_data.get('status', 'Unknown')
            
            # Check if user already has Special status
            if current_status == "Special":
                await event.respond(f"▣ Usᴇʀ **{user_name}** (`{user_id}`) Aʟʀᴇᴀᴅʏ Hᴀs **Sᴘᴇᴄɪᴀʟ** Sᴛᴀᴛᴜs!")
                return
            
            # Update user status to Special
            success = update_user(user_id, status="Special")
            
            if success:
                response = f"""
Usᴇʀ Sᴛᴀᴛᴜs Uᴘᴅᴀᴛᴇᴅ ✓

❑ **Nᴀᴍᴇ:** {user_name}
❑ **Usᴇʀ ID:** `{user_id}`
❑ **Pʀᴇᴠɪᴏᴜs Sᴛᴀᴛᴜs:** {current_status}
❑ **Nᴇᴡ Sᴛᴀᴛᴜs:** Special
"""
                await event.respond(response)
            else:
                await event.respond(f"✗ Fᴀɪʟᴇᴅ Tᴏ Uᴘᴅᴀᴛᴇ Sᴛᴀᴛᴜs Fᴏʀ Usᴇʀ **{user_name}** (`{user_id}`). Pʟᴇᴀsᴇ Tʀʏ Aɢᴀɪɴ!")
                
        except AttributeError as e:
            await event.respond("✗ Cᴏᴜʟᴅ Nᴏᴛ Rᴇᴛʀɪᴇᴠᴇ Rᴇᴘʟɪᴇᴅ Mᴇssᴀɢᴇ Iɴғᴏʀᴍᴀᴛɪᴏɴ. Pʟᴇᴀsᴇ Tʀʏ Aɢᴀɪɴ!")
            print(f"❌ AttributeError in setspecialuser command: {e}")
        except Exception as e:
            await event.respond(f"✗ Aɴ Uɴᴇxᴘᴇᴄᴛᴇᴅ Eʀʀᴏʀ Oᴄᴄᴜʀʀᴇᴅ: {str(e)}")
            print(f"❌ Error in setspecialuser command: {e}")
