"""
Shell Purchase command - Buy multiple shell products in one order
"""

import os
import asyncio
import uuid
from typing import Dict, List, Tuple
from firestoredb import (
    get_user,
    get_product,
    get_user_product_price,
    get_code_count,
    get_balance,
    get_setting,
    reserve_and_deliver_codes,
    finalize_reserved_codes,
    release_reserved_codes,
    add_transaction_sync,
)
from services.bot_operations import adjust_user_balance, adjust_user_due

# Product name mapping (command -> database)
PRODUCT_MAPPING = {
    # Singapore shells
    '50': '50Sgshell',
    '100': '100Sgshell',
    '250': '250Sgshell',
    '320': '320Sgshell',
    '1000': '1000Sgshell',
    
    # Indonesia shells
    '33': '33Indonesiashell',
    '66': '66Indonesiashell',
    '165': '165Indonesiashell',
    '330': '330Indonesiashell',
    
    # Malaysia shells
    '65': '65Myshell',
    '130': '130Myshell',
    '260': '260Myshell',
    '390': '390Myshell',
    '650': '650Myshell',
    '1300': '1300Myshell',
    '2600': '2600Myshell',
}

# Locks for concurrent request handling
user_locks: Dict[int, asyncio.Lock] = {}
product_locks: Dict[str, asyncio.Lock] = {}

def get_user_lock(user_id: int) -> asyncio.Lock:
    """Get or create a lock for a specific user"""
    if user_id not in user_locks:
        user_locks[user_id] = asyncio.Lock()
    return user_locks[user_id]

def get_product_lock(product_name: str) -> asyncio.Lock:
    """Get or create a lock for a specific product"""
    if product_name not in product_locks:
        product_locks[product_name] = asyncio.Lock()
    return product_locks[product_name]

def parse_order_items(args: List[str]) -> List[Tuple[str, int]]:
    """
    Parse command arguments into list of (product, quantity) tuples
    Example: ['50', '2', '100', '1', '250'] -> [('50', 2), ('100', 1), ('250', 1)]
    """
    items = []
    i = 0
    
    while i < len(args):
        product_cmd = args[i].lower()
        
        # Check if product is valid
        if product_cmd not in PRODUCT_MAPPING:
            return None  # Invalid product found
        
        # Check if next argument is a quantity (number)
        quantity = 1  # Default quantity
        if i + 1 < len(args):
            try:
                potential_qty = int(args[i + 1])
                if potential_qty > 0:
                    quantity = potential_qty
                    i += 1  # Skip the quantity argument
            except ValueError:
                # Next arg is not a number, it's probably another product
                pass
        
        items.append((product_cmd, quantity))
        i += 1
    
    return items if items else None

