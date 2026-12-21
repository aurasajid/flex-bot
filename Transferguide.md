# 📱💻 **Quick Guide: Transfer Databases Between VPS & Phone**

---

## 📥 **DOWNLOAD Database (VPS → Phone/Computer)**

### **Visual Workflow:**

```
┌─────────────────┐
│   VPS Server    │
│                 │
│  📊 database.db │
└────────┬────────┘
         │
         │ 1. Run ./manage.sh
         │ 2. Choose Option 14 (or 16 for all)
         │
         ▼
┌─────────────────┐
│  /downloads/    │
│                 │
│  📦 Ready file  │
└────────┬────────┘
         │
         │ 3. Use scp command shown
         │
         ▼
┌─────────────────┐
│  Your Phone     │
│                 │
│  ✅ Downloaded! │
└─────────────────┘
```

---

### **Step-by-Step: Download Individual Database**

#### **On VPS:**
```bash
cd /root/bots
./manage.sh
```
Choose: **14** (Download database - individual)
Select: **bot1**

**Output will show:**
```
📥 Downloading database for bot1...
✅ Database downloaded successfully!

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
File Details:
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  Bot:      bot1
  Size:     2.5M
  Location: /root/bots/downloads/bot1_database_20260125_143022.db
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

📱 To download to your phone/computer:
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
1. Open a NEW terminal on your phone/computer
2. Run this command:

   scp root@YOUR_VPS_IP:/root/bots/downloads/bot1_database_20260125_143022.db ./
```

#### **On Your Phone/Computer (NEW Terminal):**
```bash
# Copy the exact command from VPS output
scp root@123.45.67.89:/root/bots/downloads/bot1_database_20260125_143022.db ./
```

**Enter password when prompted**

✅ **Done! File is now on your phone/computer!**

---

### **Step-by-Step: Download ALL Databases (ZIP)**

#### **On VPS:**
```bash
./manage.sh
```
Choose: **16** (Download ALL databases)

**Output:**
```
📦 Creating database archive...

✅ bot1 - 2.5M
✅ bot2 - 1.8M
✅ bot3 - 3.2M

Creating ZIP archive...
✅ Archive created successfully!

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Archive Details:
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  Databases: 3
  Size:      7.2M
  Location:  /root/bots/downloads/all_databases_20260125_143530.zip
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

📱 To download to your phone/computer:
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
1. Open a NEW terminal on your phone/computer
2. Run this command:

   scp root@YOUR_VPS_IP:/root/bots/downloads/all_databases_20260125_143530.zip ./
```

#### **On Your Phone/Computer:**
```bash
scp root@123.45.67.89:/root/bots/downloads/all_databases_20260125_143530.zip ./

# Then extract
unzip all_databases_20260125_143530.zip
```

**You'll get:**
- `bot1_database.db`
- `bot2_database.db`
- `bot3_database.db`

---

## 📤 **UPLOAD Database (Phone/Computer → VPS)**

### **Visual Workflow:**

```
┌─────────────────┐
│  Your Phone     │
│                 │
│  📊 database.db │
└────────┬────────┘
         │
         │ 1. Use scp to upload
         │
         ▼
┌─────────────────┐
│   VPS Server    │
│  /uploads/      │
│  📦 Temp file   │
└────────┬────────┘
         │
         │ 2. Run ./manage.sh
         │ 3. Choose Option 15
         │ 4. Select bot & file
         │
         ▼
┌─────────────────┐
│ 🔄 Automatic:   │
│ • Backup old    │
│ • Stop bot      │
│ • Install new   │
│ • Restart bot   │
│ ✅ Done!        │
└─────────────────┘
```

---

### **Step-by-Step: Upload Database**

#### **Step 1: Upload File from Phone/Computer**

**On Your Phone/Computer (in the folder with your database file):**
```bash
# Upload the database
scp database.db root@123.45.67.89:/root/bots/uploads/

# Or rename it first for clarity
scp my_backup.db root@123.45.67.89:/root/bots/uploads/bot1_new_database.db
```

**Enter password when prompted**

---

#### **Step 2: Install Database on VPS**

**On VPS:**
```bash
./manage.sh
```
Choose: **15** (Upload database - individual)

**You'll see:**
```
📤 Upload database for bot1

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
📱 To upload from your phone/computer:
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
1. Open a NEW terminal on your phone/computer
2. Navigate to where your database file is
3. Run this command:

   scp database.db root@YOUR_VPS_IP:/root/bots/uploads/

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

After uploading, press Enter to continue...
```

