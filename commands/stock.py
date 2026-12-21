"""
Stock command - Shows inventory of all products with codes and total worth
"""

import os
from firestoredb import get_code_count, get_all_products

def register(client, prefix):
    """Register stock command"""
    
    from telethon import events
    
    @client.on(events.NewMessage(pattern=rf'^{prefix}stock$'))
    async def stock_handler(event):
        """Stock command - Admin only"""
        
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
            processing_msg = await event.respond("➜ Fᴇᴛᴄʜɪɴɢ Sᴛᴏᴄᴋ Iɴғᴏʀᴍᴀᴛɪᴏɴ...")
            
            # Fetch fresh prices from database
            all_products = get_all_products()
            prices = {p['product_name']: p['price'] for p in all_products if 'product_name' in p and 'price' in p}
            
            # Define product categories with their display names and product keys
            categories = {
                "UC Voucher": {
                    "title": "▢ 𝐔𝐂 𝐕𝐨𝐮𝐜𝐡𝐞𝐫 𝐒𝐭𝐨𝐜𝐤",
                    "products": ["20UC", "36UC", "80UC", "160UC", "161UC", "405UC", "800UC", "810UC", "1625UC", "2000UC"]
                },
                "Garena SG Shell": {
                    "title": "▢ 𝐆𝐚𝐫𝐞𝐧𝐚 𝐒𝐆 𝗦𝗵𝗲𝗹𝗹 𝗦𝘁𝗼𝗰𝗸",
                    "products": ["50Sgshell", "100Sgshell", "250Sgshell", "320Sgshell", "1000Sgshell"]
                },
                "Garena ID Shell": {
                    "title": "▢ 𝐆𝐚𝐫𝐞𝐧𝐚 𝐈𝐃 𝗦𝗵𝗲𝗹𝗹 𝗦𝘁𝗼𝗰𝗸",
                    "products": ["33Indonesiashell", "66Indonesiashell", "165Indonesiashell", "330Indonesiashell"]
                },
                "Garena MY Shell": {
                    "title": "▢ 𝐆𝐚𝐫𝐞𝐧𝐚 𝐌𝐘 𝗦𝗵𝗲𝗹𝗹 𝗦𝘁𝗼𝗰𝗸",
                    "products": ["65Myshell", "130Myshell", "260Myshell", "390Myshell", "650Myshell", "1300Myshell", "2600Myshell"]
                }
            }
            
            # Track out of stock and low stock items
            out_of_stock = []
            low_stock = []
            total_worth = 0  # Track total stock worth
            
            # Build response message
            response = ""
            
            # Process each category
            for category_name, category_data in categories.items():
                response += "━━━━━━━━━━━━━━━━━━\n"
                response += f"{category_data['title']}\n"
                response += "━━━━━━━━━━━━━━━━━━\n"
                
                category_has_products = False
                
                for product_name in category_data['products']:
                    category_has_products = True
                    
                    # Get code count for this product
                    try:
                        count = get_code_count(product_name)
                        if count is None:
                            count = 0
                    except Exception as e:
                        print(f"Error getting count for {product_name}: {e}")
                        count = 0
                    
                    # Calculate worth for this product
                    price = prices.get(product_name, 0)
                    if isinstance(price, (int, float)):
                        product_worth = count * price
                        total_worth += product_worth
                    
                    # Determine stock indicator
                    if count == 0:
                        indicator = "✗"
                        out_of_stock.append(product_name)
                    elif count < 50:
                        indicator = "▣"
                        if count < 5:
                            low_stock.append(product_name)
                    else:
                        indicator = "✓"
                    
                    # Format product display name
                    display_name = format_product_name(product_name)
                    
                    # Add to response with proper spacing
                    response += f"{indicator} {display_name:<12} ➜  {count} ᴘᴄs\n"
                
                response += "\n"
            
            # Add total worth line
            response += "━━━━━━━━━━━━━━━━━━\n"
            response += f"▪ **Wᴏʀᴛʜ Oғ:** {total_worth:.0f} 𝐁𝐃𝐓\n"
            response += "━━━━━━━━━━━━━━━━━━\n"
            
            # Add footer with warnings
            if out_of_stock:
                response += f"▣ Oᴜᴛ Oғ Sᴛᴏᴄᴋ: {', '.join(out_of_stock)}\n"
            else:
                response += "▣ Oᴜᴛ Oғ Sᴛᴏᴄᴋ: Nᴏɴᴇ\n"
            
            if low_stock:
                response += f"▣ Lᴏᴡ Sᴛᴏᴄᴋ (<5): {', '.join(low_stock)}\n"
            else:
                response += "▣ Lᴏᴡ Sᴛᴏᴄᴋ (<5): Nᴏɴᴇ\n"
            
            response += "━━━━━━━━━━━━━━━━━━\n"
            
            # Get bot name
            try:
                me = await client.get_me()
                bot_name = me.first_name or "Bot"
            except:
                bot_name = "Bot"
            
            response += f"▢ Sᴛᴏᴄᴋ Mᴀɴᴀɢᴇᴅ Bʏ: {bot_name}\n"
            response += "━━━━━━━━━━━━━━━━━━"
            
            # Edit the processing message with final response
            await processing_msg.edit(response)
            
        except Exception as e:
            error_msg = f"✗ Eʀʀᴏʀ Fᴇᴛᴄʜɪɴɢ Sᴛᴏᴄᴋ Iɴғᴏʀᴍᴀᴛɪᴏɴ: {str(e)}"
            print(f"❌ Error in stock command: {e}")
            try:
                await processing_msg.edit(error_msg)
            except:
                await event.respond(error_msg)


def format_product_name(product_name: str) -> str:
    """
    Format product name for display
    
    Args:
        product_name: Raw product name from database
    
    Returns:
        Formatted display name
    """
    # UC Vouchers
    if product_name.endswith("UC"):
        uc_value = product_name.replace("UC", "")
        return f"{uc_value} 𝐔𝐂"
    
    # SG Shell
    elif "Sgshell" in product_name:
        shell_value = product_name.replace("Sgshell", "")
        return f"{shell_value} Sʜᴇʟʟ"
    
    # Indonesia Shell
    elif "Indonesiashell" in product_name:
        shell_value = product_name.replace("Indonesiashell", "")
        return f"{shell_value} Sʜᴇʟʟ"
    
    # Malaysia Shell
    elif "Myshell" in product_name:
        shell_value = product_name.replace("Myshell", "")
        return f"{shell_value} Sʜᴇʟʟ"
    
    # Default: return as is
    return product_name
