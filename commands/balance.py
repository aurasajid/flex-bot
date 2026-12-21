"""
Balance command - View user balance information
"""

import os
from firestoredb import get_user, user_exists

def register(client, prefix):
    """Register balance command"""
    
    from telethon import events
    
    @client.on(events.NewMessage(pattern=rf'^{prefix}balance$'))
    async def balance_handler(event):
        """Balance command - View user balance information"""
        
        # Get the user ID of the person who sent the command
        user_id = event.sender_id
        
        try:
            # Check if user exists in database
            if not user_exists(user_id):
                await event.respond(
                    "✗ **Pʀᴏғɪʟᴇ Nᴏᴛ Fᴏᴜɴᴅ**\n\n"
                    "Yᴏᴜ Aʀᴇ Nᴏᴛ Rᴇɢɪsᴛᴇʀᴇᴅ Iɴ Tʜᴇ Dᴀᴛᴀʙᴀsᴇ.\n"
                    "Pʟᴇᴀsᴇ Cᴏɴᴛᴀᴄᴛ Aɴ Aᴅᴍɪɴ Tᴏ Gᴇᴛ Aᴅᴅᴇᴅ."
                )
                return
            
            # Get user data
            user_data = get_user(user_id)
            
            if not user_data:
                await event.respond("✗ Fᴀɪʟᴇᴅ Tᴏ Rᴇᴛʀɪᴇᴠᴇ Bᴀʟᴀɴᴄᴇ Dᴀᴛᴀ. Pʟᴇᴀsᴇ Tʀʏ Aɢᴀɪɴ!")
                return
            
            # Extract user details with fallback values
            name = user_data.get('name', 'Unknown')
            balance = user_data.get('balance', 0.0)
            due_limit = user_data.get('due_limit', 0.0)
            due_balance = user_data.get('due_balance', 0.0)
            
            # Format balance values with commas for readability
            balance_formatted = f"{balance:,.2f}" if isinstance(balance, (int, float)) else str(balance)
            due_limit_formatted = f"{due_limit:,.2f}" if isinstance(due_limit, (int, float)) else str(due_limit)
            due_balance_formatted = f"{due_balance:,.2f}" if isinstance(due_balance, (int, float)) else str(due_balance)
            
            # Create the balance message
            balance_message = f"""

➪ Nᴀᴍᴇ        : {name}

➪ Dᴜᴇ Bᴀʟᴀɴᴄᴇ : {due_balance_formatted}
➪ Bᴀʟᴀɴᴄᴇ    : {balance_formatted}
➪ Dᴜᴇ Lɪᴍɪᴛ :  {due_limit_formatted}
━━━━━━━━━━━━━━━

"""
            
            await event.respond(balance_message)
            
        except Exception as e:
            await event.respond(f"✗ Eʀʀᴏʀ Oᴄᴄᴜʀʀᴇᴅ: {str(e)}")
            print(f"✗ Error in balance command: {e}")
    
    # Admin version - View any user's balance by replying
    @client.on(events.NewMessage(pattern=rf'^{prefix}balance\s+admin$'))
    async def balance_admin_handler(event):
        """Balance admin command - Admin views any user's balance by replying"""
        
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
            await event.respond("✗ Pʟᴇᴀsᴇ Rᴇᴘʟʏ Tᴏ A Usᴇʀ's Mᴇssᴀɢᴇ Tᴏ Vɪᴇᴡ Tʜᴇɪʀ Bᴀʟᴀɴᴄᴇ!")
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
                    f"Usᴇʀ `{target_user_id}` Is Nᴏᴛ Rᴇɢɪsᴛᴇʀᴇᴅ Iɴ Tʜᴇ Dᴀᴛᴀʙᴀsᴇ."
                )
                return
            
            # Get user data
            user_data = get_user(target_user_id)
            
            if not user_data:
                await event.respond("✗ Fᴀɪʟᴇᴅ Tᴏ Rᴇᴛʀɪᴇᴠᴇ Bᴀʟᴀɴᴄᴇ Dᴀᴛᴀ. Pʟᴇᴀsᴇ Tʀʏ Aɢᴀɪɴ!")
                return
            
            # Extract user details with fallback values
            name = user_data.get('name', 'Unknown')
            balance = user_data.get('balance', 0.0)
            due_limit = user_data.get('due_limit', 0.0)
            due_balance = user_data.get('due_balance', 0.0)
            
            # Format balance values with commas for readability
            balance_formatted = f"{balance:,.2f}" if isinstance(balance, (int, float)) else str(balance)
            due_limit_formatted = f"{due_limit:,.2f}" if isinstance(due_limit, (int, float)) else str(due_limit)
            due_balance_formatted = f"{due_balance:,.2f}" if isinstance(due_balance, (int, float)) else str(due_balance)
            
            # Create the balance message
            balance_message = f"""

➪ Nᴀᴍᴇ        : {name}

➪ Dᴜᴇ Bᴀʟᴀɴᴄᴇ : {due_balance_formatted}
➪ Bᴀʟᴀɴᴄᴇ    : {balance_formatted}
➪ Dᴜᴇ Lɪᴍɪᴛ :  {due_limit_formatted}
━━━━━━━━━━━━━━━
"""
            
            await event.respond(balance_message)
            
        except Exception as e:
            await event.respond(f"✗ Eʀʀᴏʀ Oᴄᴄᴜʀʀᴇᴅ: {str(e)}")
            print(f"✗ Error in balance admin command: {e}")
