"""
Profile command - View user profile information with profile picture
"""

import os
from firestoredb import get_user, user_exists

def register(client, prefix):
    """Register profile command"""
    
    from telethon import events
    
    @client.on(events.NewMessage(pattern=rf'^{prefix}profile$'))
    async def profile_handler(event):
        """Profile command - View user information with profile picture"""
        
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
                await event.respond("✗ Fᴀɪʟᴇᴅ ᴛᴏ ʀᴇᴛʀɪᴇᴠᴇ ᴘʀᴏғɪʟᴇ ᴅᴀᴛᴀ. Pʟᴇᴀsᴇ ᴛʀʏ ᴀɢᴀɪɴ!")
                return
            
            # Extract user details with fallback values
            name = user_data.get('name', 'Unknown')
            user_id_str = str(user_data.get('user_id', user_id))
            group_id = user_data.get('group_id', 'N/A')
            balance = user_data.get('balance', 0.0)
            status = user_data.get('status', 'Regular')
            due_limit = user_data.get('due_limit', 0.0)
            due_balance = user_data.get('due_balance', 0.0)
            
            # Format balance values with commas for readability
            balance_formatted = f"{balance:,.2f}" if isinstance(balance, (int, float)) else str(balance)
            due_limit_formatted = f"{due_limit:,.2f}" if isinstance(due_limit, (int, float)) else str(due_limit)
            due_balance_formatted = f"{due_balance:,.2f}" if isinstance(due_balance, (int, float)) else str(due_balance)
            
            # Create the profile message
            profile_message = f"""```
▢ Usᴇʀ Iɴғᴏʀᴍᴀᴛɪᴏɴ  
━━━━━━━━━━━━━━━━━━━━━━━━━
❏ Nᴀᴍᴇ            : {name}
❏ Usᴇʀ ID         : {user_id_str}  
❏ Gʀᴏᴜᴘ ID        : {group_id}  
❏ Bᴀʟᴀɴᴄᴇ         : {balance_formatted} BDT  
❏ Sᴛᴀᴛᴜs          : {status}  
❏ Dᴜᴇ Lɪᴍɪᴛ       : {due_limit_formatted} BDT  
❏ Dᴜᴇ Bᴀʟᴀɴᴄᴇ     : {due_balance_formatted} BDT  
━━━━━━━━━━━━━━━━━━━━━━━━━
```
"""
            
            # Get user's profile photos
            try:
                photos = await client.get_profile_photos(user_id, limit=1)
                
                # Send with profile picture if available
                if photos:
                    await event.respond(profile_message, file=photos[0])
                else:
                    # Send without picture if no profile photo exists
                    await event.respond(profile_message)
            except Exception as photo_error:
                # If profile photo retrieval fails, send text only
                print(f"▣ Cᴏᴜʟᴅ ɴᴏᴛ ʀᴇᴛʀɪᴇᴠᴇ ᴘʀᴏғɪʟᴇ ᴘʜᴏᴛᴏ: {photo_error}")
                await event.respond(profile_message)
            
        except Exception as e:
            await event.respond(f"✗ Eʀʀᴏʀ ᴏᴄᴄᴜʀʀᴇᴅ: {str(e)}")
            print(f"✗ Eʀʀᴏʀ ɪɴ ᴘʀᴏғɪʟᴇ ᴄᴏᴍᴍᴀɴᴅ: {e}")
    
    # Admin version - View any user's profile by replying
    @client.on(events.NewMessage(pattern=rf'^{prefix}profile\s+admin$'))
    async def profile_admin_handler(event):
        """Profile admin command - Admin views any user's profile by replying"""
        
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
            await event.respond("✗ Pʟᴇᴀsᴇ ʀᴇᴘʟʏ ᴛᴏ ᴀ ᴜsᴇʀ's ᴍᴇssᴀɢᴇ ᴛᴏ ᴠɪᴇᴡ ᴛʜᴇɪʀ ᴘʀᴏғɪʟᴇ!")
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
                await event.respond("✗ Fᴀɪʟᴇᴅ ᴛᴏ ʀᴇᴛʀɪᴇᴠᴇ ᴘʀᴏғɪʟᴇ ᴅᴀᴛᴀ. Pʟᴇᴀsᴇ ᴛʀʏ ᴀɢᴀɪɴ!")
                return
            
            # Extract user details with fallback values
            name = user_data.get('name', 'Unknown')
            user_id_str = str(user_data.get('user_id', target_user_id))
            group_id = user_data.get('group_id', 'N/A')
            balance = user_data.get('balance', 0.0)
            status = user_data.get('status', 'Regular')
            due_limit = user_data.get('due_limit', 0.0)
            due_balance = user_data.get('due_balance', 0.0)
            
            # Format balance values with commas for readability
            balance_formatted = f"{balance:,.2f}" if isinstance(balance, (int, float)) else str(balance)
            due_limit_formatted = f"{due_limit:,.2f}" if isinstance(due_limit, (int, float)) else str(due_limit)
            due_balance_formatted = f"{due_balance:,.2f}" if isinstance(due_balance, (int, float)) else str(due_balance)
            
            # Create the profile message
            profile_message = f"""```
▢ Pʀᴏғɪʟᴇ Iɴғᴏʀᴍᴀᴛɪᴏɴ
━━━━━━━━━━━━━━━━━━━━━━━━━
❏ Nᴀᴍᴇ            : {name}
❏ Usᴇʀ ID         : {user_id_str}  
❏ Gʀᴏᴜᴘ ID        : {group_id}  
❏ Bᴀʟᴀɴᴄᴇ         : {balance_formatted} BDT  
❏ Sᴛᴀᴛᴜs          : {status}  
❏ Dᴜᴇ Lɪᴍɪᴛ       : {due_limit_formatted} BDT  
❏ Dᴜᴇ Bᴀʟᴀɴᴄᴇ     : {due_balance_formatted} BDT  
━━━━━━━━━━━━━━━━━━━━━━━━━
```
"""
            
            # Get target user's profile photos
            try:
                photos = await client.get_profile_photos(target_user_id, limit=1)
                
                # Send with profile picture if available
                if photos:
                    await event.respond(profile_message, file=photos[0])
                else:
                    # Send without picture if no profile photo exists
                    await event.respond(profile_message)
            except Exception as photo_error:
                # If profile photo retrieval fails, send text only
                print(f"▣ Cᴏᴜʟᴅ ɴᴏᴛ ʀᴇᴛʀɪᴇᴠᴇ ᴘʀᴏғɪʟᴇ ᴘʜᴏᴛᴏ: {photo_error}")
                await event.respond(profile_message)
            
        except Exception as e:
            await event.respond(f"✗ Eʀʀᴏʀ ᴏᴄᴄᴜʀʀᴇᴅ: {str(e)}")
            print(f"✗ Eʀʀᴏʀ ɪɴ ᴘʀᴏғɪʟᴇ ᴀᴅᴍɪɴ ᴄᴏᴍᴍᴀɴᴅ: {e}")
