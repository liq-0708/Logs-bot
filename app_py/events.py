"""所有监听器的清单：属于哪个分类、默认开还是关。显示名称写在 texts.toml。"""

import discord

from app_py import db

ON, OFF = True, False

# 分类同时决定日志发到哪个频道，也就是伺服器设定里的 "<分类>_channel"。
# 默认关闭的都是量特别大、容易洗版的。
GROUPS = {
    "audit": {
        "audit_log": ON,
        "automod_rule_create": ON,
        "automod_rule_update": ON,
        "automod_rule_delete": ON,
        "automod_action": ON,
        "member_ban": ON,
        "member_unban": ON,
        "guild_update": ON,
        "role_create": ON,
        "role_delete": ON,
        "role_update": ON,
        "role_position": OFF,
        "integration_create": ON,
        "integration_update": ON,
        "integration_delete": ON,
        "integrations_change": OFF,
        "guild_available": ON,
        "guild_unavailable": ON,
        "bot_command": ON,
        "bot_command_error": ON,
        "entitlement_create": ON,
        "entitlement_update": ON,
        "entitlement_delete": ON,
    },
    "message": {
        "message_create": OFF,
        "message_edit": ON,
        "message_delete": ON,
        "message_bulk_delete": ON,
        "thread_create": ON,
        "thread_update": ON,
        "thread_delete": ON,
        "thread_visible": ON,
        "thread_hidden": ON,
        "thread_member_join": ON,
        "thread_member_remove": ON,
        "poll_vote_add": ON,
        "poll_vote_remove": ON,
        "typing": OFF,
    },
    "member": {
        "member_join": ON,
        "member_remove": ON,
        "member_nick": ON,
        "member_roles": ON,
        "member_timeout": ON,
        "member_avatar": ON,
        "member_boost": ON,
        "member_pending": ON,
        "member_other": ON,
        "user_update": ON,
        "presence_status": OFF,
        "presence_activity": OFF,
        "voice_join": ON,
        "voice_leave": ON,
        "voice_move": ON,
        "voice_server_mute": ON,
        "voice_self_mute": OFF,
        "voice_stream": ON,
        "voice_video": ON,
        "voice_stage": ON,
        "stage_create": ON,
        "stage_update": ON,
        "stage_delete": ON,
    },
    "misc": {
        "channel_create": ON,
        "channel_delete": ON,
        "channel_update": ON,
        "channel_position": OFF,
        "channel_pins": ON,
        "emoji_update": ON,
        "sticker_update": ON,
        "webhook_update": ON,
        "invite_create": ON,
        "invite_delete": ON,
        "reaction_add": ON,
        "reaction_remove": ON,
        "reaction_clear": ON,
        "reaction_clear_emoji": ON,
        "event_create": ON,
        "event_update": ON,
        "event_delete": ON,
        "event_user_add": ON,
        "event_user_remove": ON,
        "voice_status": ON,
        "voice_effect": ON,
        "sound_create": ON,
        "sound_update": ON,
        "sound_delete": ON,
        "sound_list": ON,
    },
    "anti_raid": {
        "suspicious_join": ON,
        "raid_ban": ON,
    },
    "attachment": {
        "attachment_backup": ON,
        "attachment_delete": ON,
    },
}

GROUP_OF = {key: group for group, keys in GROUPS.items() for key in keys}


def is_enabled(guild_id: int, key: str) -> bool:
    chosen = db.get_guild_config(guild_id).get("events", {})
    return chosen.get(key, GROUPS[GROUP_OF[key]][key])


def set_enabled(guild_id: int, choices: dict[str, bool]) -> None:
    chosen = db.get_guild_config(guild_id).get("events", {})
    db.update_guild_config(guild_id, {"events": {**chosen, **choices}})


def log_channel(guild: discord.Guild | None, key: str) -> discord.TextChannel | None:
    """监听器开着、而且日志频道还在时返回频道，否则返回 None。"""
    if guild is None or not is_enabled(guild.id, key):
        return None
    channel_id = db.get_guild_config(guild.id).get(f"{GROUP_OF[key]}_channel")
    return guild.get_channel(channel_id) if channel_id else None
