import discord,os,asyncio,datetime,toml,zipfile
from discord.ext import commands
from pytz import timezone
intents = discord.Intents.all()
bot = discord.Bot(
    intents = intents,
    status = discord.Status.idle)

config=toml.load("database/config.toml")

        
@bot.event
async def on_ready():
    now_time = datetime.datetime.now(timezone('Asia/Shanghai'))
    print(f'已登錄！ {now_time.strftime("%Y{y}%m{m}%d{d} %I:%M%p").format(y="年", m="月", d="日")}')
    channel = bot.get_channel(config["setting"]["logs_channel"])       
    #discord.Status.<狀態>，可以是online青色,offline不在線,idle月亮,dnd,invisible勿擾模式
    await channel.send(f'已登錄！ {now_time.strftime("%Y{y}%m{m}%d{d} %I:%M%p").format(y="年", m="月", d="日")}')
    

async def reload_extension():
    for file_name in os.listdir('cogs'):
        if file_name.endswith('.py'):
            bot.reload_extension(f'cogs.{file_name[:-3]}')
            
#刷新模組
# @commands.is_owner()
# @bot.slash_command(description="刷新模組（僅開發者使用）")
# async def reload(ctx:discord.ApplicationContext):
#     await ctx.response.defer()
#     await reload_extension()
#     print("-~-~-~-~-~-~-~-~-~-~-~-~-~-~-~-~-~")
#     await ctx.respond(f"已刷新",ephemeral=True)

for filename in os.listdir('./cogs'):
    if filename.endswith('.py') and not filename.startswith('_'):
        try:
            bot.load_extension(f'cogs.{filename[:-3]}')
            print(f"Loaded: {filename}")
        except Exception as e:
            print(f"Failed to load {filename}: {e}")
        
bot.run(config["setting"]["bot_key"])