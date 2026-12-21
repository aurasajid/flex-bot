"""
Shell Load command - Admin loads product codes by replying to a message containing codes
"""

import os
import re
from firestoredb import product_exists, add_product_codes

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
    '2600': '2600Myshell',
}

def register(client, prefix):
    """Register shelload command"""
    
    from telethon import events
    
    @client.on(events.NewMessage(pattern=rf'^{prefix}shelload\s+(.+)$'))
    async def shelload_handler(event):
        """Load product codes command - Admin only"""
        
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
            await event.respond("✗ Pʟᴇᴀsᴇ Rᴇᴘʟʏ Tᴏ A Mᴇssᴀɢᴇ Cᴏɴᴛᴀɪɴɪɴɢ Pʀᴏᴅᴜᴄᴛ Cᴏᴅᴇs!")
            return
        
        # Extract product code from command
        try:
            product_code = event.pattern_match.group(1).strip()
            
            if not product_code:
                await event.respond(f"✗ Pʟᴇᴀsᴇ Pʀᴏᴠɪᴅᴇ A Pʀᴏᴅᴜᴄᴛ Cᴏᴅᴇ!\n\n**Usᴀɢᴇ:** `{prefix}shelload <code>`\n\n**Aᴠᴀɪʟᴀʙʟᴇ Cᴏᴅᴇs:** {', '.join(sorted(PRODUCT_MAPPING.keys(), key=lambda x: int(x)))}")
                return
            
            # Map product code to database product name
            if product_code not in PRODUCT_MAPPING:
                available_codes = ', '.join(sorted(PRODUCT_MAPPING.keys(), key=lambda x: int(x)))
                await event.respond(f"✗ Iɴᴠᴀʟɪᴅ Pʀᴏᴅᴜᴄᴛ Cᴏᴅᴇ: **{product_code}**\n\n**Aᴠᴀɪʟᴀʙʟᴇ Cᴏᴅᴇs:** {available_codes}")
                return
            
            product_name = PRODUCT_MAPPING[product_code]
            
            # Check if product exists
            if not product_exists(product_name):
                await event.respond(f"✗ Pʀᴏᴅᴜᴄᴛ **{product_name}** Dᴏᴇs Nᴏᴛ Exɪsᴛ Iɴ Dᴀᴛᴀʙᴀsᴇ!\n\nPʟᴇᴀsᴇ Cʀᴇᴀᴛᴇ Tʜᴇ Pʀᴏᴅᴜᴄᴛ Fɪʀsᴛ Bᴇғᴏʀᴇ Lᴏᴀᴅɪɴɢ Cᴏᴅᴇs.")
                return
            
            # Get the replied message
            replied_msg = await event.get_reply_message()
            
            if not replied_msg or not replied_msg.text:
                await event.respond("✗ Tʜᴇ Rᴇᴘʟɪᴇᴅ Mᴇssᴀɢᴇ Dᴏᴇs Nᴏᴛ Cᴏɴᴛᴀɪɴ Aɴʏ Tᴇxᴛ!")
                return
            
            # Extract codes from the message
            message_text = replied_msg.text
            codes = extract_codes(message_text)
            
            if not codes:
                await event.respond("✗ Nᴏ Vᴀʟɪᴅ 16-ᴅɪɢɪᴛ Cᴏᴅᴇs Fᴏᴜɴᴅ Iɴ Tʜᴇ Mᴇssᴀɢᴇ!\n\nCᴏᴅᴇs Mᴜsᴛ Bᴇ Exᴀᴄᴛʟʏ 16 Dɪɢɪᴛs.")
                return
            
            # Send processing message
            processing_msg = await event.respond(f"⏳ Pʀᴏᴄᴇssɪɴɢ {len(codes)} Cᴏᴅᴇ(s) Fᴏʀ **{product_name}** (Cᴏᴅᴇ: {product_code})...\n\nPʟᴇᴀsᴇ Wᴀɪᴛ...")
            
            # Add codes to product in batches to avoid database pressure
            batch_size = 100  # Process 100 codes at a time
            total_codes = len(codes)
            added_count = 0
            failed_count = 0
            
            for i in range(0, total_codes, batch_size):
                batch = codes[i:i + batch_size]
                
                try:
                    # Add batch to database
                    if add_product_codes(product_name, batch):
                        added_count += len(batch)
                    else:
                        failed_count += len(batch)
                    
                    # Update progress every batch
                    if total_codes > batch_size and i + batch_size < total_codes:
                        progress = min(i + batch_size, total_codes)
                        await processing_msg.edit(
                            f"⏳ Pʀᴏᴄᴇssɪɴɢ Cᴏᴅᴇs Fᴏʀ **{product_name}** (Cᴏᴅᴇ: {product_code})...\n\n"
                            f"Pʀᴏɢʀᴇss: {progress}/{total_codes} ({int(progress/total_codes*100)}%)"
                        )
                except Exception as e:
                    failed_count += len(batch)
                    print(f"✗ Error adding batch: {e}")
            
            # Delete processing message
            await processing_msg.delete()
            
            # Send final result
            if added_count > 0:
                response = f"""
𝙲𝚘𝚍𝚎𝚜 𝙻𝚘𝚊𝚍𝚎𝚍 Sᴜᴄᴄᴇssғᴜʟʟʏ ✓

▢ **Pʀᴏᴅᴜᴄᴛ:** {product_name}
▢ **Cᴏᴅᴇ:** {product_code}
✓ **Aᴅᴅᴇᴅ:** {added_count} code(s)
"""
                if failed_count > 0:
                    response += f"✗ **Fᴀɪʟᴇᴅ:** {failed_count} code(s)\n"
                
                response += f"\n▢ **Tᴏᴛᴀʟ Cᴏᴅᴇs Lᴏᴀᴅᴇᴅ:** {added_count}"
                
                await event.respond(response)
            else:
                await event.respond(f"✗ Fᴀɪʟᴇᴅ Tᴏ Lᴏᴀᴅ Cᴏᴅᴇs Fᴏʀ **{product_name}** (Cᴏᴅᴇ: {product_code}). Pʟᴇᴀsᴇ Cʜᴇᴄᴋ Tʜᴇ Lᴏɢs Aɴᴅ Tʀʏ Aɢᴀɪɴ!")
                
        except Exception as e:
            await event.respond(f"✗ Eʀʀᴏʀ Oᴄᴄᴜʀʀᴇᴅ: {str(e)}")
            print(f"✗ Error in shelload command: {e}")


def extract_codes(text: str) -> list:
    """
    Extract 16-digit codes from text
    
    Args:
        text: Text containing codes
    
    Returns:
        list: List of extracted 16-digit codes (duplicates removed)
    """
    try:
        # Find all 16-digit sequences (consecutive digits only)
        pattern = r'\b\d{16}\b'
        matches = re.findall(pattern, text)
        
        # Remove duplicates while preserving order
        seen = set()
        unique_codes = []
        for code in matches:
            if code not in seen:
                seen.add(code)
                unique_codes.append(code)
        
        return unique_codes
        
    except Exception as e:
        print(f"✗ Error extracting codes: {e}")
        return []
