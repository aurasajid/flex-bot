# 🎩✨ **Complete Bot Management System - With Database Transfer**

Your all-in-one script for managing bots AND their databases!

---

## 🚀 **Quick Installation**

```bash
ssh root@YOUR_VPS_IP
cd /root/bots
nano manage.sh
# Paste the script, then Ctrl+X, Y, Enter
chmod +x manage.sh
./manage.sh
```

---

## 📱 **NEW! Database Management Features**

### **Download Database from VPS to Phone/Computer**

#### **Method 1: Individual Bot Database (Option 14)**

1. Run the script on VPS:
```bash
./manage.sh
# Choose: 14 (Download database - individual)
# Select: bot1
```

2. Open **NEW terminal** on your phone/computer:
```bash
scp root@YOUR_VPS_IP:/root/bots/downloads/bot1_database_TIMESTAMP.db ./
```

✅ Database downloaded to your current folder!

#### **Method 2: All Databases in ZIP (Option 16)**

1. Run the script on VPS:
```bash
./manage.sh
# Choose: 16 (Download ALL databases)
```

2. Open **NEW terminal** on your phone/computer:
```bash
scp root@YOUR_VPS_IP:/root/bots/downloads/all_databases_TIMESTAMP.zip ./
```

3. Extract the ZIP:
```bash
unzip all_databases_TIMESTAMP.zip
```

✅ All bot databases in one download!

---

### **Upload Database from Phone/Computer to VPS**

#### **Step-by-Step Upload Process (Option 15)**

1. On your phone/computer terminal (where the database file is):
```bash
scp database.db root@YOUR_VPS_IP:/root/bots/uploads/
```

2. Then on VPS, run the script:
```bash
./manage.sh
# Choose: 15 (Upload database - individual)
# Select: bot1
# Press Enter after uploading
# Select the uploaded file from the list
```

**What happens automatically:**
- ✅ Existing database is backed up
- ✅ Bot is stopped if running
- ✅ New database is installed
- ✅ Bot is restarted automatically
- ✅ Upload file is cleaned up

---

### **View Database Details (Option 17)**

```bash
./manage.sh
# Choose: 17 (View database info)
# Select: bot1
```

**Shows:**
- File size
- Last modified date
- Table names (if sqlite3 installed)
- Row counts per table

---

## 📊 **Complete Feature List**

### **BOT CONTROL (1-5)**
| Option | Feature | Use Case |
|--------|---------|----------|
| **1** | 🚀 Start all bots | Start all stopped bots |
| **2** | ⏹️ Stop all bots | Stop all running bots |
| **3** | 🔄 Restart all bots | After changes to all bots |
| **4** | 📊 Check status + resources | See CPU, Memory, Uptime |
| **5** | 📋 View logs | Debug specific bot |

### **INDIVIDUAL BOT CONTROL (6-9)**
| Option | Feature | Use Case |
|--------|---------|----------|
| **6** | 🎯 Start individual | Start one bot |
| **7** | 🛑 Stop individual | Stop one bot |
| **8** | ♻️ Restart individual | Restart one bot after changes |
| **9** | 🔽 Git pull individual | Update one bot from GitHub |

### **UPDATES & MAINTENANCE (10-13)**
| Option | Feature | Use Case |
|--------|---------|----------|
| **10** | 🔽 Update ALL | Update all bots from GitHub |
| **11** | 💾 Backup databases | Create backup before updates |
| **12** | 🗑️ Clean screens | Fix duplicate processes |
| **13** | 📈 Live monitor | Real-time resource tracking |

### **DATABASE MANAGEMENT (14-17)** ✨ NEW!
| Option | Feature | Use Case |
|--------|---------|----------|
| **14** | 📥 Download database | Get one bot's database |
| **15** | 📤 Upload database | Replace one bot's database |
| **16** | 📦 Download ALL (ZIP) | Get all databases at once |
| **17** | 🔍 View database info | Check database details |

### **BOT MANAGEMENT (18-20)**
| Option | Feature | Use Case |
|--------|---------|----------|
| **18** | ➕ Add new bot | Setup bot2, bot3, etc. |
| **19** | 📝 Edit .env | Change API keys |
| **20** | 🔧 Update requirements | Install new Python packages |

