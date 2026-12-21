
"""
Due command - View user's due balance
"""

import os
from firestoredb import get_user, user_exists

def register(client, prefix):
    """Register due command"""
    
    from telethon import events
    
    @client.on(events.NewMessage(pattern=rf'^{prefix}due$'))
    async def due_handler(event):
        """Due command - View user's due balance"""
        
        # Get the user ID of the person who sent the command
        user_id = event.sender_id
        
        try:
            # Check if user exists in database
            if not user_exists(user_id):
                await event.respond(
                    "✗ **Pʀᴏғɪʟᴇ Nᴏᴛ Fᴏᴜɴᴅ**\n\n"
                    "Yᴏᴜ ᴀʀᴇ ɴᴏᴛ ʀᴇɢɪsᴛᴇʀᴇᴅ ɪɴ ᴛʜᴇ ᴅᴀᴛᴀʙᴀsᴇ.\n"
                    "Pʟᴇᴀsᴇ ᴄᴏɴᴛᴀᴄᴛ ᴀɴ ᴀᴅᴍɪɴ ᴛᴏ ɢᴇᴛ ᴀᴅᴅᴇᴅ."
                )
                return
            
            # Get user data
            user_data = get_user(user_id)
            
            if not user_data:
                await event.respond("✗ Fᴀɪʟᴇᴅ ᴛᴏ ʀᴇᴛʀɪᴇᴠᴇ ᴅᴜᴇ ᴅᴀᴛᴀ. Pʟᴇᴀsᴇ ᴛʀʏ ᴀɢᴀɪɴ!")
                return
            
            # Extract due balance with fallback value
            due_balance = user_data.get('due_balance', 0.0)
            
            # Format due balance with commas for readability
            due_balance_formatted = f"{due_balance:,.2f}" if isinstance(due_balance, (int, float)) else str(due_balance)
            
            # Create the due message
            due_message = f"☞︎︎︎ Tᴏᴛᴀʟ Dᴜᴇ Bᴀʟᴀɴᴄᴇ  ➪ {due_balance_formatted} BDT"
            
            await event.respond(due_message)
            
        except Exception as e:
            await event.respond(f"✗ Eʀʀᴏʀ ᴏᴄᴄᴜʀʀᴇᴅ: {str(e)}")
            print(f"✗ Error in due command: {e}")
    
    # Admin version - View any user's due balance by replying
    @client.on(events.NewMessage(pattern=rf'^{prefix}due\s+admin$'))
    async def due_admin_handler(event):
        """Due admin command - Admin views any user's due balance by replying"""
        
        # Get admin IDs from environment variable
        admin_ids_str = os.getenv('ADMIN_IDS', '')
        if not admin_ids_str:
            await event.respond("✗ Nᴏ ᴀᴅᴍɪɴs ᴄᴏɴғɪɢᴜʀᴇᴅ!")
            return
        
        # Convert comma-separated string to list of integers
        try:
            ADMIN_IDS = [int(id.strip()) for id in admin_ids_str.split(',') if id.strip()]
        except ValueError:
            await event.respond("✗ Iɴᴠᴀʟɪᴅ ᴀᴅᴍɪɴ ᴄᴏɴғɪɢᴜʀᴀᴛɪᴏɴ!")
            return
        
        # Check if user is admin
        sender_id = event.sender_id
        if sender_id not in ADMIN_IDS:
            await event.respond("✗ Tʜɪs ᴄᴏᴍᴍᴀɴᴅ ɪs ғᴏʀ ᴀᴅᴍɪɴs ᴏɴʟʏ!")
            return
        
        # Check if message is a reply
        if not event.is_reply:
            await event.respond("✗ Pʟᴇᴀsᴇ ʀᴇᴘʟʏ ᴛᴏ ᴀ ᴜsᴇʀ's ᴍᴇssᴀɢᴇ ᴛᴏ ᴠɪᴇᴡ ᴛʜᴇɪʀ ᴅᴜᴇ ʙᴀʟᴀɴᴄᴇ!")
            return
        
        try:
            # Get the replied message
            replied_msg = await event.get_reply_message()
            
            # Extract user ID
            target_user_id = replied_msg.sender_id
            
            # Check if user exists in database
            if not user_exists(target_user_id):
                await event.respond(
                    f"✗ **Pʀᴏғɪʟᴇ Nᴏᴛ Fᴏᴜɴᴅ**\n\n"
                    f"Usᴇʀ `{target_user_id}` ɪs ɴᴏᴛ ʀᴇɢɪsᴛᴇʀᴇᴅ ɪɴ ᴛʜᴇ ᴅᴀᴛᴀʙᴀsᴇ."
                )
                return
            
            # Get user data
            user_data = get_user(target_user_id)
            
            if not user_data:
                await event.respond("✗ Fᴀɪʟᴇᴅ ᴛᴏ ʀᴇᴛʀɪᴇᴠᴇ ᴅᴜᴇ ᴅᴀᴛᴀ. Pʟᴇᴀsᴇ ᴛʀʏ ᴀɢᴀɪɴ!")
                return
            
            # Extract due balance with fallback value
            due_balance = user_data.get('due_balance', 0.0)
            
            # Format due balance with commas for readability
            due_balance_formatted = f"{due_balance:,.2f}" if isinstance(due_balance, (int, float)) else str(due_balance)
            
            # Create the due message
            due_message = f"☞︎︎︎ Tᴏᴛᴀʟ Dᴜᴇ Bᴀʟᴀɴᴄᴇ  ➪ {due_balance_formatted} BDT"
            
            await event.respond(due_message)
            
        except Exception as e:
            await event.respond(f"✗ Eʀʀᴏʀ ᴏᴄᴄᴜʀʀᴇᴅ: {str(e)}")
            print(f"✗ Error in due admin command: {e}")
