"""
Shell Duplicate command - Admin removes duplicate codes from a product
"""

import os
from firestoredb import product_exists, get_product_codes, delete_multiple_codes

# Product name mapping: command_name -> database_name
PRODUCT_MAPPING = {
    # Singapore Shell
    '50': '50Sgshell',
    '100': '100Sgshell',
    '250': '250Sgshell',
    '320': '320Sgshell',
    '1000': '1000Sgshell',
    
    # Indonesia Shell
    '33': '33Indonesiashell',
    '66': '66Indonesiashell',
    '165': '165Indonesiashell',
    '330': '330Indonesiashell',
    
    # Malaysia Shell
    '65': '65Myshell',
    '130': '130Myshell',
    '260': '260Myshell',
    '390': '390Myshell',
    '650': '650Myshell',
    '1300': '1300Myshell',
    '2600': '2600Myshell'
}

def register(client, prefix):
    """Register shellduplicate command"""
    
    from telethon import events
    
    @client.on(events.NewMessage(pattern=rf'^{prefix}shellduplicate\s+(.+)$'))
    async def shellduplicate_handler(event):
        """Remove duplicate codes command - Admin only"""
        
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
        
        # Extract product code from command
        try:
            product_code = event.pattern_match.group(1).strip()
            
            if not product_code:
                await event.respond(f"✗ Pʟᴇᴀsᴇ Pʀᴏᴠɪᴅᴇ A Pʀᴏᴅᴜᴄᴛ Cᴏᴅᴇ!\n\n**Usᴀɢᴇ:** `{prefix}shellduplicate <code>`\n\n**Aᴠᴀɪʟᴀʙʟᴇ Cᴏᴅᴇs:** {', '.join(sorted(PRODUCT_MAPPING.keys(), key=lambda x: int(x)))}")
                return
            
            # Map product code to database product name
            if product_code not in PRODUCT_MAPPING:
                available_codes = ', '.join(sorted(PRODUCT_MAPPING.keys(), key=lambda x: int(x)))
                await event.respond(f"✗ Iɴᴠᴀʟɪᴅ Pʀᴏᴅᴜᴄᴛ Cᴏᴅᴇ: **{product_code}**\n\n**Aᴠᴀɪʟᴀʙʟᴇ Cᴏᴅᴇs:** {available_codes}")
                return
            
            product_name = PRODUCT_MAPPING[product_code]
            
            # Check if product exists
            if not product_exists(product_name):
                await event.respond(f"✗ Pʀᴏᴅᴜᴄᴛ **{product_name}** Dᴏᴇs Nᴏᴛ Exɪsᴛ!")
                return
            
            # Send processing message
            processing_msg = await event.respond(f"⏳ Cʜᴇᴄᴋɪɴɢ Cᴏᴅᴇs Fᴏʀ **{product_name}** (Cᴏᴅᴇ: {product_code})...\n\nPʟᴇᴀsᴇ Wᴀɪᴛ...")
            
            # Get all codes for the product
            codes = get_product_codes(product_name)
            
            if codes is None:
                await processing_msg.edit(f"✗ Fᴀɪʟᴇᴅ Tᴏ Rᴇᴛʀɪᴇᴠᴇ Cᴏᴅᴇs Fᴏʀ **{product_name}**!")
                return
            
            if not codes or len(codes) == 0:
                await processing_msg.edit(f"▢ Pʀᴏᴅᴜᴄᴛ **{product_name}** Hᴀs Nᴏ Cᴏᴅᴇs Lᴏᴀᴅᴇᴅ.")
                return
            
            # Find duplicates
            total_codes = len(codes)
            duplicates_info = find_duplicates(codes)
            
            if not duplicates_info['duplicates_to_remove']:
                await processing_msg.edit(f"""
✓ **Nᴏ Dᴜᴘʟɪᴄᴀᴛᴇs Fᴏᴜɴᴅ!**

▢ **Pʀᴏᴅᴜᴄᴛ:** {product_name}
▢ **Cᴏᴅᴇ:** {product_code}
▢ **Tᴏᴛᴀʟ Cᴏᴅᴇs:** {total_codes}
▢ **Uɴɪǫᴜᴇ Cᴏᴅᴇs:** {duplicates_info['unique_count']}

Aʟʟ Cᴏᴅᴇs Aʀᴇ Uɴɪǫᴜᴇ! ✨
""")
                return
            
            # Update progress message
            await processing_msg.edit(f"⏳ Rᴇᴍᴏᴠɪɴɢ {len(duplicates_info['duplicates_to_remove'])} Dᴜᴘʟɪᴄᴀᴛᴇ Cᴏᴅᴇ(s)...\n\nPʟᴇᴀsᴇ Wᴀɪᴛ...")
            
            # Delete duplicates in batches
            batch_size = 100
            duplicates_to_remove = duplicates_info['duplicates_to_remove']
            total_duplicates = len(duplicates_to_remove)
            removed_count = 0
            failed_count = 0
            
            for i in range(0, total_duplicates, batch_size):
                batch = duplicates_to_remove[i:i + batch_size]
                
                try:
                    if delete_multiple_codes(product_name, batch):
                        removed_count += len(batch)
                    else:
                        failed_count += len(batch)
                    
                    # Update progress for large deletions
                    if total_duplicates > batch_size and i + batch_size < total_duplicates:
                        progress = min(i + batch_size, total_duplicates)
                        await processing_msg.edit(
                            f"⏳ Rᴇᴍᴏᴠɪɴɢ Dᴜᴘʟɪᴄᴀᴛᴇs Fʀᴏᴍ **{product_name}** (Cᴏᴅᴇ: {product_code})...\n\n"
                            f"Pʀᴏɢʀᴇss: {progress}/{total_duplicates} ({int(progress/total_duplicates*100)}%)"
                        )
                except Exception as e:
                    failed_count += len(batch)
                    print(f"✗ Error deleting batch: {e}")
            
            # Delete processing message
            await processing_msg.delete()
            
            # Send final result
            if removed_count > 0:
                response = f"""
Dᴜᴘʟɪᴄᴀᴛᴇs Rᴇᴍᴏᴠᴇᴅ ✓

▢ **Pʀᴏᴅᴜᴄᴛ:** {product_name}
▢ **Cᴏᴅᴇ:** {product_code}
▢ **Oʀɪɢɪɴᴀʟ Tᴏᴛᴀʟ:** {total_codes} codes
▢ **Uɴɪǫᴜᴇ Cᴏᴅᴇs:** {duplicates_info['unique_count']}
▢ **Dᴜᴘʟɪᴄᴀᴛᴇs Fᴏᴜɴᴅ:** {total_duplicates}
✓ **Rᴇᴍᴏᴠᴇᴅ:** {removed_count} duplicate(s)
"""
                if failed_count > 0:
                    response += f"✗ **Fᴀɪʟᴇᴅ Tᴏ Rᴇᴍᴏᴠᴇ:** {failed_count}\n"
                
                response += f"\n▢ **Rᴇᴍᴀɪɴɪɴɢ Cᴏᴅᴇs:** {duplicates_info['unique_count']}"
                
                # Show duplicate statistics if available
                if duplicates_info['duplicate_stats']:
                    response += "\n\n**Dᴜᴘʟɪᴄᴀᴛᴇ Sᴛᴀᴛɪsᴛɪᴄs:**\n"
                    for code, count in list(duplicates_info['duplicate_stats'].items())[:5]:  # Show top 5
                        response += f"└ `{code[:8]}...` appeared {count} times\n"
                    
                    if len(duplicates_info['duplicate_stats']) > 5:
                        response += f"└ ... and {len(duplicates_info['duplicate_stats']) - 5} more\n"
                
                await event.respond(response)
            else:
                await event.respond(f"✗ Fᴀɪʟᴇᴅ Tᴏ Rᴇᴍᴏᴠᴇ Dᴜᴘʟɪᴄᴀᴛᴇs Fʀᴏᴍ **{product_name}**. Pʟᴇᴀsᴇ Cʜᴇᴄᴋ Tʜᴇ Lᴏɢs!")
                
        except Exception as e:
            await event.respond(f"✗ Eʀʀᴏʀ Oᴄᴄᴜʀʀᴇᴅ: {str(e)}")
            print(f"✗ Error in shellduplicate command: {e}")


