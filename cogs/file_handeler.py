import discord
from discord.ext import commands
import json
import os

class URLCommands(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.allowed_channel_id = os.getenv("BOT_CHANNEL_ID")
        self.owner_id = os.getenv("DISCORD_OWNER_ID")

        # Validate that the environment variables are loaded
        if not self.allowed_channel_id or not self.owner_id:
            raise ValueError("Environment variables BOT_CHANNEL_ID and DISCORD_OWNER_ID must be set.")
        
        # Convert them to integers
        self.allowed_channel_id = int(self.allowed_channel_id)
        self.owner_id = int(self.owner_id)

    async def cog_check(self, ctx):
        """Ensure the command can only be run by the owner in a specific channel."""
        # Check if the command is being used in the allowed channel
        if ctx.channel.id != self.allowed_channel_id:
            embed = discord.Embed(
                title="Invalid Channel",
                description=f"This command can only be used in <#{self.allowed_channel_id}>.",
                color=0xff0000
            )
            await ctx.send(embed=embed)
            return False

        # Check if the user is the owner
        if ctx.author.id != self.owner_id:
            embed = discord.Embed(
                title="Permission Denied",
                description="You do not have permission to use this command.",
                color=0xff0000
            )
            await ctx.send(embed=embed)
            return False

        return True

    @commands.command(name="fetch_bad_urls")
    async def fetch_bad_urls(self, ctx):
        await self.process_url_file(ctx, 'bad_urls.json', 'bad_urls.txt')

    @commands.command(name="fetch_invalid_urls")
    async def fetch_invalid_urls(self, ctx):
        await self.process_url_file(ctx, 'invalid_urls.json', 'invalid_urls.txt')

    @commands.command(name="clear_bad_urls")
    async def clear_bad_urls(self, ctx):
        await self.clear_url_file(ctx, 'bad_urls.json')

    @commands.command(name="clear_invalid_urls")
    async def clear_invalid_urls(self, ctx):
        await self.clear_url_file(ctx, 'invalid_urls.json')

    async def process_url_file(self, ctx, json_file, output_file):
        if os.path.exists(json_file):
            with open(json_file, 'r') as f:
                data = json.load(f)

            urls = data.get("urls", [])

            if urls:
                # Save the URLs to a text file
                with open(output_file, 'w') as f:
                    for url in urls:
                        f.write(f"{url}\n")

                await ctx.send(file=discord.File(output_file))

                # Clear the URLs in the JSON file after fetching
                data["urls"] = []
                with open(json_file, 'w') as f:
                    json.dump(data, f, indent=4)

                os.remove(output_file)

                embed = discord.Embed(
                    title="URLs Fetched",
                    description=f"URLs have been fetched from `{json_file}` and saved to `{output_file}`.",
                    color=0x33ff00
                )
                await ctx.send(embed=embed)
            else:
                embed = discord.Embed(
                    title="Empty File",
                    description=f"The `{json_file}` is already empty.",
                    color=0xff8000
                )
                await ctx.send(embed=embed)
        else:
            embed = discord.Embed(
                title="File Not Found",
                description=f"The `{json_file}` does not exist.",
                color=0xff0000
            )
            await ctx.send(embed=embed)

    async def clear_url_file(self, ctx, json_file):
        if os.path.exists(json_file):
            with open(json_file, 'r') as f:
                data = json.load(f)

            # Clear the "urls" list in the JSON
            data["urls"] = []

            with open(json_file, 'w') as f:
                json.dump(data, f, indent=4)

            embed = discord.Embed(
                title="File Cleared",
                description=f"The contents of `{json_file}` have been cleared.",
                color=0x33ff00
            )
            await ctx.send(embed=embed)
        else:
            embed = discord.Embed(
                title="File Not Found",
                description=f"The `{json_file}` does not exist.",
                color=0xff0000
            )
            await ctx.send(embed=embed)

async def setup(bot):
    await bot.add_cog(URLCommands(bot))
