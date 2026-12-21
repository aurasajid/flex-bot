"""
Binance command - Shows Binance ID
"""

def register(client, prefix):
    """Register binance command"""
    
    from telethon import events
    import os
    
    @client.on(events.NewMessage(pattern=rf'^{prefix}binance$'))
    async def binance_handler(event):
        """Handler for binance command"""
        
        try:
            # Get bot's information
            me = await client.get_me()
            bot_name = me.first_name if me.first_name else "Bot"
            
            # Get Binance ID from environment variable
            binance_id = os.getenv('BINANCE_ID', 'Not Set')
            
            # Build the binance message
            binance_message = f"""**{bot_name}'s**

🟡 **Bɪɴᴀɴᴄᴇ ID:-**

`{binance_id}`"""
            
            # Send the message
            await event.respond(binance_message)
            
            
        except Exception as e:
            await event.respond(f"❌ Error: {str(e)}")