def register(client, prefix):
    """Register Shell purchase command"""
    
    from telethon import events
    
    @client.on(events.NewMessage(pattern=rf'^{prefix}shell(baki)?\s+(.+)$'))
    async def shell_handler(event):
        """Shell purchase command - Supports multiple products in one order"""
        
        # Get admin IDs from environment variable
        admin_ids_str = os.getenv('ADMIN_IDS', '')
        ADMIN_IDS = []
        if admin_ids_str:
            try:
                ADMIN_IDS = [int(id.strip()) for id in admin_ids_str.split(',') if id.strip()]
            except ValueError:
                pass
        
        # Extract command arguments
        match = event.pattern_match
        is_due_purchase = match.group(1) is not None  # Check if "baki" is present
        args_str = match.group(2).strip()
        
        # Split arguments
        args = args_str.split()
        
        # Parse order items
        order_items = parse_order_items(args)
        
        if not order_items:
            available = ', '.join(sorted(PRODUCT_MAPPING.keys()))
            await event.respond(
                f"☒ Iɴᴠᴀʟɪᴅ ᴏʀᴅᴇʀ ғᴏʀᴍᴀᴛ!\n\n"
                f"**Usᴀɢᴇ:**\n"
                f"`{prefix}shell [product] [quantity] [product] [quantity] ...`\n"
                f"`{prefix}shellbaki [product] [quantity] [product] [quantity] ...`\n\n"
                f"**Exᴀᴍᴘʟᴇs:**\n"
                f"`{prefix}shell 50 2 100 1`\n"
                f"`{prefix}shell 250 65 3`\n\n"
                f"**Aᴠᴀɪʟᴀʙʟᴇ Pʀᴏᴅᴜᴄᴛs:** {available}"
            )
            return
        
        # Validate quantities
        total_items = sum(qty for _, qty in order_items)
        if total_items > 50:
            await event.respond(f"☒ Mᴀxɪᴍᴜᴍ {50} ᴛᴏᴛᴀʟ ɪᴛᴇᴍs ᴘᴇʀ ᴏʀᴅᴇʀ!")
            return
        
        for _, qty in order_items:
            if qty < 1:
                await event.respond("☒ Eᴀᴄʜ ǫᴜᴀɴᴛɪᴛʏ ᴍᴜsᴛ ʙᴇ ᴀᴛ ʟᴇᴀsᴛ 1!")
                return
        
        # Get user details
        user_id = event.sender_id
        chat_id = str(event.chat_id)
        
        # Check if user is admin
        is_admin = user_id in ADMIN_IDS
        
        # Admins cannot use due purchase
        if is_admin and is_due_purchase:
            await event.respond("☒ Aᴅᴍɪɴs ᴄᴀɴɴᴏᴛ ᴜsᴇ ᴅᴜᴇ ᴘᴜʀᴄʜᴀsᴇ!")
            return
        
        # Send processing message
        processing_msg = await event.respond("⏳ Pʀᴏᴄᴇssɪɴɢ ʏᴏᴜʀ Sʜᴇʟʟ ᴏʀᴅᴇʀ...")
        
        # Get user lock to prevent concurrent orders from same user
        user_lock = get_user_lock(user_id)
        
        if user_lock.locked():
            await processing_msg.edit("❐ Yᴏᴜ ᴀʟʀᴇᴀᴅʏ ʜᴀᴠᴇ ᴀɴ ᴏʀᴅᴇʀ ʙᴇɪɴɢ ᴘʀᴏᴄᴇssᴇᴅ! Pʟᴇᴀsᴇ ᴡᴀɪᴛ...")
            return
        
        async with user_lock:
            try:
                # Get user from database
                user = get_user(user_id)
                
                # Non-admin users must be registered
                if not is_admin and not user:
                    await processing_msg.edit("☒ Yᴏᴜ ᴀʀᴇ ɴᴏᴛ ʀᴇɢɪsᴛᴇʀᴇᴅ! Pʟᴇᴀsᴇ ᴄᴏɴᴛᴀᴄᴛ ᴀᴅᴍɪɴ.")
                    return
                
                # Check group authorization for non-admin users
                if not is_admin:
                    user_group_id = user.get('group_id', '')
                    
                    if user_group_id != chat_id:
                        await processing_msg.edit("☒ Pʟᴇᴀsᴇ ɢᴏ ᴛᴏ ᴛʜᴇ ɢʀᴏᴜᴘ ʏᴏᴜ ᴀʀᴇ ᴀᴜᴛʜᴏʀɪᴢᴇᴅ ɪɴ!")
                        return
                
                # ===== STEP 1: Validate all products and stock availability =====
                order_details = []
                total_price = 0.0
                
                for product_cmd, quantity in order_items:
                    product_name = PRODUCT_MAPPING[product_cmd]
                    
                    # Get product from database
                    product = get_product(product_name)
                    
                    if not product:
                        await processing_msg.edit(f"☒ Pʀᴏᴅᴜᴄᴛ '{product_name}' ɴᴏᴛ ғᴏᴜɴᴅ!")
                        return
                    
                    # Check stock availability
                    code_count = get_code_count(product_name)
                    
                    if code_count == 0:
                        await processing_msg.edit(
                            f"☒ **Oᴜᴛ Oғ Sᴛᴏᴄᴋ!**\n\n"
                            f"{product_name} ɪs ᴄᴜʀʀᴇɴᴛʟʏ ᴜɴᴀᴠᴀɪʟᴀʙʟᴇ."
                        )
                        return
                    
                    if code_count < quantity:
                        await processing_msg.edit(
                            f"☒ **Iɴsᴜғғɪᴄɪᴇɴᴛ Sᴛᴏᴄᴋ!**\n\n"
                            f"**Pʀᴏᴅᴜᴄᴛ:** {product_name}\n"
                            f"❏ Rᴇǫᴜᴇsᴛᴇᴅ: **{quantity}** ᴄᴏᴅᴇs\n"
                            f"❏ Aᴠᴀɪʟᴀʙʟᴇ: **{code_count}** ᴄᴏᴅᴇs"
                        )
                        return
                    
                    # Get price (custom or regular)
                    if not is_admin:
                        special_enabled = bool(get_setting("special_pricing_enabled", True))
                        custom_price = get_user_product_price(user_id, product_name) if special_enabled else None
                        price_per_unit = custom_price if custom_price is not None else product.get('price', 0.0)
                        item_total = price_per_unit * quantity
                        total_price += item_total
                    else:
                        price_per_unit = 0.0
                        item_total = 0.0
                    
                    order_details.append({
                        'product_cmd': product_cmd,
                        'product_name': product_name,
                        'quantity': quantity,
                        'price_per_unit': price_per_unit,
                        'item_total': item_total
                    })
                
                order_id = f"SH-{uuid.uuid4().hex[:10].upper()}"
                current_due_balance = float(user.get('due_balance', 0.0) or 0.0)
                current_balance = float(get_balance(user_id) or user.get('balance', 0.0) or 0.0)
                new_due_balance = current_due_balance
                new_balance = current_balance

                # ===== STEP 2: Handle balance/due deduction =====
                if not is_admin:
                    if is_due_purchase:
                        # === DUE BALANCE PURCHASE ===
                        due_limit = float(user.get('due_limit', 0.0) or 0.0)
                        baki_enabled = bool(user.get('baki_enabled', 1))
                        available_due_credit = due_limit - current_due_balance

                        if not baki_enabled:
                            await processing_msg.edit("☒ **Dᴜᴇ Pᴜʀᴄʜᴀsᴇ Dɪsᴀʙʟᴇᴅ Fᴏʀ Yᴏᴜʀ Aᴄᴄᴏᴜɴᴛ!**")
                            return

                        if due_limit <= 0:
                            await processing_msg.edit(
                                f"☒ **Dᴜᴇ Pᴜʀᴄʜᴀsᴇ Nᴏᴛ Aᴠᴀɪʟᴀʙʟᴇ!**\n\n"
                                f"Yᴏᴜ ᴅᴏɴ'ᴛ ʜᴀᴠᴇ ᴀ ᴅᴜᴇ ʟɪᴍɪᴛ sᴇᴛ."
                            )
                            return

                        if available_due_credit < total_price:
                            await processing_msg.edit(
                                f"☒ **Iɴsᴜғғɪᴄɪᴇɴᴛ Dᴜᴇ Cʀᴇᴅɪᴛ!**\n\n"
                                f"❏ Dᴜᴇ Lɪᴍɪᴛ: **{due_limit:.2f}** BDT\n"
                                f"❏ Cᴜʀʀᴇɴᴛ Dᴜᴇ: **{current_due_balance:.2f}** BDT\n"
                                f"❏ Aᴠᴀɪʟᴀʙʟᴇ Cʀᴇᴅɪᴛ: **{available_due_credit:.2f}** BDT\n"
                                f"❏ Rᴇǫᴜɪʀᴇᴅ: **{total_price:.2f}** BDT\n"
                                f"❏ Sʜᴏʀᴛ: **{total_price - available_due_credit:.2f}** BDT"
                            )
                            return

                        due_res = adjust_user_due(
                            user_id, "add", total_price,
                            operator=f"tg:{user_id}", reason=f"Shell order {order_id}",
                        )
                        if not due_res.get("ok"):
                            await processing_msg.edit("☒ Fᴀɪʟᴇᴅ ᴛᴏ ᴜᴘᴅᴀᴛᴇ ᴅᴜᴇ ʙᴀʟᴀɴᴄᴇ!")
                            return
                        new_due_balance = float(due_res["new_due"])
                    else:
                        if current_balance < total_price:
                            await processing_msg.edit(
                                f"☒ **Iɴsᴜғғɪᴄɪᴇɴᴛ Bᴀʟᴀɴᴄᴇ!**\n\n"
                                f"❏ Yᴏᴜʀ Bᴀʟᴀɴᴄᴇ: **{current_balance:.2f}** BDT\n"
                                f"❏ Rᴇǫᴜɪʀᴇᴅ: **{total_price:.2f}** BDT\n"
                                f"❏ Sʜᴏʀᴛ: **{total_price - current_balance:.2f}** BDT"
                            )
                            return

                        bal_res = adjust_user_balance(
                            user_id, "deduct", total_price,
                            operator=f"tg:{user_id}", reason=f"Shell order {order_id}", order_id=order_id,
                        )
                        if not bal_res.get("ok"):
                            await processing_msg.edit("☒ Fᴀɪʟᴇᴅ ᴛᴏ ᴅᴇᴅᴜᴄᴛ ʙᴀʟᴀɴᴄᴇ!")
                            return
                        new_balance = float(bal_res["new_balance"])

                # ===== STEP 3: Atomically reserve & deliver codes =====
                delivered_items = []
                rollback_needed = False

                for item in order_details:
                    product_name = item['product_name']
                    quantity = item['quantity']
                    product_lock = get_product_lock(product_name)
                    async with product_lock:
                        ok_alloc, codes_to_deliver, _ = reserve_and_deliver_codes(
                            product_name, quantity, order_id, user_id, mark_delivered=False,
                        )
                        if not ok_alloc or len(codes_to_deliver) < quantity:
                            rollback_needed = True
                            break
                        item['codes'] = codes_to_deliver
                        delivered_items.append(item)

                # ===== STEP 4: Rollback or finalize atomically =====
                if rollback_needed:
                    release_reserved_codes(order_id)
                    if not is_admin:
                        if is_due_purchase:
                            adjust_user_due(user_id, "add", -total_price, operator="system", reason=f"Refund shell order {order_id}")
                        else:
                            adjust_user_balance(user_id, "add", total_price, operator="system", reason=f"Refund shell order {order_id}", order_id=order_id)
                    await processing_msg.edit("☒ Fᴀɪʟᴇᴅ ᴛᴏ ᴘʀᴏᴄᴇss ᴏʀᴅᴇʀ! Bᴀʟᴀɴᴄᴇ ʀᴇsᴛᴏʀᴇᴅ.")
                    return

                finalize_reserved_codes(order_id, user_id, final_status="delivered")
                try:
                    pkg_summary = ", ".join(f"{it['product_name']} x{it['quantity']}" for it in delivered_items)
                    add_transaction_sync(
                        user_id=user_id,
                        tx_type="shell_due" if is_due_purchase else "shell_order",
                        amount=total_price,
                        description=pkg_summary,
                        order_id=order_id,
                        player_name=user.get("name", "") if user else "",
                        package_name=pkg_summary,
                        status="success",
                        previous_balance=current_balance if not is_admin and not is_due_purchase else 0.0,
                        remaining_balance=new_balance if not is_admin and not is_due_purchase else 0.0,
                        operator=f"tg:{user_id}",
                    )
                except Exception:
                    pass
                
                # ===== STEP 5: Format and send response =====
                # Get bot's display name
                me = await client.get_me()
                bot_name = me.first_name or "Bot"
                
                # Build codes section
                codes_section = ""
                
                for item in delivered_items:
                    codes_text = "\n".join([f"`{code}`" for code in item['codes']])
                    codes_section += f"\n**{item['product_name']}** ({item['quantity']} pcs):\n{codes_text}\n"
                
                # Build price breakdown section (SUPER CLEAR FOR DUMMIES)
                price_breakdown = ""
                
                if not is_admin:
                    # Show each item calculation step by step
                    for item in delivered_items:
                        price_breakdown += f"❏ {item['product_name']}: **{item['price_per_unit']:.2f}** BDT × **{item['quantity']}** pcs = **{item['item_total']:.2f}** BDT\n"
                    
                    # Add visual separator
                    price_breakdown += f"➣{'─' * 34}\n"
                    
                    # Show total with clear emphasis
                    price_breakdown += f"❏ **TOTAL PRICE = {total_price:.2f} BDT**\n"
                else:
                    # Admin summary
                    for item in delivered_items:
                        price_breakdown += f"❏ {item['product_name']}: **{item['quantity']}** pcs\n"
                
                # Build response based on purchase type
                if is_admin:
                    response = f"""**☑ Oʀᴅᴇʀ Dᴇʟɪᴠᴇʀᴇᴅ - GARENA SHELL**

🔑 **Sʜᴇʟʟ Cᴏᴅᴇs:**
{codes_section}
❏ **Oʀᴅᴇʀ Sᴜᴍᴍᴀʀʏ:**
{price_breakdown}
❏ **Tᴏᴛᴀʟ Iᴛᴇᴍs**: {total_items} pcs ☑

🛒 **Pʀᴏᴄᴇssᴇᴅ Bʏ:** {bot_name}

🔧 **Aᴅᴍɪɴ ᴏʀᴅᴇʀ - Nᴏ ʙᴀʟᴀɴᴄᴇ ᴅᴇᴅᴜᴄᴛᴇᴅ**
"""
                elif is_due_purchase:
                    response = f"""**☑ Oʀᴅᴇʀ Dᴇʟɪᴠᴇʀᴇᴅ - GARENA SHELL (Due)**

🔑 **Sʜᴇʟʟ Cᴏᴅᴇs:**
{codes_section}
➣ **Pʀɪᴄᴇ Cᴀʟᴄᴜʟᴀᴛɪᴏɴ:**
{price_breakdown}
❏ **Dᴜᴇ Bᴀʟᴀɴᴄᴇ Uᴘᴅᴀᴛᴇ:**
❏ Oʟᴅ Dᴜᴇ: **{current_due_balance:.2f}** BDT
❏ Nᴇᴡ Pᴜʀᴄʜᴀsᴇ: **+{total_price:.2f}** BDT
➣{'─' * 34}
❏ **Nᴇᴡ Tᴏᴛᴀʟ Dᴜᴇ: {new_due_balance:.2f} BDT** 🔴

🛒 **Pʀᴏᴄᴇssᴇᴅ Bʏ:** {bot_name}
"""
                else:
                    response = f"""**☑ Oʀᴅᴇʀ Dᴇʟɪᴠᴇʀᴇᴅ - GARENA SHELL**

🔑 **Sʜᴇʟʟ Cᴏᴅᴇs:**
{codes_section}
➣ **Pʀɪᴄᴇ Cᴀʟᴄᴜʟᴀᴛɪᴏɴ:**
{price_breakdown}
❏ **Bᴀʟᴀɴᴄᴇ Uᴘᴅᴀᴛᴇ:**
❏ Oʟᴅ Bᴀʟᴀɴᴄᴇ: **{current_balance:.2f}** BDT
❏ Pᴀɪᴅ: **-{total_price:.2f}** BDT
➣{'─' * 34}
❏ **Nᴇᴡ Bᴀʟᴀɴᴄᴇ: {new_balance:.2f} BDT** ☑

🛒 **Pʀᴏᴄᴇssᴇᴅ Bʏ:** {bot_name}
"""
                
                # Delete processing message and send final response
                await processing_msg.delete()
                await event.respond(response)
                
            except Exception as e:
                await processing_msg.edit(f"☒ Eʀʀᴏʀ ᴏᴄᴄᴜʀʀᴇᴅ: {str(e)}")
                print(f"☒ Eʀʀᴏʀ ɪɴ Sʜᴇʟʟ ᴘᴜʀᴄʜᴀsᴇ ᴄᴏᴍᴍᴀɴᴅ: {e}")
                import traceback
                traceback.print_exc()
