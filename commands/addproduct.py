"""
Add Product command - Admin creates new products with name and price
"""

import os
from firestoredb import create_product, product_exists

def register(client, prefix):
    """Register addproduct command"""
    
    from telethon import events
    
    @client.on(events.NewMessage(pattern=rf'^{prefix}addproduct\s+(.+)'))
    async def addproduct_handler(event):
        """Add product command - Admin only"""
        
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
            
            # Check if we have at least 2 arguments (name and price)
            if len(args) < 2:
                await event.respond(
                    f"✗ **Iɴᴠᴀʟɪᴅ Fᴏʀᴍᴀᴛ!**\n\n"
                    f"**Usᴀɢᴇ:** `{prefix}addproduct <product_name> <price>`\n"
                    f"**Exᴀᴍᴘʟᴇ:** `{prefix}addproduct Netflix 450`"
                )
                return
            
            # Last argument is price, everything else is product name
            price_str = args[-1]
            product_name = ' '.join(args[:-1])
            
            # Validate price
            try:
                price = float(price_str)
                if price < 0:
                    await event.respond("✗ Pʀɪᴄᴇ Cᴀɴɴᴏᴛ Bᴇ Nᴇɢᴀᴛɪᴠᴇ!")
                    return
            except ValueError:
                await event.respond(f"✗ Iɴᴠᴀʟɪᴅ Pʀɪᴄᴇ: `{price_str}`\nPʀɪᴄᴇ Mᴜsᴛ Bᴇ A Nᴜᴍʙᴇʀ!")
                return
            
            # Check if product already exists
            if product_exists(product_name):
                await event.respond(f"▣ Pʀᴏᴅᴜᴄᴛ **{product_name}** Aʟʀᴇᴀᴅʏ Exɪsᴛs Iɴ Tʜᴇ Dᴀᴛᴀʙᴀsᴇ!")
                return
            
            # Create the product
            success = create_product(
                product_name=product_name,
                price=price
            )
            
            if success:
                response = f"""
▣ Pʀᴏᴅᴜᴄᴛ Aᴅᴅᴇᴅ Sᴜᴄᴄᴇssғᴜʟʟʏ ✓

▢ **Pʀᴏᴅᴜᴄᴛ:** {product_name}
▢ **Pʀɪᴄᴇ:** {price:.2f}
▢ **Sᴛᴀᴛᴜs:** Aᴄᴛɪᴠᴇ
"""
                await event.respond(response)
            else:
                await event.respond("✗ Fᴀɪʟᴇᴅ Tᴏ Aᴅᴅ Pʀᴏᴅᴜᴄᴛ. Pʟᴇᴀsᴇ Tʀʏ Aɢᴀɪɴ!")
                
        except Exception as e:
            await event.respond(f"✗ Eʀʀᴏʀ Oᴄᴄᴜʀʀᴇᴅ: {str(e)}")
            print(f"✗ Eʀʀᴏʀ Iɴ Aᴅᴅᴘʀᴏᴅᴜᴄᴛ Cᴏᴍᴍᴀɴᴅ: {e}")
