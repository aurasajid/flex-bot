"""
Add Due Balance command - Admin adds due balance to user accounts
"""

import os
from firestoredb import get_user, add_due

def register(client, prefix):
    """Register baki command"""
    
    from telethon import events
    
    @client.on(events.NewMessage(pattern=rf'^{prefix}baki\s+(.+)'))
    async def baki_handler(event):
        """Add due balance command - Admin only"""
        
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
                # Format 1: {prefix}baki (amount) (user_id)
                try:
                    amount = float(args[0])
                    user_id = int(args[1])
                except ValueError:
                    await event.respond("✗ Iɴᴠᴀʟɪᴅ Fᴏʀᴍᴀᴛ! Usᴇ:\n`/baki <amount> <user_id>` ᴏʀ ʀᴇᴘʟʏ ᴛᴏ ᴜsᴇʀ ᴡɪᴛʜ `/baki <amount>`")
                    return
                
            elif len(args) == 1:
                # Format 2: {prefix}baki (amount) - reply required
                if not event.is_reply:
                    await event.respond("✗ Pʟᴇᴀsᴇ Rᴇᴘʟʏ Tᴏ A Usᴇʀ's Mᴇssᴀɢᴇ Oʀ Pʀᴏᴠɪᴅᴇ Usᴇʀ ID!\n\n**Usᴀɢᴇ:**\n`/baki <amount>` (ʀᴇᴘʟʏ ᴛᴏ ᴜsᴇʀ)\n`/baki <amount> <user_id>`")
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
                await event.respond("✗ Iɴᴠᴀʟɪᴅ Fᴏʀᴍᴀᴛ! Usᴇ:\n`/baki <amount> <user_id>` ᴏʀ ʀᴇᴘʟʏ ᴛᴏ ᴜsᴇʀ ᴡɪᴛʜ `/baki <amount>`")
                return
            
            # Validate amount
            if amount == 0:
                await event.respond("✗ Aᴍᴏᴜɴᴛ Cᴀɴɴᴏᴛ Bᴇ Zᴇʀᴏ!")
                return
            
            # Get user from database
            user_data = get_user(user_id)
            
            if not user_data:
                await event.respond(f"✗ Usᴇʀ Wɪᴛʜ ID `{user_id}` Nᴏᴛ Fᴏᴜɴᴅ Iɴ Dᴀᴛᴀʙᴀsᴇ!\n\nPʟᴇᴀsᴇ Aᴅᴅ Tʜᴇ Usᴇʀ Fɪʀsᴛ Usɪɴɢ `/adduser`")
                return
            
            # Get previous due balance
            previous_due_balance = user_data.get('due_balance', 0.0)
            
            # Add due balance
            success = add_due(user_id, amount)
            
            if not success:
                await event.respond("✗ Fᴀɪʟᴇᴅ Tᴏ Uᴘᴅᴀᴛᴇ Dᴜᴇ Bᴀʟᴀɴᴄᴇ. Pʟᴇᴀsᴇ Tʀʏ Aɢᴀɪɴ!")
                return
            
            # Calculate new due balance
            new_due_balance = previous_due_balance + amount
            
            # Get user details
            user_name = user_data.get('name', 'Unknown')
            group_id = user_data.get('group_id', 'N/A')
            
            # Format amount display
            amount_text = f"+{amount}" if amount > 0 else str(amount)
            
            # Send success response
            response = f"""
✓ Dᴜᴇ Bᴀʟᴀɴᴄᴇ Uᴘᴅᴀᴛᴇᴅ
▢ Dᴜᴇ Bᴀʟᴀɴᴄᴇ Aᴅᴅᴇᴅ    : {amount_text}
▢ Pʀᴇᴠɪᴏᴜs Dᴜᴇ Bᴀʟᴀɴᴄᴇ: {previous_due_balance:.2f}
▢ Nᴇᴡ Dᴜᴇ Bᴀʟᴀɴᴄᴇ     : {new_due_balance:.2f}
"""
            await event.respond(response)
                
        except Exception as e:
            await event.respond(f"✗ Eʀʀᴏʀ Oᴄᴄᴜʀʀᴇᴅ: {str(e)}")
            print(f"✗ Eʀʀᴏʀ ɪɴ ʙᴀᴋɪ ᴄᴏᴍᴍᴀɴᴅ: {e}")
