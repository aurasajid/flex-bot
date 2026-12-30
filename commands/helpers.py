# -*- coding: utf-8 -*-
"""
Helper functions for Free Fire commands
"""

import logging
from datetime import datetime
from typing import Any, Dict, Optional

import httpx

from config.settings import get_settings
from services.uid_checker import fetch_uid_info

logger = logging.getLogger("UCBot.helpers")

def unix_to_date(timestamp):
    try:
        timestamp = int(timestamp)
        return datetime.fromtimestamp(timestamp).strftime('%d %B %Y, %I:%M %p')
    except:
        return str(timestamp)

def format_number(num):
    try:
        return "{:,}".format(int(num))
    except:
        return str(num)

def format_time(seconds):
    try:
        seconds = int(seconds)
        hours = seconds // 3600
        minutes = (seconds % 3600) // 60
        secs = seconds % 60
        if hours > 0:
            return "{}h {}m {}s".format(hours, minutes, secs)
        elif minutes > 0:
            return "{}m {}s".format(minutes, secs)
        else:
            return "{}s".format(secs)
    except:
        return str(seconds)

def format_distance(meters):
    try:
        meters = int(meters)
        if meters >= 1000:
            km = meters / 1000
            return "{:.2f} km".format(km)
        else:
            return "{} m".format(meters)
    except:
        return str(meters)

def get_rank_tier(rank):
    if rank <= 100:
        return "Heroic"
    elif rank <= 500:
        return "Diamond"
    elif rank <= 1000:
        return "Platinum"
    elif rank <= 2000:
        return "Gold"
    else:
        return "Silver/Bronze"

