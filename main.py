import discord, os, asyncio, datetime, toml
from discord.ext import commands
from pytz import timezone

intents = discord.Intents.all()
bot = discord.Bot(intents=intents, status=discord.Status.idle)
config = toml.load("database/config.toml")

@bot.event
async def on_ready():
    now_time = datetime.datetime.now(timezone('Asia/Shanghai'))
    print(f'✅ 已登录！{now_time.strftime("%Y年%m月%d日 %I:%M%p")}')

for filename in os.listdir('./cogs'):
    if filename.endswith('.py') and not filename.startswith('_'):
        try:
            bot.load_extension(f'cogs.{filename[:-3]}')
            print(f"Loaded: {filename}")
        except Exception as e:
            print(f"Failed to load {filename}: {e}")

bot.run(config["setting"]["bot_key"])