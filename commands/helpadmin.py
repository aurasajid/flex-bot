"""
Help Admin command - Shows all admin commands
"""

def register(client, prefix):
    """Register helpadmin command"""
    
    from telethon import events
    import os
    
    # Get admin IDs from environment variable
    ADMIN_IDS = [int(id.strip()) for id in os.getenv('ADMIN_IDS', '').split(',') if id.strip()]
    
    @client.on(events.NewMessage(pattern=rf'^{prefix}helpadmin$'))
    async def helpadmin_handler(event):
        """Handler for helpadmin command"""
        
        try:
            # Get sender information
            sender = await event.get_sender()
            user_id = sender.id
            
            # Check if user is admin
            if user_id not in ADMIN_IDS:
                await event.respond("✗ Tʜɪs ᴄᴏᴍᴍᴀɴᴅ ɪs ᴏɴʟʏ ғᴏʀ ᴀᴅᴍɪɴs.")
                await event.delete()
                return
            
            # Build the help message
            help_message = f"""```╔════════════════════╗
  ⚙ Aᴅᴍɪɴ Cᴏᴍᴍᴀɴᴅ Lɪsᴛ
╚════════════════════╝

▪ Usᴇʀ Mᴀɴᴀɢᴇᴍᴇɴᴛ 
━━━━━━━━━━━━━━
সব কমান্ড ইউজারের মেসেজের রিপ্লাই দিয়ে দিবেন!
▢ {prefix}signup
➤ গ্রুপে কোনো ইউজারের মেসেজে রিপ্লাই দিয়ে তাকে বটে অ্যাড করুন।
▢ {prefix}signout
➤ গ্রুপে কোনো ইউজারের মেসেজে রিপ্লাই দিয়ে তাকে বট থেকে রিমুভ করুন।
▢ {prefix}setspecialuser
➤ ইউজারকে স্পেশাল ইউজার হিসেবে সেট করুন।
▢ {prefix}groupchange 
➤ ইউজারকে অন্য গ্রুপে শিফট করার কমান্ড। নতুন গ্রুপে এড করে কমান্ড
দিলে ইউজার আগের গ্রুপ থেকে নতুন গ্রুপে শিফট হয়ে যাবে।

▪ Bᴀʟᴀɴᴄᴇ & Dᴜᴇ Mᴀɴᴀɢᴇᴍᴇɴᴛ
━━━━━━━━━━━━━━
সব কমান্ড ইউজারের মেসেজের রিপ্লাই দিয়ে দিবেন!
▢ {prefix}addbalance
➤ ইউজারের মেসেজে রিপ্লাই দিয়ে ব্যালেন্স অ্যাড / কেটে নিন  
উদাহরণঃ  
➕ অ্যাড ➤ {prefix}addbalance 100  
➖ কাট ➤ {prefix}addbalance -100  

▢ {prefix}bakilimit
➤ ইউজারের বাকি লিমিট সেট করুন  
উদাহরণঃ {prefix}bakilimit 100  

▢ {prefix}baki
➤ ইউজারের বেলেন্সে বাকি যোগ / কমান  
উদাহরণঃ  
➕ {prefix}baki 100  
➖ {prefix}baki -100  

▢ {prefix}bakiclear
➤ ইউজারের সকল বাকি সম্পূর্ণ ক্লিয়ার করুন।

▪ Pʀᴏᴅᴜᴄᴛ & Rᴀᴛᴇ Mᴀɴᴀɢᴇᴍᴇɴᴛ
━━━━━━━━━━━━━━
সব কমান্ড ইউজারের মেসেজের রিপ্লাই দিয়ে দিবেন!
▢ {prefix}setspecialuser
ইউজারের মেসেজের রিপ্লাই দিয়ে কমান্ড দিলে ইউজার এর
স্ট্যাটাস স্পেশাল হয়ে যাবে। এটি ছাড়া স্পেশাল দাম সেট করা যাবে না।
▢ {prefix}removespecialuser 
➤ যাকে স্পেশাল ইউজার থেকে মুছে ফেলতে চান তার মেসেজের রিপ্লাই দিয়ে
কমান্ড টি দিন। তার সকল স্পেশাল রেট মুছে যাবে এবং স্ট্যাটাস রেগুলার হয়ে যাবে।
▢ {prefix}removespecialrate 
➤ যার সকল স্পেশাল রেট মুছতে চান তার মেসেজের রিপ্লাই দিয়ে 
কমান্ড টি দিন। এটির দ্বারা তার সকল কাস্টম রেট মুছে যাবে কিন্তু স্ট্যাটাস স্পেশাল থেকে রেগুলার হবে না।
▢ {prefix}setspecialrate
➤ স্পেশাল ইউজারের জন্য আলাদা দাম সেট করুন  
উদাহরণঃ {prefix}setspecialrate (প্রোডাক্ট নাম) (দাম)
▢ {prefix}removespecialrate
➤ নির্দিষ্ট প্রোডাক্টের স্পেশাল রেট রিমুভ করুন  
উদাহরণঃ {prefix}removespecialrate (প্রোডাক্ট নাম)

কোনো মেসেজের রিপ্লাই দিতে হবে না!
▢ {prefix}setrate
➤ প্রোডাক্টের নতুন দাম আপডেট করুন  
উদাহরণঃ {prefix}setrate (প্রোডাক্ট নাম) (নতুন দাম)
▢ {prefix}refreshrate
➤ প্রোডাক্টের দাম আপডেট করার পর রিফ্রেশ দিন।
▢ {prefix}refreshdiamond
➤ ডায়মন্ডের দাম আপডেট করার পর রিফ্রেশ দিন।

▪ Uɴɪᴘɪɴ / Sʜᴇʟʟ Sᴛᴏᴄᴋ Mᴀɴᴀɢᴇᴍᴇɴᴛ
━━━━━━━━━━━━━━
▢ {prefix}autoload
➤ Unipin Code এর স্টক লোড করুন (মেসেজে রিপ্লাই দিয়ে)।

▢ {prefix}shelload
➤ Shell স্টক লোড করুন  (যে শেল এর প্যাকেজ লোড করতে চাচ্ছেন সেই প্যাকেজ এর কোড গুলো একটি মেসেজে রাখবেন তারপর সেটির রিপ্লাই দিয়ে কমান্ড দিবেন)
উদাহরণঃ {prefix}shelload 50Sgshell

▢ {prefix}duplicatecheck
➤ সব ডাবল Unipin Code চেক করে রিমুভ করুন।

▢ {prefix}shellduplicate
➤ নির্দিষ্ট Shell প্রোডাক্টের ডুপ্লিকেট কোড রিমুভ করুন  
উদাহরণঃ {prefix}shellduplicate 33Indonesiashell

▪ Nᴏᴛɪғɪᴄᴀᴛɪᴏɴ & Mᴇssᴀɢᴇ Tᴏᴏʟs
━━━━━━━━━━━━━━
▢ {prefix}notify
➤ সকল বাকি ইউজারকে মেসেজ পাঠান  
উদাহরণঃ {prefix}notify হাই কেমন আছেন

▢ {prefix}notifyall
➤ সকল ইউজারকে মেসেজ পাঠান  
উদাহরণঃ {prefix}notifyall হাই কেমন আছেন

▢ {prefix}forward
➤ যেই মেসেজ ফরোয়ার্ড করবেন সেটার রিপ্লাই দিয়ে কমান্ড দিন  
উদাহরণঃ {prefix}forward

▢ {prefix}forwardbaki
➤ শুধুমাত্র বাকি ইউজারদের কাছে মেসেজ ফরোয়ার্ড করুন  
(মেসেজে রিপ্লাই দিয়ে)

▪ Rᴇᴘᴏʀᴛs & Lɪsᴛs
━━━━━━━━━━━━━━
▢ {prefix}customers
➤ বটের সকল কাস্টোমারের লিস্ট দেখুন।

▢ {prefix}bakicustomers
➤ যেসব কাস্টোমারের বাকি আছে তাদের লিস্ট ও পরিমাণ দেখুন।

▢ {prefix}totaldue
➤ সকল কাস্টোমারের মোট বাকি কত আছে তা দেখুন।

▪ Oᴛʜᴇʀ Cᴏᴍᴍᴀɴᴅs
━━━━━━━━━━━━━━
▢ {prefix}adminverify (Invoice Id)
➤ যেকোনো ইনভয়েস আইডির সকল ডিটেলস দেখুন।
▢ {prefix}normal 
➤ টেলিগ্রাম ফরমেটিং এর লেখাকে সাধারণ লেখাতে পরিণত করুন।
বিশেষ করে ইউনিপিন কোড যদি কপি ফরমেটে থাকে সেক্ষেত্রে এটি লোড হবে না। প্রথমে সে মেসেজের রিপ্লাই 
দিয়ে লেখাটিকে নরমাল করতে হবে।
▪ Hᴇʟᴘ
━━━━━━━━━━━━━━
▢ {prefix}helpadmin
➤ সকল অ্যাডমিন কমান্ড দেখুন।
▢{prefix}help
➤সকল ইউজার কমান্ড দেখুন।
▢{prefix}stocksnapshot
➤অবশিষ্ট মাল গুলো কে একসাথে ফাইল আকারে পেতে।
▢{prefix}snapshot
➤সকল ইউজারের সকল ডিটেলস এবং কাস্টমরেট সহ সকল ডিটেলস ফাইল হিসেবে পেতে
(শুধুমাত্র ডেভেলপার ইউজ করতে বললেই করবেন)```"""
            
            # Send the help message
            await event.respond(help_message)
            
            # Delete the command message
            await event.delete()
            
        except Exception as e:
            await event.respond(f"✗ Eʀʀᴏʀ: {str(e)}")
