"""
PS Command - Get player statistics
"""

def register(client, prefix):
    """Register PS command"""
    
    from telethon import events
    import logging
    from .helpers import fetch_player_stats, format_br_stats, format_cs_stats, format_number
    
    @client.on(events.NewMessage(pattern=rf'^{prefix}ps\s+(\d+)\s+(\w+)\s+(\w+)$'))
    async def ps_handler(event):
        """Get player stats"""
        
        try:
            uid = event.pattern_match.group(1)
            matchmode = event.pattern_match.group(2).upper()
            gamemode = event.pattern_match.group(3).lower()
            
            valid_matchmodes = ["CAREER", "NORMAL", "RANKED"]
            if matchmode not in valid_matchmodes:
                await event.respond("```\n❌ Invalid Match Mode!\n\nValid options: CAREER, NORMAL, RANKED\n\nExample: {}ps 1710824990 CAREER br\n```".format(prefix))
                return
            
            valid_gamemodes = ["br", "cs"]
            if gamemode not in valid_gamemodes:
                await event.respond("```\n❌ Invalid Game Mode!\n\nValid options: br, cs\n\nExample: {}ps 1710824990 CAREER br\n```".format(prefix))
                return
            
            processing_msg = await event.respond("🔍 Fetching player stats for UID: {}...\n📊 Mode: {} | 🎯 Game: {}".format(uid, matchmode, gamemode.upper()))
            
            data = await fetch_player_stats(uid, matchmode, gamemode)
            
            if data is None:
                await processing_msg.edit("```\n❌ Error: Unable to fetch data from API.\nPlease try again later.\n```")
                return
            
            if not data.get("success", False):
                await processing_msg.edit("```\n❌ Error: API returned failure.\nUID: {}\nPlease check if the UID is correct.\n```".format(uid))
                return
            
            if gamemode == "br":
                formatted_stats = format_br_stats(data, matchmode, uid)
            else:
                formatted_stats = format_cs_stats(data, matchmode, uid)
            
            await processing_msg.edit(formatted_stats)
            
        except Exception as e:
            logging.error("Player Stats Command Error: {}".format(e))
            await event.respond("```\n❌ Error: {}\n```".format(str(e)))
    
    @client.on(events.NewMessage(pattern=rf'^{prefix}ps$'))
    async def ps_help_handler(event):
        """Show PS command help"""
        
        help_lines = []
        help_lines.append("```")
        help_lines.append("📊 Player Stats Command Usage")
        help_lines.append("═════════════════════════════════════")
        help_lines.append("")
        help_lines.append("Format: {}ps [UID] [MATCHMODE] [GAMEMODE]".format(prefix))
        help_lines.append("")
        help_lines.append("📋 MATCH MODES:")
        help_lines.append("  • CAREER  - All-time statistics")
        help_lines.append("  • RANKED  - Ranked match stats")
        help_lines.append("  • NORMAL  - Normal match stats")
        help_lines.append("")
        help_lines.append("🎮 GAME MODES:")
        help_lines.append("  • br - Battle Royale")
        help_lines.append("  • cs - Clash Squad")
        help_lines.append("")
        help_lines.append("📝 EXAMPLES:")
        help_lines.append("  {}ps 1710824990 CAREER br".format(prefix))
        help_lines.append("  {}ps 1710824990 RANKED cs".format(prefix))
        help_lines.append("  {}ps 1710824990 NORMAL br".format(prefix))
        help_lines.append("```")
        await event.respond("\n".join(help_lines))
