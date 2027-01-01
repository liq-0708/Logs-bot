"""日志监听器。

这里只负责把事件整理成变量：显示什么写在 texts.toml，要不要记录由各伺服器用 /logs 决定。
"""

import datetime

import discord
from discord.ext import commands

from app_py import texts
from app_py.changes import (
    Raw,
    audit_action,
    audit_lines,
    audit_target,
    compare,
    compare_lists,
    compare_overwrites,
    compare_permissions,
    join,
    pick,
    show,
)
from app_py.events import is_enabled, log_channel
from app_py.sender import Sender

GUILD_FIELDS = (
    "name",
    "icon",
    "description",
    "banner",
    "splash",
    "discovery_splash",
    "owner",
    "afk_channel",
    "afk_timeout",
    "verification_level",
    "default_notifications",
    "explicit_content_filter",
    "mfa_level",
    "nsfw_level",
    "preferred_locale",
    "system_channel",
    "system_channel_flags",
    "rules_channel",
    "public_updates_channel",
    "premium_tier",
    "premium_subscription_count",
    "premium_progress_bar_enabled",
)
CHANNEL_FIELDS = (
    "name",
    "topic",
    "type",
    "category",
    "nsfw",
    "slowmode_delay",
    "bitrate",
    "user_limit",
    "rtc_region",
    "video_quality_mode",
    "default_auto_archive_duration",
    "default_thread_slowmode_delay",
    "default_sort_order",
    "default_reaction_emoji",
    "requires_tag",
)
ROLE_FIELDS = ("name", "hoist", "mentionable", "icon", "unicode_emoji")
THREAD_FIELDS = ("name", "archived", "locked", "slowmode_delay", "auto_archive_duration", "invitable")
USER_FIELDS = ("name", "global_name", "discriminator", "avatar", "avatar_decoration")
EVENT_FIELDS = ("name", "description", "start_time", "end_time", "status", "image")
VOICE_FIELDS = {
    "voice_server_mute": ("mute", "deaf"),
    "voice_self_mute": ("self_mute", "self_deaf"),
    "voice_stream": ("self_stream",),
    "voice_video": ("self_video",),
    "voice_stage": ("suppress", "requested_to_speak_at"),
}


def relative(moment: datetime.datetime | None) -> str | None:
    return discord.utils.format_dt(moment, "R") if moment else None


def message_link(payload) -> str:
    return f"https://discord.com/channels/{payload.guild_id}/{payload.channel_id}/{payload.message_id}"


def file_names(attachments) -> str:
    return join(attachment.filename for attachment in attachments)


def role_colors(role: discord.Role) -> str:
    """渐变身份组会有两到三种颜色。"""
    colors = role.colours
    return " ".join(str(color) for color in (colors.primary, colors.secondary, colors.tertiary) if color)


def event_place(event: discord.ScheduledEvent):
    place = event.location and event.location.value
    return Raw(f"<#{place.id}>") if hasattr(place, "id") else place


def describe_activity(activity) -> str:
    return texts.get(
        "events.presence_activity.activity",
        type=texts.name("values", activity.type.name),
        name=getattr(activity, "title", None) or activity.name,
    )


