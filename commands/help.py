"""
Help command - Shows all user commands
"""

def register(client, prefix):
    """Register help command"""
    
    from telethon import events
    
    @client.on(events.NewMessage(pattern=rf'^{prefix}help$'))
    async def help_handler(event):
        """Handler for help command"""
        
        try:
            # Build the help message
            help_message = f"""```▪ {prefix}help – Usᴇʀ Cᴏᴍᴍᴀɴᴅs Lɪsᴛ

▪ Pʀᴏғɪʟᴇ & Aᴄᴄᴏᴜɴᴛ
▢ {prefix}profile
➤ নিজের প্রোফাইলের সম্পূর্ণ ডিটেলস দেখুন।
▢ {prefix}balance
➤ আপনার বর্তমান ব্যালেন্স কত টাকা আছে দেখুন।
▢ {prefix}due
➤ আপনার মোট কত টাকা বাকি আছে দেখুন।
▢ {prefix}myinfo
➤ আপনার টেলিগ্রাম আইডির তথ্য দেখুন।

▪ Bᴀʟᴀɴᴄᴇ Aᴅᴅ & Vᴇʀɪғʏ
▢ {prefix}pay
উদাহরণ : {prefix}pay 10
➤ অটো ব্যালেন্স অ্যাড করার জন্য এই কমান্ড ব্যবহার করুন।
➤ বট থেকে ইনভয়েস আইডি এবং পেমেন্ট নাম্বার সহ মেসেজ আসবে।
➤ টাকা পাঠিয়ে ট্রানজেকশন আইডি কপি করুন
➤ তারপর ভেরিফাই কমান্ড দিন।
▢ {prefix}verify (ট্রানজেকশন আইডি) ইনভয়েস আইডি।
➤ পেমেন্ট ভেরিফাই করার কমান্ড।
উদাহরণ : {prefix}verify CLS3IT2ZPT 97f4eb5c-d64b-4e1a-91e8-a71fe8cf61e5
▪ Rᴀᴛᴇ Cʜᴇᴄᴋ
▢ {prefix}rate
➤ সব পণ্যের সাধারণ দাম দেখুন।
▢ {prefix}specialrate
➤ আপনার কাস্টম রেট দেখুন।
▢ {prefix}diamond
➤ ডায়মন্ডের সাধারণ দাম দেখুন।
▢ {prefix}diamondspecial
➤ আপনার ডায়মন্ডের কাস্টম রেট দেখুন।

▪ Uɴɪᴘɪɴ UC Pᴜʀᴄʜᴀsᴇ
▢ {prefix}uc
➤ Unipin Code নিতে ব্যবহার করুন।
▪ উদাহরণ:
এক পিস: {prefix}uc 161
একাধিক পিস: {prefix}uc 161 4
(এখানে 161 = UC, 4 = কয়টা কোড)
▢ {prefix}ucbaki
➤ বাকিতে Unipin Code নিতে ব্যবহার করুন (অ্যাডমিন অনুমতি লাগবে)।
▪ উদাহরণ:
{prefix}ucbaki 161

▪ Gᴀʀᴇɴᴀ Sʜᴇʟʟ Pᴜʀᴄʜᴀsᴇ
▢ {prefix}shell
➤ Garena Shell কিনতে এই কমান্ড ব্যবহার করুন।
▪ উদাহরণ:
{prefix}shell 50
{prefix}shell 330 2
ℹ️ একটি কোড নিলে সংখ্যা লিখতে হবে না।
▢ {prefix}shellbaki
➤ বাকিতে Shell কিনুন (অ্যাডমিন অনুমতি লাগবে)।

▪ Aᴜᴛᴏ Tᴏᴘ-Uᴘ
▢ {prefix}tp
➤ অটো টপ-আপ করতে এই কমান্ড ব্যবহার করুন।
▪ উদাহরণ:
{prefix}tp lite 2232962333
{prefix}tp lvl6 2232962333
{prefix}tp evo30 2232962333
▢ {prefix}tpbaki
➤ বাকিতে টপ-আপ করুন (অ্যাডমিন অনুমতি লাগবে)।

▪ Dᴜᴇ Cʟᴇᴀʀ
▢ {prefix}resetbaki
➤ বাকি নেওয়ার পর টাকা অ্যাড করে এই কমান্ড দিলে
➤ আপনার ব্যালেন্স থেকে টাকা কেটে বাকি ক্লিয়ার হবে।

▪ ID Cʜᴇᴄᴋ
▢ বটে শুধু Uid দিন তাহলে বট সব ডিটেলস দেখাবে।
➤ টপ-আপ করার আগে বা যেকোনো ID-র ডিটেলস দেখুন।
▪ উদাহরণ:
2232962333
▪Oᴛʜᴇʀ Cᴏᴍᴍᴀɴᴅs
━━━━━━━━━━━━━━
▪Asᴋ Aɪ-Bᴏᴛ (এ.আই বটকে জিজ্ঞাসা করুন)
▢ {prefix}sk (আপনার প্রশ্ন)
▪ উদাহরণ:{prefix}sk আমি কিভাবে ব্যালেন্স এড করবো? 
▢ যোগ বিয়োগ করুন। আপনি যে যোগ বিয়োগ বা গুণ ভাগ করতে চান বটে লিখুন
উদাহরণ :
▪100+100
▪100-90
▪100*6
▪100/10
▢ {prefix}ping / {prefix}alive 
➤ বট অনলাইন আছে কি না দেখুন।
```"""
            
            # Send the help message
            await event.respond(help_message)
            
            # Delete the command message
            await event.delete()
            
        except Exception as e:
            await event.respond(f"✗ Eʀʀᴏʀ: {str(e)}")
