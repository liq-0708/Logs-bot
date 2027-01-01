"""附件备份：有人发附件就先存一份，消息被删了也还找得到。"""

import asyncio

import discord
from discord.ext import commands

from app_py import texts
from app_py.changes import join
from app_py.events import log_channel
from app_py.sender import Sender

MAX_REMEMBERED = 10_000  # 记住最近几则备份的位置


def about(message: discord.Message | None) -> dict:
    user = message and message.author
    return {
        "user": user and user.mention,
        "user_name": user and str(user),
        "user_id": user and user.id,
        "avatar": user and user.display_avatar.url,
    }


async def download(attachments, limit: int, *, use_cached: bool = False) -> tuple[list[discord.File], list[str]]:
    """下载附件，返回（档案，没能下载的档名）。超过伺服器上传上限的就不下载了。"""
    files, failed = [], []
    for attachment in attachments:
        try:
            if attachment.size > limit:
                raise ValueError("超过伺服器的上传上限")
            files.append(await attachment.to_file(use_cached=use_cached))
        except Exception as error:
            print(f"[AttachmentLogger] 无法下载附件 {attachment.filename}: {error}")
            failed.append(attachment.filename)
    return files, failed


class AttachmentLogger(discord.Cog):
    def __init__(self, bot: discord.Bot):
        self.bot = bot
        self.sender = Sender()
        self.backups: dict[int, asyncio.Task] = {}  # 消息 ID → 备份工作，做完会得到备份消息的链接
        self.slots = asyncio.Semaphore(3)  # 同时只处理几则，避免一次下载太多占满内存

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.guild is None or message.author.bot or not message.attachments:
            return
        channel = log_channel(message.guild, "attachment_backup")
        if channel is None:
            return
        self.backups[message.id] = asyncio.create_task(self.backup(channel, message))
        if len(self.backups) > MAX_REMEMBERED:
            del self.backups[next(iter(self.backups))]

    async def backup(self, channel: discord.TextChannel, message: discord.Message) -> str | None:
        async with self.slots:
            files, failed = await download(message.attachments, channel.guild.filesize_limit)
            embed = texts.embed(
                "events.attachment_backup",
                **about(message),
                channel=message.channel.mention,
                link=message.jump_url,
                message_id=message.id,
                failed=join(failed),
            )
            try:
                sent = await channel.send(embed=embed, files=files)
            except Exception as error:
                print(f"[AttachmentLogger] 无法发送到附件频道: {error}")
                return None
            return sent.jump_url if files else None

    @commands.Cog.listener()
    async def on_raw_message_delete(self, payload: discord.RawMessageDeleteEvent):
        await self.report(payload, payload.message_id, payload.cached_message)

    @commands.Cog.listener()
    async def on_raw_bulk_message_delete(self, payload: discord.RawBulkMessageDeleteEvent):
        cached = {message.id: message for message in payload.cached_messages}
        for message_id in payload.message_ids:
            await self.report(payload, message_id, cached.get(message_id))

    async def report(self, payload, message_id: int, message: discord.Message | None) -> None:
        backup = self.backups.pop(message_id, None)
        guild = self.bot.get_guild(payload.guild_id)
        channel = log_channel(guild, "attachment_delete")
        attachments = message.attachments if message and not message.author.bot else []
        if channel is None or not (backup or attachments):
            return

        link, files = await backup if backup else None, []
        if link is None:  # 没有备份，只能趁 Discord 的暂存还在时抢救看看
            async with self.slots:
                files, _ = await download(attachments, guild.filesize_limit, use_cached=True)
        embed = texts.embed(
            "events.attachment_delete",
            **about(message),
            channel=f"<#{payload.channel_id}>",
            message_id=message_id,
            files=join(attachment.filename for attachment in attachments),
            backup_link=link,
        )
        if files:
            await channel.send(embed=embed, files=files)
        else:
            self.sender.send(channel, embed)


def setup(bot):
    bot.add_cog(AttachmentLogger(bot))