class LogsCog(discord.Cog):
    def __init__(self, bot: discord.Bot):
        self.bot = bot
        self.sender = Sender()

    def log(self, guild: discord.Guild | None, key: str, /, **values) -> None:
        """这个监听器在该伺服器有开启的话，就按 texts.toml 的范本送出一则日志。"""
        channel = log_channel(guild, key)
        if channel is not None:
            self.sender.send(channel, texts.embed(f"events.{key}", **values))

    def who(self, user, guild: discord.Guild | None = None) -> dict:
        """{user} {user_name} {user_id} {avatar}。user 可以是成员、用户、ID 或 None。"""
        user_id = user if isinstance(user, int) else getattr(user, "id", None)
        if isinstance(user, int):
            user = (guild and guild.get_member(user_id)) or self.bot.get_user(user_id)
        return {
            "user": f"<@{user_id}>" if user_id else None,
            "user_id": user_id,
            "user_name": str(user) if user else None,
            "avatar": user.display_avatar.url if user else None,
        }

    def where(self, channel_id: int, guild: discord.Guild) -> dict:
        """{channel} {channel_name} {channel_id}"""
        channel = guild.get_channel_or_thread(channel_id)
        return {
            "channel": f"<#{channel_id}>",
            "channel_id": channel_id,
            "channel_name": channel.name if channel else None,
        }

    # ═══════════════════════════════════════
    # 🛡️  审核与管理
    # ═══════════════════════════════════════

    @commands.Cog.listener()
    async def on_raw_audit_log_entry(self, entry: discord.RawAuditLogEntryEvent):
        who = self.who(entry.user_id, entry.guild)
        who["user"] = who["user"] or texts.get("values.system")  # 有些操作不是由人执行的
        self.log(
            entry.guild,
            "audit_log",
            **who,
            action=audit_action(entry),
            target=audit_target(entry),
            reason=entry.reason,
            changes=audit_lines(entry),
        )

    def about_rule(self, rule: discord.AutoModRule) -> dict:
        return {
            "rule": rule.name,
            "rule_id": rule.id,
            "enabled": show(rule.enabled),
            "trigger": texts.name("values", rule.trigger_type.name),
            "actions": join(texts.name("values", action.type.name) for action in rule.actions),
            **self.who(rule.creator_id, rule.guild),
        }

    @commands.Cog.listener()
    async def on_auto_moderation_rule_create(self, rule: discord.AutoModRule):
        self.log(rule.guild, "automod_rule_create", **self.about_rule(rule))

    @commands.Cog.listener()
    async def on_auto_moderation_rule_update(self, rule: discord.AutoModRule):
        self.log(rule.guild, "automod_rule_update", **self.about_rule(rule))

    @commands.Cog.listener()
    async def on_auto_moderation_rule_delete(self, rule: discord.AutoModRule):
        self.log(rule.guild, "automod_rule_delete", **self.about_rule(rule))

    @commands.Cog.listener()
    async def on_auto_moderation_action_execution(self, payload: discord.AutoModActionExecutionEvent):
        if payload.guild is None:
            return
        place = (
            self.where(payload.channel_id, payload.guild)
            if payload.channel_id
            else dict.fromkeys(("channel", "channel_id", "channel_name"))
        )
        self.log(
            payload.guild,
            "automod_action",
            **self.who(payload.user_id, payload.guild),
            **place,
            rule_id=payload.rule_id,
            trigger=texts.name("values", payload.rule_trigger_type.name),
            action=texts.name("values", payload.action.type.name),
            keyword=payload.matched_keyword,
            matched=payload.matched_content,
            content=payload.content,
        )

    @commands.Cog.listener()
    async def on_member_ban(self, guild: discord.Guild, user: discord.User):
        self.log(guild, "member_ban", **self.who(user))

    @commands.Cog.listener()
    async def on_member_unban(self, guild: discord.Guild, user: discord.User):
        self.log(guild, "member_unban", **self.who(user))

    @commands.Cog.listener()
    async def on_guild_update(self, before: discord.Guild, after: discord.Guild):
        lines = compare(pick(before, *GUILD_FIELDS), pick(after, *GUILD_FIELDS))
        lines += compare_lists("features", before.features, after.features)
        self.log(after, "guild_update", guild=after.name, changes="\n".join(lines))

    def about_role(self, role: discord.Role) -> dict:
        return {"role": role.mention, "role_name": role.name, "role_id": role.id}

    @commands.Cog.listener()
    async def on_guild_role_create(self, role: discord.Role):
        self.log(role.guild, "role_create", **self.about_role(role))

    @commands.Cog.listener()
    async def on_guild_role_delete(self, role: discord.Role):
        self.log(role.guild, "role_delete", **self.about_role(role))

    @commands.Cog.listener()
    async def on_guild_role_update(self, before: discord.Role, after: discord.Role):
        lines = compare(
            {**pick(before, *ROLE_FIELDS), "color": role_colors(before)},
            {**pick(after, *ROLE_FIELDS), "color": role_colors(after)},
        )
        lines += compare_permissions("permissions", before.permissions.value, after.permissions.value)
        if lines:
            self.log(after.guild, "role_update", **self.about_role(after), changes="\n".join(lines))
        if before.position != after.position:
            self.log(after.guild, "role_position", **self.about_role(after), old=before.position, new=after.position)

    def about_integration(self, integration: discord.Integration) -> dict:
        return {
            "integration": integration.name,
            "integration_id": integration.id,
            "type": texts.name("values", integration.type),
            **self.who(integration.user),
        }

    @commands.Cog.listener()
    async def on_integration_create(self, integration: discord.Integration):
        self.log(integration.guild, "integration_create", **self.about_integration(integration))

    @commands.Cog.listener()
    async def on_integration_update(self, integration: discord.Integration):
        self.log(integration.guild, "integration_update", **self.about_integration(integration))

    @commands.Cog.listener()
    async def on_raw_integration_delete(self, payload: discord.RawIntegrationDeleteEvent):
        # 移除机器人时，机器人账号的 ID 就是 application_id，可以借此查到名字
        guild = self.bot.get_guild(payload.guild_id)
        self.log(
            guild,
            "integration_delete",
            **self.who(payload.application_id, guild),
            integration_id=payload.integration_id,
        )

    @commands.Cog.listener()
    async def on_guild_integrations_update(self, guild: discord.Guild):
        self.log(guild, "integrations_change", guild=guild.name)

    @commands.Cog.listener()
    async def on_guild_available(self, guild: discord.Guild):
        self.log(guild, "guild_available", guild=guild.name)

    @commands.Cog.listener()
    async def on_guild_unavailable(self, guild: discord.Guild):
        self.log(guild, "guild_unavailable", guild=guild.name)

    def about_command(self, ctx: discord.ApplicationContext) -> dict:
        return {
            "command": ctx.command.qualified_name,
            **self.who(ctx.author),
            **self.where(ctx.channel_id, ctx.guild),
        }

    @commands.Cog.listener()
    async def on_application_command_completion(self, ctx: discord.ApplicationContext):
        if ctx.guild:
            self.log(ctx.guild, "bot_command", **self.about_command(ctx))

    @commands.Cog.listener()
    async def on_application_command_error(self, ctx: discord.ApplicationContext, error: discord.DiscordException):
        if ctx.guild:
            denied = isinstance(error, commands.MissingPermissions)
            reason = texts.get("errors.no_permission") if denied else error
            self.log(ctx.guild, "bot_command_error", **self.about_command(ctx), error=reason)

    def about_entitlement(self, entitlement: discord.Entitlement) -> tuple[discord.Guild | None, dict]:
        # 没有归属伺服器或用户时，py-cord 给的是 MISSING（会被当成 False）
        guild = self.bot.get_guild(entitlement.guild_id or 0)
        return guild, {
            "sku_id": entitlement.sku_id,
            "type": texts.name("values", entitlement.type.name),
            "ends": relative(entitlement.ends_at or None),
            **self.who(entitlement.user_id or None, guild),
        }

    @commands.Cog.listener()
    async def on_entitlement_create(self, entitlement: discord.Entitlement):
        guild, values = self.about_entitlement(entitlement)
        self.log(guild, "entitlement_create", **values)

    @commands.Cog.listener()
    async def on_entitlement_update(self, entitlement: discord.Entitlement):
        guild, values = self.about_entitlement(entitlement)
        self.log(guild, "entitlement_update", **values)

    @commands.Cog.listener()
    async def on_entitlement_delete(self, entitlement: discord.Entitlement):
        guild, values = self.about_entitlement(entitlement)
        self.log(guild, "entitlement_delete", **values)

    # ═══════════════════════════════════════
    # 💬  消息与讨论
    # ═══════════════════════════════════════

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        # 机器人的消息一律跳过，否则自己发的日志又会触发日志，没完没了
        if message.guild is None or message.author.bot or message.is_system():
            return
        self.log(
            message.guild,
            "message_create",
            **self.who(message.author),
            **self.where(message.channel.id, message.guild),
            message_id=message.id,
            link=message.jump_url,
            content=message.content,
            attachments=file_names(message.attachments),
            stickers=join(sticker.name for sticker in message.stickers),
        )

    @commands.Cog.listener()
    async def on_raw_message_edit(self, payload: discord.RawMessageUpdateEvent):
        guild = self.bot.get_guild(payload.guild_id)
        if guild is None:
            return
        before, after = payload.cached_message, payload.new_message
        if after.author == self.bot.user:
            return
        # 网址展开预览、置顶、投票结束也会触发这个事件，要排除掉不是真的编辑的情况
        edited, removed = after.edited_at is not None, []
        if before is not None:
            edited = before.content != after.content
            removed = [file for file in before.attachments if file not in after.attachments]
        if not edited and not removed:
            return
        self.log(
            guild,
            "message_edit",
            **self.who(after.author),
            **self.where(payload.channel_id, guild),
            message_id=payload.message_id,
            link=message_link(payload),
            before=(before.content or texts.get("values.empty")) if before and edited else None,
            after=(after.content or texts.get("values.empty")) if edited else None,
            removed=file_names(removed),
        )

    @commands.Cog.listener()
    async def on_raw_message_delete(self, payload: discord.RawMessageDeleteEvent):
        guild = self.bot.get_guild(payload.guild_id)
        if guild is None:
            return
        values = {**self.who(None), "content": None, "attachments": None, "stickers": None, "backup": None}
        if message := payload.cached_message:
            values = {
                **self.who(message.author),
                "content": message.content or texts.get("values.no_text"),
                "attachments": file_names(message.attachments),
                "stickers": join(sticker.name for sticker in message.stickers),
                "backup": None,
            }
            if message.attachments and log_channel(guild, "attachment_backup"):
                values["backup"] = texts.get("events.message_delete.backup")
        self.log(
            guild, "message_delete", **self.where(payload.channel_id, guild), message_id=payload.message_id, **values
        )

    @commands.Cog.listener()
    async def on_raw_bulk_message_delete(self, payload: discord.RawBulkMessageDeleteEvent):
        guild = self.bot.get_guild(payload.guild_id)
        if guild is None:
            return
        lines = [
            texts.get(
                "events.message_bulk_delete.line",
                **self.who(message.author),
                content=texts.clip(message.content, 100)
                or file_names(message.attachments)
                or texts.get("values.no_text"),
            )
            for message in sorted(payload.cached_messages, key=lambda message: message.id)
        ]
        self.log(
            guild,
            "message_bulk_delete",
            **self.where(payload.channel_id, guild),
            count=len(payload.message_ids),
            messages="\n".join(lines),
        )

    def about_thread(self, thread: discord.Thread) -> dict:
        return {
            "thread": thread.mention,
            "thread_id": thread.id,
            "thread_name": thread.name,
            **self.where(thread.parent_id, thread.guild),
            **self.who(thread.owner_id, thread.guild),
        }

    @commands.Cog.listener()
    async def on_thread_create(self, thread: discord.Thread):
        self.log(thread.guild, "thread_create", **self.about_thread(thread))

    @commands.Cog.listener()
    async def on_thread_update(self, before: discord.Thread, after: discord.Thread):
        lines = compare(
            {**pick(before, *THREAD_FIELDS), "pinned": before.flags.pinned},
            {**pick(after, *THREAD_FIELDS), "pinned": after.flags.pinned},
        )
        lines += compare_lists(
            "tags", [tag.name for tag in before.applied_tags], [tag.name for tag in after.applied_tags]
        )
        if lines:
            self.log(after.guild, "thread_update", **self.about_thread(after), changes="\n".join(lines))

    @commands.Cog.listener()
    async def on_raw_thread_delete(self, payload: discord.RawThreadDeleteEvent):
        guild = self.bot.get_guild(payload.guild_id)
        if guild is None:
            return
        self.log(
            guild,
            "thread_delete",
            thread_id=payload.thread_id,
            thread_name=payload.thread and payload.thread.name,
            **self.where(payload.parent_id, guild),
            **self.who(payload.thread and payload.thread.owner_id, guild),
        )

    @commands.Cog.listener()
    async def on_thread_join(self, thread: discord.Thread):
        if thread.archived:  # 归档中的讨论串被修改（例如锁定）也会触发，但它并没有重新开启
            self.log(thread.guild, "thread_update", **self.about_thread(thread), changes=None)
        else:
            self.log(thread.guild, "thread_visible", **self.about_thread(thread))

    @commands.Cog.listener()
    async def on_thread_remove(self, thread: discord.Thread):
        self.log(thread.guild, "thread_hidden", **self.about_thread(thread))

    @commands.Cog.listener()
    async def on_thread_member_join(self, member: discord.ThreadMember):
        thread = member.thread
        self.log(
            thread.guild, "thread_member_join", **{**self.about_thread(thread), **self.who(member.id, thread.guild)}
        )

    @commands.Cog.listener()
    async def on_raw_thread_member_remove(self, payload: discord.RawThreadMembersUpdateEvent):
        guild = self.bot.get_guild(payload.guild_id)
        thread = guild and guild.get_thread(payload.thread_id)
        if thread is None:
            return
        # 一次移除多人时 py-cord 会用同一份资料重复触发，把名单取走后，后面几次就是空的
        for user_id in payload.data.pop("removed_member_ids", []):
            self.log(guild, "thread_member_remove", **{**self.about_thread(thread), **self.who(int(user_id), guild)})

    def about_vote(self, payload: discord.RawMessagePollVoteEvent, guild: discord.Guild) -> dict:
        message = self.bot.get_message(payload.message_id)
        poll = message and message.poll
        answer = poll and poll.get_answer(payload.answer_id)
        return {
            **self.who(payload.user_id, guild),
            **self.where(payload.channel_id, guild),
            "link": message_link(payload),
            "question": poll and poll.question.text,
            "answer": answer and answer.text,
        }

    @commands.Cog.listener()
    async def on_raw_poll_vote_add(self, payload: discord.RawMessagePollVoteEvent):
        if guild := self.bot.get_guild(payload.guild_id):
            self.log(guild, "poll_vote_add", **self.about_vote(payload, guild))

    @commands.Cog.listener()
    async def on_raw_poll_vote_remove(self, payload: discord.RawMessagePollVoteEvent):
        if guild := self.bot.get_guild(payload.guild_id):
            self.log(guild, "poll_vote_remove", **self.about_vote(payload, guild))

    @commands.Cog.listener()
    async def on_raw_typing(self, payload: discord.RawTypingEvent):
        if guild := self.bot.get_guild(payload.guild_id):
            self.log(guild, "typing", **self.who(payload.user_id, guild), **self.where(payload.channel_id, guild))

    # ═══════════════════════════════════════
    # 👥  成员与语音
    # ═══════════════════════════════════════

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member):
        self.log(
            member.guild,
            "member_join",
            **self.who(member),
            created=relative(member.created_at),
            member_count=member.guild.member_count,
        )

    @commands.Cog.listener()
    async def on_raw_member_remove(self, payload: discord.RawMemberRemoveEvent):
        guild, user = self.bot.get_guild(payload.guild_id), payload.user
        if guild is None:
            return
        roles = [role.mention for role in getattr(user, "roles", []) if not role.is_default()]
        self.log(
            guild,
            "member_remove",
            **self.who(user),
            joined=relative(getattr(user, "joined_at", None)),
            roles=join(roles),
            member_count=guild.member_count,
        )

    @commands.Cog.listener()
    async def on_raw_member_update(self, payload: discord.RawMemberUpdateEvent):
        before, after = payload.cached_member, payload.member
        guild, who = after.guild, self.who(after)
        if before is None:  # 没有旧资料可以比较，只能记录有变动
            self.log(guild, "member_other", **who, changes=None)
            return

        if before.nick != after.nick:
            self.log(guild, "member_nick", **who, old=show(before.nick), new=show(after.nick))

        if before.roles != after.roles:
            added = [role.mention for role in after.roles if role not in before.roles]
            removed = [role.mention for role in before.roles if role not in after.roles]
            self.log(guild, "member_roles", **who, added=join(added), removed=join(removed))

        # 禁言自然到期不会有事件，所以只看「现在」是否还在禁言中
        now = discord.utils.utcnow()
        old_until, until = before.communication_disabled_until, after.communication_disabled_until
        if until and until > now and until != old_until:
            state = texts.get("events.member_timeout.started", until=discord.utils.format_dt(until, "f"))
            self.log(guild, "member_timeout", **who, state=state)
        elif old_until and old_until > now and not until:
            self.log(guild, "member_timeout", **who, state=texts.get("events.member_timeout.stopped"))

        lines = compare(
            *(pick(member, "guild_avatar", "guild_banner", "guild_avatar_decoration") for member in (before, after))
        )
        if lines:
            self.log(guild, "member_avatar", **who, changes="\n".join(lines))

        if bool(before.premium_since) != bool(after.premium_since):
            state = "started" if after.premium_since else "stopped"
            self.log(guild, "member_boost", **who, state=texts.get(f"events.member_boost.{state}"))

        if before.pending and not after.pending:
            self.log(guild, "member_pending", **who)

        lines = compare(pick(before, "flags"), pick(after, "flags"))
        if lines:
            self.log(guild, "member_other", **who, changes="\n".join(lines))

    @commands.Cog.listener()
    async def on_user_update(self, before: discord.User, after: discord.User):
        lines = compare(
            {**pick(before, *USER_FIELDS), "tag": before.primary_guild and before.primary_guild.tag},
            {**pick(after, *USER_FIELDS), "tag": after.primary_guild and after.primary_guild.tag},
        )
        if lines:  # 用户资料不属于任何一个伺服器，所以有他在的伺服器都要记录
            for guild in after.mutual_guilds:
                self.log(guild, "user_update", **self.who(after), changes="\n".join(lines))

    @commands.Cog.listener()
    async def on_presence_update(self, before: discord.Member, after: discord.Member):
        guild = after.guild
        if before.raw_status != after.raw_status and is_enabled(guild.id, "presence_status"):
            old, new = texts.name("values", before.raw_status), texts.name("values", after.raw_status)
            self.log(guild, "presence_status", **self.who(after), old=old, new=new)
        if before.activities != after.activities and is_enabled(guild.id, "presence_activity"):
            old, new = ([describe_activity(activity) for activity in member.activities] for member in (before, after))
            started, stopped = [item for item in new if item not in old], [item for item in old if item not in new]
            if started or stopped:
                self.log(guild, "presence_activity", **self.who(after), started=join(started), stopped=join(stopped))

    @commands.Cog.listener()
    async def on_voice_state_update(
        self, member: discord.Member, before: discord.VoiceState, after: discord.VoiceState
    ):
        who = self.who(member)
        if before.channel != after.channel:
            key = "voice_join" if before.channel is None else "voice_leave" if after.channel is None else "voice_move"
            old = before.channel and before.channel.mention
            self.log(member.guild, key, **who, channel=(after.channel or before.channel).mention, old_channel=old)
            return
        for key, fields in VOICE_FIELDS.items():
            lines = compare(pick(before, *fields), pick(after, *fields))
            if lines:
                self.log(
                    member.guild, key, **who, channel=after.channel and after.channel.mention, changes="\n".join(lines)
                )

    def about_stage(self, stage: discord.StageInstance) -> dict:
        return {"topic": stage.topic, **self.where(stage.channel_id, stage.guild)}

    @commands.Cog.listener()
    async def on_stage_instance_create(self, stage: discord.StageInstance):
        self.log(stage.guild, "stage_create", **self.about_stage(stage))

    @commands.Cog.listener()
    async def on_stage_instance_update(self, before: discord.StageInstance, after: discord.StageInstance):
        self.log(after.guild, "stage_update", **self.about_stage(after), old_topic=before.topic)

    @commands.Cog.listener()
    async def on_stage_instance_delete(self, stage: discord.StageInstance):
        self.log(stage.guild, "stage_delete", **self.about_stage(stage))

    # ═══════════════════════════════════════
    # ⚙️  频道与其他
    # ═══════════════════════════════════════

    def about_channel(self, channel) -> dict:
        return {
            "channel": channel.mention,
            "channel_id": channel.id,
            "channel_name": channel.name,
            "type": texts.name("values", channel.type.name),
            "category": channel.category and channel.category.name,
        }

    @commands.Cog.listener()
    async def on_guild_channel_create(self, channel):
        self.log(channel.guild, "channel_create", **self.about_channel(channel))

    @commands.Cog.listener()
    async def on_guild_channel_delete(self, channel):
        self.log(channel.guild, "channel_delete", **self.about_channel(channel))

    @commands.Cog.listener()
    async def on_guild_channel_update(self, before, after):
        lines = compare(pick(before, *CHANNEL_FIELDS), pick(after, *CHANNEL_FIELDS))
        old_tags, new_tags = (
            [tag.name for tag in getattr(channel, "available_tags", [])] for channel in (before, after)
        )
        lines += compare_lists("tags", old_tags, new_tags)
        lines += compare_overwrites(before.overwrites, after.overwrites)
        if lines:
            self.log(after.guild, "channel_update", **self.about_channel(after), changes="\n".join(lines))
        if before.position != after.position:
            self.log(
                after.guild, "channel_position", **self.about_channel(after), old=before.position, new=after.position
            )

    @commands.Cog.listener()
    async def on_guild_channel_pins_update(self, channel, last_pin: datetime.datetime | None):
        self.log(channel.guild, "channel_pins", **self.where(channel.id, channel.guild), time=relative(last_pin))

    @commands.Cog.listener()
    async def on_guild_emojis_update(self, guild: discord.Guild, before, after):
        old = {emoji.id: emoji for emoji in before}
        self.log(
            guild,
            "emoji_update",
            added=" ".join(str(emoji) for emoji in after if emoji.id not in old),
            removed=" ".join(emoji.name for emoji in before if emoji not in after),
            renamed=join(
                f"{old[emoji.id].name} → {emoji.name}"
                for emoji in after
                if emoji.id in old and old[emoji.id].name != emoji.name
            ),
        )

    @commands.Cog.listener()
    async def on_guild_stickers_update(self, guild: discord.Guild, before, after):
        old = {sticker.id: sticker for sticker in before}
        self.log(
            guild,
            "sticker_update",
            added=join(sticker.name for sticker in after if sticker.id not in old),
            removed=join(sticker.name for sticker in before if sticker not in after),
            renamed=join(
                f"{old[sticker.id].name} → {sticker.name}"
                for sticker in after
                if sticker.id in old and old[sticker.id].name != sticker.name
            ),
        )

    @commands.Cog.listener()
    async def on_webhooks_update(self, channel):
        self.log(channel.guild, "webhook_update", **self.where(channel.id, channel.guild))

    def about_invite(self, invite: discord.Invite) -> dict:
        place = (
            self.where(invite.channel.id, invite.guild)
            if invite.channel
            else dict.fromkeys(("channel", "channel_id", "channel_name"))
        )
        return {"code": invite.code, "link": invite.url, **place}

    @commands.Cog.listener()
    async def on_invite_create(self, invite: discord.Invite):
        if not isinstance(invite.guild, discord.Guild):
            return
        expires = invite.created_at + datetime.timedelta(seconds=invite.max_age) if invite.max_age else None
        self.log(
            invite.guild,
            "invite_create",
            **self.about_invite(invite),
            **self.who(invite.inviter),
            expires=relative(expires) or texts.get("values.never"),
            max_uses=invite.max_uses or texts.get("values.unlimited"),
            temporary=show(bool(invite.temporary)),
        )

    @commands.Cog.listener()
    async def on_invite_delete(self, invite: discord.Invite):
        if isinstance(invite.guild, discord.Guild):
            self.log(invite.guild, "invite_delete", **self.about_invite(invite))

    def log_reaction(self, key: str, payload, **values) -> None:
        if guild := self.bot.get_guild(payload.guild_id):
            self.log(guild, key, **values, **self.where(payload.channel_id, guild), link=message_link(payload))

    @commands.Cog.listener()
    async def on_raw_reaction_add(self, payload: discord.RawReactionActionEvent):
        self.log_reaction("reaction_add", payload, **self.who(payload.user_id), emoji=str(payload.emoji))

    @commands.Cog.listener()
    async def on_raw_reaction_remove(self, payload: discord.RawReactionActionEvent):
        self.log_reaction("reaction_remove", payload, **self.who(payload.user_id), emoji=str(payload.emoji))

    # 下面两个 Discord 不会告诉我们是谁清除的
    @commands.Cog.listener()
    async def on_raw_reaction_clear(self, payload: discord.RawReactionClearEvent):
        self.log_reaction("reaction_clear", payload)

    @commands.Cog.listener()
    async def on_raw_reaction_clear_emoji(self, payload: discord.RawReactionClearEmojiEvent):
        self.log_reaction("reaction_clear_emoji", payload, emoji=str(payload.emoji))

    def about_event(self, event: discord.ScheduledEvent) -> dict:
        return {
            "event": event.name,
            "event_id": event.id,
            "description": event.description,
            "link": event.url,
            "place": show(event_place(event)),
            "start": show(event.start_time),
            "end": show(event.end_time) if event.end_time else None,
            **self.who(event.creator_id, event.guild),
        }

    @commands.Cog.listener()
    async def on_scheduled_event_create(self, event: discord.ScheduledEvent):
        self.log(event.guild, "event_create", **self.about_event(event))

    @commands.Cog.listener()
    async def on_scheduled_event_update(self, before: discord.ScheduledEvent | None, after: discord.ScheduledEvent):
        lines = []
        if before is not None:
            lines = compare(
                {**pick(before, *EVENT_FIELDS), "place": event_place(before)},
                {**pick(after, *EVENT_FIELDS), "place": event_place(after)},
            )
        self.log(after.guild, "event_update", **self.about_event(after), changes="\n".join(lines))

    @commands.Cog.listener()
    async def on_scheduled_event_delete(self, event: discord.ScheduledEvent):
        self.log(event.guild, "event_delete", **self.about_event(event))

    def about_event_user(self, payload: discord.RawScheduledEventSubscription) -> dict:
        event = payload.guild.get_scheduled_event(payload.event_id)
        return {
            "event": event and event.name,
            "event_id": payload.event_id,
            "link": event and event.url,
            **self.who(payload.user_id, payload.guild),
        }

    @commands.Cog.listener()
    async def on_raw_scheduled_event_user_add(self, payload: discord.RawScheduledEventSubscription):
        self.log(payload.guild, "event_user_add", **self.about_event_user(payload))

    @commands.Cog.listener()
    async def on_raw_scheduled_event_user_remove(self, payload: discord.RawScheduledEventSubscription):
        self.log(payload.guild, "event_user_remove", **self.about_event_user(payload))

    @commands.Cog.listener()
    async def on_voice_channel_status_update(self, channel, before: str | None, after: str | None):
        self.log(
            channel.guild,
            "voice_status",
            **self.where(channel.id, channel.guild),
            old=before,
            status=after or texts.get("values.cleared"),
        )

    @commands.Cog.listener()
    async def on_voice_channel_effect_send(self, effect: discord.VoiceChannelEffectSendEvent):
        self.log(
            effect.guild,
            "voice_effect",
            **self.who(effect.user),
            channel=effect.channel and effect.channel.mention,
            emoji=effect.emoji and str(effect.emoji),
            sound=getattr(effect.sound, "name", None),
        )

    def about_sound(self, sound: discord.SoundboardSound) -> dict:
        return {
            "sound": sound.name,
            "sound_id": sound.id,
            "emoji": str(sound.emoji) if sound.emoji else None,
            **self.who(sound.user),
        }

    @commands.Cog.listener()
    async def on_soundboard_sound_create(self, sound: discord.SoundboardSound):
        self.log(sound.guild, "sound_create", **self.about_sound(sound))

    @commands.Cog.listener()
    async def on_soundboard_sound_update(self, before: discord.SoundboardSound, after: discord.SoundboardSound):
        lines = compare(
            pick(before, "name", "volume", "emoji", "available"), pick(after, "name", "volume", "emoji", "available")
        )
        self.log(after.guild, "sound_update", **self.about_sound(after), changes="\n".join(lines))

    @commands.Cog.listener()
    async def on_soundboard_sound_delete(self, sound: discord.SoundboardSound):
        self.log(sound.guild, "sound_delete", **self.about_sound(sound))

    @commands.Cog.listener()
    async def on_raw_soundboard_sounds_update(self, sounds: list[discord.SoundboardSound]):
        if sounds:
            self.log(sounds[0].guild, "sound_list", sounds=join(sound.name for sound in sounds))


def setup(bot):
    bot.add_cog(LogsCog(bot))
