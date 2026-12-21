#!/bin/bash

# ═══════════════════════════════════════════════════════════
#              TELEGRAM BOTS MASTER CONTROL
#                    by FLASH Technology
#                  Enhanced with Resource Monitor
# ═══════════════════════════════════════════════════════════

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
CYAN='\033[0;36m'
MAGENTA='\033[0;35m'
NC='\033[0m'

BOTS_DIR="/root/bots"

# ═══════════════════════════════════════════════════════════
#                    MENU DISPLAY
# ═══════════════════════════════════════════════════════════

show_menu() {
    clear
    echo -e "${MAGENTA}"
    echo "╔═══════════════════════════════════════════════════════════╗"
    echo "║                                                           ║"
    echo "║          🤖 TELEGRAM BOTS MASTER CONTROL 🤖              ║"
    echo "║                                                           ║"
    echo "╚═══════════════════════════════════════════════════════════╝"
    echo -e "${NC}"
    echo ""
    echo -e "${CYAN}┌─ BOT CONTROL ─────────────────────────────────────────┐${NC}"
    echo -e "${GREEN}  1.${NC} 🚀 Start all bots"
    echo -e "${GREEN}  2.${NC} ⏹️  Stop all bots"
    echo -e "${GREEN}  3.${NC} 🔄 Restart all bots"
    echo -e "${GREEN}  4.${NC} 📊 Check status with resource usage"
    echo -e "${GREEN}  5.${NC} 📋 View logs (specific bot)"
    echo -e "${CYAN}└───────────────────────────────────────────────────────┘${NC}"
    echo ""
    echo -e "${CYAN}┌─ INDIVIDUAL BOT CONTROL ──────────────────────────────┐${NC}"
    echo -e "${GREEN}  6.${NC} 🎯 Start individual bot"
    echo -e "${GREEN}  7.${NC} 🛑 Stop individual bot"
    echo -e "${GREEN}  8.${NC} ♻️  Restart individual bot"
    echo -e "${GREEN}  9.${NC} 🔽 Git pull individual bot"
    echo -e "${CYAN}└───────────────────────────────────────────────────────┘${NC}"
    echo ""
    echo -e "${CYAN}┌─ UPDATES & MAINTENANCE ───────────────────────────────┐${NC}"
    echo -e "${BLUE} 10.${NC} 🔽 Update ALL from GitHub (pull + restart)"
    echo -e "${BLUE} 11.${NC} 💾 Backup all databases"
    echo -e "${BLUE} 12.${NC} 🗑️  Clean up duplicate screens"
    echo -e "${BLUE} 13.${NC} 📈 Detailed resource monitor (live)"
    echo -e "${CYAN}└───────────────────────────────────────────────────────┘${NC}"
    echo ""
    echo -e "${CYAN}┌─ DATABASE MANAGEMENT ─────────────────────────────────┐${NC}"
    echo -e "${MAGENTA} 14.${NC} 📥 Download database (individual bot)"
    echo -e "${MAGENTA} 15.${NC} 📤 Upload database (individual bot)"
    echo -e "${MAGENTA} 16.${NC} 📦 Download ALL databases (zip file)"
    echo -e "${MAGENTA} 17.${NC} 🔍 View database info"
    echo -e "${CYAN}└───────────────────────────────────────────────────────┘${NC}"
    echo ""
    echo -e "${CYAN}┌─ BOT MANAGEMENT ──────────────────────────────────────┐${NC}"
    echo -e "${YELLOW} 18.${NC} ➕ Add new bot (guided setup)"
    echo -e "${YELLOW} 19.${NC} 📝 Edit bot .env file"
    echo -e "${YELLOW} 20.${NC} 🔧 Install/Update requirements only"
    echo -e "${CYAN}└───────────────────────────────────────────────────────┘${NC}"
    echo ""
    echo -e "${RED}  0.${NC} 🚪 Exit"
    echo ""
    echo -e "${CYAN}═══════════════════════════════════════════════════════════${NC}"
    echo -n "Choose option: "
}

# ═══════════════════════════════════════════════════════════
#                    HELPER FUNCTIONS
# ═══════════════════════════════════════════════════════════

get_bot_dirs() {
    find "$BOTS_DIR" -maxdepth 1 -type d -name "bot*" | sort
}

