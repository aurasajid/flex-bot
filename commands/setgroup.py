"""
Group management command - Admin adds/removes groups and auto-leaves unauthorized groups
"""

import os
from firestoredb import add_regular_users, get_regular_users, remove_regular_user, is_regular_user
from telethon import events

def register(client, prefix):
    """Register group management commands and auto-leave handler"""
    
    def get_admin_ids():
        """Get admin IDs from environment variable"""
        admin_ids_str = os.getenv('ADMIN_IDS', '')
        if not admin_ids_str:
            return []
        
        try:
            return [int(id.strip()) for id in admin_ids_str.split(',') if id.strip()]
        except ValueError:
            return []
    
    @client.on(events.NewMessage(pattern=rf'^{prefix}setgroup$'))
    async def setgroup_handler(event):
        """Set current group as regular group - Admin only"""
        
        ADMIN_IDS = get_admin_ids()
        
        if not ADMIN_IDS:
            await event.respond("✗ Nᴏ Aᴅᴍɪɴs Cᴏɴғɪɢᴜʀᴇᴅ!")
            return
        
        # Check if user is admin
        sender_id = event.sender_id
        if sender_id not in ADMIN_IDS:
            await event.respond("✗ Tʜɪs Cᴏᴍᴍᴀɴᴅ Is Fᴏʀ Aᴅᴍɪɴs Oɴʟʏ!")
            return
        
        # Check if it's a group/channel
        if event.is_private:
            await event.respond("✗ Tʜɪs Cᴏᴍᴍᴀɴᴅ Cᴀɴ Oɴʟʏ Bᴇ Usᴇᴅ Iɴ Gʀᴏᴜᴘs!")
            return
        
        try:
            # Get group ID
            group_id = event.chat_id
            
            # Check if group already exists
            if is_regular_user(group_id):
                await event.respond(f"▣ Tʜɪs Gʀᴏᴜᴘ (`{group_id}`) Is Aʟʀᴇᴀᴅʏ A Rᴇɢᴜʟᴀʀ Gʀᴏᴜᴘ!")
                return
            
            # Get group details
            chat = await event.get_chat()
            group_name = getattr(chat, 'title', 'Unknown Group')
            
            # Add group to regular groups
            success = add_regular_users(group_id)
            
            if success:
                response = f"""
✓ Gʀᴏᴜᴘ Sᴜᴄᴄᴇssғᴜʟʟʏ Aᴅᴅᴇᴅ As Rᴇɢᴜʟᴀʀ Gʀᴏᴜᴘ

▪ **Gʀᴏᴜᴘ Nᴀᴍᴇ:** {group_name}
▪ **Gʀᴏᴜᴘ ID:** `{group_id}`
▪ **Aᴅᴅᴇᴅ Bʏ:** {event.sender.first_name or 'Admin'}

Tʜᴇ Bᴏᴛ Wɪʟʟ Nᴏᴡ Oᴘᴇʀᴀᴛᴇ Iɴ Tʜɪs Gʀᴏᴜᴘ.
"""
                await event.respond(response)
            else:
                await event.respond("✗ Fᴀɪʟᴇᴅ Tᴏ Aᴅᴅ Gʀᴏᴜᴘ. Pʟᴇᴀsᴇ Tʀʏ Aɢᴀɪɴ!")
                
        except Exception as e:
            await event.respond(f"✗ Eʀʀᴏʀ Oᴄᴄᴜʀʀᴇᴅ: {str(e)}")
            print(f"✗ Eʀʀᴏʀ ɪɴ sᴇᴛɢʀᴏᴜᴘ ᴄᴏᴍᴍᴀɴᴅ: {e}")
    
    @client.on(events.NewMessage(pattern=rf'^{prefix}dismissgroup$'))
    async def dismissgroup_handler(event):
        """Remove current group from regular groups - Admin only"""
        
        ADMIN_IDS = get_admin_ids()
        
        if not ADMIN_IDS:
            await event.respond("✗ Nᴏ Aᴅᴍɪɴs Cᴏɴғɪɢᴜʀᴇᴅ!")
            return
        
        # Check if user is admin
        sender_id = event.sender_id
        if sender_id not in ADMIN_IDS:
            await event.respond("✗ Tʜɪs Cᴏᴍᴍᴀɴᴅ Is Fᴏʀ Aᴅᴍɪɴs Oɴʟʏ!")
            return
        
        # Check if it's a group/channel
        if event.is_private:
            await event.respond("✗ Tʜɪs Cᴏᴍᴍᴀɴᴅ Cᴀɴ Oɴʟʏ Bᴇ Usᴇᴅ Iɴ Gʀᴏᴜᴘs!")
            return
        
        try:
            # Get group ID
            group_id = event.chat_id
            
            # Check if group exists
            if not is_regular_user(group_id):
                await event.respond(f"▣ Tʜɪs Gʀᴏᴜᴘ (`{group_id}`) Is Nᴏᴛ A Rᴇɢᴜʟᴀʀ Gʀᴏᴜᴘ!")
                return
            
            # Get group details
            chat = await event.get_chat()
            group_name = getattr(chat, 'title', 'Unknown Group')
            
            # Remove group from regular groups
            success = remove_regular_user(group_id)
            
            if success:
                response = f"""
✓ Gʀᴏᴜᴘ Sᴜᴄᴄᴇssғᴜʟʟʏ Rᴇᴍᴏᴠᴇᴅ Fʀᴏᴍ Rᴇɢᴜʟᴀʀ Gʀᴏᴜᴘs

▪ **Gʀᴏᴜᴘ Nᴀᴍᴇ:** {group_name}
▪ **Gʀᴏᴜᴘ ID:** `{group_id}`
▪ **Rᴇᴍᴏᴠᴇᴅ Bʏ:** {event.sender.first_name or 'Admin'}

Tʜᴇ Bᴏᴛ Wɪʟʟ Nᴏ Lᴏɴɢᴇʀ Oᴘᴇʀᴀᴛᴇ Iɴ Tʜɪs Gʀᴏᴜᴘ.
"""
                await event.respond(response)
            else:
                await event.respond("✗ Fᴀɪʟᴇᴅ Tᴏ Rᴇᴍᴏᴠᴇ Gʀᴏᴜᴘ. Pʟᴇᴀsᴇ Tʀʏ Aɢᴀɪɴ!")
                
        except Exception as e:
            await event.respond(f"✗ Eʀʀᴏʀ Oᴄᴄᴜʀʀᴇᴅ: {str(e)}")
            print(f"✗ Eʀʀᴏʀ ɪɴ ᴅɪsᴍɪssɢʀᴏᴜᴘ ᴄᴏᴍᴍᴀɴᴅ: {e}")
    
    @client.on(events.NewMessage(pattern=rf'^{prefix}listgroups$'))
    async def listgroups_handler(event):
        """List all regular groups - Admin only"""
        
        ADMIN_IDS = get_admin_ids()
        
        if not ADMIN_IDS:
            await event.respond("✗ Nᴏ Aᴅᴍɪɴs Cᴏɴғɪɢᴜʀᴇᴅ!")
            return
        
        # Check if user is admin
        sender_id = event.sender_id
        if sender_id not in ADMIN_IDS:
            await event.respond("✗ Tʜɪs Cᴏᴍᴍᴀɴᴅ Is Fᴏʀ Aᴅᴍɪɴs Oɴʟʏ!")
            return
        
        try:
            # Get all regular groups
            regular_groups = get_regular_users()
            
            if not regular_groups:
                await event.respond("▣ Nᴏ Rᴇɢᴜʟᴀʀ Gʀᴏᴜᴘs Fᴏᴜɴᴅ!")
                return
            
            # Build response
            response = "📋 **Rᴇɢᴜʟᴀʀ Gʀᴏᴜᴘs Lɪsᴛ**\n\n"
            
            for idx, group_id in enumerate(regular_groups, 1):
                try:
                    # Try to get group info
                    chat = await client.get_entity(int(group_id))
                    group_name = getattr(chat, 'title', 'Unknown')
                    response += f"{idx}. **{group_name}**\n   ID: `{group_id}`\n\n"
                except:
                    response += f"{idx}. Group ID: `{group_id}`\n   (Cᴀɴɴᴏᴛ Fᴇᴛᴄʜ Dᴇᴛᴀɪʟs)\n\n"
            
            response += f"**Tᴏᴛᴀʟ Gʀᴏᴜᴘs:** {len(regular_groups)}"
            
            await event.respond(response)
            
        except Exception as e:
            await event.respond(f"✗ Eʀʀᴏʀ Oᴄᴄᴜʀʀᴇᴅ: {str(e)}")
            print(f"✗ Eʀʀᴏʀ ɪɴ ʟɪsᴛɢʀᴏᴜᴘs ᴄᴏᴍᴍᴀɴᴅ: {e}")
    
    @client.on(events.ChatAction)
    async def auto_leave_handler(event):
        """Auto-leave groups if not added by admin"""
        
        # Check if bot was added to a group
        if not event.user_added and not event.user_joined:
            return
        
        # Check if the bot itself was added
        me = await client.get_me()
        if event.user_id != me.id:
            return
        
        # Skip if it's a private chat
        if event.is_private:
            return
        
        try:
            ADMIN_IDS = get_admin_ids()
            
            # Get the user who added the bot
            added_by = event.action_message.sender_id if event.action_message else None
            
            # Get group details
            chat = await event.get_chat()
            group_name = getattr(chat, 'title', 'Unknown Group')
            group_id = event.chat_id
            
            # Check if added by admin
            if added_by and added_by in ADMIN_IDS:
                # Admin added the bot - send welcome message
                welcome_msg = f"""
✓ **Bᴏᴛ Aᴅᴅᴇᴅ Sᴜᴄᴄᴇssғᴜʟʟʏ**

Hᴇʟʟᴏ! I'ᴠᴇ Bᴇᴇɴ Aᴅᴅᴇᴅ Tᴏ Tʜɪs Gʀᴏᴜᴘ.

▪ **Gʀᴏᴜᴘ:** {group_name}
▪ **Gʀᴏᴜᴘ ID:** `{group_id}`

Usᴇ `{prefix}setgroup` ᴛᴏ ᴍᴀᴋᴇ ᴛʜɪs ᴀ ʀᴇɢᴜʟᴀʀ ɢʀᴏᴜᴘ.
"""
                await client.send_message(group_id, welcome_msg)
                print(f"✅ Bot added to group '{group_name}' ({group_id}) by admin {added_by}")
                return
            
            # Not added by admin - send leave message and leave
            from config.settings import get_settings
            credit = get_settings().developer_credit
            leave_msg = f"""
⚠️ **Uɴᴀᴜᴛʜᴏʀɪᴢᴇᴅ Aᴄᴄᴇss**

Sᴏʀʀʏ, Oɴʟʏ **Aᴜᴛʜᴏʀɪᴢᴇᴅ Aᴅᴍɪɴs** ({credit}) Cᴀɴ Aᴅᴅ Mᴇ Tᴏ Gʀᴏᴜᴘs.

Lᴇᴀᴠɪɴɢ Tʜɪs Gʀᴏᴜᴘ...
"""
            await client.send_message(group_id, leave_msg)
            
            # Wait a moment for message to be sent
            import asyncio
            await asyncio.sleep(2)
            
            # Leave the group
            await client.delete_dialog(group_id)
            print(f"🚪 Left unauthorized group '{group_name}' ({group_id}). Added by: {added_by}")
            
        except Exception as e:
            print(f"❌ Error in auto-leave handler: {e}")
            # Try to leave anyway
            try:
                await client.delete_dialog(event.chat_id)
            except:
                pass