**Press Enter** (after you've uploaded in Step 1)

---

**You'll see available files:**
```
📁 Files in upload directory:

1. /root/bots/uploads/bot1_new_database.db (2.5M)
2. /root/bots/uploads/backup_20260125.db (2.4M)

Select file number to install (or 0 to cancel): 
```

**Type:** `1` (to select the first file)

---

**Automatic Process:**
```
✅ Existing database backed up to:
   /root/bots/bot1/data/database.db.backup.20260125_143845

⏹️  Stopped bot1
✅ Database installed successfully!
🔄 Restarting bot1...
✅ bot1 restarted
🗑️  Cleaned up upload file
```

**Done!** Bot is now using the new database! ✨

---

## 🔍 **CHECK Database Info**

```bash
./manage.sh
```
Choose: **17** (View database info)
Select: **bot1**

**Output:**
```
═══════════════════════════════════════════════════════════
🔍 DATABASE INFO: bot1
═══════════════════════════════════════════════════════════

File Information:
───────────────────────────────────────────────────────────
  Path:     /root/bots/bot1/data/database.db
  Size:     2.5M
  Modified: 2026-01-25 14:38:45

Database Tables:
───────────────────────────────────────────────────────────
users  messages  settings

Table Row Counts:
───────────────────────────────────────────────────────────
  users:               1,523 rows
  messages:            45,678 rows
  settings:            12 rows
```

---

## 📱 **Device-Specific Examples**

### **Android (Termux)**
```bash
# Download
scp root@123.45.67.89:/root/bots/downloads/bot1_database.db /storage/emulated/0/Download/

# Upload
cd /storage/emulated/0/Download/
scp database.db root@123.45.67.89:/root/bots/uploads/
```

### **iPhone (iSH or other terminal)**
```bash
# Download
scp root@123.45.67.89:/root/bots/downloads/bot1_database.db ~/

# Upload
scp ~/database.db root@123.45.67.89:/root/bots/uploads/
```

### **Mac**
```bash
# Download
scp root@123.45.67.89:/root/bots/downloads/bot1_database.db ~/Downloads/

# Upload
scp ~/Downloads/database.db root@123.45.67.89:/root/bots/uploads/
```

### **Windows (PowerShell)**
```powershell
# Download
scp root@123.45.67.89:/root/bots/downloads/bot1_database.db C:\Users\YourName\Downloads\

# Upload
scp C:\Users\YourName\Downloads\database.db root@123.45.67.89:/root/bots/uploads/
```

### **Linux Desktop**
```bash
# Download
scp root@123.45.67.89:/root/bots/downloads/bot1_database.db ~/Downloads/

# Upload
scp ~/Downloads/database.db root@123.45.67.89:/root/bots/uploads/
```

---

## 🔧 **Custom SSH Port**

If your VPS uses a custom SSH port (e.g., 2222):

```bash
# Download
scp -P 2222 root@123.45.67.89:/root/bots/downloads/bot1_database.db ./

# Upload
scp -P 2222 database.db root@123.45.67.89:/root/bots/uploads/
```

---

## ⚡ **Quick Commands Cheat Sheet**

### **Download Individual:**
```bash
VPS:   ./manage.sh → 14 → Select bot
Phone: scp root@VPS:/root/bots/downloads/FILE.db ./
```

### **Download All (ZIP):**
```bash
VPS:   ./manage.sh → 16
Phone: scp root@VPS:/root/bots/downloads/FILE.zip ./
```

### **Upload:**
```bash
Phone: scp database.db root@VPS:/root/bots/uploads/
VPS:   ./manage.sh → 15 → Select bot → Select file
```

### **Check Info:**
```bash
VPS:   ./manage.sh → 17 → Select bot
```

---

## 🛡️ **Safety Features**

When you **upload** a database (Option 15):

1. ✅ **Auto Backup**: Old database saved as `database.db.backup.TIMESTAMP`
2. ✅ **Auto Stop**: Bot stopped before database replacement
3. ✅ **Auto Install**: New database copied to correct location
4. ✅ **Auto Restart**: Bot restarted with new database
5. ✅ **Auto Cleanup**: Temporary upload file removed

**You can always restore the backup if needed!**

---

## 💡 **Pro Tips**

### **Tip 1: Name Your Upload Files**
```bash
# Instead of just "database.db", use descriptive names
scp bot1_backup_before_update.db root@VPS:/root/bots/uploads/
```

### **Tip 2: Weekly Backups**
```bash
# Every week, download all databases
./manage.sh → 16 (Download ALL)
# Save the ZIP somewhere safe!
```

### **Tip 3: Test on One Bot First**
```bash
# Upload to bot3 (test bot) first
# Verify it works
# Then upload to production bots
```

### **Tip 4: Check Database After Upload**
```bash
./manage.sh → 17 (View database info)
# Verify row counts match expectations
```

### **Tip 5: Keep Upload Directory Clean**
After successful upload, the script auto-cleans the file.
But you can manually check:
```bash
ls -lh /root/bots/uploads/
# Should be empty or minimal
```

---

## 🚨 **Troubleshooting**

### **Issue: "Permission denied" when uploading**
**Solution:** Make sure uploads directory exists
```bash
mkdir -p /root/bots/uploads
chmod 755 /root/bots/uploads
```

### **Issue: "File not found" when downloading**
**Solution:** Check the exact path shown in the script output
```bash
ls -lh /root/bots/downloads/
```

### **Issue: Bot won't start after upload**
**Solution:** Check logs and restore backup
```bash
./manage.sh → 5 (View logs)
# If needed, restore backup:
cd /root/bots/bot1/data/
cp database.db.backup.TIMESTAMP database.db
./manage.sh → 8 (Restart bot1)
```

### **Issue: Upload file doesn't appear in list**
**Solution:** Verify upload completed successfully
```bash
ls -lh /root/bots/uploads/
# File should be there
```

---

## ✅ **Quick Verification Checklist**

After uploading a database:

- [ ] Bot restarted successfully (green checkmark)
- [ ] Check logs (Option 5) - no errors
- [ ] Check database info (Option 17) - correct size
- [ ] Test bot functionality
- [ ] Old database backed up (just in case)

---

**That's it! Easy database transfers between your VPS and phone! 📱✨**

**Practice on a test bot first to get comfortable with the process!**
