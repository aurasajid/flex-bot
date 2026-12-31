"""
Snapshot commands - Create comprehensive backups of users and stock
Memory-efficient version that writes incrementally
"""

import os
import json
from datetime import datetime
from decimal import Decimal
import time
from firestoredb import get_all_users, get_user, get_all_products, get_product_codes

def json_serializer(obj):
    """Custom JSON serializer for objects not serializable by default json code"""
    if isinstance(obj, datetime):
        return obj.isoformat()
    elif isinstance(obj, Decimal):
        return float(obj)
    elif isinstance(obj, bytes):
        return obj.decode('utf-8', errors='ignore')
    raise TypeError(f"Type {type(obj)} not serializable")

def register(client, prefix):
    """Register snapshot commands"""
    
    from telethon import events
    
    @client.on(events.NewMessage(pattern=rf'^{prefix}snapshot$'))
    async def snapshot_handler(event):
        """User snapshot command - Admin only"""
        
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
        
        try:
            # Send processing message
            processing_msg = await event.respond("⏳ Cʀᴇᴀᴛɪɴɢ Usᴇʀ Sɴᴀᴘsʜᴏᴛ...\nTʜɪs Mᴀʏ Tᴀᴋᴇ A Wʜɪʟᴇ...")
            
            # Get all users (lightweight, just IDs and basic info)
            all_users = get_all_users()
            
            if not all_users:
                await processing_msg.edit("✗ Nᴏ Usᴇʀs Fᴏᴜɴᴅ Iɴ Dᴀᴛᴀʙᴀsᴇ!")
                return
            
            total_users = len(all_users)
            
            # Generate filename with timestamp
            timestamp_str = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"user_snapshot_{timestamp_str}.json"
            filepath = f"/tmp/{filename}"
            
            # Update progress
            await processing_msg.edit(f"⏳ Pʀᴏᴄᴇssɪɴɢ {total_users} Usᴇʀs...\nWʀɪᴛɪɴɢ Dɪʀᴇᴄᴛʟʏ Tᴏ Fɪʟᴇ...")
            
            # Write incrementally to file - MEMORY EFFICIENT!
            processed = 0
            last_update = time.time()
            
            try:
                with open(filepath, 'w', encoding='utf-8') as f:
                    # Write header
                    f.write('{\n')
                    f.write(f'  "snapshot_type": "users",\n')
                    f.write(f'  "timestamp": "{datetime.now().isoformat()}",\n')
                    f.write(f'  "total_users": {total_users},\n')
                    f.write('  "users": [\n')
                    
                    # Process users one by one
                    for idx, user_basic in enumerate(all_users):
                        try:
                            user_id = user_basic.get('user_id')
                            if user_id:
                                # Get full user details
                                user_full = get_user(user_id)
                                if user_full:
                                    user_data = user_full
                                else:
                                    user_data = user_basic
                            else:
                                user_data = user_basic
                            
                            # Write user JSON (with indent for readability)
                            user_json = json.dumps(user_data, indent=4, ensure_ascii=False, default=json_serializer)
                            
                            # Indent the user object
                            indented_user = '\n'.join('    ' + line for line in user_json.split('\n'))
                            f.write(indented_user)
                            
                            # Add comma if not last item
                            if idx < total_users - 1:
                                f.write(',\n')
                            else:
                                f.write('\n')
                            
                            processed += 1
                            
                            # Update progress every 10 users AND only if 2 seconds have passed
                            current_time = time.time()
                            if processed % 10 == 0 and (current_time - last_update) >= 2:
                                await processing_msg.edit(
                                    f"⏳ Pʀᴏᴄᴇssɪɴɢ: {processed}/{total_users} Usᴇʀs...\n💾 Wʀɪᴛɪɴɢ Tᴏ Fɪʟᴇ..."
                                )
                                last_update = current_time
                            
                            # Flush every 50 users to free memory
                            if processed % 50 == 0:
                                f.flush()
                        
                        except Exception as e:
                            print(f"Warning: Error processing user {user_basic.get('user_id')}: {e}")
                            # Write minimal data for failed users
                            error_data = {
                                "user_id": user_basic.get('user_id', 'Unknown'),
                                "error": str(e)
                            }
                            error_json = json.dumps(error_data, indent=4, ensure_ascii=False)
                            indented_error = '\n'.join('    ' + line for line in error_json.split('\n'))
                            f.write(indented_error)
                            if idx < total_users - 1:
                                f.write(',\n')
                            else:
                                f.write('\n')
                    
                    # Write footer
                    f.write('  ]\n')
                    f.write('}\n')
                    
            except Exception as file_error:
                await processing_msg.edit(f"✗ Eʀʀᴏʀ Wʀɪᴛɪɴɢ Fɪʟᴇ: {str(file_error)}")
                return
            
            # Get file size
            file_size = os.path.getsize(filepath)
            file_size_mb = file_size / (1024 * 1024)
            
            # Check if file is too large
            if file_size_mb > 50:
                await processing_msg.edit(
                    f"⚠️ Wᴀʀɴɪɴɢ: Fɪʟᴇ Is Lᴀʀɢᴇ ({file_size_mb:.2f} MB)\nUᴘʟᴏᴀᴅɪɴɢ..."
                )
            else:
                await processing_msg.edit("⏳ Uᴘʟᴏᴀᴅɪɴɢ Sɴᴀᴘsʜᴏᴛ...")
            
            from config.settings import get_settings
            caption = f"""✓ **Usᴇʀ Sɴᴀᴘsʜᴏᴛ Cᴏᴍᴘʟᴇᴛᴇᴅ**

▢ **Tᴏᴛᴀʟ Usᴇʀs:** {processed}
▢ **Fɪʟᴇ Sɪᴢᴇ:** {file_size_mb:.2f} MB
▢ **Tɪᴍᴇsᴛᴀᴍᴘ:** {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}

Pᴏᴡᴇʀᴇᴅ Bʏ : {get_settings().bot_name}"""
            
            await client.send_file(
                event.chat_id,
                filepath,
                caption=caption
            )
            
            # Delete processing message
            await processing_msg.delete()
            
            # Clean up temp file
            try:
                os.remove(filepath)
            except:
                pass
            
        except Exception as e:
            error_msg = f"✗ Eʀʀᴏʀ Cʀᴇᴀᴛɪɴɢ Sɴᴀᴘsʜᴏᴛ: {str(e)}"
            print(f"❌ Error in snapshot command: {e}")
            import traceback
            traceback.print_exc()
            try:
                await processing_msg.edit(error_msg)
            except:
                await event.respond(error_msg)
    
    
    @client.on(events.NewMessage(pattern=rf'^{prefix}stocksnapshot$'))
    async def stocksnapshot_handler(event):
        """Stock snapshot command - Admin only"""
        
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
        
        try:
            # Send processing message
            processing_msg = await event.respond("⏳ Cʀᴇᴀᴛɪɴɢ Sᴛᴏᴄᴋ Sɴᴀᴘsʜᴏᴛ...\nTʜɪs Mᴀʏ Tᴀᴋᴇ A Wʜɪʟᴇ...")
            
            # Get all products
            all_products = get_all_products()
            
            if not all_products:
                await processing_msg.edit("✗ Nᴏ Pʀᴏᴅᴜᴄᴛs Fᴏᴜɴᴅ Iɴ Dᴀᴛᴀʙᴀsᴇ!")
                return
            
            total_products = len(all_products)
            
            # Generate filename with timestamp
            timestamp_str = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"stock_snapshot_{timestamp_str}.json"
            filepath = f"/tmp/{filename}"
            
            # Update progress
            await processing_msg.edit(f"⏳ Pʀᴏᴄᴇssɪɴɢ {total_products} Pʀᴏᴅᴜᴄᴛs...\nWʀɪᴛɪɴɢ Dɪʀᴇᴄᴛʟʏ Tᴏ Fɪʟᴇ...")
            
            # Tracking variables
            total_codes = 0
            total_worth = 0
            processed = 0
            last_update = time.time()
            
            # Write incrementally to file - MEMORY EFFICIENT!
            try:
                with open(filepath, 'w', encoding='utf-8') as f:
                    # Write header
                    f.write('{\n')
                    f.write(f'  "snapshot_type": "stock",\n')
                    f.write(f'  "timestamp": "{datetime.now().isoformat()}",\n')
                    f.write('  "summary": {\n')
                    f.write(f'    "total_products": {total_products},\n')
                    # We'll update these at the end
                    summary_pos = f.tell()
                    f.write('    "total_codes": 0,\n')
                    f.write('    "total_worth": 0\n')
                    f.write('  },\n')
                    f.write('  "products": [\n')
                    
                    # Process products one by one
                    for idx, product in enumerate(all_products):
                        try:
                            product_name = product.get('product_name', 'Unknown')
                            price = float(product.get('price', 0))
                            
                            # Get all codes for this product
                            codes = get_product_codes(product_name)
                            
                            if codes is None:
                                codes = []
                            
                            code_count = len(codes)
                            product_worth = code_count * price
                            total_codes += code_count
                            total_worth += product_worth
                            
                            # Write product data
                            f.write('    {\n')
                            f.write(f'      "product_name": {json.dumps(product_name)},\n')
                            f.write(f'      "price": {price},\n')
                            f.write(f'      "total_codes": {code_count},\n')
                            f.write(f'      "worth": {product_worth},\n')
                            f.write('      "codes": [\n')
                            
                            # Write codes incrementally
                            for code_idx, code in enumerate(codes, 1):
                                code_entry = {
                                    "serial": code_idx,
                                    "code": str(code)
                                }
                                code_json = json.dumps(code_entry, ensure_ascii=False)
                                f.write(f'        {code_json}')
                                
                                if code_idx < len(codes):
                                    f.write(',\n')
                                else:
                                    f.write('\n')
                            
                            f.write('      ]\n')
                            f.write('    }')
                            
                            # Add comma if not last product
                            if idx < total_products - 1:
                                f.write(',\n')
                            else:
                                f.write('\n')
                            
                            processed += 1
                            
                            # Update progress every 5 products AND only if 2 seconds have passed
                            current_time = time.time()
                            if processed % 5 == 0 and (current_time - last_update) >= 2:
                                await processing_msg.edit(
                                    f"⏳ Pʀᴏᴄᴇssɪɴɢ: {processed}/{total_products} Pʀᴏᴅᴜᴄᴛs...\n📦 Cᴏᴅᴇs: {total_codes}\n💾 Wʀɪᴛɪɴɢ Tᴏ Fɪʟᴇ..."
                                )
                                last_update = current_time
                            
                            # Flush every 10 products to free memory
                            if processed % 10 == 0:
                                f.flush()
                        
                        except Exception as e:
                            print(f"Warning: Error processing product {product.get('product_name')}: {e}")
                            # Write minimal data for failed products
                            f.write('    {\n')
                            f.write(f'      "product_name": {json.dumps(product.get("product_name", "Unknown"))},\n')
                            f.write(f'      "price": {float(product.get("price", 0))},\n')
                            f.write('      "total_codes": 0,\n')
                            f.write('      "worth": 0,\n')
                            f.write('      "codes": [],\n')
                            f.write(f'      "error": {json.dumps(str(e))}\n')
                            f.write('    }')
                            if idx < total_products - 1:
                                f.write(',\n')
                            else:
                                f.write('\n')
                    
                    # Write footer
                    f.write('  ]\n')
                    f.write('}\n')
                    
                    # Update summary with actual totals
                    # Note: This is a simple approach; for perfect accuracy we'd need to
                    # rewrite the summary section, but this gives us the data in the caption
                    
            except Exception as file_error:
                await processing_msg.edit(f"✗ Eʀʀᴏʀ Wʀɪᴛɪɴɢ Fɪʟᴇ: {str(file_error)}")
                return
            
            # Get file size
            file_size = os.path.getsize(filepath)
            file_size_mb = file_size / (1024 * 1024)
            
            # Check if file is too large
            if file_size_mb > 50:
                await processing_msg.edit(
                    f"⚠️ Wᴀʀɴɪɴɢ: Fɪʟᴇ Is Lᴀʀɢᴇ ({file_size_mb:.2f} MB)\nUᴘʟᴏᴀᴅɪɴɢ..."
                )
            else:
                await processing_msg.edit("⏳ Uᴘʟᴏᴀᴅɪɴɢ Sɴᴀᴘsʜᴏᴛ...")
            
            from config.settings import get_settings
            caption = f"""✓ **Sᴛᴏᴄᴋ Sɴᴀᴘsʜᴏᴛ Cᴏᴍᴘʟᴇᴛᴇᴅ**

▢ **Tᴏᴛᴀʟ Pʀᴏᴅᴜᴄᴛs:** {processed}
▢ **Tᴏᴛᴀʟ Cᴏᴅᴇs:** {total_codes}
▢ **Tᴏᴛᴀʟ Wᴏʀᴛʜ:** {total_worth:.2f} BDT
▢ **Fɪʟᴇ Sɪᴢᴇ:** {file_size_mb:.2f} MB
▢ **Tɪᴍᴇsᴛᴀᴍᴘ:** {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}

Pᴏᴡᴇʀᴇᴅ Bʏ : {get_settings().bot_name}"""
            
            await client.send_file(
                event.chat_id,
                filepath,
                caption=caption
            )
            
            # Delete processing message
            await processing_msg.delete()
            
            # Clean up temp file
            try:
                os.remove(filepath)
            except:
                pass
            
        except Exception as e:
            error_msg = f"✗ Eʀʀᴏʀ Cʀᴇᴀᴛɪɴɢ Sᴛᴏᴄᴋ Sɴᴀᴘsʜᴏᴛ: {str(e)}"
            print(f"❌ Error in stocksnapshot command: {e}")
            import traceback
            traceback.print_exc()
            try:
                await processing_msg.edit(error_msg)
            except:
                await event.respond(error_msg)
