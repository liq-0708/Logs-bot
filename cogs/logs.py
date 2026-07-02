import discord
from discord.ext import commands
import database.db as db
from database.db import save_guilds, load_guilds

class LogsCog(discord.Cog):
    def __init__(self, bot: discord.Bot):
        self.bot = bot

    async def send_log(self, guild_id: int, channel_key: str, embed: discord.Embed):
        config = db.get_guild_config(guild_id)
        channel_id = config.get(channel_key)
        if not channel_id:
            return
        guild = self.bot.get_guild(guild_id)
        if not guild:
            return
        channel = guild.get_channel(channel_id)
        if not channel:
            # 频道不存在，清除配置
            data = load_guilds()
            data.pop(str(guild_id), None)
            save_guilds(data)
            return
        try:
            await channel.send(embed=embed)
        except (discord.Forbidden, discord.HTTPException):
            # 无法发送，清除配置
            data = load_guilds()
            data.pop(str(guild_id), None)
            save_guilds(data)

    # ═══════════════════════════════════════
    # 🛡️  审核与管理
    # ═══════════════════════════════════════

    @commands.Cog.listener()
    async def on_raw_audit_log_entry(self, event):
        action_name = getattr(event.action_type, 'name', str(event.action_type))
        embed = discord.Embed(
            title="🛡️ 审核日志",
            description=f"<@{event.user_id}> 执行了操作 `{action_name}`",
            color=discord.Color.light_grey()
        )
        await self.send_log(event.guild_id, "audit_channel", embed)


    @commands.Cog.listener()
    async def on_auto_moderation_rule_create(self, rule: discord.AutoModRule):
        embed = discord.Embed(
            title="🛡️ 自动管理规则 ＋ 创建",
            description=f"规则：**{rule.name}**\n创建者：<@{rule.creator_id}>",
            color=discord.Color.green()
        )
        await self.send_log(rule.guild.id, "audit_channel", embed)

    @commands.Cog.listener()
    async def on_auto_moderation_rule_update(self, rule: discord.AutoModRule):
        embed = discord.Embed(
            title="🛡️ 自动管理规则 ✏️ 更新",
            description=f"规则：**{rule.name}**",
            color=discord.Color.orange()
        )
        await self.send_log(rule.guild.id, "audit_channel", embed)

    @commands.Cog.listener()
    async def on_auto_moderation_rule_delete(self, rule: discord.AutoModRule):
        embed = discord.Embed(
            title="🛡️ 自动管理规则 🗑️ 删除",
            description=f"规则：**{rule.name}**",
            color=discord.Color.red()
        )
        await self.send_log(rule.guild.id, "audit_channel", embed)

    @commands.Cog.listener()
    async def on_auto_moderation_action_execution(self, payload):
        embed = discord.Embed(
            title="🛡️ 自动管理触发",
            color=discord.Color.red()
        )
        embed.add_field(name="触发用户", value=f"<@{payload.user_id}>", inline=True)
        embed.add_field(name="规则 ID",  value=f"`{payload.rule_id}`",   inline=True)
        if payload.matched_content:
            embed.add_field(name="匹配内容", value=payload.matched_content, inline=False)
        await self.send_log(payload.guild_id, "audit_channel", embed)

    @commands.Cog.listener()
    async def on_member_ban(self, guild: discord.Guild, user: discord.User):
        embed = discord.Embed(
            title="🔨 成员被封禁",
            description=f"{user.mention} (`{user.id}`)",
            color=discord.Color.red()
        )
        embed.set_thumbnail(url=user.display_avatar.url)
        await self.send_log(guild.id, "audit_channel", embed)

    @commands.Cog.listener()
    async def on_member_unban(self, guild: discord.Guild, user: discord.User):
        embed = discord.Embed(
            title="🕊️ 成员解封",
            description=f"{user.mention} (`{user.id}`)",
            color=discord.Color.green()
        )
        embed.set_thumbnail(url=user.display_avatar.url)
        await self.send_log(guild.id, "audit_channel", embed)

    @commands.Cog.listener()
    async def on_guild_update(self, before: discord.Guild, after: discord.Guild):
        changes = []
        if before.name != after.name:
            changes.append(f"名称：`{before.name}` → `{after.name}`")
        if before.icon != after.icon:
            changes.append("图标已更新")
        if before.description != after.description:
            changes.append("简介已更新")
        desc = "\n".join(changes) if changes else "伺服器设置已更改"
        embed = discord.Embed(title="🏢 伺服器更新", description=desc, color=discord.Color.blurple())
        await self.send_log(after.id, "audit_channel", embed)

    @commands.Cog.listener()
    async def on_guild_role_create(self, role: discord.Role):
        embed = discord.Embed(
            title="🎭 身份组 ＋ 创建",
            description=f"{role.mention} (`{role.id}`)",
            color=discord.Color.green()
        )
        await self.send_log(role.guild.id, "audit_channel", embed)

    @commands.Cog.listener()
    async def on_guild_role_delete(self, role: discord.Role):
        embed = discord.Embed(
            title="🎭 身份组 🗑️ 删除",
            description=f"**{role.name}** (`{role.id}`)",
            color=discord.Color.red()
        )
        await self.send_log(role.guild.id, "audit_channel", embed)

    @commands.Cog.listener()
    async def on_guild_role_update(self, before: discord.Role, after: discord.Role):
        changes = []
        if before.name != after.name:
            changes.append(f"名称：`{before.name}` → `{after.name}`")
        if before.permissions != after.permissions:
            changes.append("权限已变更")
        if before.color != after.color:
            changes.append(f"颜色：`{before.color}` → `{after.color}`")
        if not changes:
            return
        embed = discord.Embed(
            title="🎭 身份组 ✏️ 更新",
            description=f"{after.mention}\n" + "\n".join(changes),
            color=discord.Color.orange()
        )
        await self.send_log(after.guild.id, "audit_channel", embed)

    # ═══════════════════════════════════════
    # 💬  消息与讨论
    # ═══════════════════════════════════════

    @commands.Cog.listener()
    async def on_raw_message_delete(self, payload: discord.RawMessageDeleteEvent):
        if not payload.guild_id:
            return
        embed = discord.Embed(title="🗑️ 消息删除", color=discord.Color.red())
        embed.add_field(name="频道", value=f"<#{payload.channel_id}>", inline=True)
        embed.add_field(name="消息 ID", value=f"`{payload.message_id}`", inline=True)
        if payload.cached_message:
            msg = payload.cached_message
            embed.add_field(name="作者", value=f"{msg.author.mention} (`{msg.author.id}`)", inline=False)
            content = msg.content or "*(无文字内容)*"
            embed.add_field(name="内容", value=content[:1024], inline=False)
            if msg.attachments:
                names = ", ".join(a.filename for a in msg.attachments)
                embed.add_field(name="附件", value=f"{names}\n*(已在📁附件记录中备份)*", inline=False)
        embed.set_footer(text="若有附件，请查阅 📁附件记录 频道")
        await self.send_log(payload.guild_id, "message_channel", embed)

    @commands.Cog.listener()
    async def on_raw_bulk_message_delete(self, payload: discord.RawBulkMessageDeleteEvent):
        embed = discord.Embed(
            title="🗑️ 批量消息删除",
            description=f"<#{payload.channel_id}> 内 **{len(payload.message_ids)}** 条消息被删除",
            color=discord.Color.red()
        )
        await self.send_log(payload.guild_id, "message_channel", embed)

    @commands.Cog.listener()
    async def on_raw_message_edit(self, payload: discord.RawMessageUpdateEvent):
        if not payload.guild_id:
            return
        embed = discord.Embed(title="✏️ 消息编辑", color=discord.Color.orange())
        embed.add_field(name="频道", value=f"<#{payload.channel_id}>", inline=True)
        embed.add_field(name="消息 ID", value=f"`{payload.message_id}`", inline=True)
        if payload.cached_message:
            msg = payload.cached_message
            embed.add_field(name="作者", value=f"{msg.author.mention}", inline=False)
            embed.add_field(name="编辑前内容", value=(msg.content or "*(空)*")[:1024], inline=False)
        new_content = payload.data.get("content", "")
        if new_content:
            embed.add_field(name="编辑后内容", value=new_content[:1024], inline=False)
        await self.send_log(payload.guild_id, "message_channel", embed)

    @commands.Cog.listener()
    async def on_thread_create(self, thread: discord.Thread):
        embed = discord.Embed(
            title="🧵 讨论串创建",
            description=f"{thread.mention}（由 <@{thread.owner_id}> 创建）",
            color=discord.Color.green()
        )
        await self.send_log(thread.guild.id, "message_channel", embed)

    @commands.Cog.listener()
    async def on_raw_thread_delete(self, payload: discord.RawThreadDeleteEvent):
        embed = discord.Embed(
            title="🧵 讨论串删除",
            description=f"讨论串 ID：`{payload.thread_id}`",
            color=discord.Color.red()
        )
        await self.send_log(payload.guild_id, "message_channel", embed)

    @commands.Cog.listener()
    async def on_raw_thread_update(self, payload: discord.RawThreadUpdateEvent):
        embed = discord.Embed(
            title="🧵 讨论串更新",
            description=f"讨论串 ID：`{payload.thread_id}`",
            color=discord.Color.blurple()
        )
        await self.send_log(payload.guild_id, "message_channel", embed)

    @commands.Cog.listener()
    async def on_thread_member_join(self, member: discord.ThreadMember):
        embed = discord.Embed(
            title="🧵 成员加入讨论串",
            description=f"<@{member.id}> 加入了 {member.thread.mention}",
            color=discord.Color.green()
        )
        await self.send_log(member.thread.guild.id, "message_channel", embed)

    @commands.Cog.listener()
    async def on_raw_thread_member_remove(self, payload: discord.RawThreadMembersUpdateEvent):
        embed = discord.Embed(
            title="🧵 成员离开讨论串",
            description=f"讨论串 ID：`{payload.thread_id}`",
            color=discord.Color.orange()
        )
        await self.send_log(payload.guild_id, "message_channel", embed)

    @commands.Cog.listener()
    async def on_raw_poll_vote_add(self, payload):
        embed = discord.Embed(
            title="📊 投票 ＋ 新增",
            description=f"<@{payload.user_id}> 在 <#{payload.channel_id}> 投了票",
            color=discord.Color.green()
        )
        await self.send_log(payload.guild_id, "message_channel", embed)

    @commands.Cog.listener()
    async def on_raw_poll_vote_remove(self, payload):
        embed = discord.Embed(
            title="📊 投票 － 撤销",
            description=f"<@{payload.user_id}> 在 <#{payload.channel_id}> 撤回了投票",
            color=discord.Color.orange()
        )
        await self.send_log(payload.guild_id, "message_channel", embed)

    # ═══════════════════════════════════════
    # 👥  成员与语音
    # ═══════════════════════════════════════

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member):
        embed = discord.Embed(
            title="👋 新成员加入",
            description=f"{member.mention} (`{member.id}`)",
            color=discord.Color.green(),
            timestamp=discord.utils.utcnow()
        )
        embed.set_thumbnail(url=member.display_avatar.url)
        embed.add_field(name="账号创建", value=discord.utils.format_dt(member.created_at, 'R'))
        await self.send_log(member.guild.id, "member_channel", embed)

    @commands.Cog.listener()
    async def on_raw_member_remove(self, payload: discord.RawMemberRemoveEvent):
        user = payload.user
        embed = discord.Embed(
            title="🚶 成员离开",
            description=f"{user.mention} (`{user.id}`)",
            color=discord.Color.red()
        )
        embed.set_thumbnail(url=user.display_avatar.url)
        await self.send_log(payload.guild_id, "member_channel", embed)

    @commands.Cog.listener()
    async def on_raw_member_update(self, payload):
        embed = discord.Embed(
            title="📝 成员资料更新",
            description=f"<@{payload.user.id}> (`{payload.user.id}`)",
            color=discord.Color.blurple()
        )
        await self.send_log(payload.guild_id, "member_channel", embed)

    @commands.Cog.listener()
    async def on_voice_state_update(self, member: discord.Member, before: discord.VoiceState, after: discord.VoiceState):
        if before.channel == after.channel:
            return
        if before.channel is None:
            desc  = f"加入 {after.channel.mention}"
            color = discord.Color.green()
        elif after.channel is None:
            desc  = f"离开 {before.channel.mention}"
            color = discord.Color.red()
        else:
            desc  = f"{before.channel.mention} → {after.channel.mention}"
            color = discord.Color.orange()
        embed = discord.Embed(
            title="🎤 语音状态",
            description=f"{member.mention} {desc}",
            color=color
        )
        await self.send_log(member.guild.id, "member_channel", embed)

    @commands.Cog.listener()
    async def on_stage_instance_create(self, stage: discord.StageInstance):
        embed = discord.Embed(
            title="🎭 舞台开启",
            description=f"{stage.channel.mention}\n主题：{stage.topic}",
            color=discord.Color.green()
        )
        await self.send_log(stage.guild_id, "member_channel", embed)

    @commands.Cog.listener()
    async def on_stage_instance_delete(self, stage: discord.StageInstance):
        embed = discord.Embed(
            title="🎭 舞台结束",
            description=stage.channel.name,
            color=discord.Color.red()
        )
        await self.send_log(stage.guild_id, "member_channel", embed)

    @commands.Cog.listener()
    async def on_stage_instance_update(self, before: discord.StageInstance, after: discord.StageInstance):
        embed = discord.Embed(
            title="🎭 舞台更新",
            description=f"{after.channel.mention}\n主题：{after.topic}",
            color=discord.Color.orange()
        )
        await self.send_log(after.guild_id, "member_channel", embed)

    # ═══════════════════════════════════════
    # ⚙️  频道与其他
    # ═══════════════════════════════════════

    @commands.Cog.listener()
    async def on_guild_channel_create(self, channel):
        embed = discord.Embed(
            title="➕ 频道创建",
            description=f"{channel.mention}（类型：{channel.type}）",
            color=discord.Color.green()
        )
        await self.send_log(channel.guild.id, "misc_channel", embed)

    @commands.Cog.listener()
    async def on_guild_channel_delete(self, channel):
        embed = discord.Embed(
            title="🗑️ 频道删除",
            description=f"**{channel.name}** (`{channel.id}`)",
            color=discord.Color.red()
        )
        await self.send_log(channel.guild.id, "misc_channel", embed)

    @commands.Cog.listener()
    async def on_guild_channel_update(self, before, after):
        changes = []
        if before.name != after.name:
            changes.append(f"名称：`{before.name}` → `{after.name}`")
        if hasattr(before, 'topic') and before.topic != after.topic:
            changes.append(f"简介已更新")
        if not changes:
            return
        embed = discord.Embed(
            title="⚙️ 频道更新",
            description=f"{after.mention}\n" + "\n".join(changes),
            color=discord.Color.blurple()
        )
        await self.send_log(after.guild.id, "misc_channel", embed)

    @commands.Cog.listener()
    async def on_guild_channel_pins_update(self, channel, last_pin):
        embed = discord.Embed(
            title="📌 置顶消息更新",
            description=channel.mention,
            color=discord.Color.blurple()
        )
        await self.send_log(channel.guild.id, "misc_channel", embed)

    @commands.Cog.listener()
    async def on_guild_emojis_update(self, guild: discord.Guild, before, after):
        added   = [e for e in after if e not in before]
        removed = [e for e in before if e not in after]
        parts = []
        if added:   parts.append("新增：" + " ".join(str(e) for e in added))
        if removed: parts.append("删除：" + " ".join(e.name for e in removed))
        embed = discord.Embed(
            title="😀 表情符号更新",
            description="\n".join(parts) or "表情符号有变动",
            color=discord.Color.blurple()
        )
        await self.send_log(guild.id, "misc_channel", embed)

    @commands.Cog.listener()
    async def on_guild_stickers_update(self, guild: discord.Guild, before, after):
        embed = discord.Embed(
            title="🏷️ 贴纸更新",
            description="伺服器贴纸有变动",
            color=discord.Color.blurple()
        )
        await self.send_log(guild.id, "misc_channel", embed)

    @commands.Cog.listener()
    async def on_webhooks_update(self, channel):
        embed = discord.Embed(
            title="🪝 Webhook 变动",
            description=channel.mention,
            color=discord.Color.blurple()
        )
        await self.send_log(channel.guild.id, "misc_channel", embed)

    @commands.Cog.listener()
    async def on_invite_create(self, invite: discord.Invite):
        if not invite.guild:
            return
        embed = discord.Embed(
            title="🔗 邀请链接创建",
            color=discord.Color.green()
        )
        embed.add_field(name="频道", value=invite.channel.mention, inline=True)
        embed.add_field(name="代码", value=f"`{invite.code}`",      inline=True)
        embed.add_field(name="创建者", value=str(invite.inviter),   inline=True)
        await self.send_log(invite.guild.id, "misc_channel", embed)

    @commands.Cog.listener()
    async def on_invite_delete(self, invite: discord.Invite):
        if not invite.guild:
            return
        embed = discord.Embed(
            title="🔗 邀请链接删除",
            description=f"频道：{invite.channel.mention}  代码：`{invite.code}`",
            color=discord.Color.red()
        )
        await self.send_log(invite.guild.id, "misc_channel", embed)

    @commands.Cog.listener()
    async def on_raw_reaction_add(self, payload: discord.RawReactionActionEvent):
        embed = discord.Embed(
            title="⭐ 添加反应",
            description=f"<@{payload.user_id}> 在 <#{payload.channel_id}> 反应了 {payload.emoji}",
            color=discord.Color.green()
        )
        await self.send_log(payload.guild_id, "misc_channel", embed)

    @commands.Cog.listener()
    async def on_raw_reaction_remove(self, payload: discord.RawReactionActionEvent):
        embed = discord.Embed(
            title="⭐ 移除反应",
            description=f"<@{payload.user_id}> 在 <#{payload.channel_id}> 移除了 {payload.emoji}",
            color=discord.Color.orange()
        )
        await self.send_log(payload.guild_id, "misc_channel", embed)

    @commands.Cog.listener()
    async def on_raw_reaction_clear(self, payload: discord.RawReactionClearEvent):
        embed = discord.Embed(
            title="⭐ 清空全部反应",
            description=f"<#{payload.channel_id}>",
            color=discord.Color.red()
        )
        await self.send_log(payload.guild_id, "misc_channel", embed)

    @commands.Cog.listener()
    async def on_raw_reaction_clear_emoji(self, payload: discord.RawReactionClearEmojiEvent):
        embed = discord.Embed(
            title="⭐ 清空特定反应",
            description=f"<#{payload.channel_id}> 的 {payload.emoji}",
            color=discord.Color.red()
        )
        await self.send_log(payload.guild_id, "misc_channel", embed)

    @commands.Cog.listener()
    async def on_scheduled_event_create(self, event: discord.ScheduledEvent):
        embed = discord.Embed(
            title="📅 预定活动创建",
            description=f"**{event.name}**",
            color=discord.Color.green()
        )
        await self.send_log(event.guild.id, "misc_channel", embed)

    @commands.Cog.listener()
    async def on_scheduled_event_update(self, before: discord.ScheduledEvent, after: discord.ScheduledEvent):
        embed = discord.Embed(
            title="📅 预定活动更新",
            description=f"**{after.name}**",
            color=discord.Color.orange()
        )
        await self.send_log(after.guild.id, "misc_channel", embed)

    @commands.Cog.listener()
    async def on_scheduled_event_delete(self, event: discord.ScheduledEvent):
        embed = discord.Embed(
            title="📅 预定活动取消",
            description=f"**{event.name}**",
            color=discord.Color.red()
        )
        await self.send_log(event.guild.id, "misc_channel", embed)

    @commands.Cog.listener()
    async def on_raw_scheduled_event_user_add(self, payload):
        embed = discord.Embed(
            title="📅 参加活动",
            description=f"<@{payload.user_id}>",
            color=discord.Color.green()
        )
        await self.send_log(payload.guild_id, "misc_channel", embed)

    @commands.Cog.listener()
    async def on_raw_scheduled_event_user_remove(self, payload):
        embed = discord.Embed(
            title="📅 取消参加活动",
            description=f"<@{payload.user_id}>",
            color=discord.Color.orange()
        )
        await self.send_log(payload.guild_id, "misc_channel", embed)

    @commands.Cog.listener()
    async def on_raw_voice_channel_status_update(self, payload):
        status = payload.status or "*(已清空)*"
        embed = discord.Embed(
            title="🎤 语音频道状态更新",
            description=f"<#{payload.channel_id}> → {status}",
            color=discord.Color.blurple()
        )
        await self.send_log(payload.guild_id, "misc_channel", embed)

    @commands.Cog.listener()
    async def on_voice_channel_effect_send(self, channel, user, effect):
        embed = discord.Embed(
            title="✨ 语音特效",
            description=f"<@{user.id}> 在 {channel.mention} 发送了特效",
            color=discord.Color.gold()
        )
        await self.send_log(channel.guild.id, "misc_channel", embed)

    @commands.Cog.listener()
    async def on_soundboard_sound_create(self, sound):
        embed = discord.Embed(
            title="🎵 音板声音 ＋ 新增",
            description=f"**{sound.name}**",
            color=discord.Color.green()
        )
        await self.send_log(sound.guild_id, "misc_channel", embed)

    @commands.Cog.listener()
    async def on_raw_soundboard_sound_update(self, payload):
        embed = discord.Embed(
            title="🎵 音板声音更新",
            description=f"ID：`{payload.sound_id}`",
            color=discord.Color.blurple()
        )
        await self.send_log(payload.guild_id, "misc_channel", embed)

    @commands.Cog.listener()
    async def on_raw_soundboard_sound_delete(self, payload):
        embed = discord.Embed(
            title="🎵 音板声音删除",
            description=f"ID：`{payload.sound_id}`",
            color=discord.Color.red()
        )
        await self.send_log(payload.guild_id, "misc_channel", embed)

    @commands.Cog.listener()
    async def on_raw_soundboard_sounds_update(self, payload):
        embed = discord.Embed(
            title="🎵 音板列表更新",
            description="伺服器音板声音列表已变动",
            color=discord.Color.blurple()
        )
        await self.send_log(payload.guild_id, "misc_channel", embed)


def setup(bot):
    bot.add_cog(LogsCog(bot))