def find_duplicates(codes: list) -> dict:
    """
    Find duplicate codes in a list
    
    Args:
        codes: List of codes
    
    Returns:
        dict: Dictionary containing duplicate information
            - unique_count: Number of unique codes
            - duplicates_to_remove: List of duplicate codes to remove (keeping first occurrence)
            - duplicate_stats: Dictionary of code: count for codes that appear more than once
    """
    try:
        if not codes:
            return {
                'unique_count': 0,
                'duplicates_to_remove': [],
                'duplicate_stats': {}
            }
        
        # Track code occurrences
        code_occurrences = {}
        codes_in_order = []
        
        for code in codes:
            if code not in code_occurrences:
                code_occurrences[code] = []
                codes_in_order.append(code)
            code_occurrences[code].append(code)
        
        # Find duplicates (all occurrences except the first one)
        duplicates_to_remove = []
        duplicate_stats = {}
        
        for code, occurrences in code_occurrences.items():
            if len(occurrences) > 1:
                # Keep the first occurrence, mark the rest for deletion
                duplicates_to_remove.extend(occurrences[1:])
                duplicate_stats[code] = len(occurrences)
        
        return {
            'unique_count': len(codes_in_order),
            'duplicates_to_remove': duplicates_to_remove,
            'duplicate_stats': duplicate_stats
        }
        
    except Exception as e:
        print(f"✗ Error finding duplicates: {e}")
        return {
            'unique_count': 0,
            'duplicates_to_remove': [],
            'duplicate_stats': {}
        }