async def fetch_player_data(uid: str, server: str = "bd", requester_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """
    Fetch full Free Fire player profile using the new Raigen/QuickInfo APIs first,
    and automatically fall back to the existing 3-API UID check service if both fail.
    """
    try:
        from services.player_profile import fetch_player_profile

        prof_res = await fetch_player_profile(str(uid), requester_id=requester_id)
        if prof_res.get("success") and isinstance(prof_res.get("data"), dict):
            return {
                "success": True,
                "uid": prof_res["data"].get("player_uid", str(uid)),
                "name": prof_res["data"].get("player_name", ""),
                "nickname": prof_res["data"].get("player_name", ""),
                "level": prof_res["data"].get("player_level"),
                "region": prof_res["data"].get("player_region"),
                "provider": prof_res.get("provider", ""),
                "standardized_profile": prof_res["data"],
            }
        if prof_res.get("invalid_uid") or prof_res.get("rate_limited"):
            return prof_res
    except Exception as exc:
        logger.warning("Player profile API lookup failed for %s: %s", uid, exc)

    # Preserve existing 3-API UID lookup fallback
    try:
        return await fetch_uid_info(str(uid))
    except Exception as exc:
        logger.error("UID Lookup Error for %s: %s", uid, exc)
        return None


async def fetch_player_stats(
    uid: str,
    matchmode: str = "CAREER",
    gamemode: str = "br",
    server: str = "bd",
) -> Optional[Dict[str, Any]]:
    """Fetch Free Fire player statistics using configured stats endpoint."""
    try:
        template = get_settings().ff_stats_api_url
        if not template:
            return None
        url = template.format(
            server=server,
            uid=uid,
            matchmode=matchmode.upper(),
            gamemode=gamemode.lower(),
        )
        async with httpx.AsyncClient(timeout=15.0, follow_redirects=True) as client:
            response = await client.get(url)
            response.raise_for_status()
            return response.json()
    except Exception as exc:
        logger.error("Stats API Error for uid=%s: %s", uid, exc)
        return None

def calculate_kd(kills, deaths):
    try:
        kills = int(kills)
        deaths = int(deaths)
        if deaths == 0:
            return "{:.2f}".format(float(kills))
        return "{:.2f}".format(kills / deaths)
    except:
        return "N/A"

def calculate_winrate(wins, games):
    try:
        wins = int(wins)
        games = int(games)
        if games == 0:
            return "0.00%"
        return "{:.2f}%".format((wins / games) * 100)
    except:
        return "N/A"

def calculate_headshot_rate(headshot_kills, kills):
    try:
        headshot_kills = int(headshot_kills)
        kills = int(kills)
        if kills == 0:
            return "0.00%"
        return "{:.2f}%".format((headshot_kills / kills) * 100)
    except:
        return "N/A"

def format_player_profile(data):
    """Format player lookup response (supports standardized profile, existing UID APIs, and legacy payloads)."""
    try:
        credit = get_settings().developer_credit

        # Preferred: standardized profile model rendered via editable template (omits missing fields)
        if isinstance(data, dict) and isinstance(data.get("standardized_profile"), dict):
            from services.templates import get_template, render_transaction_message
            tpl = get_template("player_profile")
            ctx = dict(data["standardized_profile"])
            ctx["developer_credit"] = credit
            return render_transaction_message("player_profile", ctx, content_override=tpl.get("content"))

        if "basicinfo" not in data:
            from services.player_profile import format_standardized_profile
            minimal = {
                "player_name": data.get("nickname") or data.get("name"),
                "player_uid": data.get("uid"),
                "player_region": data.get("region"),
                "player_level": data.get("level"),
            }
            return format_standardized_profile(minimal, footer_credit=credit)

        basic = data.get("basicinfo", {})
        pet = data.get("petinfo", {})
        social = data.get("socialinfo", {})
        credit = data.get("creditscoreinfo", {})
        
        nickname = basic.get("nickname", "N/A")
        player_id = basic.get("accountid", "N/A")
        region = basic.get("region", "N/A")
        account_type = basic.get("accounttype", "N/A")
        level = basic.get("level", "N/A")
        exp = format_number(basic.get("exp", 0))
        likes = format_number(basic.get("liked", 0))
        created_at = unix_to_date(basic.get("createat", "N/A"))
        last_login = unix_to_date(basic.get("lastloginat", "N/A"))
        
        br_rank = basic.get("rank", "N/A")
        rank_points = format_number(basic.get("rankingpoints", 0))
        max_rank = basic.get("maxrank", "N/A")
        cs_rank = basic.get("csrank", "N/A")
        cs_points = basic.get("csrankingpoints", 0)
        hippo_rank = basic.get("hipporank", "N/A")
        
        if br_rank != "N/A":
            rank_tier = get_rank_tier(int(br_rank))
        else:
            rank_tier = "N/A"
        
        pet_name = pet.get("name", "N/A")
        pet_id = pet.get("id", "N/A")
        pet_level = pet.get("level", "N/A")
        pet_exp = format_number(pet.get("exp", 0))
        pet_skin = pet.get("skinid", "N/A")
        pet_skill = pet.get("selectedskillid", "N/A")
        
        signature = social.get("signature", "N/A")
        
        veteran_expire = basic.get("veteranexpiretime", "")
        if veteran_expire:
            veteran_date = unix_to_date(veteran_expire)
        else:
            veteran_date = "N/A"
        
        credit_score = credit.get("creditscore", "N/A")
        
        if region == "BD":
            region_display = "🇧🇩 Bangladesh"
        else:
            region_display = "🌍 " + str(region)
        
        if account_type == 1:
            acc_type = "Garena (1)"
        else:
            acc_type = "Guest (" + str(account_type) + ")"
        
        lines = []
        lines.append("```")
        lines.append("🎮 Free Fire Player Profile")
        lines.append("═══════════════════════════════")
        lines.append("")
        lines.append("👤 Nickname: " + str(nickname))
        lines.append("🆔 Player ID: " + str(player_id))
        lines.append("🌍 Region: " + region_display)
        lines.append("🧾 Account Type: " + acc_type)
        lines.append("🏅 Level: " + str(level))
        lines.append("✨ EXP: " + str(exp))
        lines.append("❤️ Likes: " + str(likes))
        lines.append("📅 Created On: 🗓️ " + str(created_at))
        lines.append("🔑 Last Login: ⏱️ " + str(last_login))
        lines.append("")
        lines.append("🏆 Rank Information")
        lines.append("═══════════════════════════════")
        lines.append("🎯 Battle Royale Rank: " + str(br_rank) + " 🏵️ (" + rank_tier + ")")
        lines.append("⭐ Ranking Points: " + str(rank_points))
        lines.append("🚀 Max Rank: " + str(max_rank))
        lines.append("⚔️ Clash Squad Rank: " + str(cs_rank))
        lines.append("🎯 CS Points: " + str(cs_points))
        lines.append("🦈 Hippo Rank: " + str(hippo_rank))
        lines.append("")
        lines.append("🐾 Pet Information")
        lines.append("═══════════════════════════════")
        lines.append("🐶 Pet Name: " + str(pet_name))
        lines.append("🆔 Pet ID: " + str(pet_id))
        lines.append("📈 Level: " + str(pet_level) + " — EXP: " + str(pet_exp))
        lines.append("🎨 Skin ID: " + str(pet_skin))
        lines.append("💥 Selected Skill ID: " + str(pet_skill))
        lines.append("")
        lines.append("✍️ Social Information")
        lines.append("═══════════════════════════════")
        lines.append("💬 Signature: \"" + str(signature) + "\"")
        lines.append("")
        lines.append("🛡️ Veteran Status")
        lines.append("═══════════════════════════════")
        lines.append("🎖️ Expires: 🗓️ " + str(veteran_date))
        lines.append("")
        lines.append("⭐ Credit Score")
        lines.append("═══════════════════════════════")
        lines.append("🏅 Score: " + str(credit_score) + "/100")
        lines.append("```")
        
        return "\n".join(lines)
        
    except Exception as e:
        logging.error("Format Error: {}".format(e))
        return "```\nError formatting data: {}\n```".format(str(e))

def format_br_stats(data, matchmode, uid):
    try:
        stats_data = data.get("data", {})
        metadata = data.get("metadata", {})
        
        solo = stats_data.get("solostats", {})
        duo = stats_data.get("duostats", {})
        quad = stats_data.get("quadstats", {})
        
        lines = []
        lines.append("```")
        lines.append("🎮 FREE FIRE BATTLE ROYALE STATS")
        lines.append("═════════════════════════════════════")
        lines.append("")
        lines.append("🆔 Player ID: {}".format(uid))
        lines.append("📊 Match Mode: {}".format(matchmode.upper()))
        lines.append("🎯 Game Mode: Battle Royale")
        lines.append("🌍 Server: {}".format(metadata.get("server", "BD").upper()))
        lines.append("")
        
        lines.append("👤 SOLO STATISTICS")
        lines.append("─────────────────────────────────────")
        solo_detailed = solo.get("detailedstats", {})
        if solo.get("gamesplayed") or solo.get("kills") or solo.get("wins"):
            games = solo.get("gamesplayed", 0)
            kills = solo.get("kills", 0)
            wins = solo.get("wins", 0)
            deaths = solo_detailed.get("deaths", 0)
            hs_kills = solo_detailed.get("headshotkills", 0)
            
            lines.append("🎮 Games Played: {}".format(format_number(games)))
            lines.append("🏆 Wins: {} ({})".format(format_number(wins), calculate_winrate(wins, games)))
            lines.append("💀 Kills: {}".format(format_number(kills)))
            lines.append("☠️ Deaths: {}".format(format_number(deaths)))
            lines.append("📈 K/D Ratio: {}".format(calculate_kd(kills, deaths)))
            lines.append("🎯 Headshot Kills: {} ({})".format(format_number(hs_kills), calculate_headshot_rate(hs_kills, kills)))
            lines.append("💥 Damage: {}".format(format_number(solo_detailed.get("damage", 0))))
            lines.append("🔫 Highest Kills: {}".format(solo_detailed.get("highestkills", 0)))
            lines.append("⏱️ Survival Time: {}".format(format_time(solo_detailed.get("survivaltime", 0))))
            lines.append("🏃 Distance: {}".format(format_distance(solo_detailed.get("distancetravelled", 0))))
            lines.append("📦 Pickups: {}".format(format_number(solo_detailed.get("pickups", 0))))
            lines.append("🚗 Road Kills: {}".format(solo_detailed.get("roadkills", 0)))
            lines.append("🔝 Top 10 Finishes: {}".format(solo_detailed.get("topntimes", 0)))
        else:
            lines.append("❌ No solo stats available")
        lines.append("")
        
        lines.append("👥 DUO STATISTICS")
        lines.append("─────────────────────────────────────")
        duo_detailed = duo.get("detailedstats", {})
        if duo.get("gamesplayed") or duo.get("kills") or duo.get("wins"):
            games = duo.get("gamesplayed", 0)
            kills = duo.get("kills", 0)
            wins = duo.get("wins", 0)
            deaths = duo_detailed.get("deaths", 0)
            hs_kills = duo_detailed.get("headshotkills", 0)
            
            lines.append("🎮 Games Played: {}".format(format_number(games)))
            lines.append("🏆 Wins: {} ({})".format(format_number(wins), calculate_winrate(wins, games)))
            lines.append("💀 Kills: {}".format(format_number(kills)))
            lines.append("☠️ Deaths: {}".format(format_number(deaths)))
            lines.append("📈 K/D Ratio: {}".format(calculate_kd(kills, deaths)))
            lines.append("🎯 Headshot Kills: {} ({})".format(format_number(hs_kills), calculate_headshot_rate(hs_kills, kills)))
            lines.append("💥 Damage: {}".format(format_number(duo_detailed.get("damage", 0))))
            lines.append("🔫 Highest Kills: {}".format(duo_detailed.get("highestkills", 0)))
            lines.append("👊 Knockdowns: {}".format(format_number(duo_detailed.get("knockdown", 0))))
            lines.append("💉 Revives: {}".format(duo_detailed.get("revives", 0)))
            lines.append("⏱️ Survival Time: {}".format(format_time(duo_detailed.get("survivaltime", 0))))
            lines.append("🏃 Distance: {}".format(format_distance(duo_detailed.get("distancetravelled", 0))))
            lines.append("📦 Pickups: {}".format(format_number(duo_detailed.get("pickups", 0))))
            lines.append("🚗 Road Kills: {}".format(duo_detailed.get("roadkills", 0)))
            lines.append("🔝 Top 10 Finishes: {}".format(duo_detailed.get("topntimes", 0)))
        else:
            lines.append("❌ No duo stats available")
        lines.append("")
        
        lines.append("👨‍👩‍👧‍👦 SQUAD STATISTICS")
        lines.append("─────────────────────────────────────")
        quad_detailed = quad.get("detailedstats", {})
        if quad.get("gamesplayed") or quad.get("kills") or quad.get("wins"):
            games = quad.get("gamesplayed", 0)
            kills = quad.get("kills", 0)
            wins = quad.get("wins", 0)
            deaths = quad_detailed.get("deaths", 0)
            hs_kills = quad_detailed.get("headshotkills", 0)
            
            lines.append("🎮 Games Played: {}".format(format_number(games)))
            lines.append("🏆 Wins: {} ({})".format(format_number(wins), calculate_winrate(wins, games)))
            lines.append("💀 Kills: {}".format(format_number(kills)))
            lines.append("☠️ Deaths: {}".format(format_number(deaths)))
            lines.append("📈 K/D Ratio: {}".format(calculate_kd(kills, deaths)))
            lines.append("🎯 Headshot Kills: {} ({})".format(format_number(hs_kills), calculate_headshot_rate(hs_kills, kills)))
            lines.append("💥 Damage: {}".format(format_number(quad_detailed.get("damage", 0))))
            lines.append("🔫 Highest Kills: {}".format(quad_detailed.get("highestkills", 0)))
            lines.append("👊 Knockdowns: {}".format(format_number(quad_detailed.get("knockdown", 0))))
            lines.append("💉 Revives: {}".format(quad_detailed.get("revives", 0)))
            lines.append("⏱️ Survival Time: {}".format(format_time(quad_detailed.get("survivaltime", 0))))
            lines.append("🏃 Distance: {}".format(format_distance(quad_detailed.get("distancetravelled", 0))))
            lines.append("📦 Pickups: {}".format(format_number(quad_detailed.get("pickups", 0))))
            lines.append("🚗 Road Kills: {}".format(quad_detailed.get("roadkills", 0)))
            lines.append("🔝 Top 10 Finishes: {}".format(quad_detailed.get("topntimes", 0)))
        else:
            lines.append("❌ No squad stats available")
        
        lines.append("")
        lines.append("═════════════════════════════════════")
        lines.append("```")
        return "\n".join(lines)
        
    except Exception as e:
        logging.error("BR Stats Format Error: {}".format(e))
        return "```\n❌ Error formatting BR stats: {}\n```".format(str(e))

def format_cs_stats(data, matchmode, uid):
    try:
        stats_data = data.get("data", {})
        metadata = data.get("metadata", {})
        
        cs = stats_data.get("csstats", {})
        cs_detailed = cs.get("detailedstats", {})
        
        lines = []
        lines.append("```")
        lines.append("⚔️ FREE FIRE CLASH SQUAD STATS")
        lines.append("═════════════════════════════════════")
        lines.append("")
        lines.append("🆔 Player ID: {}".format(uid))
        lines.append("📊 Match Mode: {}".format(matchmode.upper()))
        lines.append("🎯 Game Mode: Clash Squad")
        lines.append("🌍 Server: {}".format(metadata.get("server", "BD").upper()))
        lines.append("")
        
        if cs.get("gamesplayed") or cs.get("kills") or cs.get("wins"):
            games = cs.get("gamesplayed", 0)
            kills = cs.get("kills", 0)
            wins = cs.get("wins", 0)
            deaths = cs_detailed.get("deaths", 0)
            hs_kills = cs_detailed.get("headshotkills", 0)
            
            lines.append("📊 GENERAL STATISTICS")
            lines.append("─────────────────────────────────────")
            lines.append("🎮 Games Played: {}".format(format_number(games)))
            lines.append("🏆 Wins: {} ({})".format(format_number(wins), calculate_winrate(wins, games)))
            lines.append("💀 Kills: {}".format(format_number(kills)))
            lines.append("☠️ Deaths: {}".format(format_number(deaths)))
            lines.append("📈 K/D Ratio: {}".format(calculate_kd(kills, deaths)))
            lines.append("🎯 Headshot Kills: {} ({})".format(format_number(hs_kills), calculate_headshot_rate(hs_kills, kills)))
            lines.append("💥 Damage: {}".format(format_number(cs_detailed.get("damage", 0))))
            lines.append("👊 Knockdowns: {}".format(format_number(cs_detailed.get("knockdowns", 0))))
            lines.append("🤝 Assists: {}".format(format_number(cs_detailed.get("assists", 0))))
            lines.append("💉 Revivals: {}".format(format_number(cs_detailed.get("revivals", 0))))
            lines.append("⭐ MVP Count: {}".format(format_number(cs_detailed.get("mvpcount", 0))))
            lines.append("")
            
            lines.append("🔥 MULTI-KILL STATISTICS")
            lines.append("─────────────────────────────────────")
            lines.append("2️⃣ Double Kills: {}".format(format_number(cs_detailed.get("doublekills", 0))))
            lines.append("3️⃣ Triple Kills: {}".format(format_number(cs_detailed.get("triplekills", 0))))
            lines.append("4️⃣ Quadra Kills: {}".format(format_number(cs_detailed.get("fourkills", 0))))
            
            if matchmode.upper() == "RANKED":
                lines.append("")
                lines.append("🏅 RANKED STATISTICS")
                lines.append("─────────────────────────────────────")
                if cs_detailed.get("ratingpoints"):
                    lines.append("⭐ Rating Points: {:.2f}".format(cs_detailed.get("ratingpoints", 0)))
                if cs_detailed.get("ratingenabledgames"):
                    lines.append("🎮 Ranked Games: {}".format(cs_detailed.get("ratingenabledgames", 0)))
                if cs_detailed.get("streakwins"):
                    lines.append("🔥 Win Streak: {}".format(cs_detailed.get("streakwins", 0)))
                if cs_detailed.get("onegamemostkills"):
                    lines.append("🔫 Best Kills (1 Game): {}".format(cs_detailed.get("onegamemostkills", 0)))
                if cs_detailed.get("onegamemostdamage"):
                    lines.append("💥 Best Damage (1 Game): {}".format(format_number(cs_detailed.get("onegamemostdamage", 0))))
                if cs_detailed.get("headshotcount"):
                    lines.append("🎯 Total Headshots: {}".format(format_number(cs_detailed.get("headshotcount", 0))))
                if cs_detailed.get("hitcount"):
                    lines.append("🔫 Total Hits: {}".format(format_number(cs_detailed.get("hitcount", 0))))
                if cs_detailed.get("throwingkills"):
                    lines.append("💣 Grenade Kills: {}".format(cs_detailed.get("throwingkills", 0)))
        else:
            lines.append("❌ No Clash Squad stats available")
        
        lines.append("")
        lines.append("═════════════════════════════════════")
        lines.append("```")
        return "\n".join(lines)
        
    except Exception as e:
        logging.error("CS Stats Format Error: {}".format(e))
        return "```\n❌ Error formatting CS stats: {}\n```".format(str(e))
