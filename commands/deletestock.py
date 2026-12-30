"""
Delete Stock command - Admin deletes product codes from Shell and UC products
"""

import os
from firestoredb import (
    product_exists,
    get_product_codes,
    delete_multiple_codes,
    get_code_count,
    record_activity,
    execute_query,
    _get_current_timestamp,
)

# Product name mapping (command -> database)
PRODUCT_MAPPING = {
    # UC products
    '20': '20UC',
    '36': '36UC',
    '80': '80UC',
    '160': '160UC',
    '161': '161UC',
    '405': '405UC',
    '800': '800UC',
    '810': '810UC',
    '1625': '1625UC',
    '2000': '2000UC',
    
    # Singapore shells
    '50': '50Sgshell',
    '100': '100Sgshell',
    '250': '250Sgshell',
    '320': '320Sgshell',
    '1000': '1000Sgshell',
    
    # Indonesia shells
    '33': '33Indonesiashell',
    '66': '66Indonesiashell',
    '165': '165Indonesiashell',
    '330': '330Indonesiashell',
    
    # Malaysia shells
    '65': '65Myshell',
    '130': '130Myshell',
    '260': '260Myshell',
    '390': '390Myshell',
    '650': '650Myshell',
    '1300': '1300Myshell',
}

def register(client, prefix):
    """Register deletestock command"""
    
    from telethon import events
    
    @client.on(events.NewMessage(pattern=rf'^{prefix}deletestock\s+(.+)'))
    async def deletestock_handler(event):
        """Delete stock command - Admin only"""
        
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
            
            # Check if we have at least 1 argument (product)
            if len(args) < 1:
                available = ', '.join(sorted(PRODUCT_MAPPING.keys()))
                await event.respond(
                    f"✗ **Iɴᴠᴀʟɪᴅ Fᴏʀᴍᴀᴛ!**\n\n"
                    f"**Usᴀɢᴇ:** `{prefix}deletestock <product> [quantity]`\n"
                    f"**Exᴀᴍᴘʟᴇ:** `{prefix}deletestock 20` (deletes all)\n"
                    f"**Exᴀᴍᴘʟᴇ:** `{prefix}deletestock 20 5` (deletes 5)\n\n"
                    f"**Aᴠᴀɪʟᴀʙʟᴇ Pʀᴏᴅᴜᴄᴛs:** {available}"
                )
                return
            
            # Extract product
            product_cmd = args[0].lower()
            
            # Validate product
            if product_cmd not in PRODUCT_MAPPING:
                available = ', '.join(sorted(PRODUCT_MAPPING.keys()))
                await event.respond(
                    f"✗ **Iɴᴠᴀʟɪᴅ Pʀᴏᴅᴜᴄᴛ!**\n\n"
                    f"**Aᴠᴀɪʟᴀʙʟᴇ Pʀᴏᴅᴜᴄᴛs:** {available}"
                )
                return
            
            # Get actual product name from database
            product_name = PRODUCT_MAPPING[product_cmd]
            
            # Extract quantity (optional - if not provided, delete all)
            quantity = None
            delete_all = True
            
            if len(args) >= 2:
                quantity_str = args[1]
                try:
                    quantity = int(quantity_str)
                    if quantity < 1:
                        await event.respond("✗ Qᴜᴀɴᴛɪᴛʏ Mᴜsᴛ Bᴇ Aᴛ Lᴇᴀsᴛ 1!")
                        return
                    delete_all = False
                except ValueError:
                    await event.respond(f"✗ Iɴᴠᴀʟɪᴅ Qᴜᴀɴᴛɪᴛʏ: `{quantity_str}`\nQᴜᴀɴᴛɪᴛʏ Mᴜsᴛ Bᴇ A Nᴜᴍʙᴇʀ!")
                    return
            
            # Check if product exists in database
            if not product_exists(product_name):
                await event.respond(f"✗ Pʀᴏᴅᴜᴄᴛ **{product_name}** Dᴏᴇs Nᴏᴛ Exɪsᴛ Iɴ Tʜᴇ Dᴀᴛᴀʙᴀsᴇ!")
                return
            
            # Get current stock count
            current_stock = get_code_count(product_name)
            
            if current_stock == 0:
                await event.respond(
                    f"✗ **Nᴏ Sᴛᴏᴄᴋ Aᴠᴀɪʟᴀʙʟᴇ!**\n\n"
                    f"Pʀᴏᴅᴜᴄᴛ **{product_name}** ʜᴀs **0** ᴄᴏᴅᴇs ɪɴ sᴛᴏᴄᴋ."
                )
                return
            
            # If delete_all is True, set quantity to current stock
            if delete_all:
                quantity = current_stock
            else:
                # Check if requested quantity exceeds available stock
                if quantity > current_stock:
                    await event.respond(
                        f"✗ **Iɴsᴜғғɪᴄɪᴇɴᴛ Sᴛᴏᴄᴋ!**\n\n"
                        f"▢ Rᴇǫᴜᴇsᴛᴇᴅ: **{quantity}** ᴄᴏᴅᴇs\n"
                        f"▢ Aᴠᴀɪʟᴀʙʟᴇ: **{current_stock}** ᴄᴏᴅᴇs\n\n"
                        f"Pʟᴇᴀsᴇ ʀᴇᴅᴜᴄᴇ ᴛʜᴇ ǫᴜᴀɴᴛɪᴛʏ."
                    )
                    return
            
            # Send processing message
            if delete_all:
                processing_msg = await event.respond(f"⏳ Dᴇʟᴇᴛɪɴɢ **ALL {current_stock}** ᴄᴏᴅᴇ(s) ғʀᴏᴍ **{product_name}**...")
            else:
                processing_msg = await event.respond(f"⏳ Dᴇʟᴇᴛɪɴɢ **{quantity}** ᴄᴏᴅᴇ(s) ғʀᴏᴍ **{product_name}**...")
            
            # Get codes to delete
            all_codes = get_product_codes(product_name)
            
            if not all_codes or len(all_codes) < quantity:
                await processing_msg.edit("✗ Eʀʀᴏʀ ʀᴇᴛʀɪᴇᴠɪɴɢ ᴄᴏᴅᴇs! Pʟᴇᴀsᴇ ᴛʀʏ ᴀɢᴀɪɴ.")
                return
            
            # Get the first N codes to delete
            codes_to_delete = all_codes[:quantity]
            
            # Delete codes from database
            delete_success = delete_multiple_codes(product_name, codes_to_delete)

            if not delete_success:
                await processing_msg.edit("✗ Fᴀɪʟᴇᴅ ᴛᴏ ᴅᴇʟᴇᴛᴇ ᴄᴏᴅᴇs! Pʟᴇᴀsᴇ ᴛʀʏ ᴀɢᴀɪɴ.")
                return

            try:
                execute_query(
                    """
                    INSERT INTO stock_history (product_name, code_preview, action, quantity, operator, details, created_at)
                    VALUES (?, ?, 'delete', ?, ?, ?, ?)
                    """,
                    (product_name, f"{quantity} code(s)", quantity, f"tg:{sender_id}", "Deleted via deletestock command", _get_current_timestamp()),
                )
                record_activity(
                    f"tg:{sender_id}",
                    "stock_deleted",
                    product_name,
                    f"Deleted {quantity} code(s)",
                )
            except Exception:
                pass
            
            # Calculate remaining stock
            remaining_stock = current_stock - quantity
            
            # Format success response
            if delete_all:
                response = f"""
✓ **Aʟʟ Sᴛᴏᴄᴋ Dᴇʟᴇᴛᴇᴅ Sᴜᴄᴄᴇssғᴜʟʟʏ**

❑ **Pʀᴏᴅᴜᴄᴛ:** {product_name}
❑ **Dᴇʟᴇᴛᴇᴅ:** {quantity} ᴄᴏᴅᴇ(s) (ALL)
❑ **Pʀᴇᴠɪᴏᴜs Sᴛᴏᴄᴋ:** {current_stock}
❑ **Rᴇᴍᴀɪɴɪɴɢ Sᴛᴏᴄᴋ:** {remaining_stock}
"""
            else:
                response = f"""
✓ **Sᴛᴏᴄᴋ Dᴇʟᴇᴛᴇᴅ Sᴜᴄᴄᴇssғᴜʟʟʏ**

❑ **Pʀᴏᴅᴜᴄᴛ:** {product_name}
❑ **Dᴇʟᴇᴛᴇᴅ:** {quantity} ᴄᴏᴅᴇ(s)
❑ **Pʀᴇᴠɪᴏᴜs Sᴛᴏᴄᴋ:** {current_stock}
❑ **Rᴇᴍᴀɪɴɪɴɢ Sᴛᴏᴄᴋ:** {remaining_stock}
"""
            
            await processing_msg.edit(response)
            
        except Exception as e:
            await event.respond(f"✗ Eʀʀᴏʀ Oᴄᴄᴜʀʀᴇᴅ: {str(e)}")
            print(f"✗ Eʀʀᴏʀ ɪɴ ᴅᴇʟᴇᴛᴇsᴛᴏᴄᴋ ᴄᴏᴍᴍᴀɴᴅ: {e}")
            import traceback
            traceback.print_exc()
