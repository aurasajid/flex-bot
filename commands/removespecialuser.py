"""
Remove Special User Status - Admin removes special status and clears all custom rates
"""

import os
from firestoredb import (
    user_exists,
    get_user,
    update_user,
    clear_all_user_product_prices
)

def register(client, prefix):
    """Register remove special user command"""
    
    from telethon import events
    
    def get_admin_ids():
        """Get list of admin IDs from environment"""
        admin_ids_str = os.getenv('ADMIN_IDS', '')
        if not admin_ids_str:
            return None
        
        try:
            return [int(id.strip()) for id in admin_ids_str.split(',') if id.strip()]
        except ValueError:
            return None
    
    def is_admin(user_id):
        """Check if user is admin"""
        admin_ids = get_admin_ids()
        if admin_ids is None:
            return False
        return user_id in admin_ids
    
    @client.on(events.NewMessage(pattern=rf'^{prefix}removespecialuser$'))
    async def removespecialuser_handler(event):
        """Remove special user status and clear all custom rates - Admin only"""
        
        # Check admin permission
        if not is_admin(event.sender_id):
            await event.respond("✗ Tʜɪs Cᴏᴍᴍᴀɴᴅ Is Fᴏʀ Aᴅᴍɪɴs Oɴʟʏ!")
            return
        
        # Check if message is a reply
        if not event.is_reply:
            await event.respond(
                "✗ Pʟᴇᴀsᴇ Rᴇᴘʟʏ Tᴏ A Usᴇʀ's Mᴇssᴀɢᴇ Tᴏ Rᴇᴍᴏᴠᴇ Tʜᴇɪʀ Sᴘᴇᴄɪᴀʟ Sᴛᴀᴛᴜs!\n\n"
                f"**Usᴀɢᴇ:** Rᴇᴘʟʏ Tᴏ A Usᴇʀ Aɴᴅ Tʏᴘᴇ `{prefix}removespecialuser`"
            )
            return
        
        try:
            # Get the replied message and user details
            replied_msg = await event.get_reply_message()
            user_id = replied_msg.sender_id
            user = await replied_msg.get_sender()
            
            # Get user's name
            if hasattr(user, 'first_name'):
                name = user.first_name or "Unknown"
                if hasattr(user, 'last_name') and user.last_name:
                    name += f" {user.last_name}"
            else:
                name = "Unknown User"
            
            # Check if user exists in database
            if not user_exists(user_id):
                await event.respond(
                    f"✗ Usᴇʀ **{name}** (`{user_id}`) Is Nᴏᴛ Rᴇɢɪsᴛᴇʀᴇᴅ In Tʜᴇ Dᴀᴛᴀʙᴀsᴇ!"
                )
                return
            
            # Get user data to check status
            user_data = get_user(user_id)
            if not user_data:
                await event.respond(
                    f"✗ Fᴀɪʟᴇᴅ Tᴏ Rᴇᴛʀɪᴇᴠᴇ Usᴇʀ Dᴀᴛᴀ Fᴏʀ **{name}** (`{user_id}`)!"
                )
                return
            
            # Check if user status is "Special"
            user_status = user_data.get('status', 'Regular')
            if user_status != "Special":
                await event.respond(
                    f"▣ Usᴇʀ **{name}** Is Nᴏᴛ A Sᴘᴇᴄɪᴀʟ Usᴇʀ!\n"
                    f"Cᴜʀʀᴇɴᴛ Sᴛᴀᴛᴜs: **{user_status}**"
                )
                return
            
            # Get all custom prices before clearing (for reporting)
            custom_prices = user_data.get('product_prices', {})
            custom_price_count = len(custom_prices)
            
            # Clear all custom product prices
            clear_success = clear_all_user_product_prices(user_id)
            
            if not clear_success:
                await event.respond(
                    f"✗ Fᴀɪʟᴇᴅ Tᴏ Cʟᴇᴀʀ Cᴜsᴛᴏᴍ Pʀɪᴄᴇs Fᴏʀ **{name}**!\n"
                    "Pʟᴇᴀsᴇ Tʀʏ Aɢᴀɪɴ."
                )
                return
            
            # Update user status to Regular
            update_success = update_user(user_id, status="Regular")
            
            if not update_success:
                await event.respond(
                    f"▣ Cᴜsᴛᴏᴍ Pʀɪᴄᴇs Cʟᴇᴀʀᴇᴅ Bᴜᴛ Fᴀɪʟᴇᴅ Tᴏ Uᴘᴅᴀᴛᴇ Sᴛᴀᴛᴜs Fᴏʀ **{name}**!\n"
                    "Pʟᴇᴀsᴇ Tʀʏ Uᴘᴅᴀᴛɪɴɢ Tʜᴇ Sᴛᴀᴛᴜs Mᴀɴᴜᴀʟʟʏ."
                )
                return
            
            # Build success response
            products_list = ""
            if custom_prices:
                products_list = "\n**Rᴇᴍᴏᴠᴇᴅ Cᴜsᴛᴏᴍ Rᴀᴛᴇs:**\n" + "\n".join(
                    [f"❏ {product}: {price:.2f}" for product, price in custom_prices.items()]
                )
            
            response = f"""
✓ **Sᴘᴇᴄɪᴀʟ Usᴇʀ Sᴛᴀᴛᴜs Rᴇᴍᴏᴠᴇᴅ Sᴜᴄᴄᴇssғᴜʟʟʏ!**

❏ **Usᴇʀ:** {name}
❏ **Usᴇʀ ID:** `{user_id}`
❏ **Sᴛᴀᴛᴜs Cʜᴀɴɢᴇᴅ:** Special → Regular
**⇄** **Cᴜsᴛᴏᴍ Rᴀᴛᴇs Cʟᴇᴀʀᴇᴅ:** {custom_price_count} product(s)
{products_list}

Usᴇʀ Nᴏᴡ Hᴀs Rᴇɢᴜʟᴀʀ Sᴛᴀᴛᴜs Aɴᴅ Usᴇs Dᴇғᴀᴜʟᴛ Pʀɪᴄɪɴɢ Fᴏʀ Aʟʟ Pʀᴏᴅᴜᴄᴛs.
"""
            await event.respond(response)
                
        except Exception as e:
            await event.respond(f"✗ Eʀʀᴏʀ Oᴄᴄᴜʀʀᴇᴅ: {str(e)}")
            print(f"✗ Eʀʀᴏʀ In Rᴇᴍᴏᴠᴇsᴘᴇᴄɪᴀʟᴜsᴇʀ Cᴏᴍᴍᴀɴᴅ: {e}")
