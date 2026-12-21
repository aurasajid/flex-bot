"""
Emoji Info command - Extract document IDs of custom emojis from messages
"""

import os

def register(client, prefix):
    """Register emoji info command"""
    
    from telethon import events
    from telethon.tl.types import MessageEntityCustomEmoji
    
    @client.on(events.NewMessage(pattern=rf'^{prefix}emojiinfo$'))
    async def emojiinfo_handler(event):
        """Emoji Info command - Get document IDs of custom emojis in a message"""
        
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
            await event.respond(
                f"✗ Pʟᴇᴀsᴇ Rᴇᴘʟʏ Tᴏ A Mᴇssᴀɢᴇ Tᴏ Gᴇᴛ Eᴍᴏᴊɪ Iɴғᴏ!\n\n"
                f"**Usᴀɢᴇ:** Reply to any message with `{prefix}emojiinfo`\n"
                f"**Nᴏᴛᴇ:** This will extract document IDs of all custom emojis in the message"
            )
            return
        
        # Get the replied message
        replied_msg = await event.get_reply_message()
        
        if not replied_msg:
            await event.respond("✗ Cᴏᴜʟᴅ Nᴏᴛ Gᴇᴛ Tʜᴇ Rᴇᴘʟɪᴇᴅ Mᴇssᴀɢᴇ!")
            return
        
        if not replied_msg.text:
            await event.respond("✗ Tʜᴇ Rᴇᴘʟɪᴇᴅ Mᴇssᴀɢᴇ Dᴏᴇsɴ'ᴛ Cᴏɴᴛᴀɪɴ Aɴʏ Tᴇxᴛ!")
            return
        
        try:
            # Check if message has entities
            if not replied_msg.entities:
                await event.respond("✗ Nᴏ Eɴᴛɪᴛɪᴇs Fᴏᴜɴᴅ Iɴ Tʜᴇ Mᴇssᴀɢᴇ!")
                return
            
            # Filter custom emoji entities
            custom_emojis = [
                entity for entity in replied_msg.entities 
                if isinstance(entity, MessageEntityCustomEmoji)
            ]
            
            if not custom_emojis:
                await event.respond("✗ Nᴏ Cᴜsᴛᴏᴍ Eᴍᴏᴊɪs Fᴏᴜɴᴅ Iɴ Tʜᴇ Mᴇssᴀɢᴇ!")
                return
            
            # Build response message
            response = f"**🎨 Cᴜsᴛᴏᴍ Eᴍᴏᴊɪ Iɴғᴏ**\n\n"
            response += f"**Tᴏᴛᴀʟ Cᴜsᴛᴏᴍ Eᴍᴏᴊɪs:** {len(custom_emojis)}\n\n"
            
            # Extract text and info for each emoji
            for idx, emoji_entity in enumerate(custom_emojis, 1):
                # Get the emoji text from the message
                start = emoji_entity.offset
                end = emoji_entity.offset + emoji_entity.length
                emoji_text = replied_msg.text[start:end]
                
                response += f"**Eᴍᴏᴊɪ #{idx}:**\n"
                response += f"• Tᴇxᴛ: {emoji_text}\n"
                response += f"• Dᴏᴄᴜᴍᴇɴᴛ ID: `{emoji_entity.document_id}`\n"
                response += f"• Oғғsᴇᴛ: {emoji_entity.offset}\n"
                response += f"• Lᴇɴɢᴛʜ: {emoji_entity.length}\n\n"
            
            # Add usage example
            response += "**📝 Usᴀɢᴇ Exᴀᴍᴘʟᴇ:**\n"
            if custom_emojis:
                first_emoji = custom_emojis[0]
                response += f"```python\n"
                response += f"from telethon.tl.types import MessageEntityCustomEmoji\n\n"
                response += f"await client.send_message(\n"
                response += f"    chat,\n"
                response += f"    \"Your text here 🔥\",\n"
                response += f"    formatting_entities=[MessageEntityCustomEmoji(\n"
                response += f"        offset=15,  # Position in text\n"
                response += f"        length=2,   # Emoji character length\n"
                response += f"        document_id={first_emoji.document_id}\n"
                response += f"    )]\n"
                response += f")\n"
                response += f"```"
            
            await event.respond(response)
        
        except Exception as e:
            error_msg = str(e)
            if len(error_msg) > 100:
                error_msg = error_msg[:100] + "..."
            await event.respond(f"✗ Eʀʀᴏʀ Exᴛʀᴀᴄᴛɪɴɢ Eᴍᴏᴊɪ Iɴғᴏ: {error_msg}")
