"""
Add Balance command - Admin adds balance to user accounts
"""

import os
from firestoredb import get_user, add_balance

def register(client, prefix):
    """Register addbalance command"""
    
    from telethon import events
    
    @client.on(events.NewMessage(pattern=rf'^{prefix}addbalance\s+(.+)'))
    async def addbalance_handler(event):
        """Add balance command - Admin only"""
        
        # Get admin IDs from environment variable
        admin_ids_str = os.getenv('ADMIN_IDS', '')
        if not admin_ids_str:
            await event.respond("✗ Nᴏ ᴀᴅᴍɪɴs ᴀʀᴇ ᴄᴏɴғɪɢᴜʀᴇᴅ. Cᴏɴᴛᴀᴄᴛ ᴅᴇᴠ!")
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
            await event.respond("✗Aᴄᴄᴇss ᴅᴇɴɪᴇᴅ! Yᴏᴜ ᴀʀᴇ ɴᴏᴛ ᴀɴ ᴀᴅᴍɪɴ.")
            return
        
        try:
            # Parse command arguments
            args = event.pattern_match.group(1).strip().split()
            
            # Determine command format and extract data
            if len(args) == 2:
                # Format 1: {prefix}addbalance (amount) (user_id)
                try:
                    amount = float(args[0])
                    user_id = int(args[1])
                except ValueError:
                    await event.respond("✗Iɴᴠᴀʟɪᴅ ғᴏʀᴍᴀᴛᴇ Usᴇ:\n`{prefix}addbalance` <amount> ʙʏ ʀᴇᴘʟʏɪɴɢ ᴛᴏ ᴀ ᴜsᴇʀs ᴍᴇssᴀɢᴇ. ")
                    return
                
            elif len(args) == 1:
                # Format 2: {prefix}addbalance (amount) - reply required
                if not event.is_reply:
                    await event.respond("❏ Pʟᴇᴀsᴇ ʀᴇᴘʟʏ ᴛᴏ ᴀ ᴜsᴇʀs ᴍᴇssᴀɢᴇ!`")
                    return
                
                try:
                    amount = float(args[0])
                except ValueError:
                    await event.respond("✗ Iɴᴠᴀʟɪᴅ ᴀᴍᴏᴜɴᴛ ᴘʟᴇᴀsᴇ ᴇɴᴛᴇʀ ᴀ ᴠᴀʟɪᴅ ᴀᴍᴏᴜɴᴛ.")
                    return
                
                # Get user ID from replied message
                replied_msg = await event.get_reply_message()
                user_id = replied_msg.sender_id
                
            else:
                await event.respond("❏ Pʟᴇᴀsᴇ ʀᴇᴘʟʏ ᴛᴏ ᴀ ᴜsᴇʀs ᴍᴇssᴀɢᴇ!")
                return
            
            # Validate amount
            if amount == 0:
                await event.respond("✗ Aᴍᴏᴜɴᴛ ᴄᴀɴ'ᴛ ʙᴇ ᴢᴇʀᴏ!")
                return
            
            # Get user from database
            user_data = get_user(user_id)
            
            if not user_data:
                await event.respond(f"✗Usᴇʀ Iᴅ`{user_id}` ɴᴏᴛ ғᴏᴜɴᴅ ɪɴ ᴛʜᴇ ᴅᴀᴛᴀʙᴀᴇ!")
                return
            
            # Get previous balance
            previous_balance = user_data.get('balance', 0.0)
            
            # Add balance
            success = add_balance(user_id, amount)
            
            if not success:
                await event.respond("✗ Fᴀɪʟᴇᴅ ᴛᴏ ᴜᴘᴅᴀᴛᴇ ʙᴀʟᴀɴᴄᴇ! Tʀʏ ᴀɢᴀɪɴ.")
                return
            
            # Calculate new balance
            new_balance = previous_balance + amount
            
            # Get user details
            user_name = user_data.get('name', 'Unknown')
            group_id = user_data.get('group_id', 'N/A')
            
            # Format amount display
            amount_text = f"+{amount}" if amount > 0 else str(amount)
            
            # Send success response
            response = f"""
✔ Balance Updated
❒ Aᴍᴏᴜɴᴛ ᴀᴅᴅᴇᴅ    : {amount_text}
❒ Pʀᴇᴠɪᴏᴜs Bᴀʟᴀɴᴄᴇ : {previous_balance:.2f}
❒ Nᴇᴡ Bᴀʟᴀɴᴄᴇ     : {new_balance:.2f}
"""
            await event.respond(response)
                
        except Exception as e:
            await event.respond(f"✗Eʀʀᴏʀ ᴏᴄᴄᴜʀᴇᴅ! {str(e)}")
            print(f"❌ Error in addbalance command: {e}")
