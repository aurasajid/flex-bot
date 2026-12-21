"""
Reset Baki (Due) command - Pay off due balance using available balance
"""

from firestoredb import get_user, user_exists, add_balance, add_due

def register(client, prefix):
    """Register resetbaki command"""
    
    from telethon import events
    
    @client.on(events.NewMessage(pattern=rf'^{prefix}resetbaki$'))
    async def resetbaki_handler(event):
        """Reset Baki command - Pay off due balance using available balance"""
        
        # Get the user ID of the person who sent the command
        user_id = event.sender_id
        
        try:
            # Check if user exists in database
            if not user_exists(user_id):
                await event.respond(
                    "✗ **Usᴇʀ Nᴏᴛ Fᴏᴜɴᴅ**\n\n"
                    "Yᴏᴜ ᴀʀᴇ ɴᴏᴛ ʀᴇɢɪsᴛᴇʀᴇᴅ ɪɴ ᴛʜᴇ ᴅᴀᴛᴀʙᴀsᴇ.\n"
                    "Pʟᴇᴀsᴇ ᴄᴏɴᴛᴀᴄᴛ ᴀɴ ᴀᴅᴍɪɴ ᴛᴏ ɢᴇᴛ ᴀᴅᴅᴇᴅ."
                )
                return
            
            # Get user data
            user_data = get_user(user_id)
            
            if not user_data:
                await event.respond("✗ Fᴀɪʟᴇᴅ ᴛᴏ ʀᴇᴛʀɪᴇᴠᴇ ᴜsᴇʀ ᴅᴀᴛᴀ. Pʟᴇᴀsᴇ ᴛʀʏ ᴀɢᴀɪɴ!")
                return
            
            # Extract user details
            name = user_data.get('name', 'Unknown')
            user_id_str = str(user_data.get('user_id', user_id))
            balance = user_data.get('balance', 0.0)
            due_balance = user_data.get('due_balance', 0.0)
            
            # Check if user has any balance
            if balance <= 0:
                await event.respond(
                    "✗ **Iɴsᴜғғɪᴄɪᴇɴᴛ Bᴀʟᴀɴᴄᴇ**\n\n"
                    f"▪ Cᴜʀʀᴇɴᴛ Bᴀʟᴀɴᴄᴇ: {balance:,.2f} BDT\n"
                    f"▪ Dᴜᴇ Bᴀʟᴀɴᴄᴇ: {due_balance:,.2f} BDT\n\n"
                    "Yᴏᴜ ᴅᴏɴ'ᴛ ʜᴀᴠᴇ ᴀɴʏ ʙᴀʟᴀɴᴄᴇ ᴛᴏ ᴘᴀʏ ᴏғғ ʏᴏᴜʀ ᴅᴜᴇ.\n"
                    "Pʟᴇᴀsᴇ ʀᴇᴄʜᴀʀɢᴇ ʏᴏᴜʀ ᴀᴄᴄᴏᴜɴᴛ ғɪʀsᴛ!"
                )
                return
            
            # Check if user has any due
            if due_balance <= 0:
                await event.respond(
                    "✓ **Nᴏ Dᴜᴇ Fᴏᴜɴᴅ**\n\n"
                    f"▪ Cᴜʀʀᴇɴᴛ Bᴀʟᴀɴᴄᴇ: {balance:,.2f} BDT\n"
                    f"▪ Dᴜᴇ Bᴀʟᴀɴᴄᴇ: {due_balance:,.2f} BDT\n\n"
                    "Yᴏᴜ ᴅᴏɴ'ᴛ ʜᴀᴠᴇ ᴀɴʏ ᴅᴜᴇ ᴛᴏ ᴘᴀʏ ᴏғғ!"
                )
                return
            
            # Calculate payment amount
            # If balance >= due_balance, pay full due
            # If balance < due_balance, pay what's available
            payment_amount = min(balance, due_balance)
            
            # Deduct balance (negative amount to deduct)
            balance_deducted = add_balance(user_id, -payment_amount)
            
            # Reduce due balance (negative amount to reduce)
            due_reduced = add_due(user_id, -payment_amount)
            
            if not balance_deducted or not due_reduced:
                await event.respond("✗ Fᴀɪʟᴇᴅ ᴛᴏ ᴘʀᴏᴄᴇss ᴘᴀʏᴍᴇɴᴛ. Pʟᴇᴀsᴇ ᴛʀʏ ᴀɢᴀɪɴ!")
                return
            
            # Calculate new balances
            new_balance = balance - payment_amount
            new_due_balance = due_balance - payment_amount
            
            # Format values
            balance_formatted = f"{balance:,.2f}"
            due_balance_formatted = f"{due_balance:,.2f}"
            payment_formatted = f"{payment_amount:,.2f}"
            new_balance_formatted = f"{new_balance:,.2f}"
            new_due_balance_formatted = f"{new_due_balance:,.2f}"
            
            # Create success message
            success_message = f"""```
✓ Dᴜᴇ Rᴇsᴇᴛ Sᴜᴄᴄᴇssғᴜʟʟʏ
━━━━━━━━━━━━━━━━━━━━━━━━━
❏ Nᴀᴍᴇ    : {name}
❏ Usᴇʀ ID : {user_id_str}

▢ PAYMENT DETAILS
━━━━━━━━━━━━━━━━━━━━━━━━━
❏ Pʀᴇᴠɪᴏᴜs Bᴀʟᴀɴᴄᴇ : {balance_formatted} BDT
❏ Pʀᴇᴠɪᴏᴜs Dᴜᴇ Bᴀʟᴀɴᴄᴇ : {due_balance_formatted} BDT
❏ Pᴀʏᴍᴇɴᴛ Aᴍᴏᴜɴᴛ : {payment_formatted} BDT

▢ UPDATED BALANCES
━━━━━━━━━━━━━━━━━━━━━━━━━
❏ Nᴇᴡ Bᴀʟᴀɴᴄᴇ : {new_balance_formatted} BDT
❏ Nᴇᴡ Dᴜᴇ Bᴀʟᴀɴᴄᴇ : {new_due_balance_formatted} BDT
━━━━━━━━━━━━━━━━━━━━━━━━━
```
"""
            
            await event.respond(success_message)
            
        except Exception as e:
            await event.respond(f"✗ Eʀʀᴏʀ ᴏᴄᴄᴜʀʀᴇᴅ: {str(e)}")
            print(f"✗ Eʀʀᴏʀ ɪɴ ʀᴇsᴇᴛʙᴀᴋɪ ᴄᴏᴍᴍᴀɴᴅ: {e}")