---

## 🎯 **Common Scenarios**

### **Scenario 1: Backup Database Before Update**

```bash
./manage.sh
# 1. Choose: 14 (Download database)
#    Select: bot1
# 2. Download to phone using scp command shown
# 3. Choose: 10 (Update ALL from GitHub)
```

---

### **Scenario 2: Transfer Database Between Bots**

```bash
# Download from bot1
./manage.sh → 14 → Select bot1

# Upload to bot2
# (First upload file via scp)
./manage.sh → 15 → Select bot2
```

---

### **Scenario 3: Weekly Backup Routine**

```bash
./manage.sh
# Choose: 16 (Download ALL databases ZIP)
# Download to computer/phone
# Keep it safe!
```

---

### **Scenario 4: Restore Database After Issue**

```bash
# Upload your backup
scp backup_database.db root@YOUR_VPS_IP:/root/bots/uploads/

# Install it
./manage.sh → 15 → Select bot1 → Choose uploaded file
```

---

### **Scenario 5: Check Database Size**

```bash
./manage.sh
# Choose: 17 (View database info)
# Select: bot1
```

See size, tables, row counts!

---

## 📱 **SCP Commands Reference**

### **From Different Devices:**

#### **Termux (Android)**
```bash
scp database.db root@YOUR_VPS_IP:/root/bots/uploads/
scp root@YOUR_VPS_IP:/root/bots/downloads/file.db ./
```

#### **Mac/Linux Terminal**
```bash
scp database.db root@YOUR_VPS_IP:/root/bots/uploads/
scp root@YOUR_VPS_IP:/root/bots/downloads/file.db ~/Downloads/
```

#### **Windows PowerShell**
```powershell
scp database.db root@YOUR_VPS_IP:/root/bots/uploads/
scp root@YOUR_VPS_IP:/root/bots/downloads/file.db C:\Users\YourName\Downloads\
```

#### **Custom SSH Port**
```bash
scp -P 2222 database.db root@YOUR_VPS_IP:/root/bots/uploads/
scp -P 2222 root@YOUR_VPS_IP:/root/bots/downloads/file.db ./
```

---

## 🗂️ **File Locations**

```
/root/bots/
├── bot1/
│   ├── data/
│   │   └── database.db          ← Active database
│   │   └── database.db.backup.* ← Auto backups
│   ├── main.py
│   ├── .env
│   └── venv/
├── bot2/
│   └── data/
│       └── database.db
├── downloads/                    ← Download from here
│   ├── bot1_database_*.db
│   ├── bot2_database_*.db
│   └── all_databases_*.zip
├── uploads/                      ← Upload to here
│   └── (temporary files)
├── backups/                      ← Auto backups (Option 11)
│   └── 20260125_143022/
│       ├── bot1_database.db
│       └── bot2_database.db
└── manage.sh                     ← The script
```

---

## 🎓 **Database Management Workflow**

### **Daily Workflow:**
```
Check Status (4) → View Resources
```

### **Before Major Changes:**
```
Download Database (14 or 16) → Make Changes → Test
```

### **After Bot Update:**
```
Git Pull (9 or 10) → Check Status (4) → View Logs (5)
```

### **Weekly Backup:**
```
Download ALL Databases (16) → Save to safe location
```

### **Restore Process:**
```
Upload Database (15) → Auto-restart → Verify (5)
```

---

## 💡 **Pro Tips**

### **Tip 1: Automatic Backups**
Before uploading a new database, the old one is automatically backed up:
```
/root/bots/bot1/data/database.db.backup.20260125_143022
```

### **Tip 2: Quick Download All**
Option 16 creates a ZIP with all databases - perfect for weekly backups!

### **Tip 3: Database Info**
Option 17 shows table counts - great for verifying data integrity!

### **Tip 4: Safe Uploads**
The upload process (Option 15) automatically:
- Backs up existing database
- Stops the bot
- Installs new database
- Restarts the bot
- Cleans up temp files