select_bot() {
    clear
    echo -e "${CYAN}═══════════════════════════════════════════════════════════${NC}"
    echo -e "${GREEN}SELECT A BOT${NC}"
    echo -e "${CYAN}═══════════════════════════════════════════════════════════${NC}\n"
    
    bots=($(get_bot_dirs))
    
    if [ ${#bots[@]} -eq 0 ]; then
        echo -e "${RED}❌ No bots found!${NC}"
        read -p "Press Enter to continue..."
        return 1
    fi
    
    for i in "${!bots[@]}"; do
        bot_name=$(basename "${bots[$i]}")
        if screen -list | grep -q "$bot_name"; then
            status="${GREEN}●${NC} Running"
        else
            status="${RED}●${NC} Stopped"
        fi
        echo -e "  $((i+1)). $bot_name $status"
    done
    
    echo ""
    echo -n "Choose bot number (or 0 to cancel): "
    read choice
    
    if [ "$choice" -eq 0 ] 2>/dev/null; then
        return 1
    fi
    
    if [ "$choice" -ge 1 ] && [ "$choice" -le "${#bots[@]}" ] 2>/dev/null; then
        SELECTED_BOT=$(basename "${bots[$((choice-1))]}")
        SELECTED_BOT_PATH="${bots[$((choice-1))]}"
        return 0
    else
        echo -e "${RED}Invalid choice!${NC}"
        sleep 2
        return 1
    fi
}

# Get process info for a bot
get_bot_pid() {
    local bot_name="$1"
    screen -ls | grep "$bot_name" | awk '{print $1}' | cut -d. -f1 | head -n 1
}

get_process_info() {
    local pid="$1"
    if [ -z "$pid" ]; then
        echo "N/A|N/A|N/A"
        return
    fi
    
    # Get CPU, Memory, and uptime
    if ps -p "$pid" > /dev/null 2>&1; then
        local cpu=$(ps -p "$pid" -o %cpu --no-headers | xargs)
        local mem=$(ps -p "$pid" -o %mem --no-headers | xargs)
        local rss=$(ps -p "$pid" -o rss --no-headers | xargs)
        local mem_mb=$((rss / 1024))
        local etime=$(ps -p "$pid" -o etime --no-headers | xargs)
        echo "${cpu}%|${mem_mb}MB|${etime}"
    else
        echo "N/A|N/A|N/A"
    fi
}

# ═══════════════════════════════════════════════════════════
#                    1. START ALL BOTS
# ═══════════════════════════════════════════════════════════

start_all() {
    clear
    echo -e "${GREEN}🚀 Starting all bots...${NC}\n"
    
    count=0
    for bot_path in $(get_bot_dirs); do
        bot_name=$(basename "$bot_path")
        
        if screen -list | grep -q "\\.$bot_name"; then
            echo -e "${YELLOW}⚠️  $bot_name already running${NC}"
        else
            screen -dmS "$bot_name" bash -c "cd $bot_path && source venv/bin/activate && python3 main.py"
            sleep 1
            
            if screen -list | grep -q "\\.$bot_name"; then
                echo -e "${GREEN}✅ $bot_name started${NC}"
                ((count++))
            else
                echo -e "${RED}❌ $bot_name failed to start${NC}"
            fi
        fi
    done
    
    echo -e "\n${GREEN}Started $count bot(s)${NC}"
    read -p "Press Enter to continue..."
}

# ═══════════════════════════════════════════════════════════
#                    2. STOP ALL BOTS
# ═══════════════════════════════════════════════════════════

stop_all() {
    clear
    echo -e "${YELLOW}⏹️  Stopping all bots...${NC}\n"
    
    count=0
    for bot_path in $(get_bot_dirs); do
        bot_name=$(basename "$bot_path")
        
        if screen -list | grep -q "\\.$bot_name"; then
            screen -S "$bot_name" -X quit 2>/dev/null
            echo -e "${YELLOW}⏹️  $bot_name stopped${NC}"
            ((count++))
        else
            echo -e "${BLUE}ℹ️  $bot_name not running${NC}"
        fi
    done
    
    echo -e "\n${GREEN}Stopped $count bot(s)${NC}"
    read -p "Press Enter to continue..."
}

# ═══════════════════════════════════════════════════════════
#                    3. RESTART ALL BOTS
# ═══════════════════════════════════════════════════════════

restart_all() {
    clear
    echo -e "${CYAN}🔄 Restarting all bots...${NC}\n"
    
    # Stop all
    for bot_path in $(get_bot_dirs); do
        bot_name=$(basename "$bot_path")
        screen -S "$bot_name" -X quit 2>/dev/null
        echo -e "${YELLOW}⏹️  $bot_name stopped${NC}"
    done
    
    echo -e "\n${BLUE}Waiting 3 seconds...${NC}"
    sleep 3
    
    # Start all
    echo ""
    count=0
    for bot_path in $(get_bot_dirs); do
        bot_name=$(basename "$bot_path")
        screen -dmS "$bot_name" bash -c "cd $bot_path && source venv/bin/activate && python3 main.py"
        sleep 1
        
        if screen -list | grep -q "\\.$bot_name"; then
            echo -e "${GREEN}✅ $bot_name restarted${NC}"
            ((count++))
        else
            echo -e "${RED}❌ $bot_name failed to restart${NC}"
        fi
    done
    
    echo -e "\n${GREEN}Restarted $count bot(s)${NC}"
    read -p "Press Enter to continue..."
}

# ═══════════════════════════════════════════════════════════
#                    4. CHECK STATUS WITH RESOURCES
# ═══════════════════════════════════════════════════════════

check_status() {
    clear
    echo -e "${CYAN}═══════════════════════════════════════════════════════════${NC}"
    echo -e "${GREEN}📊 BOT STATUS & RESOURCE USAGE${NC}"
    echo -e "${CYAN}═══════════════════════════════════════════════════════════${NC}\n"
    
    printf "%-15s %-12s %-8s %-10s %-12s\n" "BOT" "STATUS" "CPU" "MEMORY" "UPTIME"
    echo -e "${CYAN}───────────────────────────────────────────────────────────${NC}"
    
    running=0
    stopped=0
    total_cpu=0
    total_mem=0
    
    for bot_path in $(get_bot_dirs); do
        bot_name=$(basename "$bot_path")
        
        if screen -list | grep -q "\\.$bot_name"; then
            pid=$(get_bot_pid "$bot_name")
            info=$(get_process_info "$pid")
            cpu=$(echo "$info" | cut -d'|' -f1)
            mem=$(echo "$info" | cut -d'|' -f2)
            uptime=$(echo "$info" | cut -d'|' -f3)
            
            printf "${GREEN}%-15s %-12s %-8s %-10s %-12s${NC}\n" \
                "$bot_name" "Running" "$cpu" "$mem" "$uptime"
            
            # Add to totals (remove % and MB for calculation)
            cpu_num=$(echo "$cpu" | sed 's/%//')
            mem_num=$(echo "$mem" | sed 's/MB//')
            if [[ "$cpu_num" =~ ^[0-9.]+$ ]]; then
                total_cpu=$(echo "$total_cpu + $cpu_num" | bc 2>/dev/null || echo "$total_cpu")
            fi
            if [[ "$mem_num" =~ ^[0-9]+$ ]]; then
                total_mem=$((total_mem + mem_num))
            fi
            
            ((running++))
        else
            printf "${RED}%-15s %-12s %-8s %-10s %-12s${NC}\n" \
                "$bot_name" "Stopped" "-" "-" "-"
            ((stopped++))
        fi
    done
    
    total=$((running + stopped))
    
    echo -e "${CYAN}───────────────────────────────────────────────────────────${NC}"
    printf "%-15s %-12s %-8s %-10s\n" "TOTAL" "" "${total_cpu}%" "${total_mem}MB"
    echo ""
    echo -e "${GREEN}Running:${NC} $running | ${RED}Stopped:${NC} $stopped | ${BLUE}Total:${NC} $total"
    echo -e "${CYAN}═══════════════════════════════════════════════════════════${NC}"
    
    # System overview
    echo -e "\n${YELLOW}System Overview:${NC}"
    echo -e "${CYAN}───────────────────────────────────────────────────────────${NC}"
    
    # CPU usage
    cpu_usage=$(top -bn1 | grep "Cpu(s)" | sed "s/.*, *\([0-9.]*\)%* id.*/\1/" | awk '{print 100 - $1}')
    echo -e "Total CPU Usage: ${BLUE}${cpu_usage}%${NC}"
    
    # Memory usage
    mem_info=$(free -m | awk 'NR==2{printf "Used: %sMB / Total: %sMB (%.1f%%)", $3,$2,$3*100/$2 }')
    echo -e "Memory: ${BLUE}${mem_info}${NC}"
    
    # Disk usage
    disk_usage=$(df -h / | awk 'NR==2{printf "Used: %s / Total: %s (%s)", $3,$2,$5}')
    echo -e "Disk: ${BLUE}${disk_usage}${NC}"
    
    echo ""
    read -p "Press Enter to continue..."
}

# ═══════════════════════════════════════════════════════════
#                    5. VIEW LOGS
# ═══════════════════════════════════════════════════════════

view_logs() {
    if select_bot; then
        clear
        echo -e "${BLUE}📋 Attaching to $SELECTED_BOT logs...${NC}"
        echo -e "${YELLOW}Press Ctrl+A then D to detach (keep bot running)${NC}"
        echo -e "${RED}Press Ctrl+C to stop the bot${NC}\n"
        sleep 3
        screen -r "$SELECTED_BOT"
    fi
}

# ═══════════════════════════════════════════════════════════
#                    6. START INDIVIDUAL BOT
# ═══════════════════════════════════════════════════════════

start_individual() {
    if select_bot; then
        clear
        echo -e "${GREEN}🚀 Starting $SELECTED_BOT...${NC}\n"
        
        if screen -list | grep -q "\\.$SELECTED_BOT"; then
            echo -e "${YELLOW}⚠️  $SELECTED_BOT is already running${NC}"
        else
            screen -dmS "$SELECTED_BOT" bash -c "cd $SELECTED_BOT_PATH && source venv/bin/activate && python3 main.py"
            sleep 1
            
            if screen -list | grep -q "\\.$SELECTED_BOT"; then
                echo -e "${GREEN}✅ $SELECTED_BOT started successfully${NC}"
            else
                echo -e "${RED}❌ $SELECTED_BOT failed to start${NC}"
            fi
        fi
        
        read -p "Press Enter to continue..."
    fi
}

# ═══════════════════════════════════════════════════════════
#                    7. STOP INDIVIDUAL BOT
# ═══════════════════════════════════════════════════════════

stop_individual() {
    if select_bot; then
        clear
        echo -e "${YELLOW}⏹️  Stopping $SELECTED_BOT...${NC}\n"
        
        if screen -list | grep -q "\\.$SELECTED_BOT"; then
            screen -S "$SELECTED_BOT" -X quit 2>/dev/null
            echo -e "${GREEN}✅ $SELECTED_BOT stopped${NC}"
        else
            echo -e "${BLUE}ℹ️  $SELECTED_BOT is not running${NC}"
        fi
        
        read -p "Press Enter to continue..."
    fi
}

# ═══════════════════════════════════════════════════════════
#                    8. RESTART INDIVIDUAL BOT
# ═══════════════════════════════════════════════════════════

restart_individual() {
    if select_bot; then
        clear
        echo -e "${CYAN}🔄 Restarting $SELECTED_BOT...${NC}\n"
        
        # Stop if running
        if screen -list | grep -q "\\.$SELECTED_BOT"; then
            screen -S "$SELECTED_BOT" -X quit 2>/dev/null
            echo -e "${YELLOW}⏹️  $SELECTED_BOT stopped${NC}"
        fi
        
        echo -e "${BLUE}Waiting 2 seconds...${NC}"
        sleep 2
        
        # Start
        screen -dmS "$SELECTED_BOT" bash -c "cd $SELECTED_BOT_PATH && source venv/bin/activate && python3 main.py"
        sleep 1
        
        if screen -list | grep -q "\\.$SELECTED_BOT"; then
            echo -e "${GREEN}✅ $SELECTED_BOT restarted successfully${NC}"
        else
            echo -e "${RED}❌ $SELECTED_BOT failed to restart${NC}"
        fi
        
        read -p "Press Enter to continue..."
    fi
}

# ═══════════════════════════════════════════════════════════
#                    9. GIT PULL INDIVIDUAL BOT
# ═══════════════════════════════════════════════════════════

git_pull_individual() {
    if select_bot; then
        clear
        echo -e "${BLUE}🔽 Updating $SELECTED_BOT from GitHub...${NC}\n"
        
        # Stop bot
        if screen -list | grep -q "\\.$SELECTED_BOT"; then
            screen -S "$SELECTED_BOT" -X quit 2>/dev/null
            echo -e "${YELLOW}⏹️  Stopped $SELECTED_BOT${NC}"
        fi
        
        # Pull updates
        cd "$SELECTED_BOT_PATH"
        echo -e "${BLUE}📥 Pulling from GitHub...${NC}"
        git pull
        
        if [ $? -eq 0 ]; then
            echo -e "${GREEN}✅ Code updated${NC}"
        else
            echo -e "${RED}❌ Git pull failed${NC}"
            read -p "Press Enter to continue..."
            return
        fi
        
        # Update requirements
        echo -e "${BLUE}📦 Updating requirements...${NC}"
        source venv/bin/activate
        pip install -r requirements.txt --upgrade --quiet
        
        if [ $? -eq 0 ]; then
            echo -e "${GREEN}✅ Requirements updated${NC}"
        else
            echo -e "${YELLOW}⚠️  Requirements update had issues${NC}"
        fi
        
        # Ask to restart
        echo ""
        read -p "Restart $SELECTED_BOT now? (y/n): " restart_choice
        
        if [[ "$restart_choice" =~ ^[Yy]$ ]]; then
            screen -dmS "$SELECTED_BOT" bash -c "cd $SELECTED_BOT_PATH && source venv/bin/activate && python3 main.py"
            sleep 2
            
            if screen -list | grep -q "\\.$SELECTED_BOT"; then
                echo -e "${GREEN}✅ $SELECTED_BOT restarted successfully${NC}"
            else
                echo -e "${RED}❌ $SELECTED_BOT failed to restart${NC}"
            fi
        fi
        
        read -p "Press Enter to continue..."
    fi
}

# ═══════════════════════════════════════════════════════════
#                    10. UPDATE ALL FROM GITHUB
# ═══════════════════════════════════════════════════════════

update_all() {
    clear
    echo -e "${BLUE}🔽 Updating all bots from GitHub...${NC}\n"
    
    for bot_path in $(get_bot_dirs); do
        bot_name=$(basename "$bot_path")
        echo -e "${CYAN}━━━ Updating $bot_name ━━━${NC}"
        
        # Stop bot
        if screen -list | grep -q "\\.$bot_name"; then
            screen -S "$bot_name" -X quit 2>/dev/null
            echo -e "${YELLOW}⏹️  Stopped $bot_name${NC}"
        fi
        
        # Pull updates
        cd "$bot_path"
        echo -e "${BLUE}📥 Pulling from GitHub...${NC}"
        git pull
        
        if [ $? -eq 0 ]; then
            echo -e "${GREEN}✅ Code updated${NC}"
        else
            echo -e "${RED}❌ Git pull failed${NC}"
            continue
        fi
        
        # Update requirements
        echo -e "${BLUE}📦 Updating requirements...${NC}"
        source venv/bin/activate
        pip install -r requirements.txt --upgrade --quiet
        
        if [ $? -eq 0 ]; then
            echo -e "${GREEN}✅ Requirements updated${NC}"
        else
            echo -e "${YELLOW}⚠️  Requirements update had issues${NC}"
        fi
        
        # Restart bot
        screen -dmS "$bot_name" bash -c "cd $bot_path && source venv/bin/activate && python3 main.py"
        sleep 2
        
        if screen -list | grep -q "\\.$bot_name"; then
            echo -e "${GREEN}✅ $bot_name restarted successfully${NC}"
        else
            echo -e "${RED}❌ $bot_name failed to restart${NC}"
        fi
        
        echo ""
    done
    
    echo -e "${GREEN}Update complete!${NC}"
    read -p "Press Enter to continue..."
}

# ═══════════════════════════════════════════════════════════
#                    11. BACKUP DATABASES
# ═══════════════════════════════════════════════════════════

backup_databases() {
    clear
    backup_dir="/root/bots/backups/$(date +%Y%m%d_%H%M%S)"
    mkdir -p "$backup_dir"
    
    echo -e "${BLUE}💾 Backing up databases...${NC}\n"
    
    count=0
    for bot_path in $(get_bot_dirs); do
        bot_name=$(basename "$bot_path")
        db_file="$bot_path/data/database.db"
        
        if [ -f "$db_file" ]; then
            cp "$db_file" "$backup_dir/${bot_name}_database.db"
            size=$(du -h "$db_file" | cut -f1)
            echo -e "${GREEN}✅ $bot_name${NC} - $size backed up"
            ((count++))
        else
            echo -e "${YELLOW}⚠️  $bot_name${NC} - No database found"
        fi
    done
    
    echo -e "\n${GREEN}Backed up $count database(s)${NC}"
    echo -e "${CYAN}Location:${NC} $backup_dir"
    echo ""
    read -p "Press Enter to continue..."
}

# ═══════════════════════════════════════════════════════════
#                    12. CLEAN DUPLICATE SCREENS
# ═══════════════════════════════════════════════════════════

clean_screens() {
    clear
    echo -e "${YELLOW}🗑️  Cleaning up duplicate screens...${NC}\n"
    
    cleaned=0
    for bot_path in $(get_bot_dirs); do
        bot_name=$(basename "$bot_path")
        
        # Count screens for this bot
        count=$(screen -ls | grep -c "$bot_name" 2>/dev/null || echo "0")
        
        if [ "$count" -gt 0 ]; then
            # Kill all screens for this bot
            screen -ls | grep "$bot_name" | cut -d. -f1 | awk '{print $1}' | while read sid; do
                screen -S "$sid" -X quit 2>/dev/null
            done
            echo -e "${GREEN}✅ Cleaned $count screen(s) for $bot_name${NC}"
            ((cleaned+=$count))
        fi
    done
    
    if [ $cleaned -eq 0 ]; then
        echo -e "${BLUE}ℹ️  No duplicate screens found${NC}"
    else
        echo -e "\n${GREEN}Cleaned $cleaned screen(s) total${NC}"
    fi
    
    echo ""
    read -p "Press Enter to continue..."
}

# ═══════════════════════════════════════════════════════════
#                    13. DETAILED RESOURCE MONITOR
# ═══════════════════════════════════════════════════════════

resource_monitor() {
    clear
    echo -e "${CYAN}═══════════════════════════════════════════════════════════${NC}"
    echo -e "${GREEN}📈 LIVE RESOURCE MONITOR${NC}"
    echo -e "${CYAN}═══════════════════════════════════════════════════════════${NC}"
    echo -e "${YELLOW}Press Ctrl+C to exit${NC}\n"
    
    sleep 2
    
    while true; do
        clear
        echo -e "${CYAN}═══════════════════════════════════════════════════════════${NC}"
        echo -e "${GREEN}📈 LIVE RESOURCE MONITOR - $(date '+%Y-%m-%d %H:%M:%S')${NC}"
        echo -e "${CYAN}═══════════════════════════════════════════════════════════${NC}\n"
        
        # System resources
        echo -e "${YELLOW}SYSTEM RESOURCES:${NC}"
        echo -e "${CYAN}───────────────────────────────────────────────────────────${NC}"
        
        # CPU
        cpu_usage=$(top -bn1 | grep "Cpu(s)" | sed "s/.*, *\([0-9.]*\)%* id.*/\1/" | awk '{print 100 - $1}')
        echo -e "CPU Usage: ${BLUE}${cpu_usage}%${NC}"
        
        # Memory
        free -m | awk 'NR==2{printf "Memory: Used: %sMB / Total: %sMB (%.1f%%)\n", $3,$2,$3*100/$2 }'
        
        # Disk
        df -h / | awk 'NR==2{printf "Disk: Used: %s / Total: %s (%s)\n", $3,$2,$5}'
        
        # Load average
        uptime | awk -F'load average:' '{print "Load Average:" $2}'
        
        echo ""
        echo -e "${YELLOW}BOT PROCESSES:${NC}"
        echo -e "${CYAN}───────────────────────────────────────────────────────────${NC}"
        printf "%-15s %-8s %-8s %-10s %-10s %-12s\n" "BOT" "PID" "CPU%" "MEM%" "MEM(MB)" "UPTIME"
        echo -e "${CYAN}───────────────────────────────────────────────────────────${NC}"
        
        for bot_path in $(get_bot_dirs); do
            bot_name=$(basename "$bot_path")
            
            if screen -list | grep -q "\\.$bot_name"; then
                pid=$(get_bot_pid "$bot_name")
                if [ -n "$pid" ] && ps -p "$pid" > /dev/null 2>&1; then
                    cpu=$(ps -p "$pid" -o %cpu --no-headers | xargs)
                    mem=$(ps -p "$pid" -o %mem --no-headers | xargs)
                    rss=$(ps -p "$pid" -o rss --no-headers | xargs)
                    mem_mb=$((rss / 1024))
                    uptime=$(ps -p "$pid" -o etime --no-headers | xargs)
                    
                    printf "${GREEN}%-15s %-8s %-8s %-10s %-10s %-12s${NC}\n" \
                        "$bot_name" "$pid" "$cpu" "$mem" "$mem_mb" "$uptime"
                fi
            else
                printf "${RED}%-15s %-8s %-8s %-10s %-10s %-12s${NC}\n" \
                    "$bot_name" "-" "-" "-" "-" "STOPPED"
            fi
        done
        
        echo -e "\n${CYAN}Refreshing in 3 seconds... (Ctrl+C to exit)${NC}"
        sleep 3
    done
}

# ═══════════════════════════════════════════════════════════
#                    14. DOWNLOAD DATABASE (INDIVIDUAL)
# ═══════════════════════════════════════════════════════════

download_database() {
    if select_bot; then
        clear
        echo -e "${BLUE}📥 Downloading database for $SELECTED_BOT...${NC}\n"
        
        db_file="$SELECTED_BOT_PATH/data/database.db"
        
        if [ ! -f "$db_file" ]; then
            echo -e "${RED}❌ Database not found at: $db_file${NC}"
            read -p "Press Enter to continue..."
            return
        fi
        
        # Create downloads directory
        download_dir="/root/bots/downloads"
        mkdir -p "$download_dir"
        
        # Create filename with timestamp
        timestamp=$(date +%Y%m%d_%H%M%S)
        output_file="$download_dir/${SELECTED_BOT}_database_${timestamp}.db"
        
        # Copy database
        cp "$db_file" "$output_file"
        
        if [ $? -eq 0 ]; then
            size=$(du -h "$output_file" | cut -f1)
            echo -e "${GREEN}✅ Database downloaded successfully!${NC}\n"
            echo -e "${CYAN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
            echo -e "${YELLOW}File Details:${NC}"
            echo -e "${CYAN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
            echo -e "  Bot:      ${GREEN}$SELECTED_BOT${NC}"
            echo -e "  Size:     ${BLUE}$size${NC}"
            echo -e "  Location: ${MAGENTA}$output_file${NC}"
            echo -e "${CYAN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}\n"
            
            echo -e "${YELLOW}📱 To download to your phone/computer:${NC}"
            echo -e "${CYAN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
            echo -e "1. Open a ${GREEN}NEW terminal${NC} on your phone/computer"
            echo -e "2. Run this command:\n"
            echo -e "${GREEN}   scp root@161.248.188.246:$output_file ./${NC}\n"
            echo -e "   ${BLUE}If using custom SSH port (e.g., 2222):${NC}\n"
            echo -e "${GREEN}   scp -P 2222 root@161.248.188.246:$output_file ./${NC}\n"
            echo -e "${CYAN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}\n"
            echo -e "${BLUE}💡 Tip: Replace 2222 with your actual SSH port if needed${NC}"
            echo -e "${BLUE}💡 The file will be downloaded to your current directory${NC}"
        else
            echo -e "${RED}❌ Failed to copy database${NC}"
        fi
        
        echo ""
        read -p "Press Enter to continue..."
    fi
}

# ═══════════════════════════════════════════════════════════
#                    15. UPLOAD DATABASE (INDIVIDUAL)
# ═══════════════════════════════════════════════════════════

upload_database() {
    if select_bot; then
        clear
        echo -e "${YELLOW}📤 Upload database for $SELECTED_BOT${NC}\n"
        
        db_file="$SELECTED_BOT_PATH/data/database.db"
        upload_dir="/root/bots/uploads"
        mkdir -p "$upload_dir"
        
        echo -e "${CYAN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
        echo -e "${YELLOW}📱 To upload from your phone/computer:${NC}"
        echo -e "${CYAN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
        echo -e "1. Open a ${GREEN}NEW terminal${NC} on your phone/computer"
        echo -e "2. Navigate to where your database file is"
        echo -e "3. Run this command:\n"
        echo -e "${GREEN}   scp database.db root@161.248.188.246:$upload_dir/${NC}\n"
        echo -e "   ${BLUE}If using custom SSH port (e.g., 2222):${NC}\n"
        echo -e "${GREEN}   scp -P 2222 database.db root@161.248.188.246:$upload_dir/${NC}\n"
        echo -e "${CYAN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}\n"
        echo -e "${BLUE}💡 Tip: Replace 2222 with your actual SSH port if needed${NC}\n"
        
        echo -e "${YELLOW}After uploading, press Enter to continue...${NC}"
        read
        
        # List uploaded files
        clear
        echo -e "${BLUE}📁 Files in upload directory:${NC}\n"
        
        if [ "$(ls -A $upload_dir 2>/dev/null)" ]; then
            ls -lh "$upload_dir"/*.db 2>/dev/null | awk '{print NR". "$9" ("$5")"}'
            
            echo ""
            echo -n "Select file number to install (or 0 to cancel): "
            read file_choice
            
            if [ "$file_choice" -eq 0 ] 2>/dev/null; then
                echo -e "${YELLOW}Upload cancelled${NC}"
                read -p "Press Enter to continue..."
                return
            fi
            
            selected_file=$(ls -1 "$upload_dir"/*.db 2>/dev/null | sed -n "${file_choice}p")
            
            if [ -z "$selected_file" ]; then
                echo -e "${RED}❌ Invalid selection${NC}"
                read -p "Press Enter to continue..."
                return
            fi
            
            # Backup existing database
            if [ -f "$db_file" ]; then
                backup_file="${db_file}.backup.$(date +%Y%m%d_%H%M%S)"
                cp "$db_file" "$backup_file"
                echo -e "${GREEN}✅ Existing database backed up to:${NC}"
                echo -e "   $backup_file\n"
            fi
            
            # Stop bot if running
            was_running=false
            if screen -list | grep -q "\\.$SELECTED_BOT"; then
                screen -S "$SELECTED_BOT" -X quit 2>/dev/null
                echo -e "${YELLOW}⏹️  Stopped $SELECTED_BOT${NC}"
                was_running=true
                sleep 2
            fi
            
            # Copy new database
            cp "$selected_file" "$db_file"
            
            if [ $? -eq 0 ]; then
                echo -e "${GREEN}✅ Database installed successfully!${NC}"
                
                # Restart bot if it was running
                if [ "$was_running" = true ]; then
                    echo -e "${BLUE}🔄 Restarting $SELECTED_BOT...${NC}"
                    screen -dmS "$SELECTED_BOT" bash -c "cd $SELECTED_BOT_PATH && source venv/bin/activate && python3 main.py"
                    sleep 2
                    
                    if screen -list | grep -q "\\.$SELECTED_BOT"; then
                        echo -e "${GREEN}✅ $SELECTED_BOT restarted${NC}"
                    else
                        echo -e "${RED}❌ Failed to restart $SELECTED_BOT${NC}"
                    fi
                fi
                
                # Clean up uploaded file
                rm "$selected_file"
                echo -e "${BLUE}🗑️  Cleaned up upload file${NC}"
            else
                echo -e "${RED}❌ Failed to install database${NC}"
            fi
        else
            echo -e "${YELLOW}⚠️  No files found in upload directory${NC}"
            echo -e "${BLUE}Please upload a file first using the scp command above${NC}"
        fi
        
        echo ""
        read -p "Press Enter to continue..."
    fi
}

# ═══════════════════════════════════════════════════════════
#                    16. DOWNLOAD ALL DATABASES (ZIP)
# ═══════════════════════════════════════════════════════════

download_all_databases() {
    clear
    echo -e "${BLUE}📦 Creating database archive...${NC}\n"
    
    download_dir="/root/bots/downloads"
    mkdir -p "$download_dir"
    
    timestamp=$(date +%Y%m%d_%H%M%S)
    zip_file="$download_dir/all_databases_${timestamp}.zip"
    
    # Create temporary directory for collection
    temp_dir="$download_dir/temp_$$"
    mkdir -p "$temp_dir"
    
    count=0
    for bot_path in $(get_bot_dirs); do
        bot_name=$(basename "$bot_path")
        db_file="$bot_path/data/database.db"
        
        if [ -f "$db_file" ]; then
            cp "$db_file" "$temp_dir/${bot_name}_database.db"
            size=$(du -h "$db_file" | cut -f1)
            echo -e "${GREEN}✅ $bot_name${NC} - $size"
            ((count++))
        else
            echo -e "${YELLOW}⚠️  $bot_name${NC} - No database found"
        fi
    done
    
    if [ $count -eq 0 ]; then
        echo -e "\n${RED}❌ No databases found!${NC}"
        rm -rf "$temp_dir"
        read -p "Press Enter to continue..."
        return
    fi
    
    # Create zip file
    echo -e "\n${BLUE}Creating ZIP archive...${NC}"
    cd "$temp_dir"
    zip -q "$zip_file" *.db
    cd - > /dev/null
    
    # Clean up temp directory
    rm -rf "$temp_dir"
    
    if [ -f "$zip_file" ]; then
        zip_size=$(du -h "$zip_file" | cut -f1)
        echo -e "${GREEN}✅ Archive created successfully!${NC}\n"
        echo -e "${CYAN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
        echo -e "${YELLOW}Archive Details:${NC}"
        echo -e "${CYAN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
        echo -e "  Databases: ${GREEN}$count${NC}"
        echo -e "  Size:      ${BLUE}$zip_size${NC}"
        echo -e "  Location:  ${MAGENTA}$zip_file${NC}"
        echo -e "${CYAN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}\n"
        
        echo -e "${YELLOW}📱 To download to your phone/computer:${NC}"
        echo -e "${CYAN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
        echo -e "1. Open a ${GREEN}NEW terminal${NC} on your phone/computer"
        echo -e "2. Run this command:\n"
        echo -e "${GREEN}   scp root@161.248.188.246:$zip_file ./${NC}\n"
        echo -e "   ${BLUE}If using custom SSH port (e.g., 2222):${NC}\n"
        echo -e "${GREEN}   scp -P 2222 root@161.248.188.246:$zip_file ./${NC}\n"
        echo -e "${CYAN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}\n"
        echo -e "${BLUE}💡 Tip: Replace 2222 with your actual SSH port if needed${NC}"
        echo -e "${BLUE}💡 Extract the ZIP to get individual database files${NC}"
    else
        echo -e "${RED}❌ Failed to create archive${NC}"
    fi
    
    echo ""
    read -p "Press Enter to continue..."
}

# ═══════════════════════════════════════════════════════════
#                    17. VIEW DATABASE INFO
# ═══════════════════════════════════════════════════════════

view_database_info() {
    if select_bot; then
        clear
        echo -e "${CYAN}═══════════════════════════════════════════════════════════${NC}"
        echo -e "${GREEN}🔍 DATABASE INFO: $SELECTED_BOT${NC}"
        echo -e "${CYAN}═══════════════════════════════════════════════════════════${NC}\n"
        
        db_file="$SELECTED_BOT_PATH/data/database.db"
        
        if [ ! -f "$db_file" ]; then
            echo -e "${RED}❌ Database not found at: $db_file${NC}"
            read -p "Press Enter to continue..."
            return
        fi
        
        # File info
        size=$(du -h "$db_file" | cut -f1)
        modified=$(stat -c %y "$db_file" 2>/dev/null || stat -f %Sm "$db_file" 2>/dev/null)
        
        echo -e "${YELLOW}File Information:${NC}"
        echo -e "${CYAN}───────────────────────────────────────────────────────────${NC}"
        echo -e "  Path:     ${MAGENTA}$db_file${NC}"
        echo -e "  Size:     ${BLUE}$size${NC}"
        echo -e "  Modified: ${GREEN}$modified${NC}"
        
        # Try to get table info (requires sqlite3)
        if command -v sqlite3 &> /dev/null; then
            echo -e "\n${YELLOW}Database Tables:${NC}"
            echo -e "${CYAN}───────────────────────────────────────────────────────────${NC}"
            
            tables=$(sqlite3 "$db_file" ".tables" 2>/dev/null)
            if [ -n "$tables" ]; then
                echo -e "${GREEN}$tables${NC}"
                
                echo -e "\n${YELLOW}Table Row Counts:${NC}"
                echo -e "${CYAN}───────────────────────────────────────────────────────────${NC}"
                
                for table in $tables; do
                    count=$(sqlite3 "$db_file" "SELECT COUNT(*) FROM $table;" 2>/dev/null)
                    if [ -n "$count" ]; then
                        printf "  %-20s ${BLUE}%s${NC} rows\n" "$table:" "$count"
                    fi
                done
            else
                echo -e "${YELLOW}Unable to read table information${NC}"
            fi
        else
            echo -e "\n${YELLOW}💡 Install sqlite3 to view table information:${NC}"
            echo -e "${BLUE}   apt install sqlite3${NC}"
        fi
        
        echo ""
        read -p "Press Enter to continue..."
    fi
}

# ═══════════════════════════════════════════════════════════
#                    18. ADD NEW BOT
# ═══════════════════════════════════════════════════════════

add_new_bot() {
    clear
    echo -e "${CYAN}═══════════════════════════════════════════════════════════${NC}"
    echo -e "${GREEN}➕ ADD NEW BOT - GUIDED SETUP${NC}"
    echo -e "${CYAN}═══════════════════════════════════════════════════════════${NC}\n"
    
    echo -n "Enter bot name (e.g., bot3): "
    read bot_name
    
    # Validate bot name
    if [[ ! "$bot_name" =~ ^bot[0-9]+$ ]]; then
        echo -e "${RED}❌ Bot name must be in format: bot1, bot2, bot3, etc.${NC}"
        read -p "Press Enter to continue..."
        return
    fi
    
    bot_path="$BOTS_DIR/$bot_name"
    
    if [ -d "$bot_path" ]; then
        echo -e "${RED}❌ Error: $bot_name already exists!${NC}"
        read -p "Press Enter to continue..."
        return
    fi
    
    echo -n "Enter GitHub repo URL: "
    read repo_url
    
    if [ -z "$repo_url" ]; then
        echo -e "${RED}❌ Repository URL cannot be empty!${NC}"
        read -p "Press Enter to continue..."
        return
    fi
    
    echo -e "\n${BLUE}📥 Cloning repository...${NC}"
    cd "$BOTS_DIR"
    git clone "$repo_url" "$bot_name"
    
    if [ $? -ne 0 ]; then
        echo -e "${RED}❌ Failed to clone repository!${NC}"
        read -p "Press Enter to continue..."
        return
    fi
    
    cd "$bot_path"
    
    echo -e "${BLUE}🐍 Creating virtual environment...${NC}"
    python3 -m venv venv
    
    echo -e "${BLUE}📦 Installing requirements...${NC}"
    source venv/bin/activate
    pip install -r requirements.txt --quiet
    
    echo -e "${BLUE}📁 Creating data directory...${NC}"
    mkdir -p data
    
    echo -e "\n${GREEN}✅ $bot_name setup complete!${NC}"
    echo -e "${YELLOW}Now you need to create .env file with your credentials${NC}"
    echo -e "${CYAN}Opening nano editor in 3 seconds...${NC}\n"
    sleep 3
    
    nano .env
    
    echo -e "\n${GREEN}✅ Configuration saved!${NC}"
    echo -e "${YELLOW}To start $bot_name, use option 1 (Start all bots)${NC}"
    read -p "Press Enter to continue..."
}

# ═══════════════════════════════════════════════════════════
#                    19. EDIT .ENV FILE
# ═══════════════════════════════════════════════════════════

edit_env() {
    if select_bot; then
        clear
        echo -e "${YELLOW}📝 Editing .env for $SELECTED_BOT${NC}\n"
        
        if [ ! -f "$SELECTED_BOT_PATH/.env" ]; then
            echo -e "${RED}❌ .env file not found!${NC}"
            echo -e "${BLUE}Creating new .env file...${NC}\n"
            sleep 2
        fi
        
        nano "$SELECTED_BOT_PATH/.env"
        
        echo -e "\n${GREEN}✅ .env file saved${NC}"
        echo -e "${YELLOW}Remember to restart the bot for changes to take effect${NC}"
        read -p "Press Enter to continue..."
    fi
}

# ═══════════════════════════════════════════════════════════
#                    20. INSTALL/UPDATE REQUIREMENTS
# ═══════════════════════════════════════════════════════════

update_requirements() {
    if select_bot; then
        clear
        echo -e "${BLUE}📦 Installing/Updating requirements for $SELECTED_BOT...${NC}\n"
        
        cd "$SELECTED_BOT_PATH"
        source venv/bin/activate
        pip install -r requirements.txt --upgrade
        
        if [ $? -eq 0 ]; then
            echo -e "\n${GREEN}✅ Requirements updated successfully${NC}"
        else
            echo -e "\n${RED}❌ Failed to update requirements${NC}"
        fi
        
        read -p "Press Enter to continue..."
    fi
}

# ═══════════════════════════════════════════════════════════
#                    MAIN LOOP
# ═══════════════════════════════════════════════════════════

while true; do
    show_menu
    read choice
    
    case $choice in
        1) start_all ;;
        2) stop_all ;;
        3) restart_all ;;
        4) check_status ;;
        5) view_logs ;;
        6) start_individual ;;
        7) stop_individual ;;
        8) restart_individual ;;
        9) git_pull_individual ;;
        10) update_all ;;
        11) backup_databases ;;
        12) clean_screens ;;
        13) resource_monitor ;;
        14) download_database ;;
        15) upload_database ;;
        16) download_all_databases ;;
        17) view_database_info ;;
        18) add_new_bot ;;
        19) edit_env ;;
        20) update_requirements ;;
        0) 
            clear
            echo -e "\n${GREEN}╔═══════════════════════════════════════╗${NC}"
            echo -e "${GREEN}║                                       ║${NC}"
            echo -e "${GREEN}║          👋 Goodbye! 👋               ║${NC}"
            echo -e "${GREEN}║                                       ║${NC}"
            echo -e "${GREEN}╚═══════════════════════════════════════╝${NC}\n"
            exit 0
            ;;
        *)
            echo -e "\n${RED}❌ Invalid option!${NC}"
            sleep 1
            ;;
    esac
done
