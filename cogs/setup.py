import discord
from discord.ext import commands
from discord.commands import slash_command
import database.db as db
import asyncio

SEP = "─" * 30

class Step1View(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
        self.action = None

    @discord.ui.button(label="一键取消全部", style=discord.ButtonStyle.danger)
    async def cancel_all(self, button: discord.ui.Button, interaction: discord.Interaction):
        self.action = "remove"
        await interaction.response.defer()
        for item in self.children:
            item.disabled = True
        await interaction.message.edit(view=self)
        self.stop()

    @discord.ui.button(label="跳过", style=discord.ButtonStyle.grey)
    async def skip(self, button: discord.ui.Button, interaction: discord.Interaction):
        self.action = "skip"
        await interaction.response.defer()
        for item in self.children:
            item.disabled = True
        await interaction.message.edit(view=self)
        self.stop()

class NextButtonView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="下一步", style=discord.ButtonStyle.grey)
    async def next_step(self, button: discord.ui.Button, interaction: discord.Interaction):
        await interaction.response.defer()
        button.disabled = True
        await interaction.message.edit(view=self)
        self.stop()

class SkipButtonView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
        self.action = None

    @discord.ui.button(label="跳过（不通知任何人）", style=discord.ButtonStyle.grey)
    async def skip(self, button: discord.ui.Button, interaction: discord.Interaction):
        self.action = "skip"
        await interaction.response.defer()
        button.disabled = True
        await interaction.message.edit(view=self)
        self.stop()

