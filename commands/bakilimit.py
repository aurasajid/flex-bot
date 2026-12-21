"""
Set Due Limit command - Admin sets due limit for user accounts
"""

import os
from firestoredb import get_user, set_due_limit

def register(client, prefix):
    """Register bakilimit command"""
    
    from telethon import events
    
    @client.on(events.NewMessage(pattern=rf'^{prefix}bakilimit\s+(.+)'))
    async def bakilimit_handler(event):
        """Set due limit command - Admin only"""
        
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
            # Parse command arguments
            args = event.pattern_match.group(1).strip().split()
            
            # Determine command format and extract data
            if len(args) == 2:
                # Format 1: {prefix}bakilimit (amount) (user_id)
                try:
                    amount = float(args[0])
                    user_id = int(args[1])
                except ValueError:
                    await event.respond("✗ Iɴᴠᴀʟɪᴅ Fᴏʀᴍᴀᴛ! Usᴇ:\n`/bakilimit <amount> <user_id>` ᴏʀ ʀᴇᴘʟʏ ᴛᴏ ᴜsᴇʀ ᴡɪᴛʜ `/bakilimit <amount>`")
                    return
                
            elif len(args) == 1:
                # Format 2: {prefix}bakilimit (amount) - reply required
                if not event.is_reply:
                    await event.respond("✗ Pʟᴇᴀsᴇ Rᴇᴘʟʏ Tᴏ A Usᴇʀ's Mᴇssᴀɢᴇ Oʀ Pʀᴏᴠɪᴅᴇ Usᴇʀ ID!\n\n**Usᴀɢᴇ:**\n`/bakilimit <amount>` (ʀᴇᴘʟʏ ᴛᴏ ᴜsᴇʀ)\n`/bakilimit <amount> <user_id>`")
                    return
                
                try:
                    amount = float(args[0])
                except ValueError:
                    await event.respond("✗ Iɴᴠᴀʟɪᴅ Aᴍᴏᴜɴᴛ! Pʟᴇᴀsᴇ Pʀᴏᴠɪᴅᴇ A Vᴀʟɪᴅ Nᴜᴍʙᴇʀ.")
                    return
                
                # Get user ID from replied message
                replied_msg = await event.get_reply_message()
                user_id = replied_msg.sender_id
                
            else:
                await event.respond("✗ Iɴᴠᴀʟɪᴅ Fᴏʀᴍᴀᴛ! Usᴇ:\n`/bakilimit <amount> <user_id>` ᴏʀ ʀᴇᴘʟʏ ᴛᴏ ᴜsᴇʀ ᴡɪᴛʜ `/bakilimit <amount>`")
                return
            
            # Validate amount (due limit should be non-negative)
            if amount < 0:
                await event.respond("✗ Dᴜᴇ Lɪᴍɪᴛ Cᴀɴɴᴏᴛ Bᴇ Nᴇɢᴀᴛɪᴠᴇ!")
                return
            
            # Get user from database
            user_data = get_user(user_id)
            
            if not user_data:
                await event.respond(f"✗ Usᴇʀ Wɪᴛʜ ID `{user_id}` Nᴏᴛ Fᴏᴜɴᴅ Iɴ Dᴀᴛᴀʙᴀsᴇ!\n\nPʟᴇᴀsᴇ Aᴅᴅ Tʜᴇ Usᴇʀ Fɪʀsᴛ Usɪɴɢ `/adduser`")
                return
            
            # Get previous due limit
            previous_due_limit = user_data.get('due_limit', 0.0)
            
            # Set new due limit
            success = set_due_limit(user_id, amount)
            
            if not success:
                await event.respond("✗ Fᴀɪʟᴇᴅ Tᴏ Uᴘᴅᴀᴛᴇ Dᴜᴇ Lɪᴍɪᴛ. Pʟᴇᴀsᴇ Tʀʏ Aɢᴀɪɴ!")
                return
            
            # Get user details
            user_name = user_data.get('name', 'Unknown')
            group_id = user_data.get('group_id', 'N/A')
            
            # Send success response
            response = f"""```
✓ Dᴜᴇ Lɪᴍɪᴛ Uᴘᴅᴀᴛᴇᴅ
▢ Pʀᴇᴠɪᴏᴜs Lɪᴍɪᴛ  : {previous_due_limit:.2f}
▢ Cᴜʀʀᴇɴᴛ Dᴜᴇ Lɪᴍɪᴛ: {amount:.2f}
"""
            await event.respond(response)
                
        except Exception as e:
            await event.respond(f"✗ Eʀʀᴏʀ Oᴄᴄᴜʀʀᴇᴅ: {str(e)}")
            print(f"✗ Eʀʀᴏʀ Iɴ Bᴀᴋɪʟɪᴍɪᴛ Cᴏᴍᴍᴀɴᴅ: {e}")
