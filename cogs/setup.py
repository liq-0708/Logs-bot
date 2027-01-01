"""三个指令：/setup 配置向导、/logs 选择监听器、/reset_logs 清除配置。"""

import asyncio
import contextlib
from functools import partial

import discord
from discord.ext import commands

from app_py import db, texts
from app_py.changes import join
from app_py.events import GROUPS
from app_py.panel import PanelView

STEP_TIMEOUT = 600  # 每一步最多等几秒
MAX_LINES = 30  # 清单最多列几行，避免超过一则消息 2000 字的上限

# 缺了就没办法建立日志频道，或是没办法更改谁能查看（需要「管理身份组」）
REQUIRED = ("view_channel", "manage_channels", "manage_roles", "send_messages", "embed_links", "attach_files")
# 缺了只是部分功能会用不了：审核日志、自动管理、封禁、通知身份组
OPTIONAL = ("view_audit_log", "manage_guild", "ban_members", "mention_everyone")


def missing_permissions(guild: discord.Guild, names: tuple[str, ...]) -> str:
    owned = guild.me.guild_permissions
    return join(texts.name("permissions", name) for name in names if not getattr(owned, name))


def listing(items: list) -> str:
    """一行一个的清单，太长就只列前面一部分。"""
    lines = [texts.get("values.item", item=item.mention) for item in items[:MAX_LINES]]
    if len(items) > MAX_LINES:
        lines.append(texts.get("values.more", count=len(items) - MAX_LINES))
    return "\n".join(lines) or texts.get("values.none")


def admin_command(name: str):
    """只有管理员能在伺服器里使用的指令，名称和说明写在 texts.toml。"""

    def decorator(function):
        command = discord.slash_command(
            name=texts.get(f"commands.{name}.name"),
            description=texts.get(f"commands.{name}.description"),
            contexts={discord.InteractionContextType.guild},
            default_member_permissions=discord.Permissions(administrator=True),
        )
        return command(commands.has_permissions(administrator=True)(function))

    return decorator


class ChoiceView(discord.ui.View):
    """一排按钮，按下任何一个就结束，choice 是按下的那个。"""

    def __init__(self, **buttons: discord.ButtonStyle):
        super().__init__(timeout=STEP_TIMEOUT)
        self.choice = None
        for name, style in buttons.items():
            button = discord.ui.Button(label=texts.get(f"setup.buttons.{name}"), style=style)
            button.callback = partial(self.choose, name)
            self.add_item(button)

    async def choose(self, name: str, interaction: discord.Interaction) -> None:
        self.choice = name
        self.disable_all_items()
        await interaction.response.edit_message(view=self)
        self.stop()


