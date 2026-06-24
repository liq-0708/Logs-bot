import discord
from discord.ext import commands
import database.db as db

class AttachmentLogger(discord.Cog):
    def __init__(self, bot: discord.Bot):
        self.bot = bot
        # message_id -> list of discord.File-ready data (stored as attachment objects)
        # We store the actual discord.Attachment objects; files are re-fetched on delete
        self._cache: dict[int, list[discord.Attachment]] = {}

    async def _get_attach_channel(self, guild: discord.Guild) -> discord.TextChannel | None:
        config = db.get_guild_config(guild.id)
        ch_id = config.get("attachment_channel")
        if not ch_id:
            return None
        return guild.get_channel(ch_id)

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot or not message.guild or not message.attachments:
            return

        # Cache the attachment objects keyed by message id
        self._cache[message.id] = message.attachments

        attach_channel = await self._get_attach_channel(message.guild)
        if not attach_channel:
            return

        files = []
        for attachment in message.attachments:
            try:
                files.append(await attachment.to_file())
            except Exception as e:
                print(f"[AttachmentLogger] 无法下载附件: {e}")

        if not files:
            return

        embed = discord.Embed(
            title="📁 附件备份",
            color=discord.Color.blurple(),
            timestamp=discord.utils.utcnow()
        )
        embed.add_field(name="作者", value=f"{message.author.mention} (`{message.author.id}`)", inline=True)
        embed.add_field(name="频道", value=message.channel.mention, inline=True)
        embed.add_field(name="跳转", value=f"[点击]({message.jump_url})", inline=True)
        embed.set_footer(text=f"消息 ID: {message.id}")

        try:
            await attach_channel.send(embed=embed, files=files)
        except Exception as e:
            print(f"[AttachmentLogger] 无法发送到附件频道: {e}")

    @commands.Cog.listener()
    async def on_raw_message_delete(self, payload: discord.RawMessageDeleteEvent):
        if not payload.guild_id:
            return

        cached_attachments = self._cache.pop(payload.message_id, None)
        if not cached_attachments:
            return  # 没有附件缓存，不做处理

        guild = self.bot.get_guild(payload.guild_id)
        if not guild:
            return

        attach_channel = await self._get_attach_channel(guild)
        if not attach_channel:
            return

        # 尝试重新下载并发送被删除消息中的附件
        files = []
        for attachment in cached_attachments:
            try:
                files.append(await attachment.to_file())
            except Exception:
                pass  # 附件 URL 已失效则跳过

        if not files:
            return

        author_info = ""
        if payload.cached_message:
            author_info = f"\n作者：{payload.cached_message.author.mention} (`{payload.cached_message.author.id}`)"

        embed = discord.Embed(
            title="🗑️ 已删除消息的附件",
            description=f"频道：<#{payload.channel_id}>{author_info}",
            color=discord.Color.red(),
            timestamp=discord.utils.utcnow()
        )
        embed.set_footer(text=f"消息 ID: {payload.message_id}")

        try:
            await attach_channel.send(embed=embed, files=files)
        except Exception as e:
            print(f"[AttachmentLogger] 无法发送已删除附件: {e}")

def setup(bot):
    bot.add_cog(AttachmentLogger(bot))
