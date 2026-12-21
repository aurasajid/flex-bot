"""
Combined Purchase Command Module
- Auto Top-up (/tp) - Purchase and deliver game top-ups automatically  
- UC Purchase (/uc) - Buy UC codes directly
Supports both regular balance and due balance purchases
THREAD-SAFE: Prevents duplicate code delivery across both commands
"""

import asyncio
import logging
import os
import random
import time
from datetime import datetime
from typing import Dict, List, Optional, Tuple

import aiohttp
from zoneinfo import ZoneInfo

from config.settings import get_settings
from services.uid_checker import fetch_player_name

logger = logging.getLogger("UCBot.uc")

from firestoredb import (
    get_user,
    get_product,
    get_user_product_price,
    add_balance,
    get_balance,
    add_due,
    get_due,
    get_code_count,
    get_product_codes,
    delete_product_code,
    delete_multiple_codes,
)

# ==================== CONFIGURATION ====================

def get_admin_ids():
    """Get admin IDs from environment variable"""
    admin_ids_str = os.getenv('ADMIN_IDS', '')
    if admin_ids_str:
        try:
            return [int(id.strip()) for id in admin_ids_str.split(',') if id.strip()]
        except ValueError:
            return []
    return []

# Environment variables for shell products
LITE_CODE = os.getenv('LITE_CODE', 'sgshell')
EVO_3DAY_CODE = os.getenv('EVO_3DAY_CODE', 'shell')
EVO_7DAY_CODE = os.getenv('EVO_7DAY_CODE', 'shell')
EVO_30DAY_CODE = os.getenv('EVO_30DAY_CODE', 'sgshell')
LVL6_CODE = os.getenv('LVL6_CODE', 'shell')
LVL10_CODE = os.getenv('LVL10_CODE', 'shell')
LVL15_CODE = os.getenv('LVL15_CODE', 'shell')
LVL20_CODE = os.getenv('LVL20_CODE', 'shell')
LVL25_CODE = os.getenv('LVL25_CODE', 'shell')
LVL30_CODE = os.getenv('LVL30_CODE', 'shell')

# ==================== SHARED LOCKS (CRITICAL FOR THREAD SAFETY) ====================

# User locks prevent concurrent orders from same user
user_locks: Dict[int, asyncio.Lock] = {}

# Product locks prevent race conditions on inventory (SHARED ACROSS BOTH COMMANDS)
product_locks: Dict[str, asyncio.Lock] = {}

def get_user_lock(user_id: int) -> asyncio.Lock:
    """Get or create a lock for a specific user"""
    if user_id not in user_locks:
        user_locks[user_id] = asyncio.Lock()
    return user_locks[user_id]

def get_product_lock(product_name: str) -> asyncio.Lock:
    """Get or create a lock for a specific product (SHARED BETWEEN COMMANDS)"""
    if product_name not in product_locks:
        product_locks[product_name] = asyncio.Lock()
    return product_locks[product_name]

async def cleanup_user_lock(user_id: int, delay: int = 60):
    """Clean up user lock after delay to prevent memory leak"""
    await asyncio.sleep(delay)
    user_locks.pop(user_id, None)

# ==================== ORDER ID GENERATION (FIXED) ====================

def generate_order_id() -> str:
    """Generate unique order ID using timestamp + random suffix"""
    timestamp = int(time.time() * 1000)  # milliseconds
    random_suffix = random.randint(1000, 9999)
    return f"{timestamp}{random_suffix}"

# ==================== UTILITY FUNCTIONS ====================

