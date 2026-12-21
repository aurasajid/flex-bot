"""
Sign Out - Admin removes user from the database by replying to their message
"""

import os
from firestoredb import (
    user_exists,
    get_user,
    delete_user,
    clear_all_user_product_prices
)

def register(client, prefix):
    """Register signout command"""
    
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
    
    @client.on(events.NewMessage(pattern=rf'^{prefix}signout$'))
    async def signout_handler(event):
        """Sign out user from database - Admin only"""
        
        # Check admin permission
        if not is_admin(event.sender_id):
            await event.respond("✗ Tʜɪs Cᴏᴍᴍᴀɴᴅ Is Fᴏʀ Aᴅᴍɪɴs Oɴʟʏ!")
            return
        
        # Check if message is a reply
        if not event.is_reply:
            await event.respond(
                "✗ Pʟᴇᴀsᴇ Rᴇᴘʟʏ Tᴏ A Usᴇʀ's Mᴇssᴀɢᴇ Tᴏ Sɪɢɴ Tʜᴇᴍ Oᴜᴛ!\n\n"
                f"**Usᴀɢᴇ:** Rᴇᴘʟʏ Tᴏ A Usᴇʀ Aɴᴅ Tʏᴘᴇ `{prefix}signout`"
            )
            return
        
        try:
            # Get the replied message and user details
            replied_msg = await event.get_reply_message()
            target_user_id = replied_msg.sender_id
            user = await replied_msg.get_sender()
            
            # Get user's name
            if hasattr(user, 'first_name'):
                name = user.first_name or "Unknown"
                if hasattr(user, 'last_name') and user.last_name:
                    name += f" {user.last_name}"
            else:
                name = "Unknown User"
            
            # Check if user exists in database
            if not user_exists(target_user_id):
                await event.respond(
                    f"✗ Usᴇʀ **{name}** (`{target_user_id}`) Is Nᴏᴛ Rᴇɢɪsᴛᴇʀᴇᴅ In Tʜᴇ Dᴀᴛᴀʙᴀsᴇ!"
                )
                return
            
            # Get user data to check status and gather info
            user_data = get_user(target_user_id)
            if not user_data:
                await event.respond(
                    f"✗ Fᴀɪʟᴇᴅ Tᴏ Rᴇᴛʀɪᴇᴠᴇ Usᴇʀ Dᴀᴛᴀ Fᴏʀ **{name}** (`{target_user_id}`)!"
                )
                return
            
            user_status = user_data.get('status', 'Regular')
            user_balance = user_data.get('balance', 0.0)
            user_due = user_data.get('due_balance', 0.0)
            custom_prices = user_data.get('product_prices', {})
            custom_price_count = len(custom_prices)
            
            # If user is Special, clear all custom product prices first
            if user_status == "Special":
                clear_success = clear_all_user_product_prices(target_user_id)
                
                if not clear_success:
                    await event.respond(
                        f"✗ Fᴀɪʟᴇᴅ Tᴏ Cʟᴇᴀʀ Cᴜsᴛᴏᴍ Pʀɪᴄᴇs Fᴏʀ **{name}**!\n"
                        "Pʟᴇᴀsᴇ Tʀʏ Aɢᴀɪɴ."
                    )
                    return
            
            # Delete the user
            delete_success = delete_user(target_user_id)
            
            if not delete_success:
                await event.respond(
                    f"✗ Fᴀɪʟᴇᴅ Tᴏ Dᴇʟᴇᴛᴇ Usᴇʀ **{name}** Fʀᴏᴍ Tʜᴇ Dᴀᴛᴀʙᴀsᴇ!\n"
                    "Pʟᴇᴀsᴇ Tʀʏ Aɢᴀɪɴ."
                )
                return
            
            # Build success response
            special_info = ""
            if user_status == "Special" and custom_price_count > 0:
                products_list = "\n".join(
                    [f"❏ {product}: {price:.2f}" for product, price in custom_prices.items()]
                )
                special_info = f"\n\n**Cʟᴇᴀʀᴇᴅ Cᴜsᴛᴏᴍ Rᴀᴛᴇs:** {custom_price_count} product(s)\n{products_list}"
            
            balance_info = ""
            if user_balance > 0 or user_due > 0:
                balance_info = f"\n❏ **Fɪɴᴀʟ Bᴀʟᴀɴᴄᴇ:** {user_balance:.2f}"
                if user_due > 0:
                    balance_info += f"\n❏ **Pᴇɴᴅɪɴɢ Dᴜᴇ:** {user_due:.2f}"
            
            response = f"""
✓ **Usᴇʀ Sɪɢɴᴇᴅ Oᴜᴛ Sᴜᴄᴄᴇssғᴜʟʟʏ!**

❏ **Usᴇʀ:** {name}
❏ **Usᴇʀ ID:** `{target_user_id}`
❏ **Sᴛᴀᴛᴜs:** {user_status}{balance_info}{special_info}

Usᴇʀ Aᴄᴄᴏᴜɴᴛ Hᴀs Bᴇᴇɴ Rᴇᴍᴏᴠᴇᴅ Fʀᴏᴍ Tʜᴇ Dᴀᴛᴀʙᴀsᴇ.
"""
            
            await event.respond(response)
                
        except Exception as e:
            await event.respond(f"✗ Eʀʀᴏʀ Oᴄᴄᴜʀʀᴇᴅ: {str(e)}")
            print(f"✗ Eʀʀᴏʀ In Sɪɢɴᴏᴜᴛ Cᴏᴍᴍᴀɴᴅ: {e}")
