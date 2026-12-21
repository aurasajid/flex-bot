"""
Duplicate Check command - Admin can detect and remove duplicate codes
"""

import os
from collections import Counter
from firestoredb import get_product_codes, delete_product_code

def register(client, prefix):
    """Register duplicatecheck command"""
    
    from telethon import events
    
    @client.on(events.NewMessage(pattern=rf'^{prefix}duplicatecheck$'))
    async def duplicatecheck_handler(event):
        """Check and remove duplicate codes - Admin only"""
        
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
        
        # Send initial message
        status_msg = await event.respond("❒ **Sᴛᴀʀᴛɪɴɢ Dᴜᴘʟɪᴄᴀᴛᴇ Cʜᴇᴄᴋ...**\nTʜɪs Mᴀʏ Tᴀᴋᴇ A Wʜɪʟᴇ. Pʟᴇᴀsᴇ Wᴀɪᴛ...")
        
        try:
            # List of all products
            products = [
                "20UC", "36UC", "80UC", "160UC", "161UC",
                "405UC", "800UC", "810UC", "1625UC", "2000UC"
            ]
            
            total_duplicates_removed = 0
            products_with_duplicates = []
            detailed_report = []
            
            # Process each product
            for index, product_name in enumerate(products, 1):
                # Update status
                await status_msg.edit(
                    f"❒ **Pʀᴏᴄᴇssɪɴɢ...**\n\n"
                    f"Pʀᴏɢʀᴇss: {index}/{len(products)}\n"
                    f"Cᴜʀʀᴇɴᴛ: **{product_name}**\n"
                    f"Dᴜᴘʟɪᴄᴀᴛᴇs Rᴇᴍᴏᴠᴇᴅ Sᴏ Fᴀʀ: `{total_duplicates_removed}`"
                )
                
                # Get all codes for this product
                codes = get_product_codes(product_name)
                
                if codes is None or len(codes) == 0:
                    continue
                
                # Count occurrences of each code
                code_counts = Counter(codes)
                
                # Find duplicates (codes that appear more than once)
                duplicates = {code: count for code, count in code_counts.items() if count > 1}
                
                if duplicates:
                    products_with_duplicates.append(product_name)
                    product_duplicates_removed = 0
                    duplicate_details = []
                    
                    # Remove duplicates (keep only 1 of each)
                    for code, count in duplicates.items():
                        # Delete (count - 1) instances, keeping 1
                        duplicates_to_remove = count - 1
                        
                        for _ in range(duplicates_to_remove):
                            success = delete_product_code(product_name, code)
                            if success:
                                product_duplicates_removed += 1
                                total_duplicates_removed += 1
                        
                        duplicate_details.append(f"  ➲ `{code}` (ʜᴀᴅ {count} ᴄᴏᴘɪᴇs, ʀᴇᴍᴏᴠᴇᴅ {duplicates_to_remove})")
                    
                    # Store detailed info
                    detailed_report.append({
                        'product': product_name,
                        'removed': product_duplicates_removed,
                        'details': duplicate_details
                    })
            
            # Build final report
            if total_duplicates_removed > 0:
                response = "✓ **DUPLICATE CHECK COMPLETED**\n"
                response += "━━━━━━━━━━━━━━━━━━━━\n\n"
                response += f"❒ **Tᴏᴛᴀʟ Dᴜᴘʟɪᴄᴀᴛᴇs Rᴇᴍᴏᴠᴇᴅ:** `{total_duplicates_removed}`\n"
                response += f"❒ **Pʀᴏᴅᴜᴄᴛs Aғғᴇᴄᴛᴇᴅ:** `{len(products_with_duplicates)}`\n\n"
                
                if products_with_duplicates:
                    response += f"**Pʀᴏᴅᴜᴄᴛs Wɪᴛʜ Dᴜᴘʟɪᴄᴀᴛᴇs:**\n{', '.join(products_with_duplicates)}\n\n"
                
                response += "━━━━━━━━━━━━━━━━━━━━\n"
                response += "**Dᴇᴛᴀɪʟᴇᴅ Rᴇᴘᴏʀᴛ:**\n\n"
                
                for report in detailed_report:
                    response += f"❒ **{report['product']}** ➲ Rᴇᴍᴏᴠᴇᴅ `{report['removed']}` ᴅᴜᴘʟɪᴄᴀᴛᴇ(s)\n"
                    for detail in report['details'][:5]:  # Show first 5 to avoid message being too long
                        response += f"{detail}\n"
                    if len(report['details']) > 5:
                        response += f"  ... ᴀɴᴅ {len(report['details']) - 5} ᴍᴏʀᴇ\n"
                    response += "\n"
                
                # If message is too long, split it
                if len(response) > 4000:
                    # Send summary first
                    summary = "✓ **DUPLICATE CHECK COMPLETED**\n"
                    summary += "━━━━━━━━━━━━━━━━━━━━\n\n"
                    summary += f"❒ **Tᴏᴛᴀʟ Dᴜᴘʟɪᴄᴀᴛᴇs Rᴇᴍᴏᴠᴇᴅ:** `{total_duplicates_removed}`\n"
                    summary += f"❒ **Pʀᴏᴅᴜᴄᴛs Aғғᴇᴄᴛᴇᴅ:** `{len(products_with_duplicates)}`\n\n"
                    summary += f"**Pʀᴏᴅᴜᴄᴛs:** {', '.join(products_with_duplicates)}\n\n"
                    summary += "━━━━━━━━━━━━━━━━━━━━\n\n"
                    
                    for report in detailed_report:
                        summary += f"❒ **{report['product']}:** `{report['removed']}` ᴅᴜᴘʟɪᴄᴀᴛᴇs ʀᴇᴍᴏᴠᴇᴅ\n"
                    
                    await status_msg.edit(summary)
                else:
                    await status_msg.edit(response)
            else:
                response = "✓ **DUPLICATE CHECK COMPLETED**\n"
                response += "━━━━━━━━━━━━━━━━━━━━\n\n"
                response += "❒ **Nᴏ Dᴜᴘʟɪᴄᴀᴛᴇs Fᴏᴜɴᴅ!**\n"
                response += "Aʟʟ Pʀᴏᴅᴜᴄᴛ Cᴏᴅᴇs Aʀᴇ Uɴɪǫᴜᴇ.\n\n"
                response += f"Cʜᴇᴄᴋᴇᴅ {len(products)} ᴘʀᴏᴅᴜᴄᴛs."
                
                await status_msg.edit(response)
            
        except Exception as e:
            await status_msg.edit(f"✗ **Eʀʀᴏʀ Oᴄᴄᴜʀʀᴇᴅ Dᴜʀɪɴɢ Dᴜᴘʟɪᴄᴀᴛᴇ Cʜᴇᴄᴋ:**\n\n`{str(e)}`")
            print(f"✗ Eʀʀᴏʀ ɪɴ ᴅᴜᴘʟɪᴄᴀᴛᴇᴄʜᴇᴄᴋ ᴄᴏᴍᴍᴀɴᴅ: {e}")
