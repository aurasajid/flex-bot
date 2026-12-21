"""
Test command - For testing new features
"""

def register(client, prefix):
    """Register ping command"""
    
    from telethon import events
    
    @client.on(events.NewMessage(pattern=rf'^Prefix$'))
    async def ping_handler(event):
        """Test command"""
        
        message = f"""Hᴇʏ.. I'ᴍ Aʟɪᴠᴇ. 🙋🏻‍♂️

Usᴇ Pʀᴇғɪx: {prefix}"""
        
        await event.respond(message)
