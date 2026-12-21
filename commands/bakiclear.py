"""
Bakiclear command - Admin clears user's due balance
"""

import os
from datetime import datetime
from zoneinfo import ZoneInfo
from firestoredb import get_user, user_exists, set_due

def register(client, prefix):
    """Register bakiclear command"""
    
    from telethon import events
    
    @client.on(events.NewMessage(pattern=rf'^{prefix}bakiclear$'))
    async def bakiclear_handler(event):
        """Bakiclear command - Admin clears user's due balance by replying"""
        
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
            await event.respond("✗ Pʟᴇᴀsᴇ Rᴇᴘʟʏ Tᴏ A Usᴇʀ's Mᴇssᴀɢᴇ Tᴏ Cʟᴇᴀʀ Tʜᴇɪʀ Dᴜᴇ Bᴀʟᴀɴᴄᴇ!")
            return
        
        try:
            # Get the replied message
            replied_msg = await event.get_reply_message()
            
            # Extract target user ID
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
                await event.respond("✗ Fᴀɪʟᴇᴅ Tᴏ Rᴇᴛʀɪᴇᴠᴇ Usᴇʀ Dᴀᴛᴀ. Pʟᴇᴀsᴇ Tʀʏ Aɢᴀɪɴ!")
                return
            
            # Extract user details
            user_name = user_data.get('name', 'Unknown')
            previous_due = user_data.get('due_balance', 0.0)
            
            # Check if user has any due balance
            if previous_due <= 0:
                await event.respond(f"▣ **{user_name}** ʜᴀs ɴᴏ ᴅᴜᴇ ʙᴀʟᴀɴᴄᴇ ᴛᴏ ᴄʟᴇᴀʀ.")
                return
            
            # Clear the due balance
            success = set_due(target_user_id, 0)
            
            if not success:
                await event.respond("✗ Fᴀɪʟᴇᴅ Tᴏ Cʟᴇᴀʀ Dᴜᴇ Bᴀʟᴀɴᴄᴇ. Pʟᴇᴀsᴇ Tʀʏ Aɢᴀɪɴ!")
                return
            
            # Get current date and time in Bangladesh timezone
            bd_timezone = ZoneInfo('Asia/Dhaka')
            current_time = datetime.now(bd_timezone)
            formatted_date = current_time.strftime('%d-%b-%Y %I:%M %p')
            
            # Get admin's profile name
            admin_user = await event.get_sender()
            admin_name = admin_user.first_name
            if admin_user.last_name:
                admin_name += f" {admin_user.last_name}"
            
            # Format previous due with commas
            previous_due_formatted = f"{previous_due:,.2f}" if isinstance(previous_due, (int, float)) else str(previous_due)
            
            # Create success message
            success_message = f"""✓ Dᴜᴇ Cʟᴇᴀʀᴇᴅ Sᴜᴄᴄᴇssғᴜʟʟʏ
━━━━━━━━━━━━━━━━━━━
▢ Usᴇʀ       : {user_name}
▢ Aᴍᴏᴜɴᴛ     : {previous_due_formatted} BDT
▢ Dᴀᴛᴇ       : {formatted_date}
▢ Sᴛᴀᴛᴜs     : Pᴀɪᴅ ✓

Tʜᴀɴᴋ Yᴏᴜ Fᴏʀ Yᴏᴜʀ Sᴜᴘᴘᴏʀᴛ
━━━━━━━━━━━━━━━━━━━
▣ Pᴏᴡᴇʀᴇᴅ Bʏ {admin_name}"""
            
            await event.respond(success_message)
            
        except Exception as e:
            await event.respond(f"✗ Eʀʀᴏʀ Oᴄᴄᴜʀʀᴇᴅ: {str(e)}")
            print(f"✗ Eʀʀᴏʀ ɪɴ ʙᴀᴋɪᴄʟᴇᴀʀ ᴄᴏᴍᴍᴀɴᴅ: {e}")