def format_time_taken(seconds: float) -> str:
    """Format seconds into a readable time string"""
    if seconds < 1:
        return f"{seconds*1000:.0f}ms"
    elif seconds < 60:
        return f"{seconds:.1f}s"
    else:
        minutes = int(seconds // 60)
        secs = seconds % 60
        return f"{minutes}m {secs:.1f}s"

# ==================== PRODUCT MAPPINGS ====================

# TP Command: Shell/SGShell + Voucher-based products
TP_PRODUCT_MAPPING = {
    # Shell/SGShell products
    'lite': {
        'db_name': 'Weeklylite',
        'api_code': 'LITE',
        'code_type': LITE_CODE,
        'display_name': 'Weekly Lite',
        'duration': '7 Days'
    },
    'evo3': {
        'db_name': 'Evo3day',
        'api_code': '3D',
        'code_type': EVO_3DAY_CODE,
        'display_name': 'EVO 3 Day',
        'duration': '3 Days'
    },
    'evo7': {
        'db_name': 'Evo7day',
        'api_code': '7D',
        'code_type': EVO_7DAY_CODE,
        'display_name': 'EVO 7 Day',
        'duration': '7 Days'
    },
    'evo30': {
        'db_name': 'Evo30day',
        'api_code': '30D',
        'code_type': EVO_30DAY_CODE,
        'display_name': 'EVO 30 Day',
        'duration': '30 Days'
    },
    'lvl6': {
        'db_name': 'Levelup6',
        'api_code': '108588',
        'code_type': LVL6_CODE,
        'display_name': 'Level Up 6',
        'duration': 'Permanent'
    },
    'lvl10': {
        'db_name': 'Levelup10',
        'api_code': '108589',
        'code_type': LVL10_CODE,
        'display_name': 'Level Up 10',
        'duration': 'Permanent'
    },
    'lvl15': {
        'db_name': 'Levelup15',
        'api_code': '108590',
        'code_type': LVL15_CODE,
        'display_name': 'Level Up 15',
        'duration': 'Permanent'
    },
    'lvl20': {
        'db_name': 'Levelup20',
        'api_code': '108591',
        'code_type': LVL20_CODE,
        'display_name': 'Level Up 20',
        'duration': 'Permanent'
    },
    'lvl25': {
        'db_name': 'Levelup25',
        'api_code': '108592',
        'code_type': LVL25_CODE,
        'display_name': 'Level Up 25',
        'duration': 'Permanent'
    },
    'lvl30': {
        'db_name': 'Levelup30',
        'api_code': '108593',
        'code_type': LVL30_CODE,
        'display_name': 'Level Up 30',
        'duration': 'Permanent'
    },
    
    # Voucher-based products (Diamond/UC) - Uses same UC inventory as /uc command
    '25': {
        'db_name': '25Diamond',
        'api_code': '20UC',  # SHARED with /uc command
        'code_type': 'voucher',
        'display_name': '25 Diamond',
        'duration': 'Instant'
    },
    '50': {
        'db_name': '50Diamond',
        'api_code': '36UC',  # SHARED with /uc command
        'code_type': 'voucher',
        'display_name': '50 Diamond',
        'duration': 'Instant'
    },
    '115': {
        'db_name': '115Diamond',
        'api_code': '80UC',  # SHARED with /uc command
        'code_type': 'voucher',
        'display_name': '115 Diamond',
        'duration': 'Instant'
    },
    '240': {
        'db_name': '240Diamond',
        'api_code': '160UC',  # SHARED with /uc command
        'code_type': 'voucher',
        'display_name': '240 Diamond',
        'duration': 'Instant'
    },
    '610': {
        'db_name': '610Diamond',
        'api_code': '405UC',  # SHARED with /uc command
        'code_type': 'voucher',
        'display_name': '610 Diamond',
        'duration': 'Instant'
    },
    '1240': {
        'db_name': '1240Diamond',
        'api_code': '810UC',  # SHARED with /uc command
        'code_type': 'voucher',
        'display_name': '1240 Diamond',
        'duration': 'Instant'
    },
    '2530': {
        'db_name': '2530Diamond',
        'api_code': '1625UC',  # SHARED with /uc command
        'code_type': 'voucher',
        'display_name': '2530 Diamond',
        'duration': 'Instant'
    },
    'weekly': {
        'db_name': 'WeeklyDiamond',
        'api_code': '161UC',  # SHARED with /uc command
        'code_type': 'voucher',
        'display_name': 'Weekly Diamond',
        'duration': '7 Days'
    },
    'monthly': {
        'db_name': 'MonthlyDiamond',
        'api_code': '800UC',  # SHARED with /uc command
        'code_type': 'voucher',
        'display_name': 'Monthly Diamond',
        'duration': '30 Days'
    },
}

# UC Command: Direct UC code purchases (SHARES INVENTORY WITH TP VOUCHER PRODUCTS)
UC_PRODUCT_MAPPING = {
    '20': '20UC',
    '36': '36UC',
    '80': '80UC',
    '160': '160UC',
    '161': '161UC',
    '405': '405UC',
    '800': '800UC',
    '810': '810UC',
    '1625': '1625UC',
    '2000': '2000UC',
}

# ==================== API CALL FUNCTIONS ====================

async def call_topup_api_sync(order_id: str, player_id: str, product_info: dict, voucher_code: Optional[str] = None) -> Tuple[bool, dict, str]:
    """
    Call the synchronous top-up API (/topup-sync)
    Returns: (success: bool, response_data: dict, user_name: str)
    """
    topup_url = os.getenv('TOPUP_URL', '')
    if not topup_url:
        return False, {"error": "TOPUP_URL not configured", "should_refund": True}, "Topup is not done"
    
    api_url = f"{topup_url.rstrip('/')}/topup-sync"
    topup_api_key = os.getenv('TOPUP_API_KEY', '')
    topup_receiver_url = os.getenv('TOPUP_RECIEVER_URL', '')
    
    # Build payload based on product type
    if product_info['code_type'] == 'voucher':
        payload = {
            "orderid": order_id,
            "playerid": player_id,
            "code": voucher_code
        }
        print(f"🎫 Voucher API call - Order: {order_id}, Code: {voucher_code}")
    else:
        # Shell/SGShell products
        if product_info['code_type'] == 'sgshell':
            username = os.getenv('SG_USERNAME', '')
            password = os.getenv('SG_PASSWORD', '')
            autocode = os.getenv('SG_AUTOCODE', '')
            code = 'sgshell'
        else:
            username = os.getenv('INDO_USERNAME', '')
            password = os.getenv('INDO_PASSWORD', '')
            autocode = os.getenv('INDO_AUTOCODE', '')
            code = 'shell'
        
        payload = {
            "orderid": order_id,
            "playerid": player_id,
            "code": code,
            "url": topup_receiver_url,
            "pacakge": product_info['api_code'],
            "username": username,
            "password": password,
            "autocode": autocode
        }
        print(f"🔧 Shell API call - Order: {order_id}, Type: {code}, Package: {product_info['api_code']}")
    
    headers = {
        "Authorization": topup_api_key,
        "Content-Type": "application/json"
    }
    
    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(api_url, json=payload, headers=headers, timeout=30) as response:
                if response.status == 200:
                    response_data = await response.json()
                    print(f"✅ API Response - Order: {order_id}, Data: {response_data}")
                    
                    if product_info['code_type'] == 'voucher':
                        batch = response_data.get('batch', [])
                        if batch and len(batch) > 0:
                            first_item = batch[0]
                            is_success = first_item.get('ok', False)
                            detail = first_item.get('detail', '')
                            username_from_response = response_data.get('username', 'Unknown')
                            
                            if is_success:
                                return True, response_data, username_from_response
                            else:
                                should_refund = "Used Uc Code" in detail or "Used uc code" in detail.lower()
                                response_data['should_refund'] = should_refund
                                return False, response_data, "Topup is not done"
                        else:
                            return False, {"error": "Invalid batch response", "should_refund": False}, "Topup is not done"
                    else:
                        status = response_data.get('status', '')
                        if status == 'success':
                            nickname = response_data.get('nickname', 'Unknown Player')
                            return True, response_data, nickname
                        else:
                            response_data['should_refund'] = True
                            return False, response_data, "Topup is not done"
                else:
                    error_text = await response.text()
                    print(f"❌ API Error - Order: {order_id}, Status: {response.status}, Error: {error_text}")
                    is_voucher = product_info['code_type'] == 'voucher'
                    return False, {"error": f"API status {response.status}: {error_text}", "should_refund": not is_voucher}, "Topup is not done"
                    
    except asyncio.TimeoutError:
        print(f"⏱️ API Timeout - Order: {order_id}")
        is_voucher = product_info['code_type'] == 'voucher'
        return False, {"error": "API timeout", "should_refund": not is_voucher}, "Topup is not done"
    except Exception as e:
        print(f"❌ API Exception - Order: {order_id}, Error: {str(e)}")
        is_voucher = product_info['code_type'] == 'voucher'
        return False, {"error": str(e), "should_refund": not is_voucher}, "Topup is not done"

# ==================== SHARED HELPER FUNCTIONS ====================

async def handle_balance_deduction(user_id: int, user: dict, total_price: float, is_due_purchase: bool, is_admin: bool, processing_msg) -> Tuple[bool, float, float]:
    """
    Handle balance or due deduction
    Returns: (success, old_balance/due, new_balance/due)
    """
    if is_admin:
        return True, 0.0, 0.0
    
    if is_due_purchase:
        due_limit = user.get('due_limit', 0.0)
        current_due_balance = get_due(user_id)
        if current_due_balance is None:
            current_due_balance = user.get('due_balance', 0.0)
        
        available_due_credit = due_limit - current_due_balance
        
        if due_limit <= 0:
            await processing_msg.edit(
                f"✗ **Dᴜᴇ Pᴜʀᴄʜᴀsᴇ Nᴏᴛ Aᴠᴀɪʟᴀʙʟᴇ!**\n\n"
                f"Yᴏᴜ Dᴏɴ'ᴛ Hᴀᴠᴇ A Dᴜᴇ Lɪᴍɪᴛ Sᴇᴛ.\n"
                f"Pʟᴇᴀsᴇ Cᴏɴᴛᴀᴄᴛ Aᴅᴍɪɴ."
            )
            return False, 0.0, 0.0
        
        if available_due_credit < total_price:
            await processing_msg.edit(
                f"✗ **Iɴsᴜғғɪᴄɪᴇɴᴛ Dᴜᴇ Cʀᴇᴅɪᴛ!**\n\n"
                f"▢ Dᴜᴇ Lɪᴍɪᴛ: **{due_limit:.2f}** BDT\n"
                f"▢ Cᴜʀʀᴇɴᴛ Dᴜᴇ: **{current_due_balance:.2f}** BDT\n"
                f"▢ Aᴠᴀɪʟᴀʙʟᴇ: **{available_due_credit:.2f}** BDT\n"
                f"▢ Rᴇǫᴜɪʀᴇᴅ: **{total_price:.2f}** BDT\n"
                f"▢ Sʜᴏʀᴛ: **{total_price - available_due_credit:.2f}** BDT"
            )
            return False, 0.0, 0.0
        
        due_success = add_due(user_id, total_price)
        if not due_success:
            await processing_msg.edit("✗ Fᴀɪʟᴇᴅ Tᴏ Uᴘᴅᴀᴛᴇ Dᴜᴇ Bᴀʟᴀɴᴄᴇ!")
            return False, 0.0, 0.0
        
        new_due_balance = current_due_balance + total_price
        print(f"💳 Due added - User: {user_id}, Amount: {total_price:.2f}, New: {new_due_balance:.2f}")
        return True, current_due_balance, new_due_balance
    
    else:
        current_balance = get_balance(user_id)
        if current_balance is None:
            current_balance = user.get('balance', 0.0)
        
        if current_balance < total_price:
            await processing_msg.edit(
                f"✗ **Iɴsᴜғғɪᴄɪᴇɴᴛ Bᴀʟᴀɴᴄᴇ!**\n\n"
                f"▢ Yᴏᴜʀ Bᴀʟᴀɴᴄᴇ: **{current_balance:.2f}** BDT\n"
                f"▢ Rᴇǫᴜɪʀᴇᴅ: **{total_price:.2f}** BDT\n"
                f"▢ Sʜᴏʀᴛ: **{total_price - current_balance:.2f}** BDT"
            )
            return False, 0.0, 0.0
        
        deduct_success = add_balance(user_id, -total_price)
        if not deduct_success:
            await processing_msg.edit("✗ Fᴀɪʟᴇᴅ Tᴏ Dᴇᴅᴜᴄᴛ Bᴀʟᴀɴᴄᴇ!")
            return False, 0.0, 0.0
        
        new_balance = current_balance - total_price
        print(f"💰 Balance deducted - User: {user_id}, Amount: {total_price:.2f}, New: {new_balance:.2f}")
        return True, current_balance, new_balance

def refund_balance(user_id: int, amount: float, is_due_purchase: bool, is_admin: bool) -> bool:
    """Refund balance or due"""
    if is_admin or amount <= 0:
        return True
    
    if is_due_purchase:
        success = add_due(user_id, -amount)
        if success:
            print(f"💳 Due refunded - User: {user_id}, Amount: {amount:.2f}")
        else:
            print(f"⚠️ CRITICAL: Due refund FAILED - User: {user_id}, Amount: {amount:.2f}")
        return success
    else:
        success = add_balance(user_id, amount)
        if success:
            print(f"💰 Balance refunded - User: {user_id}, Amount: {amount:.2f}")
        else:
            print(f"⚠️ CRITICAL: Balance refund FAILED - User: {user_id}, Amount: {amount:.2f}")
        return success

async def get_voucher_code_atomic(product_name: str, quantity: int = 1) -> Tuple[bool, List[str], str]:
    """
    🔒 CRITICAL: Atomically get and delete voucher codes
    Uses product-level lock to prevent race conditions between /tp and /uc commands
    Returns: (success, codes_list, error_message)
    """
    product_lock = get_product_lock(product_name)
    
    async with product_lock:
        # Check stock
        stock_count = get_code_count(product_name)
        if stock_count is None or stock_count < quantity:
            return False, [], f"Insufficient stock (need {quantity}, have {stock_count or 0})"
        
        # Get codes
        all_codes = get_product_codes(product_name)
        if not all_codes or len(all_codes) < quantity:
            return False, [], "Failed to retrieve codes"
        
        # Select codes
        selected_codes = all_codes[:quantity]
        
        # Delete codes atomically
        if quantity == 1:
            delete_success = delete_product_code(product_name, selected_codes[0])
        else:
            delete_success = delete_multiple_codes(product_name, selected_codes)
        
        if not delete_success:
            return False, [], "Database error - failed to reserve codes"
        
        print(f"📦 Codes reserved - Product: {product_name}, Qty: {quantity}")
        return True, selected_codes, ""

# ==================== COMMAND HANDLERS ====================

def register(client, prefix):
    """Register both tp and uc commands"""
    
    from telethon import events
    
    # ==================== TP COMMAND ====================
    
    @client.on(events.NewMessage(pattern=rf'^{prefix}tp(baki)?\s+(\S+)\s+(\S+)$'))
    async def topup_handler(event):
        """Auto top-up command"""
        
        ADMIN_IDS = get_admin_ids()
        match = event.pattern_match
        is_due_purchase = match.group(1) is not None
        product_cmd = match.group(2).lower()
        player_id = match.group(3)
        
        if not player_id.isdigit() or len(player_id) < 5:
            await event.respond("✗ Iɴᴠᴀʟɪᴅ Pʟᴀʏᴇʀ ID!")
            return
        
        if product_cmd not in TP_PRODUCT_MAPPING:
            available = ', '.join(sorted(TP_PRODUCT_MAPPING.keys()))
            await event.respond(f"✗ Iɴᴠᴀʟɪᴅ Pʀᴏᴅᴜᴄᴛ!\n\n**Aᴠᴀɪʟᴀʙʟᴇ:** {available}")
            return
        
        product_info = TP_PRODUCT_MAPPING[product_cmd]
        db_product_name = product_info['db_name']
        is_voucher_product = product_info['code_type'] == 'voucher'
        voucher_code_product_name = product_info['api_code'] if is_voucher_product else None
        
        user_id = event.sender_id
        chat_id = str(event.chat_id)
        is_admin = user_id in ADMIN_IDS
        
        if is_admin and is_due_purchase:
            await event.respond("✗ Aᴅᴍɪɴs Cᴀɴɴᴏᴛ Usᴇ Dᴜᴇ Pᴜʀᴄʜᴀsᴇ!")
            return
        
        processing_msg = await event.respond("▢ 𝑷𝒓𝒐𝒄𝒆𝒔𝒔𝒊𝒏𝒈 𝒀𝒐𝒖𝒓 𝑶𝒓𝒅𝒆𝒓.....")
        
        user_lock = get_user_lock(user_id)
        if user_lock.locked():
            await processing_msg.edit("▣ Yᴏᴜ Aʟʀᴇᴀᴅʏ Hᴀᴠᴇ Aɴ Oʀᴅᴇʀ Bᴇɪɴɢ Pʀᴏᴄᴇssᴇᴅ!")
            return
        
        async with user_lock:
            start_time = time.time()
            price = 0.0
            balance_deducted = False
            order_id = None
            player_name = "Unknown"
            selected_voucher_codes = []
            old_balance = 0.0
            new_balance = 0.0
            
            try:
                asyncio.create_task(cleanup_user_lock(user_id, 60))
                
                user = get_user(user_id)
                if not is_admin and not user:
                    await processing_msg.edit("✗ Yᴏᴜ Aʀᴇ Nᴏᴛ Rᴇɢɪsᴛᴇʀᴇᴅ!")
                    return
                
                if not is_admin:
                    user_group_id = user.get('group_id', '')
                    if user_group_id != chat_id:
                        await processing_msg.edit("✗ 𝙿𝚕𝚎𝚊𝚜𝚎 𝚐𝚘 𝚝𝚘 𝚝𝚑𝚎 𝚐𝚛𝚘𝚞𝚙 𝚢𝚘𝚞 𝚊𝚛𝚎 𝚊𝚞𝚝𝚑𝚘𝚛𝚒𝚣𝚎𝚍 𝚒𝚗!")
                        return
                
                product = get_product(db_product_name)
                if not product:
                    await processing_msg.edit(f"✗ Pʀᴏᴅᴜᴄᴛ '{db_product_name}' Nᴏᴛ Fᴏᴜɴᴅ!")
                    return
                
                if is_voucher_product:
                    stock_count = get_code_count(voucher_code_product_name)
                    if stock_count is None or stock_count <= 0:
                        await processing_msg.edit(
                            f"✗ **Sᴛᴏᴄᴋ Oᴜᴛ!**\n\n"
                            f"▢ Pʀᴏᴅᴜᴄᴛ: **{product_info['display_name']}**\n"
                            f"▢ Sᴛᴏᴄᴋ: **0**"
                        )
                        return
                
                if not is_admin:
                    custom_price = get_user_product_price(user_id, db_product_name)
                    price = custom_price if custom_price is not None else product.get('price', 0.0)
                    
                    success, old_balance, new_balance = await handle_balance_deduction(
                        user_id, user, price, is_due_purchase, is_admin, processing_msg
                    )
                    if not success:
                        return
                    balance_deducted = True
                
                if is_voucher_product:
                    code_success, selected_voucher_codes, error_msg = await get_voucher_code_atomic(
                        voucher_code_product_name, quantity=1
                    )
                    
                    if not code_success:
                        refund_balance(user_id, price, is_due_purchase, is_admin)
                        await processing_msg.edit(
                            f"✗ **Cᴏᴅᴇ Rᴇsᴇʀᴠᴀᴛɪᴏɴ Fᴀɪʟᴇᴅ!**\n\n"
                            f"{error_msg}\n\n"
                            f"✓ Yᴏᴜʀ Bᴀʟᴀɴᴄᴇ Hᴀs Bᴇᴇɴ Rᴇғᴜɴᴅᴇᴅ."
                        )
                        return
                
                order_id = generate_order_id()
                selected_voucher_code = selected_voucher_codes[0] if selected_voucher_codes else None
                
                api_success, api_response, player_name = await call_topup_api_sync(
                    order_id, player_id, product_info, selected_voucher_code
                )
                if player_name in ("Unknown", "Unknown Player", "Topup is not done", ""):
                    looked_up = await fetch_player_name(player_id)
                    if looked_up:
                        player_name = looked_up
                credit = get_settings().developer_credit
                
                time_taken = format_time_taken(time.time() - start_time)
                
                if api_success:
                    # SUCCESS
                    if is_admin:
                        uc_code_display = f"{selected_voucher_code}\n" if selected_voucher_code else ""
                        response = f"""```
❍ {product_info['display_name']} 💎 TOPUP DONE ✓
┌──────────────────────────┐
│ Order ID : #{order_id}
│ User     : {player_name}
│ UID      : {player_id}
└──────────────────────────┘
{uc_code_display}┌──────────────────────────┐
│ Status      : Admin Order ✓
│ Price       : 0.00 BDT
│ Duration    : {time_taken}
└── ⚡ Powered by {credit} ──┘
```✓ আপনার টপআপ সম্পন্ন হয়েছে⋆˚꩜｡"""
                    
                    elif is_due_purchase:
                        uc_code_display = f"{selected_voucher_code}\n" if selected_voucher_code else ""
                        response = f"""```
❍ {product_info['display_name']} 💎 TOPUP DONE ✓
┌──────────────────────────┐
│ Order ID : #{order_id}
│ User     : {player_name}
│ UID      : {player_id}
└──────────────────────────┘
{uc_code_display}┌──────────────────────────┐
│ Status      : Due Purchase
│ Price       : {price:.2f} BDT
│ Due Balance : {old_balance:.2f} + {price:.2f}
│ New Due     : {new_balance:.2f} BDT
│ Duration    : {time_taken}
└── ⚡ Powered by {credit} ──┘
``` ✓ আপনার টপ আপ সম্পন্ন হয়েছে⋆˚꩜｡"""
                    
                    else:
                        uc_code_display = f"{selected_voucher_code}\n" if selected_voucher_code else ""
                        status_text = "Used Given UC" if is_voucher_product else "Paid ✓"
                        response = f"""```
❍ {product_info['display_name']} 💎 TOPUP DONE ✓
┌──────────────────────────┐
│ Order ID : #{order_id}
│ User     : {player_name}
│ UID      : {player_id}
└──────────────────────────┘
{uc_code_display}┌──────────────────────────┐
│ Status      : {status_text}
│ Price       : {price:.2f} BDT
│ Balance     : {old_balance:.2f} - {price:.2f}
│ New Balance : {new_balance:.2f} BDT
│ Duration    : {time_taken}
└── ⚡ Powered by {credit} ──┘
```✓ আপনার টপ আপ সম্পন্ন হয়েছে⋆˚꩜｡"""
                    
                    await processing_msg.delete()
                    await event.respond(response)
                    print(f"✅ TP SUCCESS - Order: {order_id}, User: {user_id}, Product: {db_product_name}")
                
                else:
                    # FAILED
                    should_refund = api_response.get('should_refund', False)
                    
                    if should_refund:
                        refund_balance(user_id, price, is_due_purchase, is_admin)
                        refund_msg = "✓ Yᴏᴜʀ Bᴀʟᴀɴᴄᴇ Hᴀs Bᴇᴇɴ Rᴇғᴜɴᴅᴇᴅ"
                    else:
                        refund_msg = "✗ Bᴀʟᴀɴᴄᴇ NOT Rᴇғᴜɴᴅᴇᴅ As Pᴇʀ Pᴏʟɪᴄʏ"
                    
                    if is_voucher_product:
                        batch = api_response.get('batch', [])
                        failure_reason = batch[0].get('detail', 'Unknown error') if batch else api_response.get('error', 'Unknown error')
                    else:
                        failure_reason = api_response.get('error', 'Unknown error')
                    
                    uc_code_display = f"{selected_voucher_code}\n" if selected_voucher_code else ""
                    response = f"""```
{product_info['display_name']} 💎 TOPUP FAILED ✗
┌──────────────────────────┐
│ Order ID : #{order_id}
│ UID      : {player_id}
└──────────────────────────┘
{uc_code_display}┌──────────────────────────┐
│ Status   : Failed ✗
│ Duration : {time_taken}
└── ⚡ Powered by {credit} ──┘
```✗ দু:খিত কোনো একটি সমস্যা হয়েছে **(˙◠˙)**

**Rᴇᴀsᴏɴ:** {failure_reason}
**Rᴇғᴜɴᴅ:** {refund_msg}"""
                    
                    await processing_msg.delete()
                    await event.respond(response)
                    print(f"❌ TP FAILED - Order: {order_id}, Reason: {failure_reason}")
                    
            except Exception as e:
                refund_balance(user_id, price, is_due_purchase, is_admin)
                error_msg = f"✗ Eʀʀᴏʀ: {str(e)}"
                if balance_deducted:
                    error_msg += "\n\n▢ Yᴏᴜʀ Bᴀʟᴀɴᴄᴇ Hᴀs Bᴇᴇɴ Rᴇғᴜɴᴅᴇᴅ."
                await processing_msg.edit(error_msg)
                print(f"❌ TP Exception - User: {user_id}, Error: {e}")
                import traceback
                traceback.print_exc()
    
# ==================== UC COMMAND ====================
    
    @client.on(events.NewMessage(pattern=rf'^{prefix}uc(baki)?\s+(.+)$'))
    async def uc_handler(event):
        """UC purchase command - supports multiple products"""
        
        ADMIN_IDS = get_admin_ids()
        match = event.pattern_match
        is_due_purchase = match.group(1) is not None
        args_text = match.group(2).strip()
        
        # Parse the command arguments
        args = args_text.split()
        
        # Build order list: [(product_cmd, quantity), ...]
        order_items = []
        i = 0
        while i < len(args):
            product_cmd = args[i].lower()
            
            # Check if product exists
            if product_cmd not in UC_PRODUCT_MAPPING:
                available = ', '.join(sorted(UC_PRODUCT_MAPPING.keys()))
                await event.respond(f"✗ Iɴᴠᴀʟɪᴅ Pʀᴏᴅᴜᴄᴛ '{product_cmd}'!\n\n**Aᴠᴀɪʟᴀʙʟᴇ:** {available}")
                return
            
            # Check for quantity (next argument if it's a number)
            quantity = 1
            if i + 1 < len(args):
                try:
                    potential_qty = int(args[i + 1])
                    if potential_qty > 0:
                        quantity = potential_qty
                        i += 1  # Skip the quantity argument
                except ValueError:
                    pass  # Not a number, treat as next product
            
            order_items.append((product_cmd, quantity))
            i += 1
        
        if not order_items:
            await event.respond("✗ Nᴏ Vᴀʟɪᴅ Pʀᴏᴅᴜᴄᴛs Sᴘᴇᴄɪғɪᴇᴅ!")
            return
        
        # Validate quantities
        for product_cmd, qty in order_items:
            if qty > 50:
                await event.respond(f"✗ Mᴀxɪᴍᴜᴍ Qᴜᴀɴᴛɪᴛʏ Pᴇʀ Pʀᴏᴅᴜᴄᴛ Is 50!\n▢ {product_cmd}: {qty} (ᴛᴏᴏ ᴍᴀɴʏ)")
                return
        
        user_id = event.sender_id
        chat_id = str(event.chat_id)
        is_admin = user_id in ADMIN_IDS
        
        if is_admin and is_due_purchase:
            await event.respond("✗ Aᴅᴍɪɴs Cᴀɴɴᴏᴛ Usᴇ Dᴜᴇ Pᴜʀᴄʜᴀsᴇ!")
            return
        
        processing_msg = await event.respond("▢ 𝙿𝚛𝚘𝚌𝚎𝚜𝚜𝚒𝚗𝚐 𝚢𝚘𝚞𝚛 𝚄𝙲 𝚘𝚛𝚍𝚎𝚛...")
        
        user_lock = get_user_lock(user_id)
        if user_lock.locked():
            await processing_msg.edit("▣ Yᴏᴜ Aʟʀᴇᴀᴅʏ Hᴀᴠᴇ Aɴ Oʀᴅᴇʀ Bᴇɪɴɢ Pʀᴏᴄᴇssᴇᴅ!")
            return
        
        async with user_lock:
            total_price = 0.0
            balance_deducted = False
            old_balance = 0.0
            new_balance = 0.0
            reserved_codes = {}  # {product_name: [codes]}
            
            try:
                asyncio.create_task(cleanup_user_lock(user_id, 60))
                
                user = get_user(user_id)
                if not is_admin and not user:
                    await processing_msg.edit("✗ Yᴏᴜ Aʀᴇ Nᴏᴛ Rᴇɢɪsᴛᴇʀᴇᴅ!")
                    return
                
                if not is_admin:
                    user_group_id = user.get('group_id', '')
                    if user_group_id != chat_id:
                        await processing_msg.edit("✗ 𝙿𝚕𝚎𝚊𝚜𝚎 𝚐𝚘 𝚝𝚘 𝚢𝚘𝚞𝚛 𝚊𝚞𝚝𝚑𝚘𝚛𝚒𝚣𝚎𝚍 𝚐𝚛𝚘𝚞𝚙!")
                        return
                
                # Step 1: Validate all products and calculate total price
                order_details = []  # [(product_name, product_cmd, quantity, price_per_unit, subtotal)]
                
                for product_cmd, quantity in order_items:
                    product_name = UC_PRODUCT_MAPPING[product_cmd]
                    
                    # Check product exists
                    product = get_product(product_name)
                    if not product:
                        await processing_msg.edit(f"✗ Pʀᴏᴅᴜᴄᴛ '{product_name}' Nᴏᴛ Fᴏᴜɴᴅ!")
                        return
                    
                    # Check stock
                    code_count = get_code_count(product_name)
                    if code_count == 0:
                        await processing_msg.edit(f"✗ **Oᴜᴛ Oғ Sᴛᴏᴄᴋ!**\n\n▢ {product_name} Uɴᴀᴠᴀɪʟᴀʙʟᴇ.")
                        return
                    
                    if code_count < quantity:
                        await processing_msg.edit(
                            f"✗ **Iɴsᴜғғɪᴄɪᴇɴᴛ Sᴛᴏᴄᴋ!**\n\n"
                            f"▢ Pʀᴏᴅᴜᴄᴛ: {product_name}\n"
                            f"▢ Rᴇǫᴜᴇsᴛᴇᴅ: **{quantity}**\n"
                            f"▢ Aᴠᴀɪʟᴀʙʟᴇ: **{code_count}**"
                        )
                        return
                    
                    # Calculate price
                    if not is_admin:
                        custom_price = get_user_product_price(user_id, product_name)
                        price_per_unit = custom_price if custom_price is not None else product.get('price', 0.0)
                        subtotal = price_per_unit * quantity
                        total_price += subtotal
                    else:
                        price_per_unit = 0.0
                        subtotal = 0.0
                    
                    order_details.append((product_name, product_cmd, quantity, price_per_unit, subtotal))
                
                # Step 2: Deduct balance
                if not is_admin:
                    success, old_balance, new_balance = await handle_balance_deduction(
                        user_id, user, total_price, is_due_purchase, is_admin, processing_msg
                    )
                    if not success:
                        return
                    balance_deducted = True
                
                # Step 3: Reserve all codes atomically
                for product_name, product_cmd, quantity, _, _ in order_details:
                    code_success, codes_to_deliver, error_msg = await get_voucher_code_atomic(
                        product_name, quantity=quantity
                    )
                    
                    if not code_success:
                        # Log reserved codes for manual recovery
                        if reserved_codes:
                            print(f"⚠️ CRITICAL: Order failed mid-process - User: {user_id}")
                            print(f"Reserved codes that need manual recovery: {reserved_codes}")
                        
                        refund_balance(user_id, total_price, is_due_purchase, is_admin)
                        await processing_msg.edit(
                            f"✗ **Oʀᴅᴇʀ Fᴀɪʟᴇᴅ!**\n\n"
                            f"Pʀᴏᴅᴜᴄᴛ: {product_name}\n"
                            f"{error_msg}\n\n"
                            f"✓ Yᴏᴜʀ Bᴀʟᴀɴᴄᴇ Hᴀs Bᴇᴇɴ Rᴇғᴜɴᴅᴇᴅ."
                        )
                        return
                    
                    reserved_codes[product_name] = codes_to_deliver
                
                # Step 4: Build price calculation breakdown
                calculation_lines = []
                if not is_admin:
                    for product_name, product_cmd, quantity, price_per_unit, subtotal in order_details:
                        calculation_lines.append(f"▢ {product_cmd}UC × {quantity} = {price_per_unit:.2f} × {quantity} = {subtotal:.2f} BDT")
                    calculation_text = "\n".join(calculation_lines)
                    calculation_section = f"**❏ Pʀɪᴄᴇ Cᴀʟᴄᴜʟᴀᴛɪᴏɴ:**\n{calculation_text}\n{'━' * 22}\n**➣Tᴏᴛᴀʟ: {total_price:.2f} BDT**\n\n"
                else:
                    calculation_section = ""
                
                # Step 5: Format and deliver codes
                codes_sections = []
                for product_name, product_cmd, quantity, price_per_unit, subtotal in order_details:
                    codes = reserved_codes[product_name]
                    codes_text = "\n".join([f"`{code}`" for code in codes])
                    section = f"{codes_text}\n**{product_cmd}🆄︎🅲︎** x{quantity}:"
                    codes_sections.append(section)
                
                all_codes_text = "\n\n".join(codes_sections)
                
                # Step 6: Build response
                if is_admin:
                    response = f"""**✓ 𝗔𝗗𝗠𝗜𝗡 𝗢𝗥𝗗𝗘𝗥 𝗗𝗘𝗟𝗜𝗩𝗘𝗥𝗘𝗗**

{all_codes_text}

🔧 **Aᴅᴍɪɴ Oʀᴅᴇʀ - Nᴏ Cʜᴀʀɢᴇ**
"""
                elif is_due_purchase:
                    response = f"""**✓ 𝗗𝗨𝗘 𝗢𝗥𝗗𝗘𝗥 𝗗𝗘𝗟𝗜𝗩𝗘𝗥𝗘𝗗**

{all_codes_text}

{calculation_section}➜ Fᴜʟʟ Bᴀᴋɪ : {total_price:.2f} 𝐁DT
➜ Tᴏᴛᴀʟ Dᴜᴇ : {old_balance:.2f} + {total_price:.2f} = **{new_balance:.2f} 𝐁DT**
"""
                else:
                    response = f"""**✓ 𝗢𝗥𝗗𝗘𝗥 𝗗𝗘𝗟𝗜𝗩𝗘𝗥𝗘𝗗**

{all_codes_text}

{calculation_section}▢ Bᴀʟᴀɴᴄᴇ : {old_balance:.2f} - {total_price:.2f} = **{new_balance:.2f} BDT**
"""
                
                await processing_msg.delete()
                await event.respond(response)
                print(f"✅ UC SUCCESS - User: {user_id}, Items: {len(order_items)}, Total: {total_price:.2f}")
                
            except Exception as e:
                # Log reserved codes for manual recovery
                if reserved_codes:
                    print(f"⚠️ CRITICAL: Exception during order - User: {user_id}")
                    print(f"Reserved codes that need manual recovery: {reserved_codes}")
                
                refund_balance(user_id, total_price, is_due_purchase, is_admin)
                error_msg = f"✗ Eʀʀᴏʀ: {str(e)}"
                if balance_deducted:
                    error_msg += "\n\n✓ Yᴏᴜʀ Bᴀʟᴀɴᴄᴇ Hᴀs Bᴇᴇɴ Rᴇғᴜɴᴅᴇᴅ."
                await processing_msg.edit(error_msg)
                print(f"❌ UC Exception - User: {user_id}, Error: {e}")
                import traceback
                traceback.print_exc()
