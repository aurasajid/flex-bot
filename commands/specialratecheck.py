"""
Special Rate command - Display personalized prices with custom rates
"""
import os
from firestoredb import get_all_products, get_all_user_product_prices, user_exists, get_user

# Cache storage (never auto-expires)
_default_price_cache = {}

def register(client, prefix):
    """Register specialrate command"""
    
    from telethon import events
    
    def get_admin_ids():
        """Get list of admin IDs from environment"""
        admin_ids_str = os.getenv('ADMIN_IDS', '')
        if not admin_ids_str:
            return None
        
        try:
            return [int(id.strip()) for id in admin_ids_str.split(',') if id.strip()]
        except ValueError:
            return None
    
    def is_admin(user_id):
        """Check if user is admin"""
        admin_ids = get_admin_ids()
        if admin_ids is None:
            return False
        return user_id in admin_ids
    
    def build_price_list(user_id, user_name=None):
        """Build price list for a specific user"""
        global _default_price_cache
        
        # Load default prices cache (only once or after refresh)
        if not _default_price_cache:
            all_products = get_all_products()
            _default_price_cache = {p['product_name']: p['price'] for p in all_products if 'product_name' in p and 'price' in p}
        
        # Get user's custom prices
        custom_prices = get_all_user_product_prices(user_id)
        
        # Check if user has any custom prices
        has_custom_rates = len(custom_prices) > 0
        
        # Product mapping: Display Name -> Database Name
        product_mapping = {
            # Unipin Voucher
            '20UC': '20UC',
            '36UC': '36UC',
            '80UC': '80UC',
            '160UC': '160UC',
            '161UC': '161UC',
            '405UC': '405UC',
            '800UC': '800UC',
            '810UC': '810UC',
            '1625UC': '1625UC',
            '2000UC': '2000UC',
            
            # Special Items
            'Weekly Lite': 'Weeklylite',
            'Level Up-6': 'Levelup6',
            'Level Up-10': 'Levelup10',
            'Level Up-15': 'Levelup15',
            'Level Up-20': 'Levelup20',
            'Level Up-25': 'Levelup25',
            'Level Up-30': 'Levelup30',
            
            # Evo Access
            'Evo 3 Day': 'Evo3day',
            'Evo 7 Day': 'Evo7day',
            'Evo 30 Day': 'Evo30day',
            
            # Singapore Shell
            '50 Sg Shell': '50Sgshell',
            '100 Sg Shell': '100Sgshell',
            '250 Sg Shell': '250Sgshell',
            '320 Sg Shell': '320Sgshell',
            '1000 Sg Shell': '1000Sgshell',
            
            # Indonesia Shell
            '33 Indo Shell': '33Indonesiashell',
            '66 Indo Shell': '66Indonesiashell',
            '165 Indo Shell': '165Indonesiashell',
            '330 Indo Shell': '330Indonesiashell',
            
            # Malaysia Shell
            '65 My Shell': '65Myshell',
            '130 My Shell': '130Myshell',
            '260 My Shell': '260Myshell',
            '390 My Shell': '390Myshell',
            '650 My Shell': '650Myshell',
            '1300 My Shell': '1300Myshell',
            '2600 My Shell': '2600Myshell',
        }
        
        # Build prices dictionary (custom price overrides default)
        prices = {}
        for display_name, db_name in product_mapping.items():
            # Priority: Custom price > Default price > N/A
            if db_name in custom_prices:
                prices[display_name] = custom_prices[db_name]
            elif db_name in _default_price_cache:
                prices[display_name] = _default_price_cache[db_name]
            else:
                prices[display_name] = 'N/A'
        
        # Helper function to format price with special rate indicator
        def fmt(display_name):
            db_name = product_mapping[display_name]
            price = prices[display_name]
            
            # Add ⭐ indicator if this is a custom price
            if db_name in custom_prices and isinstance(price, (int, float)):
                return f"{price:.0f}⭐"
            elif isinstance(price, (int, float)):
                return f"{price:.0f}"
            else:
                return price
        
        # Build header with custom rate info
        header = "💳 ᑌᑎᎥᑭᎥᑎ ᐯOᑌᑕᕼᗴᖇ - 𝙋𝙧𝙞𝙘𝙚 𝙇𝙞𝙨𝙩\n"
        if user_name:
            header += f"▪ **Usᴇʀ:** {user_name} (`{user_id}`)\n"
        if has_custom_rates:
            header += f"⭐ **Sᴘᴇᴄɪᴀʟ Rᴀᴛᴇs Aᴄᴛɪᴠᴇ** ({len(custom_prices)} ᴘʀᴏᴅᴜᴄᴛs)\n"
        header += "━━━━━━━━━━━━━━"
        
        # Build response message
        response = f"""{header}
☞ 20   🆄🅲  ➪  {fmt('20UC')} 𝐁𝐃𝐓
☞ 36   🆄🅲  ➪  {fmt('36UC')} 𝐁𝐃𝐓
☞ 80   🆄🅲  ➪  {fmt('80UC')} 𝐁𝐃𝐓
☞ 160  🆄🅲  ➪  {fmt('160UC')} 𝐁𝐃𝐓
☞ 161  🆄🅲  ➪  {fmt('161UC')} 𝐁𝐃𝐓
☞ 405  🆄🅲  ➪  {fmt('405UC')} 𝐁𝐃𝐓
☞ 800  🆄🅲  ➪  {fmt('800UC')} 𝐁𝐃𝐓
☞ 810  🆄🅲  ➪  {fmt('810UC')} 𝐁𝐃𝐓
☞ 1625 🆄🅲  ➪  {fmt('1625UC')} 𝐁𝐃𝐓
☞ 2000 🆄🅲  ➪  {fmt('2000UC')} 𝐁𝐃𝐓
━━━━━━━━━━━━━━

🛍️ 𝑺𝒑𝒆𝒄𝒊𝒂𝒍 𝑰𝒕𝒆𝒎
┏━━━━━━━━━━━━━━━┓
┃ 🎟️ Wᴇᴇᴋʟʏ Lɪᴛᴇ ➪ {fmt('Weekly Lite')} 𝐁𝐃𝐓
┗━━━━━━━━━━━━━━━┛
☞ Lᴇᴠᴇʟ Uᴘ-6   ➪ {fmt('Level Up-6')} 𝐁𝐃𝐓
☞ Lᴇᴠᴇʟ Uᴘ-10 ➪ {fmt('Level Up-10')} 𝐁𝐃𝐓
☞ Lᴇᴠᴇʟ Uᴘ-15 ➪ {fmt('Level Up-15')} 𝐁𝐃𝐓
☞ Lᴇᴠᴇʟ Uᴘ-20 ➪ {fmt('Level Up-20')} 𝐁𝐃𝐓
☞ Lᴇᴠᴇʟ Uᴘ-25 ➪ {fmt('Level Up-25')} 𝐁𝐃𝐓
☞ Lᴇᴠᴇʟ Uᴘ-30 ➪ {fmt('Level Up-30')} 𝐁𝐃𝐓
━━━━━━━━━━━━━━

🌟 Eᴠᴏ Aᴄᴄᴇss:
☞ Eᴠᴏ 3 Dᴀʏ  ➪ {fmt('Evo 3 Day')} 𝐁𝐃𝐓
☞ Eᴠᴏ 7 Dᴀʏ  ➪ {fmt('Evo 7 Day')} 𝐁𝐃𝐓
☞ Eᴠᴏ 30 Dᴀʏ ➪ {fmt('Evo 30 Day')} 𝐁𝐃𝐓
━━━━━━━━━━━━━━

╭─❖ 𝐆𝐚𝐫𝐞𝐧𝐚 𝐒𝐢𝐧𝐠𝐚𝐩𝐨𝐫𝐞 Տᕼᗴᒪᒪ ❖─╮
│ 🎏 50 Sɢ Sʜᴇʟʟ    ➪ {fmt('50 Sg Shell')} 𝐁𝐃𝐓
│ 🎏 100 Sɢ Sʜᴇʟʟ   ➪ {fmt('100 Sg Shell')} 𝐁𝐃𝐓
│ 🎏 250 Sɢ Sʜᴇʟʟ   ➪ {fmt('250 Sg Shell')} 𝐁𝐃𝐓
│ 🎏 320 Sɢ Sʜᴇʟʟ   ➪ {fmt('320 Sg Shell')} 𝐁𝐃𝐓
│ 🎏 1000 Sɢ Sʜᴇʟʟ  ➪ {fmt('1000 Sg Shell')} 𝐁𝐃𝐓
╰─────────────────────╯

╭─❖ 𝐆𝐚𝐫𝐞𝐧𝐚 𝐈𝐧𝐝𝐨𝐧𝐞𝐬𝐢𝐚 Տᕼᗴᒪᒪ ❖─╮
│ 🔮 33 Iɴᴅᴏ Sʜᴇʟʟ   ➪ {fmt('33 Indo Shell')} 𝐁𝐃𝐓
│ 🔮 66 Iɴᴅᴏ Sʜᴇʟʟ   ➪ {fmt('66 Indo Shell')} 𝐁𝐃𝐓
│ 🔮 165 Iɴᴅᴏ Sʜᴇʟʟ  ➪ {fmt('165 Indo Shell')} 𝐁𝐃𝐓
│ 🔮 330 Iɴᴅᴏ Sʜᴇʟʟ  ➪ {fmt('330 Indo Shell')} 𝐁𝐃𝐓
╰─────────────────────╯

╭─❖ 𝐆𝐚𝐫𝐞𝐧𝐚 𝐌𝐚𝐥𝐚𝐲𝐬𝐢𝐚 Տᕼᗴᒪᒪ ❖─╮
│ 🟢 65 Mʏ Sʜᴇʟʟ    ➪ {fmt('65 My Shell')} 𝐁𝐃𝐓
│ 🟢 130 Mʏ Sʜᴇʟʟ   ➪ {fmt('130 My Shell')} 𝐁𝐃𝐓
│ 🟢 260 Mʏ Sʜᴇʟʟ   ➪ {fmt('260 My Shell')} 𝐁𝐃𝐓
│ 🟢 390 Mʏ Sʜᴇʟʟ   ➪ {fmt('390 My Shell')} 𝐁𝐃𝐓
│ 🟢 650 Mʏ Sʜᴇʟʟ   ➪ {fmt('650 My Shell')} 𝐁𝐃𝐓
│ 🟢 1300 Mʏ Sʜᴇʟʟ  ➪ {fmt('1300 My Shell')} 𝐁𝐃𝐓
│ 🟢 2600 Mʏ Sʜᴇʟʟ  ➪ {fmt('2600 My Shell')} 𝐁𝐃𝐓
╰─────────────────────╯

☞︎︎︎ 𝑆𝑀 𝑃𝑎𝑦𝑚𝑒𝑛𝑡 ➪ +0.00%"""
        
        # Add footer note if user has special rates
        if has_custom_rates:
            response += "\n\n⭐ = Sᴘᴇᴄɪᴀʟ Rᴀᴛᴇ"
        
        return response
    
    @client.on(events.NewMessage(pattern=rf'^{prefix}specialrate(?:\s+admin)?$'))
    async def specialrate_handler(event):
        """Show personalized product price list with custom rates"""
        
        try:
            # Check if this is an admin viewing another user's rates
            is_admin_view = event.pattern_match.group(0).strip().endswith('admin')
            
            if is_admin_view:
                # Admin must use this command as a reply
                if not is_admin(event.sender_id):
                    await event.respond("✗ Tʜɪs Cᴏᴍᴍᴀɴᴅ Is Fᴏʀ Aᴅᴍɪɴs Oɴʟʏ!")
                    return
                
                if not event.is_reply:
                    await event.respond(
                        "✗ Pʟᴇᴀsᴇ Rᴇᴘʟʏ Tᴏ A Usᴇʀ's Mᴇssᴀɢᴇ Tᴏ Vɪᴇᴡ Tʜᴇɪʀ Sᴘᴇᴄɪᴀʟ Rᴀᴛᴇs!\n\n"
                        f"**Usᴀɢᴇ:** Rᴇᴘʟʏ Tᴏ A Usᴇʀ Aɴᴅ Tʏᴘᴇ `{prefix}specialrate admin`"
                    )
                    return
                
                # Get the replied message and user details
                replied_msg = await event.get_reply_message()
                target_user_id = replied_msg.sender_id
                user = await replied_msg.get_sender()
                
                # Get user's name
                if hasattr(user, 'first_name'):
                    name = user.first_name or "Unknown"
                    if hasattr(user, 'last_name') and user.last_name:
                        name += f" {user.last_name}"
                else:
                    name = "Unknown User"
                
                # Check if user exists in database
                if not user_exists(target_user_id):
                    await event.respond(
                        f"✗ Usᴇʀ **{name}** (`{target_user_id}`) Is Nᴏᴛ Rᴇɢɪsᴛᴇʀᴇᴅ Iɴ Tʜᴇ Dᴀᴛᴀʙᴀsᴇ!"
                    )
                    return
                
                # Get user data to show status
                user_data = get_user(target_user_id)
                user_status = user_data.get('status', 'Regular') if user_data else 'Unknown'
                
                # Build and send price list for target user
                response = build_price_list(target_user_id, name)
                response += f"\n\n▢ **Sᴛᴀᴛᴜs:** {user_status}"
                
                await event.respond(response)
            
            else:
                # Regular user viewing their own rates
                user_id = event.sender_id
                
                # Check if user exists in database
                if not user_exists(user_id):
                    await event.respond(
                        "✗ Yᴏᴜ Aʀᴇ Nᴏᴛ Rᴇɢɪsᴛᴇʀᴇᴅ Iɴ Tʜᴇ Sʏsᴛᴇᴍ!\n"
                        "Pʟᴇᴀsᴇ Cᴏɴᴛᴀᴄᴛ Aɴ Aᴅᴍɪɴ Tᴏ Aᴅᴅ Yᴏᴜ Tᴏ Tʜᴇ Dᴀᴛᴀʙᴀsᴇ."
                    )
                    return
                
                # Build and send price list for requesting user
                response = build_price_list(user_id)
                await event.respond(response)
            
        except Exception as e:
            await event.respond(f"✗ Eʀʀᴏʀ Oᴄᴄᴜʀʀᴇᴅ: {str(e)}")
            print(f"✗ Eʀʀᴏʀ ɪɴ sᴘᴇᴄɪᴀʟʀᴀᴛᴇ ᴄᴏᴍᴍᴀɴᴅ: {e}")
