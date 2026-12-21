"""
List command - Shows UC Voucher to Diamond conversion rates
"""

def register(client, prefix):
    """Register list command"""
    
    from telethon import events
    
    @client.on(events.NewMessage(pattern=rf'^{prefix}list$'))
    async def list_handler(event):
        """Handler for list command"""
        
        try:
            # Get bot information
            me = await client.get_me()
            bot_name = me.first_name if me.first_name else "Bot"
            
            # Build the list message
            list_message = f"""```
━━━━━━━━━━━━━━━━━━━━━━━  
▢ UC Vᴏᴜᴄʜᴇʀ → 𝗗𝗶𝗮𝗺𝗼𝗻𝗱 𝗪𝗼𝗿𝘁𝗵  
━━━━━━━━━━━━━━━━━━━━━━━  
➜ 20   🆄︎🅲︎   ➪ 25 💎  
➜ 36   🆄︎🅲︎   ➪ 50 💎  
➜ 80   🆄︎🅲︎   ➪ 115 💎  
➜ 160  🆄︎🅲︎   ➪ 240 💎  
➜ 161  🆄︎🅲︎   ➪ Wᴇᴇᴋʟʏ 💎  
➜ 405  🆄︎🅲︎   ➪ 610 💎  
➜ 800  🆄︎🅲︎   ➪ Mᴏɴᴛʜʟʏ 💎  
➜ 810  🆄︎🅲︎   ➪ 1240 💎  
➜ 1625 🆄︎🅲︎   ➪ 2530 💎  
━━━━━━━━━━━━━━━━━━━━━━━  
▢ Uᴘᴅᴀᴛᴇᴅ Bʏ: {bot_name}
━━━━━━━━━━━━━━━━━━━━━━━```"""
            
            # Send the list
            await event.respond(list_message)
            
        except Exception as e:
            await event.respond(f"✗ Eʀʀᴏʀ: {str(e)}")
