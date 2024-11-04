import discord
import asyncio
from discord.ext import commands
from utils.url_downloader import main_browser
from dotenv import load_dotenv
import os
import subprocess

load_dotenv()

TOKEN = os.getenv('DISCORD_TOKEN')

# Define the required intents for the bot
intents = discord.Intents.default()
intents.messages = True  # Enable receiving message events
intents.guilds = True    # Enable receiving guild events
intents.members = True  # Enable member-related events (like join/leave)
intents.reactions = True  # Enable reaction-related events
intents.message_content = True  # Enable MESSAGE_CONTENT intent


# Initialize bot with command prefix and intents
bot = commands.Bot(command_prefix='!', intents=intents)

# Load commands from the commands folder
async def load_cogs():
    for filename in os.listdir('./cogs'):
        if filename.endswith('.py'):
            try:
                await bot.load_extension(f'cogs.{filename[:-3]}')
                print(f"Loaded {filename}")
            except Exception as e:
                print(f"Failed to load {filename}: {e}")
                

@bot.event
async def on_ready():
    await load_cogs()
    await bot.tree.sync()
    print(f'Logged in as {bot.user.name}')

# Run the session manager continuously alongside the bot
async def run_url_downloader():
    await main_browser()  # Call the session manager's main browser function

# Run the Drive uploader in a separate process
async def run_drive_uploader():
    process = await asyncio.create_subprocess_exec(
        'python', './utils/drive_uploader.py',  # Path to your drive uploader script
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE
    )
    # Keep reading the process output (optional, but useful for logging)
    while True:
        stdout = await process.stdout.readline()
        if stdout:
            print(f"[Drive Uploader]: {stdout.decode().strip()}")
        else:
            break

async def main():
    # Create tasks for running both the URL downloader and the telegram uploader in parallel with the bot
    url_downloader_task = asyncio.create_task(run_url_downloader())
    telegram_uploader_task = asyncio.create_task(run_drive_uploader())
        
    # Start the bot
    await bot.start(TOKEN)

    # Wait for both tasks to complete (which they won't, as they're continuous)
    await asyncio.gather(url_downloader_task, telegram_uploader_task)
  
# Run both the bot and the parallel tasks concurrently
if __name__ == "__main__":
    asyncio.run(main())