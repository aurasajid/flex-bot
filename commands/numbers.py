"""
Number command - Shows all payment gateway numbers
"""

def register(client, prefix):
    """Register number command"""
    
    from telethon import events
    import os
    
    # Get admin IDs from environment variable
    ADMIN_IDS = [int(id.strip()) for id in os.getenv('ADMIN_IDS', '').split(',') if id.strip()]
    
    @client.on(events.NewMessage(pattern=rf'^{prefix}number$'))
    async def number_handler(event):
        """Handler for number command"""
        
        try:
            # Get sender information
            sender = await event.get_sender()
            user_id = sender.id
            
            # Check if user is admin
            if user_id not in ADMIN_IDS:
                await event.respond("✗ Tʜɪs Cᴏᴍᴍᴀɴᴅ Is Oɴʟʏ Fᴏʀ Aᴅᴍɪɴs.")
                await event.delete()
                return
            
            # Get payment gateway numbers from environment variables
            bkash = os.getenv('BKASH', 'Not Set')
            nagad = os.getenv('NAGAD', 'Not Set')
            rocket = os.getenv('ROCKET', 'Not Set')
            binance = os.getenv('BINANCE_ID', 'Not Set')
            
            # Build the numbers message
            numbers_message = f"""
Bᴋᴀsʜ
━━━━━━━━━━━━━━
➤ {bkash}

Nᴀɢᴀᴅ
━━━━━━━━━━━━━━
➤ {nagad}

Rᴏᴄᴋᴇᴛ
━━━━━━━━━━━━━━
➤ {rocket}

Bɪɴᴀɴᴄᴇ
━━━━━━━━━━━━━━
➤ `{binance}`"""
            
            # Send the numbers message
            await event.respond(numbers_message)
            
            # Delete the command message
            await event.delete()
            
        except Exception as e:
            await event.respond(f"✗ Eʀʀᴏʀ: {str(e)}")