### **Tip 5: Naming Convention**
Downloaded files include timestamp:
```
bot1_database_20260125_143022.db
```
Easy to organize!

---

## 🔍 **Troubleshooting**

### **Problem: Database not found when downloading**

**Solution:**
```bash
./manage.sh → 17 (View database info)
# Check if database exists
# Path should be: /root/bots/bot1/data/database.db
```

---

### **Problem: Upload file not appearing**

**Check:**
```bash
ls -lh /root/bots/uploads/
# Make sure file was uploaded correctly
```

---

### **Problem: Can't see table information**

**Install sqlite3:**
```bash
apt install sqlite3
./manage.sh → 17 (View database info)
# Now you'll see tables and row counts!
```

---

### **Problem: Bot won't start after database upload**

**Check:**
```bash
./manage.sh → 5 (View logs)
# Look for database errors
# Verify database format is correct
```

---

## 📊 **Resource Monitoring (Enhanced)**

### **Option 4 - Status Display:**
```
BOT             STATUS       CPU      MEMORY     UPTIME      
───────────────────────────────────────────────────────────
bot1            Running      2.3%     145MB      2-04:32:10
bot2            Running      1.8%     132MB      1-18:20:45
───────────────────────────────────────────────────────────
TOTAL                        4.1%     277MB

System Overview:
Total CPU Usage: 12.5%
Memory: Used: 1250MB / Total: 2048MB (61.0%)
Disk: Used: 8.5G / Total: 25G (34%)
```

### **Option 13 - Live Monitor:**
Updates every 3 seconds with:
- System CPU, Memory, Disk, Load Average
- Per-bot PID, CPU%, Memory, Uptime
- Real-time changes

---

## 🎯 **Quick Reference Card**

```
╔════════════════════════════════════════════════╗
║         DATABASE QUICK COMMANDS                ║
╠════════════════════════════════════════════════╣
║ Download one DB        → Option 14             ║
║ Upload one DB          → Option 15             ║
║ Download all (ZIP)     → Option 16             ║
║ Check DB info          → Option 17             ║
║                                                ║
║ Before upload (phone):                         ║
║   scp database.db root@VPS:/root/bots/uploads/ ║
║                                                ║
║ After download (phone):                        ║
║   scp root@VPS:/path/to/file.db ./             ║
╚════════════════════════════════════════════════╝
```

---

## 🔐 **Security Best Practices**

1. **Regular Backups**: Use Option 16 weekly
2. **Test Uploads**: Upload to test bot first
3. **Keep Local Copies**: Always download before major changes
4. **Verify After Upload**: Check logs (Option 5) after database upload
5. **Monitor Resources**: Use Option 13 after uploads

---

## 🚀 **Getting Started Checklist**

- [ ] Install script on VPS
- [ ] Make executable (`chmod +x manage.sh`)
- [ ] Test Option 4 (Status check)
- [ ] Download database (Option 14 or 16)
- [ ] Save backup to safe location
- [ ] Practice upload process with test database
- [ ] Set up weekly backup routine

---

## 📞 **Support & Tips**

### **Create Alias for Quick Access:**
```bash
echo 'alias bots="cd /root/bots && ./manage.sh"' >> ~/.bashrc
source ~/.bashrc
```

Now just type: `bots` ✨

### **Install sqlite3 for Full Database Info:**
```bash
apt update
apt install sqlite3
```

### **Check Disk Space Before Backups:**
```bash
df -h
# Make sure you have enough space for backups!
```

---

## 🎉 **What's New in This Version?**

✨ **Database Download** - Download individual or all databases
✨ **Database Upload** - Upload and auto-install with safety backups  
✨ **Database Info** - View size, tables, row counts
✨ **Auto Backup** - Old database backed up before upload
✨ **Auto Restart** - Bot restarts automatically after upload
✨ **ZIP Archive** - Download all databases in one file
✨ **Smart Cleanup** - Temporary files removed automatically

---

**You now have COMPLETE control over your bots AND their data! 🎊**

Run it:
```bash
cd /root/bots
./manage.sh
```

Or with alias:
```bash
bots
```

**Happy Bot & Database Managing! 🤖📊✨**
