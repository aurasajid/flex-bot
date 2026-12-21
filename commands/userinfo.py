"""
Info command - Display detailed user and chat information
Admin only command to view user details
"""

def register(client, prefix):
    """Register info command"""
    
    from telethon import events
    from telethon.tl.types import User, Channel, Chat
    from datetime import datetime
    import os
    
    # Get admin IDs from environment variable
    ADMIN_IDS = list(map(int, os.getenv('ADMIN_IDS', '').split(','))) if os.getenv('ADMIN_IDS') else []
    
    async def is_admin(event):
        """Check if user is admin (bot-level or group-level)"""
        try:
            # Check if user is a bot-level admin (from env variable)
            if event.sender_id in ADMIN_IDS:
                return True
            
            # In private chats, only bot admins can use commands
            if event.is_private:
                return event.sender_id in ADMIN_IDS
            
            # In groups, check Telegram group admin permissions
            perms = await client.get_permissions(event.chat_id, event.sender_id)
            return perms.is_admin or perms.is_creator
        except:
            return False
    
    @client.on(events.NewMessage(pattern=rf'^{prefix}info$'))
    async def info_handler(event):
        """Info command - show details of replied user or target user"""
        
        # Check if user is admin
        if not await is_admin(event):
            await event.respond("✗ **Aᴄᴄᴇss Dᴇɴɪᴇᴅ**\n\nTʜɪs Cᴏᴍᴍᴀɴᴅ Is Oɴʟʏ Aᴠᴀɪʟᴀʙʟᴇ Fᴏʀ Aᴅᴍɪɴs.")
            return
        
        target_user = None
        chat_info = None
        
        # If replying to a message, get that user's info
        if event.is_reply:
            reply_msg = await event.get_reply_message()
            target_user = await reply_msg.get_sender()
        else:
            # If no reply, show message to reply to someone
            await event.respond("▢ **Rᴇᴘʟʏ Tᴏ A Usᴇʀ's Mᴇssᴀɢᴇ** ᴛᴏ ᴠɪᴇᴡ ᴛʜᴇɪʀ ɪɴғᴏʀᴍᴀᴛɪᴏɴ.\n\nOʀ ᴜsᴇ `/myinfo` ᴛᴏ sᴇᴇ ʏᴏᴜʀ ᴏᴡɴ ᴅᴇᴛᴀɪʟs.")
            return
        
        # Get chat information
        try:
            chat = await event.get_chat()
            chat_info = chat
        except:
            chat_info = None
        
        # Build user info message
        if isinstance(target_user, User):
            # User details
            full_name = ""
            if target_user.first_name:
                full_name = target_user.first_name
            if target_user.last_name:
                full_name += f" {target_user.last_name}"
            
            username = f"@{target_user.username}" if target_user.username else "Nᴏɴᴇ"
            user_id = target_user.id
            phone = target_user.phone if target_user.phone else "Hɪᴅᴅᴇɴ"
            is_bot = "Yᴇs ✓" if target_user.bot else "Nᴏ ✗"
            is_premium = "Yᴇs ⭐" if target_user.premium else "Nᴏ"
            lang_code = target_user.lang_code if target_user.lang_code else "Uɴᴋɴᴏᴡɴ"
            
            # Last seen status
            if hasattr(target_user.status, 'was_online'):
                last_seen = target_user.status.was_online.strftime("%Y-%m-%d %H:%M:%S")
            elif hasattr(target_user.status, '__class__'):
                status_type = target_user.status.__class__.__name__
                if status_type == "UserStatusOnline":
                    last_seen = "Oɴʟɪɴᴇ Nᴏᴡ ✓"
                elif status_type == "UserStatusRecently":
                    last_seen = "Rᴇᴄᴇɴᴛʟʏ"
                elif status_type == "UserStatusLastWeek":
                    last_seen = "Lᴀsᴛ Wᴇᴇᴋ"
                elif status_type == "UserStatusLastMonth":
                    last_seen = "Lᴀsᴛ Mᴏɴᴛʜ"
                else:
                    last_seen = "Uɴᴋɴᴏᴡɴ"
            else:
                last_seen = "Hɪᴅᴅᴇɴ"
            
            # Chat details
            chat_title = "Pʀɪᴠᴀᴛᴇ Cʜᴀᴛ"
            chat_type = "Pʀɪᴠᴀᴛᴇ"
            chat_id_display = event.chat_id
            members_count = "2 (Yᴏᴜ ᴀɴᴅ Usᴇʀ)"
            
            if chat_info:
                if isinstance(chat_info, (Channel, Chat)):
                    chat_title = chat_info.title if hasattr(chat_info, 'title') else "Uɴᴋɴᴏᴡɴ"
                    
                    if isinstance(chat_info, Channel):
                        if chat_info.broadcast:
                            chat_type = "Cʜᴀɴɴᴇʟ ▢"
                        elif chat_info.megagroup:
                            chat_type = "Sᴜᴘᴇʀɢʀᴏᴜᴘ ▢"
                        else:
                            chat_type = "Gʀᴏᴜᴘ ▢"
                    else:
                        chat_type = "Gʀᴏᴜᴘ ▢"
                    
                    # Get member count
                    try:
                        if hasattr(chat_info, 'participants_count'):
                            members_count = f"{chat_info.participants_count:,}"
                        else:
                            members_count = "Uɴᴋɴᴏᴡɴ"
                    except:
                        members_count = "Uɴᴋɴᴏᴡɴ"
            
            message = f"""╭─『▢ Usᴇʀ Iɴғᴏʀᴍᴀᴛɪᴏɴ』
│ ▪ Nᴀᴍᴇ: {full_name}
│ ▪ Usᴇʀɴᴀᴍᴇ: {username}
│ ▪ Usᴇʀ ID: `{user_id}`
│ ▪ Nᴜᴍʙᴇʀ: {phone}
│ ▪ Bᴏᴛ?: {is_bot}
│ ▪ Pʀᴇᴍɪᴜᴍ: {is_premium}
│ ▪ Lᴀɴɢᴜᴀɢᴇ: {lang_code}
│ ▪ Lᴀsᴛ Sᴇᴇɴ: {last_seen}
├─『▢ Cʜᴀᴛ Iɴғᴏʀᴍᴀᴛɪᴏɴ』
│ ▪ Tɪᴛʟᴇ: {chat_title}
│ ▪ Tʏᴘᴇ: {chat_type}
│ ▪ Mᴇᴍʙᴇʀs: {members_count}
│ ▪ Cʜᴀᴛ ID: `{chat_id_display}`
╰──────────────────────"""
            
            await event.respond(message)
        else:
            await event.respond("✗ **Eʀʀᴏʀ**: Uɴᴀʙʟᴇ ᴛᴏ ʀᴇᴛʀɪᴇᴠᴇ ᴜsᴇʀ ɪɴғᴏʀᴍᴀᴛɪᴏɴ.")
    
    @client.on(events.NewMessage(pattern=rf'^{prefix}myinfo$'))
    async def myinfo_handler(event):
        """MyInfo command - show own account details (available to all users)"""
        
        # NO ADMIN CHECK - Allow all users to see their own info
        
        # Get sender's information
        sender = await event.get_sender()
        chat_info = None
        
        # Get chat information
        try:
            chat = await event.get_chat()
            chat_info = chat
        except:
            chat_info = None
        
        # Build user info message
        if isinstance(sender, User):
            # User details
            full_name = ""
            if sender.first_name:
                full_name = sender.first_name
            if sender.last_name:
                full_name += f" {sender.last_name}"
            
            username = f"@{sender.username}" if sender.username else "Nᴏɴᴇ"
            user_id = sender.id
            phone = sender.phone if sender.phone else "Hɪᴅᴅᴇɴ"
            is_bot = "Yᴇs ✓" if sender.bot else "Nᴏ ✗"
            is_premium = "Yᴇs ⭐" if sender.premium else "Nᴏ"
            lang_code = sender.lang_code if sender.lang_code else "Uɴᴋɴᴏᴡɴ"
            
            # Last seen status (will show as Online for self)
            last_seen = "Oɴʟɪɴᴇ Nᴏᴡ ✓"
            
            # Chat details
            chat_title = "Pʀɪᴠᴀᴛᴇ Cʜᴀᴛ"
            chat_type = "Pʀɪᴠᴀᴛᴇ"
            chat_id_display = event.chat_id
            members_count = "N/A"
            
            if chat_info:
                if isinstance(chat_info, (Channel, Chat)):
                    chat_title = chat_info.title if hasattr(chat_info, 'title') else "Uɴᴋɴᴏᴡɴ"
                    
                    if isinstance(chat_info, Channel):
                        if chat_info.broadcast:
                            chat_type = "Cʜᴀɴɴᴇʟ ▢"
                        elif chat_info.megagroup:
                            chat_type = "Sᴜᴘᴇʀɢʀᴏᴜᴘ ▢"
                        else:
                            chat_type = "Gʀᴏᴜᴘ ▢"
                    else:
                        chat_type = "Gʀᴏᴜᴘ ▢"
                    
                    # Get member count
                    try:
                        if hasattr(chat_info, 'participants_count'):
                            members_count = f"{chat_info.participants_count:,}"
                        else:
                            members_count = "Uɴᴋɴᴏᴡɴ"
                    except:
                        members_count = "Uɴᴋɴᴏᴡɴ"
            
            message = f"""╭─『▢ Yᴏᴜʀ Aᴄᴄᴏᴜɴᴛ Iɴғᴏʀᴍᴀᴛɪᴏɴ』
│ ▪ Nᴀᴍᴇ: {full_name}
│ ▪ Usᴇʀɴᴀᴍᴇ: {username}
│ ▪ Usᴇʀ ID: `{user_id}`
│ ▪ Nᴜᴍʙᴇʀ: {phone}
│ ▪ Bᴏᴛ?: {is_bot}
│ ▪ Pʀᴇᴍɪᴜᴍ: {is_premium}
│ ▪ Lᴀɴɢᴜᴀɢᴇ: {lang_code}
│ ▪ Lᴀsᴛ Sᴇᴇɴ: {last_seen}
├─『▢ Cʜᴀᴛ Iɴғᴏʀᴍᴀᴛɪᴏɴ』
│ ▪ Tɪᴛʟᴇ: {chat_title}
│ ▪ Tʏᴘᴇ: {chat_type}
│ ▪ Mᴇᴍʙᴇʀs: {members_count}
│ ▪ Cʜᴀᴛ ID: `{chat_id_display}`
╰──────────────────────"""
            
            await event.respond(message)
        else:
            await event.respond("✗ **Eʀʀᴏʀ**: Uɴᴀʙʟᴇ ᴛᴏ ʀᴇᴛʀɪᴇᴠᴇ ʏᴏᴜʀ ɪɴғᴏʀᴍᴀᴛɪᴏɴ.")
