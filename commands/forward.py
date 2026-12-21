"""
Forward Messages command - Admin forwards messages to users (Inbox or Group)
Optimized for large scale forwards (1000+ users)
Handles albums/media groups correctly
"""

import os
import asyncio
from firestoredb import get_all_users, get_users_with_due, get_user

def register(client, prefix):
    """Register forward commands"""
    
    from telethon import events
    from telethon.errors import (
        UserIsBlockedError, 
        InputUserDeactivatedError,
        PeerIdInvalidError,
        ChatWriteForbiddenError,
        FloodWaitError,
        ChatAdminRequiredError,
        UserNotParticipantError
    )
    
    async def forward_to_users(client, users, messages_to_forward, forward_type, destination, status_msg=None):
        """
        Forward message(s) to all users with error handling and intelligent rate limiting
        
        Args:
            client: Telethon client
            users: List of user dictionaries
            messages_to_forward: Single message or list of messages (for albums)
            forward_type: Type of forward (for logging)
            destination: 'inbox' or 'group'
            status_msg: Status message to update progress
        
        Returns:
            dict: Statistics about forwarded/failed messages
        """
        if not users:
            return {"total": 0, "success": 0, "failed": 0, "errors": [], "skipped": 0}
        
        # Ensure messages_to_forward is a list
        if not isinstance(messages_to_forward, list):
            messages_to_forward = [messages_to_forward]
        
        stats = {
            "total": len(users),
            "success": 0,
            "failed": 0,
            "skipped": 0,
            "errors": []
        }
        
        # Calculate optimal delays based on total users
        total_users = len(users)
        
        # Telegram limits: ~30 msg/sec, but we stay conservative
        if total_users <= 50:
            base_delay = 0.3  # Fast for small batches
            batch_size = 20
            batch_pause = 1.0
        elif total_users <= 200:
            base_delay = 0.4  # Medium speed
            batch_size = 25
            batch_pause = 2.0
        elif total_users <= 500:
            base_delay = 0.5  # Safer for larger batches
            batch_size = 30
            batch_pause = 3.0
        else:  # 500+ users
            base_delay = 0.6  # Very conservative for 1000+ users
            batch_size = 30
            batch_pause = 5.0
        
        destination_text = "inbox" if destination == "inbox" else "groups"
        is_album = len(messages_to_forward) > 1
        print(f"▢ Fᴏʀᴡᴀʀᴅ ᴄᴏɴғɪɢ: {total_users} ᴜsᴇʀs ᴛᴏ {destination_text}, {base_delay}s ᴅᴇʟᴀʏ, ʙᴀᴛᴄʜ sɪᴢᴇ {batch_size}")
        if is_album:
            print(f"▢ Aʟʙᴜᴍ ᴅᴇᴛᴇᴄᴛᴇᴅ: {len(messages_to_forward)} ᴍᴇssᴀɢᴇs")
        
        # Forward messages with intelligent rate limiting
        for index, user in enumerate(users, 1):
            try:
                # Extract user_id and name
                user_id = user.get('user_id')
                user_name = user.get('name', 'User')
                
                # Convert to integer if string
                user_id_int = int(user_id) if isinstance(user_id, str) else user_id
                
                # Determine target (inbox or group)
                if destination == "group":
                    # Get user data to retrieve group_id
                    user_data = get_user(user_id)
                    
                    if not user_data:
                        stats["skipped"] += 1
                        stats["errors"].append(f"Usᴇʀ {user_id} ({user_name}): Usᴇʀ ᴅᴀᴛᴀ ɴᴏᴛ ғᴏᴜɴᴅ")
                        continue
                    
                    group_id = user_data.get('group_id', '').strip()
                    
                    if not group_id:
                        stats["skipped"] += 1
                        stats["errors"].append(f"Usᴇʀ {user_id} ({user_name}): Nᴏ ɢʀᴏᴜᴘ ID sᴇᴛ")
                        continue
                    
                    # Convert group_id to integer
                    try:
                        # Handle both numeric and string group IDs (like -100123456789)
                        if isinstance(group_id, str):
                            # Remove any non-numeric characters except minus sign
                            group_id_clean = ''.join(c for c in group_id if c.isdigit() or c == '-')
                            target_id = int(group_id_clean)
                        else:
                            target_id = int(group_id)
                    except ValueError:
                        stats["skipped"] += 1
                        stats["errors"].append(f"Usᴇʀ {user_id} ({user_name}): Iɴᴠᴀʟɪᴅ ɢʀᴏᴜᴘ ID ғᴏʀᴍᴀᴛ")
                        continue
                else:
                    # Forward to inbox (user's private chat)
                    target_id = user_id_int
                
                # Forward the message(s) - handles both single messages and albums
                await client.forward_messages(target_id, messages_to_forward)
                stats["success"] += 1
                
                # Update progress every 10 users
                if status_msg and index % 10 == 0:
                    try:
                        progress_percent = (index / total_users) * 100
                        media_info = f"{len(messages_to_forward)} items (album)" if is_album else "1 message"
                        await status_msg.edit(
                            f"▢ **Fᴏʀᴡᴀʀᴅɪɴɢ ɪɴ Pʀᴏɢʀᴇss...**\n\n"
                            f"▢ Dᴇsᴛɪɴᴀᴛɪᴏɴ: {destination_text.title()}\n"
                            f"▢ Mᴇᴅɪᴀ: {media_info}\n"
                            f"▢ Pʀᴏɢʀᴇss: {index}/{total_users} ({progress_percent:.1f}%)\n"
                            f"✓ Fᴏʀᴡᴀʀᴅᴇᴅ: {stats['success']}\n"
                            f"➜ Sᴋɪᴘᴘᴇᴅ: {stats['skipped']}\n"
                            f"✗ Fᴀɪʟᴇᴅ: {stats['failed']}\n\n"
                            f"⏳ Pʟᴇᴀsᴇ ᴡᴀɪᴛ..."
                        )
                    except Exception:
                        pass  # Ignore edit errors
                
                # Base delay between messages
                await asyncio.sleep(base_delay)
                
                # Batch pause - longer break every N messages
                if index % batch_size == 0:
                    print(f"⏸️ Bᴀᴛᴄʜ ᴘᴀᴜsᴇ ᴀᴛ {index}/{total_users} ᴜsᴇʀs")
                    await asyncio.sleep(batch_pause)
                
            except FloodWaitError as e:
                # If we hit flood limit, wait and retry
                print(f"▣ FʟᴏᴏᴅWᴀɪᴛ: {e.seconds}s ᴀᴛ ᴜsᴇʀ {index}/{total_users}")
                
                # Update status about flood wait
                if status_msg:
                    try:
                        await status_msg.edit(
                            f"▣ **Rᴀᴛᴇ Lɪᴍɪᴛ Hɪᴛ - Wᴀɪᴛɪɴɢ...**\n\n"
                            f"▢ Pʀᴏɢʀᴇss: {index}/{total_users}\n"
                            f"⏳ Wᴀɪᴛɪɴɢ {e.seconds} sᴇᴄᴏɴᴅs...\n\n"
                            f"_Tʜɪs ɪs ɴᴏʀᴍᴀʟ ғᴏʀ ʟᴀʀɢᴇ ғᴏʀᴡᴀʀᴅs_"
                        )
                    except Exception:
                        pass
                
                await asyncio.sleep(e.seconds)
                
                # Retry forwarding after wait
                try:
                    await client.forward_messages(target_id, messages_to_forward)
                    stats["success"] += 1
                    # Extra conservative delay after flood
                    await asyncio.sleep(base_delay * 2)
                except Exception as retry_error:
                    stats["failed"] += 1
                    error_msg = str(retry_error)
                    if len(error_msg) > 80:
                        error_msg = error_msg[:80] + "..."
                    stats["errors"].append(f"Usᴇʀ {user_id} ({user_name}): {error_msg}")
            
            except UserIsBlockedError:
                stats["failed"] += 1
                stats["errors"].append(f"Usᴇʀ {user_id} ({user_name}): Bʟᴏᴄᴋᴇᴅ ᴛʜᴇ ʙᴏᴛ")
            
            except InputUserDeactivatedError:
                stats["failed"] += 1
                stats["errors"].append(f"Usᴇʀ {user_id} ({user_name}): Aᴄᴄᴏᴜɴᴛ ᴅᴇᴀᴄᴛɪᴠᴀᴛᴇᴅ")
            
            except PeerIdInvalidError:
                stats["failed"] += 1
                stats["errors"].append(f"Usᴇʀ {user_id} ({user_name}): Iɴᴠᴀʟɪᴅ ᴘᴇᴇʀ ID")
            
            except ChatWriteForbiddenError:
                stats["failed"] += 1
                stats["errors"].append(f"Usᴇʀ {user_id} ({user_name}): Cᴀɴ'ᴛ ᴡʀɪᴛᴇ ᴛᴏ ᴄʜᴀᴛ")
            
            except ChatAdminRequiredError:
                stats["failed"] += 1
                stats["errors"].append(f"Usᴇʀ {user_id} ({user_name}): Bᴏᴛ ɴᴇᴇᴅs ᴀᴅᴍɪɴ ʀɪɢʜᴛs ɪɴ ɢʀᴏᴜᴘ")
            
            except UserNotParticipantError:
                stats["failed"] += 1
                stats["errors"].append(f"Usᴇʀ {user_id} ({user_name}): Bᴏᴛ ɴᴏᴛ ɪɴ ɢʀᴏᴜᴘ")
            
            except ValueError as e:
                # Handle "Could not find the input entity" errors
                stats["failed"] += 1
                error_msg = str(e)
                if "Could not find the input entity" in error_msg:
                    stats["errors"].append(f"Usᴇʀ {user_id} ({user_name}): Eɴᴛɪᴛʏ ɴᴏᴛ ғᴏᴜɴᴅ ᴏʀ ʙʟᴏᴄᴋᴇᴅ ʙᴏᴛ")
                else:
                    if len(error_msg) > 80:
                        error_msg = error_msg[:80] + "..."
                    stats["errors"].append(f"Usᴇʀ {user_id} ({user_name}): {error_msg}")
            
            except Exception as e:
                stats["failed"] += 1
                error_msg = str(e)
                # Shorten long error messages
                if len(error_msg) > 80:
                    error_msg = error_msg[:80] + "..."
                stats["errors"].append(f"Usᴇʀ {user_id} ({user_name}): {error_msg}")
                print(f"✗ Eʀʀᴏʀ ғᴏʀᴡᴀʀᴅɪɴɢ ᴛᴏ {user_id}: {e}")
        
        print(f"✓ Fᴏʀᴡᴀʀᴅ ᴄᴏᴍᴘʟᴇᴛᴇ: {stats['success']}/{stats['total']} ғᴏʀᴡᴀʀᴅᴇᴅ, {stats['skipped']} sᴋɪᴘᴘᴇᴅ")
        return stats
    
    async def get_album_messages(event):
        """
        Get all messages in an album/media group
        Returns list of messages if part of album, or single message otherwise
        """
        replied_message = await event.get_reply_message()
        
        if not replied_message:
            return None
        
        # Check if message is part of a grouped media (album)
        if replied_message.grouped_id:
            # Get all messages with the same grouped_id
            chat = await event.get_chat()
            messages = []
            
            # Search for messages around the replied message with same grouped_id
            # We'll fetch messages before and after to ensure we get all album items
            async for msg in client.iter_messages(chat, limit=20, offset_id=replied_message.id + 1):
                if msg.grouped_id == replied_message.grouped_id:
                    messages.append(msg)
                elif messages:  # Stop if we've found messages and now found one without the group
                    break
            
            # Also check messages after
            async for msg in client.iter_messages(chat, limit=20, min_id=replied_message.id - 1):
                if msg.grouped_id == replied_message.grouped_id and msg.id != replied_message.id:
                    messages.append(msg)
                elif messages and msg.id < replied_message.id:
                    break
            
            # Add the replied message itself if not already in list
            if replied_message not in messages:
                messages.append(replied_message)
            
            # Sort by message ID to maintain order
            messages.sort(key=lambda m: m.id)
            
            return messages if messages else [replied_message]
        else:
            # Single message, not part of album
            return [replied_message]
    
    # Store pending forward requests
    pending_forwards = {}
    
    @client.on(events.NewMessage(pattern=f'^{prefix}forward$'))
    async def forward_handler(event):
        """Forward message to all users - Admin only"""
        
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
                f"✗ Pʟᴇᴀsᴇ Rᴇᴘʟʏ Tᴏ A Mᴇssᴀɢᴇ Tᴏ Fᴏʀᴡᴀʀᴅ Iᴛ!\n\n"
                f"**Usᴀɢᴇ:** Rᴇᴘʟʏ ᴛᴏ ᴀɴʏ ᴍᴇssᴀɢᴇ (ᴛᴇxᴛ, ᴘʜᴏᴛᴏ, ᴠɪᴅᴇᴏ, ᴀᴜᴅɪᴏ, ᴀʟʙᴜᴍ, ᴇᴛᴄ.) ᴡɪᴛʜ `{prefix}forward`\n"
                f"**Exᴀᴍᴘʟᴇ:** Rᴇᴘʟʏ ᴛᴏ ᴀ ᴍᴇssᴀɢᴇ ᴀɴᴅ ᴛʏᴘᴇ `{prefix}forward`"
            )
            return
        
        # Get the replied message(s) - handles albums automatically
        replied_messages = await get_album_messages(event)
        
        if not replied_messages:
            await event.respond("✗ Cᴏᴜʟᴅ Nᴏᴛ Gᴇᴛ Tʜᴇ Rᴇᴘʟɪᴇᴅ Mᴇssᴀɢᴇ!")
            return
        
        # Get all users
        all_users = get_all_users()
        
        if not all_users:
            await event.respond("▣ Nᴏ Usᴇʀs Fᴏᴜɴᴅ Iɴ Tʜᴇ Dᴀᴛᴀʙᴀsᴇ!")
            return
        
        total_users = len(all_users)
        
        # Determine message type for display
        is_album = len(replied_messages) > 1
        if is_album:
            message_type = f"album ({len(replied_messages)} items)"
        else:
            msg = replied_messages[0]
            if msg.photo:
                message_type = "photo"
            elif msg.video:
                message_type = "video"
            elif msg.voice:
                message_type = "voice message"
            elif msg.audio:
                message_type = "audio"
            elif msg.document:
                message_type = "document"
            elif msg.sticker:
                message_type = "sticker"
            elif msg.gif:
                message_type = "GIF"
            else:
                message_type = "message"
        
        # Store pending forward
        pending_forwards[sender_id] = {
            'messages': replied_messages,
            'users': all_users,
            'type': 'all_users',
            'message_type': message_type
        }
        
        # Ask for destination
        await event.respond(
            f"▢ **Fᴏʀᴡᴀʀᴅ Mᴇssᴀɢᴇ Tᴏ {total_users} Usᴇʀs**\n\n"
            f"▢ Mᴇssᴀɢᴇ ᴛʏᴘᴇ: {message_type}\n"
            f"▢ Tᴏᴛᴀʟ ᴜsᴇʀs: {total_users}\n\n"
            f"**Wʜᴇʀᴇ Dᴏ Yᴏᴜ Wᴀɴᴛ Tᴏ Fᴏʀᴡᴀʀᴅ Tʜɪs?**\n"
            f"• Tʏᴘᴇ `i` ᴛᴏ sᴇɴᴅ ᴛᴏ Iɴʙᴏx (ᴘʀɪᴠᴀᴛᴇ ᴍᴇssᴀɢᴇs)\n"
            f"• Tʏᴘᴇ `g` ᴛᴏ sᴇɴᴅ ᴛᴏ Gʀᴏᴜᴘs\n\n"
            f"⏱️ Rᴇᴘʟʏ ᴡɪᴛʜ ʏᴏᴜʀ ᴄʜᴏɪᴄᴇ..."
        )
    
    @client.on(events.NewMessage(pattern=f'^{prefix}forwardbaki$'))
    async def forwardbaki_handler(event):
        """Forward message to users with due balance - Admin only"""
        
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
                f"✗ Pʟᴇᴀsᴇ Rᴇᴘʟʏ Tᴏ A Mᴇssᴀɢᴇ Tᴏ Fᴏʀᴡᴀʀᴅ Iᴛ!\n\n"
                f"**Usᴀɢᴇ:** Rᴇᴘʟʏ ᴛᴏ ᴀɴʏ ᴍᴇssᴀɢᴇ (ᴛᴇxᴛ, ᴘʜᴏᴛᴏ, ᴠɪᴅᴇᴏ, ᴀᴜᴅɪᴏ, ᴀʟʙᴜᴍ, ᴇᴛᴄ.) ᴡɪᴛʜ `{prefix}forwardbaki`\n"
                f"**Exᴀᴍᴘʟᴇ:** Rᴇᴘʟʏ ᴛᴏ ᴀ ᴍᴇssᴀɢᴇ ᴀɴᴅ ᴛʏᴘᴇ `{prefix}forwardbaki`"
            )
            return
        
        # Get the replied message(s) - handles albums automatically
        replied_messages = await get_album_messages(event)
        
        if not replied_messages:
            await event.respond("✗ Cᴏᴜʟᴅ Nᴏᴛ Gᴇᴛ Tʜᴇ Rᴇᴘʟɪᴇᴅ Mᴇssᴀɢᴇ!")
            return
        
        # Get all users with due balance
        users_with_due = get_users_with_due()
        
        if not users_with_due:
            await event.respond("▣ Nᴏ Usᴇʀs Wɪᴛʜ Dᴜᴇ Bᴀʟᴀɴᴄᴇ Fᴏᴜɴᴅ Iɴ Tʜᴇ Dᴀᴛᴀʙᴀsᴇ!")
            return
        
        total_users = len(users_with_due)
        
        # Determine message type for display
        is_album = len(replied_messages) > 1
        if is_album:
            message_type = f"album ({len(replied_messages)} items)"
        else:
            msg = replied_messages[0]
            if msg.photo:
                message_type = "photo"
            elif msg.video:
                message_type = "video"
            elif msg.voice:
                message_type = "voice message"
            elif msg.audio:
                message_type = "audio"
            elif msg.document:
                message_type = "document"
            elif msg.sticker:
                message_type = "sticker"
            elif msg.gif:
                message_type = "GIF"
            else:
                message_type = "message"
        
        # Store pending forward
        pending_forwards[sender_id] = {
            'messages': replied_messages,
            'users': users_with_due,
            'type': 'due_users',
            'message_type': message_type
        }
        
        # Ask for destination
        await event.respond(
            f"▢ **Fᴏʀᴡᴀʀᴅ Mᴇssᴀɢᴇ Tᴏ {total_users} Usᴇʀs Wɪᴛʜ Dᴜᴇ Bᴀʟᴀɴᴄᴇ**\n\n"
            f"▢ Mᴇssᴀɢᴇ ᴛʏᴘᴇ: {message_type}\n"
            f"▢ Tᴏᴛᴀʟ ᴜsᴇʀs: {total_users}\n\n"
            f"**Wʜᴇʀᴇ Dᴏ Yᴏᴜ Wᴀɴᴛ Tᴏ Fᴏʀᴡᴀʀᴅ Tʜɪs?**\n"
            f"• Tʏᴘᴇ `i` ᴛᴏ sᴇɴᴅ ᴛᴏ Iɴʙᴏx (ᴘʀɪᴠᴀᴛᴇ ᴍᴇssᴀɢᴇs)\n"
            f"• Tʏᴘᴇ `g` ᴛᴏ sᴇɴᴅ ᴛᴏ Gʀᴏᴜᴘs\n\n"
            f"⏱️ Rᴇᴘʟʏ ᴡɪᴛʜ ʏᴏᴜʀ ᴄʜᴏɪᴄᴇ..."
        )
    
    @client.on(events.NewMessage(pattern=r'^[iIgG]$'))
    async def destination_handler(event):
        """Handle destination choice (inbox or group)"""
        
        # Get admin IDs from environment variable
        admin_ids_str = os.getenv('ADMIN_IDS', '')
        if not admin_ids_str:
            return
        
        # Convert comma-separated string to list of integers
        try:
            ADMIN_IDS = [int(id.strip()) for id in admin_ids_str.split(',') if id.strip()]
        except ValueError:
            return
        
        # Check if user is admin
        sender_id = event.sender_id
        if sender_id not in ADMIN_IDS:
            return
        
        # Check if there's a pending forward for this admin
        if sender_id not in pending_forwards:
            return
        
        # Get the pending forward data
        forward_data = pending_forwards[sender_id]
        replied_messages = forward_data['messages']
        users = forward_data['users']
        forward_type = forward_data['type']
        message_type = forward_data['message_type']
        
        # Determine destination
        choice = event.text.lower()
        if choice == 'i':
            destination = 'inbox'
            destination_text = 'Iɴʙᴏx (Pʀɪᴠᴀᴛᴇ Mᴇssᴀɢᴇs)'
        elif choice == 'g':
            destination = 'group'
            destination_text = 'Gʀᴏᴜᴘs'
        else:
            return
        
        # Remove from pending forwards
        del pending_forwards[sender_id]
        
        total_users = len(users)
        
        # Estimate time
        if total_users <= 50:
            est_time = "~30 sᴇᴄᴏɴᴅs"
        elif total_users <= 200:
            est_time = "~2 ᴍɪɴᴜᴛᴇs"
        elif total_users <= 500:
            est_time = "~5 ᴍɪɴᴜᴛᴇs"
        else:
            est_time = f"~{(total_users * 0.65) / 60:.0f} ᴍɪɴᴜᴛᴇs"
        
        # Send initial status
        forward_type_label = "Aʟʟ Usᴇʀs" if forward_type == "all_users" else "Usᴇʀs Wɪᴛʜ Dᴜᴇ Bᴀʟᴀɴᴄᴇ"
        status_msg = await event.respond(
            f"▢ **Fᴏʀᴡᴀʀᴅɪɴɢ Tᴏ {forward_type_label}**\n\n"
            f"▢ Dᴇsᴛɪɴᴀᴛɪᴏɴ: {destination_text}\n"
            f"▢ Mᴇssᴀɢᴇ ᴛʏᴘᴇ: {message_type}\n"
            f"▢ Tᴏᴛᴀʟ ᴜsᴇʀs: {total_users}\n"
            f"⏱️ Esᴛɪᴍᴀᴛᴇᴅ ᴛɪᴍᴇ: {est_time}\n"
            f"⏳ Sᴛᴀʀᴛɪɴɢ ғᴏʀᴡᴀʀᴅ...\n\n"
            f"_Pʟᴇᴀsᴇ ᴅᴏɴ'ᴛ sᴇɴᴅ ᴏᴛʜᴇʀ ᴄᴏᴍᴍᴀɴᴅs ᴅᴜʀɪɴɢ ғᴏʀᴡᴀʀᴅ_"
        )
        
        # Forward messages with progress updates
        stats = await forward_to_users(client, users, replied_messages, forward_type, destination, status_msg)
        
        # Calculate success rate
        success_rate = (stats['success'] / stats['total'] * 100) if stats['total'] > 0 else 0
        
        # Prepare final report
        from config.settings import get_settings
        report = f"""▢ **Fᴏʀᴡᴀʀᴅ Cᴏᴍᴘʟᴇᴛᴇ - {forward_type_label}**

▢ **Dᴇsᴛɪɴᴀᴛɪᴏɴ:** {destination_text}
✓ **Sᴜᴄᴄᴇssғᴜʟʟʏ Fᴏʀᴡᴀʀᴅᴇᴅ:** {stats['success']}
➜ **Sᴋɪᴘᴘᴇᴅ:** {stats['skipped']}
✗ **Fᴀɪʟᴇᴅ:** {stats['failed']}
▢ **Tᴏᴛᴀʟ Usᴇʀs:** {stats['total']}
▢ **Sᴜᴄᴄᴇss Rᴀᴛᴇ:** {success_rate:.1f}%
▢ **Mᴇssᴀɢᴇ Tʏᴘᴇ:** {message_type}

▔▔▔▔▔▔▔▔▔▔▔▔
Fᴏʀᴡᴀʀᴅ Fʀᴏᴍ {get_settings().developer_credit}"""
        
        # Add error details if there are failures (max 5 errors shown)
        if stats['errors']:
            report += "\n\n▣ **Sᴀᴍᴘʟᴇ Eʀʀᴏʀs:**\n"
            for error in stats['errors'][:5]:
                report += f"• {error}\n"
            
            if len(stats['errors']) > 5:
                report += f"\n_... ᴀɴᴅ {len(stats['errors']) - 5} ᴍᴏʀᴇ ᴇʀʀᴏʀs_"
        
        await status_msg.edit(report)
