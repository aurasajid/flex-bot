"""
Notify Users command - Admin broadcasts messages to users (Inbox or Group)
Optimized for large scale broadcasts (1000+ users)
"""

import os
import re
import asyncio
from firestoredb import get_all_users, get_users_with_due, get_user

def register(client, prefix):
    """Register notification commands"""
    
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
    
    async def send_notification(client, users, message, notification_type, destination, status_msg=None):
        """
        Send notification to all users with error handling and intelligent rate limiting
        
        Args:
            client: Telethon client
            users: List of user dictionaries
            message: Message to send
            notification_type: Type of notification (for logging)
            destination: 'inbox' or 'group'
            status_msg: Status message to update progress
        
        Returns:
            dict: Statistics about sent/failed messages
        """
        if not users:
            return {"total": 0, "success": 0, "failed": 0, "skipped": 0, "errors": []}
        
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
        print(f"❑ Bʀᴏᴀᴅᴄᴀsᴛ ᴄᴏɴғɪɢ: {total_users} ᴜsᴇʀs ᴛᴏ {destination_text}, {base_delay}s ᴅᴇʟᴀʏ, ʙᴀᴛᴄʜ sɪᴢᴇ {batch_size}")
        
        # Send messages with intelligent rate limiting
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
                        stats["errors"].append(f"User {user_id} ({user_name}): User data not found")
                        continue
                    
                    group_id = user_data.get('group_id', '').strip()
                    
                    if not group_id:
                        stats["skipped"] += 1
                        stats["errors"].append(f"User {user_id} ({user_name}): No group ID set")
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
                        stats["errors"].append(f"User {user_id} ({user_name}): Invalid group ID format")
                        continue
                else:
                    # Send to inbox (user's private chat)
                    target_id = user_id_int
                
                # Format message with user's name and footer
                from config.settings import get_settings
                formatted_message = f"𝐃𝐞𝐚𝐫 {user_name},\n\n{message}\n\n▔▔▔▔▔▔▔▔▔▔▔▔\nNᴏᴛɪғɪᴄᴀᴛɪᴏɴ Fʀᴏᴍ {get_settings().developer_credit}"
                
                # Try to send the message
                await client.send_message(target_id, formatted_message)
                stats["success"] += 1
                
                # Update progress every 10 users
                if status_msg and index % 10 == 0:
                    try:
                        progress_percent = (index / total_users) * 100
                        await status_msg.edit(
                            f"❑ **Bʀᴏᴀᴅᴄᴀsᴛɪɴɢ ɪɴ Pʀᴏɢʀᴇss...**\n\n"
                            f"❑ Dᴇsᴛɪɴᴀᴛɪᴏɴ: {destination_text.title()}\n"
                            f"❑ Pʀᴏɢʀᴇss: {index}/{total_users} ({progress_percent:.1f}%)\n"
                            f"✓ Sᴇɴᴛ: {stats['success']}\n"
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
                            f"❑ Pʀᴏɢʀᴇss: {index}/{total_users}\n"
                            f"⏳ Wᴀɪᴛɪɴɢ {e.seconds} sᴇᴄᴏɴᴅs...\n\n"
                            f"_Tʜɪs ɪs ɴᴏʀᴍᴀʟ ғᴏʀ ʟᴀʀɢᴇ ʙʀᴏᴀᴅᴄᴀsᴛs_"
                        )
                    except Exception:
                        pass
                
                await asyncio.sleep(e.seconds)
                
                # Retry sending after wait
                try:
                    await client.send_message(target_id, formatted_message)
                    stats["success"] += 1
                    # Extra conservative delay after flood
                    await asyncio.sleep(base_delay * 2)
                except Exception as retry_error:
                    stats["failed"] += 1
                    error_msg = str(retry_error)
                    if len(error_msg) > 80:
                        error_msg = error_msg[:80] + "..."
                    stats["errors"].append(f"User {user_id} ({user_name}): {error_msg}")
                
            except UserIsBlockedError:
                stats["failed"] += 1
                stats["errors"].append(f"User {user_id} ({user_name}): Blocked the bot")
            
            except InputUserDeactivatedError:
                stats["failed"] += 1
                stats["errors"].append(f"User {user_id} ({user_name}): Account deactivated")
            
            except PeerIdInvalidError:
                stats["failed"] += 1
                stats["errors"].append(f"User {user_id} ({user_name}): Invalid peer ID")
            
            except ChatWriteForbiddenError:
                stats["failed"] += 1
                stats["errors"].append(f"User {user_id} ({user_name}): Can't write to chat")
            
            except ChatAdminRequiredError:
                stats["failed"] += 1
                stats["errors"].append(f"User {user_id} ({user_name}): Bot needs admin rights in group")
            
            except UserNotParticipantError:
                stats["failed"] += 1
                stats["errors"].append(f"User {user_id} ({user_name}): Bot not in group")
            
            except ValueError as e:
                # Handle "Could not find the input entity" errors
                stats["failed"] += 1
                error_msg = str(e)
                if "Could not find the input entity" in error_msg:
                    stats["errors"].append(f"User {user_id} ({user_name}): Entity not found or blocked bot")
                else:
                    if len(error_msg) > 80:
                        error_msg = error_msg[:80] + "..."
                    stats["errors"].append(f"User {user_id} ({user_name}): {error_msg}")
            
            except Exception as e:
                stats["failed"] += 1
                error_msg = str(e)
                # Shorten long error messages
                if len(error_msg) > 80:
                    error_msg = error_msg[:80] + "..."
                stats["errors"].append(f"User {user_id} ({user_name}): {error_msg}")
                print(f"✗ Eʀʀᴏʀ sᴇɴᴅɪɴɢ ᴛᴏ {user_id}: {e}")
        
        print(f"✓ Bʀᴏᴀᴅᴄᴀsᴛ ᴄᴏᴍᴘʟᴇᴛᴇ: {stats['success']}/{stats['total']} sᴇɴᴛ, {stats['skipped']} sᴋɪᴘᴘᴇᴅ")
        return stats
    
    # Store pending notifications
    pending_notifications = {}
    
    # Compile regex patterns with DOTALL flag to match newlines
    notify_pattern = re.compile(rf'^{prefix}notify(?:\s+([\s\S]+))?$', re.DOTALL)
    notifyall_pattern = re.compile(rf'^{prefix}notifyall(?:\s+([\s\S]+))?$', re.DOTALL)
    
    @client.on(events.NewMessage(pattern=notify_pattern))
    async def notify_handler(event):
        """Notify all users with due balance - Admin only"""
        
        # Get admin IDs from environment variable
        admin_ids_str = os.getenv('ADMIN_IDS', '')
        if not admin_ids_str:
            await event.respond("✗ Nᴏ ᴀᴅᴍɪɴs ᴄᴏɴғɪɢᴜʀᴇᴅ!")
            return
        
        # Convert comma-separated string to list of integers
        try:
            ADMIN_IDS = [int(id.strip()) for id in admin_ids_str.split(',') if id.strip()]
        except ValueError:
            await event.respond("✗ Iɴᴠᴀʟɪᴅ ᴀᴅᴍɪɴ ᴄᴏɴғɪɢᴜʀᴀᴛɪᴏɴ!")
            return
        
        # Check if user is admin
        sender_id = event.sender_id
        if sender_id not in ADMIN_IDS:
            await event.respond("✗ Tʜɪs ᴄᴏᴍᴍᴀɴᴅ ɪs ғᴏʀ ᴀᴅᴍɪɴs ᴏɴʟʏ!")
            return
        
        # Get message from command
        match = event.pattern_match
        message = match.group(1)
        
        if not message or not message.strip():
            await event.respond(
                f"✗ Pʟᴇᴀsᴇ ᴘʀᴏᴠɪᴅᴇ ᴀ ᴍᴇssᴀɢᴇ ᴛᴏ sᴇɴᴅ!\n\n"
                f"**Usᴀɢᴇ:** `{prefix}notify <message>`\n"
                f"**Exᴀᴍᴘʟᴇ:** `{prefix}notify Please clear your dues as soon as possible.`"
            )
            return
        
        message = message.strip()
        
        # Get all users with due balance
        users_with_due = get_users_with_due()
        
        if not users_with_due:
            await event.respond("▣ Nᴏ ᴜsᴇʀs ᴡɪᴛʜ ᴅᴜᴇ ʙᴀʟᴀɴᴄᴇ ғᴏᴜɴᴅ ɪɴ ᴛʜᴇ ᴅᴀᴛᴀʙᴀsᴇ!")
            return
        
        total_users = len(users_with_due)
        
        # Store pending notification
        pending_notifications[sender_id] = {
            'message': message,
            'users': users_with_due,
            'type': 'due_users'
        }
        
        # Ask for destination
        await event.respond(
            f"❑ **Bʀᴏᴀᴅᴄᴀsᴛ ᴛᴏ {total_users} Usᴇʀs ᴡɪᴛʜ Dᴜᴇ Bᴀʟᴀɴᴄᴇ**\n\n"
            f"❑ Mᴇssᴀɢᴇ ᴘʀᴇᴠɪᴇᴡ:\n{message[:100]}{'...' if len(message) > 100 else ''}\n\n"
            f"**Wʜᴇʀᴇ ᴅᴏ ʏᴏᴜ ᴡᴀɴᴛ ᴛᴏ sᴇɴᴅ ᴛʜɪs?**\n"
            f"▪ Tʏᴘᴇ `i` ᴛᴏ sᴇɴᴅ ᴛᴏ Iɴʙᴏx (ᴘʀɪᴠᴀᴛᴇ ᴍᴇssᴀɢᴇs)\n"
            f"▪ Tʏᴘᴇ `g` ᴛᴏ sᴇɴᴅ ᴛᴏ Gʀᴏᴜᴘs\n\n"
            f"⏱️ Rᴇᴘʟʏ ᴡɪᴛʜ ʏᴏᴜʀ ᴄʜᴏɪᴄᴇ..."
        )
    
    @client.on(events.NewMessage(pattern=notifyall_pattern))
    async def notifyall_handler(event):
        """Notify all users - Admin only"""
        
        # Get admin IDs from environment variable
        admin_ids_str = os.getenv('ADMIN_IDS', '')
        if not admin_ids_str:
            await event.respond("✗ Nᴏ ᴀᴅᴍɪɴs ᴄᴏɴғɪɢᴜʀᴇᴅ!")
            return
        
        # Convert comma-separated string to list of integers
        try:
            ADMIN_IDS = [int(id.strip()) for id in admin_ids_str.split(',') if id.strip()]
        except ValueError:
            await event.respond("✗ Iɴᴠᴀʟɪᴅ ᴀᴅᴍɪɴ ᴄᴏɴғɪɢᴜʀᴀᴛɪᴏɴ!")
            return
        
        # Check if user is admin
        sender_id = event.sender_id
        if sender_id not in ADMIN_IDS:
            await event.respond("✗ Tʜɪs ᴄᴏᴍᴍᴀɴᴅ ɪs ғᴏʀ ᴀᴅᴍɪɴs ᴏɴʟʏ!")
            return
        
        # Get message from command
        match = event.pattern_match
        message = match.group(1)
        
        if not message or not message.strip():
            await event.respond(
                f"✗ Pʟᴇᴀsᴇ ᴘʀᴏᴠɪᴅᴇ ᴀ ᴍᴇssᴀɢᴇ ᴛᴏ sᴇɴᴅ!\n\n"
                f"**Usᴀɢᴇ:** `{prefix}notifyall <message>`\n"
                f"**Exᴀᴍᴘʟᴇ:** `{prefix}notifyall Hello everyone! New updates available.`"
            )
            return
        
        message = message.strip()
        
        # Get all users
        all_users = get_all_users()
        
        if not all_users:
            await event.respond("▣ Nᴏ ᴜsᴇʀs ғᴏᴜɴᴅ ɪɴ ᴛʜᴇ ᴅᴀᴛᴀʙᴀsᴇ!")
            return
        
        total_users = len(all_users)
        
        # Store pending notification
        pending_notifications[sender_id] = {
            'message': message,
            'users': all_users,
            'type': 'all_users'
        }
        
        # Ask for destination
        await event.respond(
            f"❑ **Bʀᴏᴀᴅᴄᴀsᴛ ᴛᴏ {total_users} Usᴇʀs**\n\n"
            f"❑ Mᴇssᴀɢᴇ ᴘʀᴇᴠɪᴇᴡ:\n{message[:100]}{'...' if len(message) > 100 else ''}\n\n"
            f"**Wʜᴇʀᴇ ᴅᴏ ʏᴏᴜ ᴡᴀɴᴛ ᴛᴏ sᴇɴᴅ ᴛʜɪs?**\n"
            f"▪ Tʏᴘᴇ `i` ᴛᴏ sᴇɴᴅ ᴛᴏ Iɴʙᴏx (ᴘʀɪᴠᴀᴛᴇ ᴍᴇssᴀɢᴇs)\n"
            f"▪ Tʏᴘᴇ `g` ᴛᴏ sᴇɴᴅ ᴛᴏ Gʀᴏᴜᴘs\n\n"
            f"⏱️ Rᴇᴘʟʏ ᴡɪᴛʜ ʏᴏᴜʀ ᴄʜᴏɪᴄᴇ..."
        )
    
    @client.on(events.NewMessage(pattern=r'^[iIgG]$'))
    async def destination_handler(event):
        """Handle destination choice (inbox or group) for notifications"""
        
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
        
        # Check if there's a pending notification for this admin
        if sender_id not in pending_notifications:
            return
        
        # Get the pending notification data
        notif_data = pending_notifications[sender_id]
        message = notif_data['message']
        users = notif_data['users']
        notification_type = notif_data['type']
        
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
        
        # Remove from pending notifications
        del pending_notifications[sender_id]
        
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
        notification_type_label = "Aʟʟ Usᴇʀs" if notification_type == "all_users" else "Usᴇʀs ᴡɪᴛʜ Dᴜᴇ Bᴀʟᴀɴᴄᴇ"
        status_msg = await event.respond(
            f"❑ **Bʀᴏᴀᴅᴄᴀsᴛɪɴɢ ᴛᴏ {notification_type_label}**\n\n"
            f"❑ Dᴇsᴛɪɴᴀᴛɪᴏɴ: {destination_text}\n"
            f"❑ Tᴏᴛᴀʟ ᴜsᴇʀs: {total_users}\n"
            f"⏱️ Esᴛɪᴍᴀᴛᴇᴅ ᴛɪᴍᴇ: {est_time}\n"
            f"⏳ Sᴛᴀʀᴛɪɴɢ ʙʀᴏᴀᴅᴄᴀsᴛ...\n\n"
            f"_Pʟᴇᴀsᴇ ᴅᴏɴ'ᴛ sᴇɴᴅ ᴏᴛʜᴇʀ ᴄᴏᴍᴍᴀɴᴅs ᴅᴜʀɪɴɢ ʙʀᴏᴀᴅᴄᴀsᴛ_"
        )
        
        # Send notifications with progress updates
        stats = await send_notification(client, users, message, notification_type, destination, status_msg)
        
        # Calculate success rate
        success_rate = (stats['success'] / stats['total'] * 100) if stats['total'] > 0 else 0
        
        # Prepare final report
        report = f"""❑ **Bʀᴏᴀᴅᴄᴀsᴛ Cᴏᴍᴘʟᴇᴛᴇ - {notification_type_label}**

❑ **Dᴇsᴛɪɴᴀᴛɪᴏɴ:** {destination_text}
✓ **Sᴜᴄᴄᴇssғᴜʟʟʏ sᴇɴᴛ:** {stats['success']}
➜ **Sᴋɪᴘᴘᴇᴅ:** {stats['skipped']}
✗ **Fᴀɪʟᴇᴅ:** {stats['failed']}
❑ **Tᴏᴛᴀʟ ᴜsᴇʀs:** {stats['total']}
❑ **Sᴜᴄᴄᴇss ʀᴀᴛᴇ:** {success_rate:.1f}%

❑ **Mᴇssᴀɢᴇ Pʀᴇᴠɪᴇᴡ:**
{message[:100]}{'...' if len(message) > 100 else ''}

▔▔▔▔▔▔▔▔▔▔▔▔
Nᴏᴛɪғɪᴄᴀᴛɪᴏɴ Fʀᴏᴍ {get_settings().developer_credit}"""
        
        # Add error details if there are failures (max 5 errors shown)
        if stats['errors']:
            report += "\n\n▣ **Sᴀᴍᴘʟᴇ Eʀʀᴏʀs:**\n"
            for error in stats['errors'][:5]:
                report += f"▪ {error}\n"
            
            if len(stats['errors']) > 5:
                report += f"\n_... ᴀɴᴅ {len(stats['errors']) - 5} ᴍᴏʀᴇ ᴇʀʀᴏʀs_"
        
        await status_msg.edit(report)
