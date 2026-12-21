"""
Bank command - Shows bank account details
"""

def register(client, prefix):
    """Register bank command"""
    
    from telethon import events
    import os
    
    @client.on(events.NewMessage(pattern=rf'^{prefix}bank$'))
    async def bank_handler(event):
        """Handler for bank command"""
        
        try:
            # Get bot's information
            me = await client.get_me()
            bot_name = me.first_name if me.first_name else "Bot"
            
            # Get bank details from environment variable
            bank_details = os.getenv('BANK_DETAILS', 'Not Set')
            
            # Build the bank message
            bank_message = f"""**{bot_name}'s**

🏦 **Bᴀɴᴋ Aᴄᴄᴏᴜɴᴛ Dᴇᴛᴀɪʟs:-**

{bank_details}"""
            
            # Send the message
            await event.respond(bank_message)
            
            
        except Exception as e:
            await event.respond(f"❌ Error: {str(e)}")
