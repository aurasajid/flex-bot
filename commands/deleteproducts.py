"""
Delete Product command - Admin deletes products from the system
"""

import os
from firestoredb import delete_product, product_exists, get_product

def register(client, prefix):
    """Register deleteproduct command"""
    
    from telethon import events
    
    @client.on(events.NewMessage(pattern=rf'^{prefix}deleteproduct\s+(.+)'))
    async def deleteproduct_handler(event):
        """Delete product command - Admin only"""
        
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
            # Parse product name
            product_name = event.pattern_match.group(1).strip()
            
            # Check if product name is provided
            if not product_name:
                await event.respond(
                    f"✗ **Iɴᴠᴀʟɪᴅ Fᴏʀᴍᴀᴛ!**\n\n"
                    f"**Usᴀɢᴇ:** `{prefix}deleteproduct <product_name>`\n"
                    f"**Exᴀᴍᴘʟᴇ:** `{prefix}deleteproduct Netflix`"
                )
                return
            
            # Check if product exists
            if not product_exists(product_name):
                await event.respond(f"✗ Pʀᴏᴅᴜᴄᴛ **{product_name}** Dᴏᴇs Nᴏᴛ Exɪsᴛ Iɴ Tʜᴇ Dᴀᴛᴀʙᴀsᴇ!")
                return
            
            # Get product details before deletion (for confirmation message)
            product_data = get_product(product_name)
            price = product_data.get('price', 0.0) if product_data else 0.0
            codes_count = len(product_data.get('codes', [])) if product_data else 0
            
            # Delete the product
            success = delete_product(product_name)
            
            if success:
                response = f"""
Pʀᴏᴅᴜᴄᴛ Dᴇʟᴇᴛᴇᴅ Sᴜᴄᴄᴇssғᴜʟʟʏ ✓

▢ **Pʀᴏᴅᴜᴄᴛ:** {product_name}
▢ **Pʀɪᴄᴇ:** {price:.2f}
▢ **Cᴏᴅᴇs Dᴇʟᴇᴛᴇᴅ:** {codes_count}
▣ **Sᴛᴀᴛᴜs:** Pᴇʀᴍᴀɴᴇɴᴛʟʏ Rᴇᴍᴏᴠᴇᴅ
"""
                await event.respond(response)
            else:
                await event.respond("✗ Fᴀɪʟᴇᴅ Tᴏ Dᴇʟᴇᴛᴇ Pʀᴏᴅᴜᴄᴛ. Pʟᴇᴀsᴇ Tʀʏ Aɢᴀɪɴ!")
                
        except Exception as e:
            await event.respond(f"✗ Eʀʀᴏʀ Oᴄᴄᴜʀʀᴇᴅ: {str(e)}")
            print(f"✗ Eʀʀᴏʀ Iɴ Dᴇʟᴇᴛᴇᴘʀᴏᴅᴜᴄᴛ Cᴏᴍᴍᴀɴᴅ: {e}")
