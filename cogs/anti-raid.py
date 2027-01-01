"""防炸群：提醒可疑的新成员，自动封禁跨频道洗版的人。"""

import asyncio
import re
import time
from datetime import timedelta

import discord
from discord.ext import commands

from app_py import db, texts
from app_py.events import log_channel

WINDOW_SECONDS = 10  # 几秒之内
CHANNEL_LIMIT = 3  # 在几个不同的频道发送无意义消息，就自动封禁
DELETE_SECONDS = 3600  # 自动封禁时，顺便删除对方最近几秒内的消息（0 = 不删，最多 604800，也就是 7 天）

ONLY_LINK = re.compile(r"https?://\S+")
ENGLISH_NAME = re.compile(r"[A-Za-z0-9 _.]+")
BAN_BUTTON = "ban_btn_"


def alert(guild_id: int) -> dict:
    """提醒文字，前面会 @ 配置时选的通知对象。"""
    config = db.get_guild_config(guild_id)
    roles = [f"<@&{role_id}>" for role_id in config.get("sus_roles", [])]
    users = [f"<@{user_id}>" for user_id in config.get("sus_users", [])]
    return {
        "content": " ".join([*roles, *users, texts.get("anti_raid.alert")]),
        "allowed_mentions": discord.AllowedMentions(everyone=False, roles=True, users=True),
    }


def about(user: discord.Member) -> dict:
    return {
        "user": user.mention,
        "user_name": str(user),
        "user_id": user.id,
        "avatar": user.display_avatar.url,
    }


def ban_view(user_id: int, *, disabled: bool = False) -> discord.ui.View:
    # 按钮由下面的 on_interaction 处理，所以机器人重启之后，旧的提醒也还能按
    button = discord.ui.Button(
        label=texts.get("anti_raid.button_ban"),
        style=discord.ButtonStyle.danger,
        custom_id=f"{BAN_BUTTON}{user_id}",
        disabled=disabled,
    )
    return discord.ui.View(button, timeout=None, store=False)


def signature(message: discord.Message) -> str | None:
    """用来判断洗版的特征：纯附件和纯链接一律视为同一种，其他则要内容完全相同才算。"""
    content = message.content.strip()
    if ONLY_LINK.fullmatch(content) or (message.attachments and not content):
        return ""
    return content or None


class AntiRaid(discord.Cog):
    def __init__(self, bot: discord.Bot):
        self.bot = bot
        self.recent: dict[tuple[int, int], list] = {}  # (伺服器, 用户) → 最近的 (时间, 频道, 特征)
        self.handled: set[tuple[int, int]] = set()  # 刚处理过的人，避免同一波重复封禁和通知

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member):
        channel = log_channel(member.guild, "suspicious_join")
        if member.bot or channel is None:
            return

        age = discord.utils.utcnow() - member.created_at
        reasons = []
        if member.avatar is None and ENGLISH_NAME.fullmatch(member.display_name):
            reasons.append(texts.get("anti_raid.reason_name"))
        if age < timedelta(days=30):
            reasons.append(texts.get("anti_raid.reason_new", days=age.days))
        if not reasons:
            return

        embed = texts.embed(
            "events.suspicious_join",
            **about(member),
            created=discord.utils.format_dt(member.created_at, "R"),
            reasons="\n".join(texts.get("values.item", item=reason) for reason in reasons),
        )
        await channel.send(embed=embed, view=ban_view(member.id), **alert(member.guild.id))

    @commands.Cog.listener()
    async def on_interaction(self, interaction: discord.Interaction):
        custom_id = (interaction.data or {}).get("custom_id", "")
        if not custom_id.startswith(BAN_BUTTON):
            return

        guild, moderator = interaction.guild, interaction.user
        user_id = int(custom_id.removeprefix(BAN_BUTTON))
        member = guild.get_member(user_id)
        outranked = member is None or moderator == guild.owner or moderator.top_role > member.top_role
        if not (moderator.guild_permissions.ban_members and outranked):
            await interaction.response.send_message(texts.get("anti_raid.no_permission"), ephemeral=True)
            return

        try:
            await guild.ban(discord.Object(user_id), reason=texts.get("reasons.ban_button"))
        except discord.Forbidden:
            await interaction.response.send_message(texts.get("anti_raid.forbidden"), ephemeral=True)
        except discord.NotFound:
            await interaction.response.send_message(texts.get("anti_raid.not_found"), ephemeral=True)
        else:
            await interaction.response.edit_message(view=ban_view(user_id, disabled=True))
            await interaction.followup.send(texts.get("anti_raid.banned", user=f"<@{user_id}>"), ephemeral=True)

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        guild, member = message.guild, message.author
        channel = log_channel(guild, "raid_ban")
        if channel is None or member.bot or not isinstance(member, discord.Member):
            return
        if member.guild_permissions.manage_messages:  # 管理人员可能会同时在多个频道发公告，不列入侦测
            return
        if not self.is_raiding((guild.id, member.id), message):
            return

        try:
            await guild.ban(member, delete_message_seconds=DELETE_SECONDS, reason=texts.get("reasons.raid"))
        except discord.Forbidden:
            await channel.send(embed=texts.embed("anti_raid.ban_failed", **about(member)), **alert(guild.id))
        else:
            await channel.send(embed=texts.embed("events.raid_ban", **about(member)))

    def is_raiding(self, key: tuple[int, int], message: discord.Message) -> bool:
        """短时间内，有没有在太多频道发送同样的（或无意义的）内容。"""
        now, mark = time.monotonic(), signature(message)
        if mark is None or key in self.handled:
            return False

        if len(self.recent) > 1000:  # 清掉早就没动静的人，避免越积越多
            self.recent = {key: sent for key, sent in self.recent.items() if now - sent[-1][0] < WINDOW_SECONDS}
        sent = [item for item in self.recent.get(key, []) if now - item[0] < WINDOW_SECONDS]
        sent.append((now, message.channel.id, mark))
        self.recent[key] = sent
        if len({channel_id for _, channel_id, other in sent if other == mark}) < CHANNEL_LIMIT:
            return False

        self.handled.add(key)
        asyncio.get_running_loop().call_later(60, self.handled.discard, key)
        return True


def setup(bot):
    bot.add_cog(AntiRaid(bot))
