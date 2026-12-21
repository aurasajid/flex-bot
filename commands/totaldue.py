"""
Total Due command - Display total due balance of all customers
"""

import os
from firestoredb import get_users_with_due

def register(client, prefix):
    """Register total due command"""
    
    from telethon import events
    
    @client.on(events.NewMessage(pattern=rf'^{prefix}totaldue$'))
    async def total_due_handler(event):
        """Get total due amount - Admin only"""
        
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
            # Send processing message
            processing_msg = await event.respond("⏳ Cᴀʟᴄᴜʟᴀᴛɪɴɢ Tᴏᴛᴀʟ Dᴜᴇ...")
            
            # Get all users with due balance
            due_users = get_users_with_due()
            
            # Calculate total due amount
            total_due_amount = 0.0
            for user in due_users:
                due_balance = user.get('due_balance', 0.0)
                total_due_amount += due_balance
            
            # Get sender's name for personalization
            sender = await event.get_sender()
            sender_name = sender.first_name or "Admin"
            
            # Build response message
            response = f"""𝗗𝗲𝗮𝗿 **{sender_name}**,

𝗬𝗼𝘂𝗿 𝘁𝗼𝘁𝗮𝗹 𝗱𝘂𝗲 𝗶𝘀 **{total_due_amount:.2f}** 𝐁𝐃𝐓"""
            
            # Edit the processing message with results
            await processing_msg.edit(response)
            
        except Exception as e:
            await event.respond(f"✗ Eʀʀᴏʀ Oᴄᴄᴜʀʀᴇᴅ: {str(e)}")
            print(f"✗ Eʀʀᴏʀ ɪɴ ᴛᴏᴛᴀʟ ᴅᴜᴇ ᴄᴏᴍᴍᴀɴᴅ: {e}")
