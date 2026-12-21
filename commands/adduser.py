"""
Signup command - Admin adds users by replying to their message
"""

import os
from firestoredb import create_user, user_exists

def register(client, prefix):
    """Register signup command"""
    
    from telethon import events
    
    @client.on(events.NewMessage(pattern=rf'^{prefix}signup$'))
    async def signup_handler(event):
        """Signup command - Admin only"""
        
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
            await event.respond("✗ Pʟᴇᴀsᴇ Rᴇᴘʟʏ Tᴏ A Usᴇʀ's Mᴇssᴀɢᴇ Tᴏ Aᴅᴅ Tʜᴇᴍ!")
            return
        
        try:
            # Get the replied message
            replied_msg = await event.get_reply_message()
            
            # Extract user details
            user_id = replied_msg.sender_id
            user = await replied_msg.get_sender()
            
            # Get user's name (first_name + last_name if available)
            if hasattr(user, 'first_name'):
                name = user.first_name or "Unknown"
                if hasattr(user, 'last_name') and user.last_name:
                    name += f" {user.last_name}"
            else:
                name = "Unknown User"
            
            # Get group/chat ID
            group_id = str(event.chat_id)
            
            # Check if user already exists
            if user_exists(user_id):
                await event.respond(f"▣ Usᴇʀ **{name}** (`{user_id}`) Aʟʀᴇᴀᴅʏ Exɪsᴛs Iɴ Tʜᴇ Dᴀᴛᴀʙᴀsᴇ!")
                return
            
            # Create the user
            success = create_user(
                user_id=user_id,
                name=name,
                group_id=group_id,
                balance=0.0,
                status="Regular",
                due_limit=0.0,
                due_balance=0.0
            )
            
            if success:
                response = f"""
✓ Usᴇʀ Sᴜᴄᴄᴇssғᴜʟʟʏ Sɪɢɴᴇᴅ Uᴘ Tᴏ Tʜᴇ Bᴏᴛ
Gʀᴏᴜᴘ Lᴏᴄᴋᴇᴅ Iɴ:- `{group_id}`
▪ **Nᴀᴍᴇ:** {name}
▪ **Usᴇʀ ID:** `{user_id}`
▪ **Gʀᴏᴜᴘ ID:** `{group_id}`
▪ **Bᴀʟᴀɴᴄᴇ:** 0.0
▪ **Sᴛᴀᴛᴜs:** Regular
"""
                await event.respond(response)
            else:
                await event.respond("✗ Fᴀɪʟᴇᴅ Tᴏ Aᴅᴅ Usᴇʀ. Pʟᴇᴀsᴇ Tʀʏ Aɢᴀɪɴ!")
                
        except Exception as e:
            await event.respond(f"✗ Eʀʀᴏʀ Oᴄᴄᴜʀʀᴇᴅ: {str(e)}")
            print(f"✗ Eʀʀᴏʀ ɪɴ sɪɢɴᴜᴘ ᴄᴏᴍᴍᴀɴᴅ: {e}")