class SetupWizardCog(discord.Cog):
    def __init__(self, bot: discord.Bot):
        self.bot = bot
        self.wizards: dict[int, int] = {}  # 进行中的配置流程：伺服器 ID → 向导频道 ID

    @admin_command("setup")
    async def setup(self, ctx: discord.ApplicationContext):
        await ctx.defer(ephemeral=True)
        guild = ctx.guild
        if missing := missing_permissions(guild, REQUIRED):
            await ctx.respond(texts.get("setup.missing", permissions=missing))
            return

        channel = guild.get_channel(self.wizards.get(guild.id, 0))
        if channel is not None:  # 上一次的流程还没走完，回到同一个频道继续就好
            await ctx.respond(texts.get("setup.go", channel=channel.mention))
            return

        # 建立向导私密频道
        visible = discord.PermissionOverwrite(view_channel=True)
        overwrites = {
            guild.default_role: discord.PermissionOverwrite(view_channel=False),
            ctx.author: visible,
            guild.me: visible,
        }
        channel = await guild.create_text_channel(texts.get("channels.setup"), overwrites=overwrites)
        self.wizards[guild.id] = channel.id
        await ctx.respond(texts.get("setup.go", channel=channel.mention))

        ending = "setup.done"
        try:
            await self.run_steps(channel)
        except TimeoutError:
            ending = "setup.timeout"
        except discord.HTTPException as error:  # 保留频道，让管理员看得到原因
            with contextlib.suppress(discord.HTTPException):
                await channel.send(texts.get("setup.failed", error=error))
            return
        finally:
            if self.wizards.get(guild.id) == channel.id:
                del self.wizards[guild.id]

        with contextlib.suppress(discord.NotFound):  # 频道可能已经被手动删掉
            await channel.send(texts.get(ending))
            await asyncio.sleep(5)
            await channel.delete(reason=texts.get("reasons.setup_done"))

    async def run_steps(self, channel: discord.TextChannel) -> None:
        guild = channel.guild
        grey, red = discord.ButtonStyle.grey, discord.ButtonStyle.danger

        if limited := missing_permissions(guild, OPTIONAL):
            await channel.send(texts.get("setup.limited", permissions=limited))

        # ── 步骤 1: @everyone 权限检查 ──
        # 机器人自己的身份组不算：它需要这个权限才能通知身份组，而且也改不了自己
        everyone_roles = [role for role in guild.roles if role.permissions.mention_everyone and role != guild.self_role]
        if everyone_roles:
            text = texts.get("setup.step_everyone", roles=listing(everyone_roles))
            if await self.ask(channel, text, remove=red, keep=grey) == "remove":
                await self.remove_everyone(channel, everyone_roles)
        else:
            await channel.send(texts.get("setup.step_everyone_none"))

        # ── 步骤 2: 管理员盘点 ──
        admin_roles = [role for role in guild.roles if role.permissions.administrator and not role.is_default()]
        admin_users = [member for member in guild.members if member.guild_permissions.administrator and not member.bot]
        text = texts.get("setup.step_admins", roles=listing(admin_roles), users=listing(admin_users))
        await self.ask(channel, text, next=grey)

        # ── 步骤 3: 可被任意人 @ 的身份组 ──
        mentionable = [role for role in guild.roles if role.mentionable and not role.is_default()]
        await self.ask(channel, texts.get("setup.step_mentionable", roles=listing(mentionable)), next=grey)

        # ── 步骤 4: 防炸群通知对象 ──
        sus_roles, sus_users = await self.ask_mentions(channel, texts.get("setup.step_notify"), skip_notify=grey)

        # ── 步骤 5: 选择监听器 ──
        panel = PanelView(guild.id, done_button=True)
        await channel.send(texts.get("setup.step_events"), embed=panel.embed(), view=panel)
        if await panel.wait():
            raise TimeoutError

        # ── 步骤 6: 日志频道查看权限 ──
        view_roles, view_users = await self.ask_mentions(channel, texts.get("setup.step_viewers"), skip_viewers=grey)

        # ── 最终执行 ──
        await channel.send(texts.get("setup.working"))
        await self.create_channels(guild, [*view_roles, *view_users])
        db.update_guild_config(
            guild.id,
            {
                "sus_roles": [role.id for role in sus_roles],
                "sus_users": [user.id for user in sus_users],
                "view_roles": [role.id for role in view_roles],
                "view_users": [user.id for user in view_users],
            },
        )

    async def ask(self, channel: discord.TextChannel, text: str, **buttons: discord.ButtonStyle) -> str:
        """发出一则带按钮的消息，等管理员按下其中一个，返回按下的是哪个。"""
        view = ChoiceView(**buttons)
        await channel.send(text, view=view)
        if await view.wait():
            raise TimeoutError
        return view.choice

    async def ask_mentions(
        self, channel: discord.TextChannel, text: str, **skip: discord.ButtonStyle
    ) -> tuple[list[discord.Role], list[discord.Member]]:
        """等管理员发送 @身份组 / @用户，或按下跳过。"""

        def users(message: discord.Message) -> list[discord.Member]:  # 回复机器人的消息时，会自动 @ 到机器人自己
            return [user for user in message.mentions if user != self.bot.user]

        def check(message: discord.Message) -> bool:
            return (
                message.channel == channel and not message.author.bot and bool(message.role_mentions or users(message))
            )

        view = ChoiceView(**skip)
        question = await channel.send(text, view=view)
        reply = asyncio.create_task(self.bot.wait_for("message", check=check))
        click = asyncio.create_task(view.wait())
        await asyncio.wait([reply, click], return_when=asyncio.FIRST_COMPLETED)

        if not reply.done():
            reply.cancel()
            if click.result():
                raise TimeoutError
            return [], []

        view.stop()
        view.disable_all_items()
        await question.edit(view=view)
        message = reply.result()
        with contextlib.suppress(discord.HTTPException):  # 只是个回应，加不上也不影响配置
            await message.add_reaction(texts.get("setup.received"))
        return message.role_mentions, users(message)

    async def remove_everyone(self, channel: discord.TextChannel, roles: list[discord.Role]) -> None:
        failed = []
        for role in roles:
            permissions = role.permissions
            permissions.mention_everyone = False
            try:
                await role.edit(permissions=permissions, reason=texts.get("reasons.everyone"))
            except discord.Forbidden:
                failed.append(role.name)
        if failed:
            await channel.send(texts.get("setup.everyone_failed", roles=join(failed)))
        else:
            await channel.send(texts.get("setup.everyone_done"))

    async def create_channels(self, guild: discord.Guild, viewers: list[discord.Role | discord.Member]) -> None:
        """建立日志频道。已经有的会沿用，只补上缺少的，并更新谁能查看。"""
        visible = discord.PermissionOverwrite(view_channel=True)
        overwrites = {
            guild.default_role: discord.PermissionOverwrite(view_channel=False),
            guild.me: visible,
            **dict.fromkeys(viewers, visible),
        }
        config = db.get_guild_config(guild.id)
        category = guild.get_channel(config.get("category_id", 0))
        if category is None:
            category = await guild.create_category(texts.get("channels.category"), overwrites=overwrites)
        else:
            await category.edit(overwrites=overwrites)

        created = {"category_id": category.id}
        try:
            for group in GROUPS:
                key = f"{group}_channel"
                if guild.get_channel(config.get(key, 0)) is None:
                    channel = await guild.create_text_channel(texts.get(f"channels.{group}"), category=category)
                    created[key] = channel.id
        finally:  # 中途失败也要记下已经建好的，下次 /setup 才能接着补
            db.update_guild_config(guild.id, created)

    @admin_command("logs")
    async def logs(self, ctx: discord.ApplicationContext):
        config = db.get_guild_config(ctx.guild.id)
        missing = [
            texts.get(f"channels.{group}")
            for group in GROUPS
            if ctx.guild.get_channel(config.get(f"{group}_channel", 0)) is None
        ]
        warning = texts.get("panel.not_ready", channels=join(missing)) if missing else None
        panel = PanelView(ctx.guild.id)
        await ctx.respond(warning, embed=panel.embed(), view=panel, ephemeral=True)

    @admin_command("reset_logs")
    async def reset(self, ctx: discord.ApplicationContext):
        await ctx.defer(ephemeral=True)
        guild = ctx.guild
        config = db.get_guild_config(guild.id)
        db.delete_guild_config(guild.id)  # 先清除配置，删除频道的过程才不会又产生日志

        # 只删机器人自己建立的。分类里如果还有别的频道，就保留分类
        ours = [guild.get_channel(config.get(f"{group}_channel", 0)) for group in GROUPS]
        category = guild.get_channel(config.get("category_id", 0))
        if category is not None and all(channel in ours for channel in category.channels):
            ours.append(category)
        for channel in ours:
            if channel is not None:
                with contextlib.suppress(discord.HTTPException):
                    await channel.delete(reason=texts.get("reasons.reset"))

        with contextlib.suppress(discord.NotFound):  # 在日志频道里使用指令的话，频道已经不在了
            await ctx.respond(texts.get("reset.done"))


def setup(bot):
    bot.add_cog(SetupWizardCog(bot))