class SetupWizardCog(discord.Cog):
    def __init__(self, bot: discord.Bot):
        self.bot = bot

    @slash_command(name="setup", description="配置日志")
    @commands.has_permissions(administrator=True)
    async def setup(self, ctx: discord.ApplicationContext):
        guild = ctx.guild

        # 建立向导私密频道
        overwrites = {
            guild.default_role: discord.PermissionOverwrite(read_messages=False),
            ctx.author: discord.PermissionOverwrite(read_messages=True),
            guild.me: discord.PermissionOverwrite(read_messages=True)
        }
        setup_ch = await guild.create_text_channel("logs-setup", overwrites=overwrites)
        await ctx.respond(f"请前往 {setup_ch.mention} 进行下一步", ephemeral=True)

        # ── 步骤 1: @everyone 权限检查 ──
        everyone_roles = [r for r in guild.roles if r.permissions.mention_everyone]
        if everyone_roles:
            role_list = "\n".join([f"- {r.mention}" for r in everyone_roles])
            msg_text = f"{SEP}\n**[1/5] @everyone 权限身份组**\n{role_list}\n一键取消全部，或跳过。"
        else:
            msg_text = f"{SEP}\n**[1/5] @everyone 权限身份组**\n✅ 目前没有身份组拥有此权限。"

        view1 = Step1View()
        await setup_ch.send(msg_text, view=view1)

        if everyone_roles:
            await view1.wait()
            if view1.action == "remove":
                failed = []
                for r in everyone_roles:
                    try:
                        perms = r.permissions
                        perms.mention_everyone = False
                        await r.edit(permissions=perms, reason="Logs Setup: 取消提及权限")
                    except discord.Forbidden:
                        failed.append(r.name)
                if failed:
                    await setup_ch.send(f"⚠️ 以下身份组层级高于机器人，跳过：{', '.join(failed)}")
                else:
                    await setup_ch.send("✅ 已取消。")

        # ── 步骤 2: 管理员盘点 ──
        admin_roles = [r for r in guild.roles if r.permissions.administrator and not r.is_default()]
        admin_users = [m for m in guild.members if m.guild_permissions.administrator and not m.bot]
        roles_text = "\n".join([f"- {r.mention}" for r in admin_roles]) or "无"
        users_text = "\n".join([f"- {u.mention}" for u in admin_users]) or "无"
        msg2 = f"{SEP}\n**[2/5] 管理员**（可无视权限查看所有 Log 频道）\n身份组：\n{roles_text}\n用户：\n{users_text}"
        view2 = NextButtonView()
        await setup_ch.send(msg2, view=view2)
        await view2.wait()

        # ── 步骤 3: 可被任意人@的身份组 ──
        mentionable_roles = [r for r in guild.roles if r.mentionable and not r.is_default()]
        ment_text = "\n".join([f"- {r.mention}" for r in mentionable_roles]) or "无"
        msg3 = f"{SEP}\n**[3/5] 可被任意人 @ 的身份组**（留意通知轰炸风险）\n{ment_text}"
        view3 = NextButtonView()
        await setup_ch.send(msg3, view=view3)
        await view3.wait()

        # ── 步骤 4: 防炸群通知对象 ──
        sus_roles = set()
        sus_users = set()

        def check(m):
            return m.channel == setup_ch and m.author == ctx.author

        view4 = SkipButtonView()
        msg4 = await setup_ch.send(
            f"{SEP}\n**[4/5] 防炸群通知对象**\n发送 @身份组 / @用户 后自动进入下一步，不需要则跳过。",
            view=view4
        )

        wait_msg_task = asyncio.create_task(self.bot.wait_for('message', check=check))
        wait_btn_task = asyncio.create_task(view4.wait())
        done, pending = await asyncio.wait([wait_msg_task, wait_btn_task], return_when=asyncio.FIRST_COMPLETED)
        for t in pending:
            t.cancel()

        if wait_msg_task in done:
            m = wait_msg_task.result()
            for r in m.role_mentions: sus_roles.add(r.id)
            for u in m.mentions: sus_users.add(u.id)
            await m.add_reaction("✅")
            for item in view4.children: item.disabled = True
            await msg4.edit(view=view4)

        # ── 步骤 5: 日志频道查看权限 ──
        view_roles = set()
        view_users = set()

        view5 = SkipButtonView()
        msg5 = await setup_ch.send(
            f"{SEP}\n**[5/5] Log 频道查看权限**\n发送 @身份组 / @用户 后自动完成配置。仅管理员可看则跳过。",
            view=view5
        )

        wait_msg_task = asyncio.create_task(self.bot.wait_for('message', check=check))
        wait_btn_task = asyncio.create_task(view5.wait())
        done, pending = await asyncio.wait([wait_msg_task, wait_btn_task], return_when=asyncio.FIRST_COMPLETED)
        for t in pending:
            t.cancel()

        if wait_msg_task in done:
            m = wait_msg_task.result()
            for r in m.role_mentions: view_roles.add(r.id)
            for u in m.mentions: view_users.add(u.id)
            await m.add_reaction("✅")
            for item in view5.children: item.disabled = True
            await msg5.edit(view=view5)

        # ── 最终执行 ──
        await setup_ch.send(f"{SEP}\n⏳ 正在创建频道并应用设定...")

        final_overwrites = {
            guild.default_role: discord.PermissionOverwrite(read_messages=False),
            guild.me: discord.PermissionOverwrite(read_messages=True)
        }
        for rid in view_roles:
            r = guild.get_role(rid)
            if r: final_overwrites[r] = discord.PermissionOverwrite(read_messages=True)
        for uid in view_users:
            u = guild.get_member(uid)
            if u: final_overwrites[u] = discord.PermissionOverwrite(read_messages=True)

        category = await guild.create_category("𝐋𝐨𝐠𝐬", overwrites=final_overwrites)
        audit_ch   = await guild.create_text_channel("🛡️审核与管理", category=category)
        msg_ch     = await guild.create_text_channel("💬消息与讨论", category=category)
        member_ch  = await guild.create_text_channel("👥成员与语音", category=category)
        misc_ch    = await guild.create_text_channel("⚙️频道与其他", category=category)
        raid_ch    = await guild.create_text_channel("🚨防炸群警告", category=category)
        attach_ch  = await guild.create_text_channel("📁附件记录",   category=category)

        db.update_guild_config(guild.id, {
            "category_id":        category.id,
            "audit_channel":      audit_ch.id,
            "message_channel":    msg_ch.id,
            "member_channel":     member_ch.id,
            "misc_channel":       misc_ch.id,
            "anti_raid_channel":  raid_ch.id,
            "attachment_channel": attach_ch.id,
            "sus_roles":          list(sus_roles),
            "sus_users":          list(sus_users),
            "view_roles":         list(view_roles),
            "view_users":         list(view_users),
        })

        await setup_ch.send("✅ 配置完成！Logs 分类已生成，此频道将在 5 秒后自动删除。")
        await asyncio.sleep(5)
        await setup_ch.delete(reason="配置向导流程已结束")

    @slash_command(name="reset_logs", description="取消日志记录，删除全部 Logs 频道并清除配置")
    @commands.has_permissions(administrator=True)
    async def reset_logs(self, ctx: discord.ApplicationContext):
        await ctx.response.defer(ephemeral=True)
        guild = ctx.guild
        config = db.get_guild_config(guild.id)

        category_id = config.get("category_id")
        deleted_count = 0

        if category_id:
            category = guild.get_channel(category_id)
            if category:
                for ch in list(category.channels):
                    try:
                        await ch.delete(reason="reset_logs 指令触发")
                        deleted_count += 1
                    except discord.Forbidden:
                        pass
                try:
                    await category.delete(reason="reset_logs 指令触发")
                except discord.Forbidden:
                    pass

        from database.db import save_guilds, load_guilds
        data = load_guilds()
        data.pop(str(guild.id), None)
        save_guilds(data)

        await ctx.followup.send(f"✅ 已删除 {deleted_count} 个 Logs 频道并清除全部配置。")

def setup(bot):
    bot.add_cog(SetupWizardCog(bot))
