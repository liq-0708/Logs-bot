import discord
from discord.ext import commands
import database.db as db
import re
from datetime import timedelta
import time

class BanButton(discord.ui.Button):
    def __init__(self, member_id: int):
        super().__init__(label="立即封禁 (Ban)", style=discord.ButtonStyle.danger, custom_id=f"ban_btn_{member_id}")
        self.member_id = member_id

    async def callback(self, interaction: discord.Interaction):
        if not interaction.user.guild_permissions.ban_members:
            return await interaction.response.send_message("您没有权限封禁成员。", ephemeral=True)
            
        guild = interaction.guild
        member = guild.get_member(self.member_id)
        if member:
            try:
                await member.ban(reason="管理员手动封禁（可疑账号）")
                await interaction.response.send_message(f"已封禁 {member.mention}。", ephemeral=True)
                self.disabled = True
                await interaction.message.edit(view=self.view)
            except discord.Forbidden:
                await interaction.response.send_message("机器人权限不足，无法封禁该成员。", ephemeral=True)
        else:
            await interaction.response.send_message("找不到该成员（可能已经离开或被封禁）。", ephemeral=True)

class AntiRaid(discord.Cog):
    def __init__(self, bot: discord.Bot):
        self.bot = bot
        self.message_cache = {}  # user_id -> [(timestamp, channel_id, content, has_attachment, is_url)]

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member):
        if member.bot: return
        
        now = discord.utils.utcnow()
        account_age = now - member.created_at
        
        is_english_name = bool(re.fullmatch(r'[A-Za-z0-9 _]+', member.name))
        no_avatar = member.avatar is None
        is_new_account = account_age < timedelta(days=30)
        
        reasons = []
        if is_english_name and no_avatar:
            reasons.append("名字仅为英文且无头像")
        if is_new_account:
            reasons.append(f"账号创建于 1 个月内 ({account_age.days} 天前)")
            
        if reasons:
            config = db.get_guild_config(member.guild.id)
            raid_ch_id = config.get("anti_raid_channel")
            if not raid_ch_id: return
            raid_channel = member.guild.get_channel(raid_ch_id)
            if not raid_channel: return
            
            sus_roles = config.get("sus_roles", [])
            sus_users = config.get("sus_users", [])
            role_mentions = " ".join([f"<@&{r}>" for r in sus_roles])
            user_mentions = " ".join([f"<@{u}>" for u in sus_users])
            mentions = f"{role_mentions} {user_mentions}".strip()
            
            embed = discord.Embed(
                title="⚠️ 发现可疑账号",
                description=f"**成员**: {member.mention} (`{member.id}`)\n**注册时间**: {discord.utils.format_dt(member.created_at, 'R')}\n**可疑原因**:\n- " + "\n- ".join(reasons),
                color=discord.Color.yellow(),
                timestamp=now
            )
            embed.set_thumbnail(url=member.display_avatar.url)
            
            view = discord.ui.View(timeout=None)
            view.add_item(BanButton(member.id))
            
            await raid_channel.send(content=f"{mentions} 请注意可疑账号！" if mentions else "请注意可疑账号！", embed=embed, view=view)

    def is_meaningless(self, content: str, has_attachment: bool, last_content: str = None) -> bool:
        if has_attachment and not content:
            return True # Only image/file
        
        url_regex = re.compile(r'https?://(?:[-\w.]|(?:%[\da-fA-F]{2}))+')
        if content and url_regex.fullmatch(content.strip()):
            return True # Only link
            
        if content and last_content and content == last_content:
            return True # Same content
            
        return False

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot or not message.guild: return
        
        user_id = message.author.id
        now_ts = time.time()
        channel_id = message.channel.id
        content = message.content
        has_attachment = bool(message.attachments)
        
        if user_id not in self.message_cache:
            self.message_cache[user_id] = []
            
        cache = self.message_cache[user_id]
        
        # Clean up cache older than 10 seconds
        cache = [msg for msg in cache if now_ts - msg[0] < 10]
        
        last_content = cache[-1][2] if cache else None
        
        meaningless = self.is_meaningless(content, has_attachment, last_content)
        
        if meaningless:
            # Check if previous was also meaningless in a DIFFERENT channel
            for past_msg in cache:
                p_ts, p_ch, p_content, p_att, p_mean = past_msg
                if p_mean and p_ch != channel_id:
                    # Trigger RAID BAN
                    try:
                        await message.author.ban(reason="自动防炸群：短时间内跨频道发送无意义消息")
                        
                        # Notify
                        config = db.get_guild_config(message.guild.id)
                        raid_ch_id = config.get("anti_raid_channel")
                        if raid_ch_id:
                            raid_channel = message.guild.get_channel(raid_ch_id)
                            if raid_channel:
                                embed = discord.Embed(
                                    title="🚨 自动防炸群拦截",
                                    description=f"**成员**: {message.author.mention} (`{message.author.id}`) 已被自动封禁。\n**原因**: 短时间内跨频道发送多条无意义消息（纯图片、纯链接或复读）。",
                                    color=discord.Color.red(),
                                    timestamp=discord.utils.utcnow()
                                )
                                await raid_channel.send(embed=embed)
                    except discord.Forbidden:
                        pass
                    
                    # Clear cache to avoid multiple bans
                    self.message_cache[user_id] = []
                    return
                    
        cache.append((now_ts, channel_id, content, has_attachment, meaningless))
        self.message_cache[user_id] = cache

def setup(bot):
    bot.add_cog(AntiRaid(bot))
