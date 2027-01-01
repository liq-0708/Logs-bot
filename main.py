import contextlib
import datetime
import os
import traceback

import discord
import toml
from discord.ext import commands
from pytz import timezone

from app_py import texts

CONFIG = "database/config.toml"
if not os.path.exists(CONFIG):
    raise SystemExit(f"找不到 {CONFIG}，请按照 README.md 建立，并填入机器人的 token。")
config = toml.load(CONFIG)

bot = discord.Bot(
    intents=discord.Intents.all(),
    status=discord.Status.idle,
    max_messages=10_000,  # 记住最近几则消息，编辑和删除时才看得到原本的内容
    allowed_mentions=discord.AllowedMentions.none(),  # 日志里的 @ 只是显示，不会真的通知人
)


@bot.event
async def on_ready():
    now_time = datetime.datetime.now(timezone("Asia/Shanghai"))
    print(f"✅ 已登录！{now_time.strftime('%Y年%m月%d日 %I:%M%p')}")


@bot.event
async def on_application_command_error(ctx: discord.ApplicationContext, error: discord.DiscordException):
    if isinstance(error, commands.MissingPermissions):
        text = texts.get("errors.no_permission")
    else:
        traceback.print_exception(error)
        text = texts.get("errors.failed")
    with contextlib.suppress(discord.HTTPException):
        await ctx.respond(text, ephemeral=True)


for filename in os.listdir("./cogs"):
    if filename.endswith(".py") and not filename.startswith("_"):
        try:
            bot.load_extension(f"cogs.{filename[:-3]}")
            print(f"Loaded: {filename}")
        except Exception as e:
            print(f"Failed to load {filename}: {e}")

bot.run(config["setting"]["bot_key"])
