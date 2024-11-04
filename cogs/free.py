import os
import discord
import asyncio
from discord import app_commands
from discord.ext import commands
from discord.ui import Button, View
from pymongo import MongoClient
from dotenv import load_dotenv
import json

# Load environment variables
load_dotenv()

# MongoDB setup
MONGO_URI = os.getenv("MONGO_DB_URL")
client = MongoClient(MONGO_URI)
db = client["fpbot_db"]
collection = db["metadata"]

# Channel and role restrictions
BOT_CHANNEL_ID = int(os.getenv("BOT_CHANNEL_ID"))
SPECIFIC_ROLE_ID = int(os.getenv("FREE_ROLE_ID"))  # Ensure this is converted to int if stored as a string

# Valid file types
VALID_FILE_TYPES = ["premium-vector", "premium-psd", "premium-ai-image", "premium-photo", "premium-video", "premium-disney-template"]

# Function to extract file type from URL
def extract_file_type(url):
    try:
        path_segments = url.split("/")
        file_type = path_segments[3]  # Extract file type from the 4th segment
        return file_type
    except IndexError:
        return None
    
# Unified function to append URL to JSON with file lock
def append_url_to_file(file_path, url):
    """Safely append the URL to the request_urls.json file to avoid missing data."""
    data = {"urls": []}
    if os.path.exists(file_path):
        try:
            with open(file_path, "r") as f:
                data = json.load(f)
        except (json.JSONDecodeError, FileNotFoundError):
            # If there's an error with the existing file, start fresh
            data = {"urls": []}

    # Avoid adding duplicates
    if url not in data["urls"]:
        data["urls"].append(url)
        # Write the updated list back to the file
        with open(file_path, "w") as f:
            json.dump(data, f, indent=4)

class GetCommand(commands.Cog):
    def __init__(self, bot):
        self.bot = bot  


    # Command to fetch metadata and send an embedded message
    @app_commands.command(name="free", description="Retrieve the download link for the requested file.")
    async def get(self, interaction: discord.Interaction, url: str):
        if interaction.channel_id != BOT_CHANNEL_ID:
            await interaction.response.send_message(f"This command can only be used in <#{BOT_CHANNEL_ID}>.", ephemeral=True)
            return
        
        if not any(role.id == SPECIFIC_ROLE_ID for role in interaction.user.roles):
            await interaction.response.send_message(f"You don't have the required role to use this command.", ephemeral=True)
            return
        
        # Extract and validate file type from the URL
        file_type = extract_file_type(url)
        if file_type not in VALID_FILE_TYPES:
            invalid_embed = discord.Embed(
                title="Invalid URL",
                description=f"The file type '{file_type}' is not valid for the provided URL.",
                color=0xff0000
            )
            await interaction.response.send_message(embed=invalid_embed, ephemeral=True)
            return

        # Fetch metadata from MongoDB based on the provided URL
        metadata = collection.find_one({"request_url": url})
        
        if metadata:
            # Create the first embed (visible to everyone)
            embed = discord.Embed(
                title="Get Your Download",
                description="Here is the information about the file you're requesting:",
                color=0xf01686
            )
            
            embed.add_field(name="Original Filename", value=metadata['original_filename'], inline=False)
            embed.add_field(name="File UID", value=metadata['uid'], inline=False)
            embed.add_field(name="File Type", value=metadata['file_type'], inline=False)
            embed.add_field(name="Resource ID", value=metadata['resource_id'], inline=False)
            user_avatar_url = interaction.user.display_avatar.url
            embed.set_footer(text=f"Requested by {interaction.user.display_name}", icon_url=user_avatar_url)
            # Add premium image (preview image from the metadata)
            if 'preview_image' in metadata and metadata['preview_image']:
                embed.set_thumbnail(url=metadata['preview_image'])
            
            # Create buttons for "Get" and "Cancel"
            get_button = Button(label="Get", style=discord.ButtonStyle.green)
            cancel_button = Button(label="Cancel", style=discord.ButtonStyle.red)

            # Define button actions
            async def get_button_callback(button_interaction: discord.Interaction):
                # Ensure only the original user can interact
                if button_interaction.user.id != interaction.user.id:
                    await button_interaction.response.send_message("You cannot interact with this request.", ephemeral=True)
                    return

                # Increment the total downloads
                collection.update_one({"uid": metadata['uid']}, {"$inc": {"total_downloads": 1}})
                
                # Disable buttons after interaction
                view.clear_items()
                await interaction.edit_original_response(embed=embed, view=view)  # Update the original message
                
                # Send the Google Drive link
                link_embed = discord.Embed(
                    title="Here's your download link",
                    description=f"[Click here to download]({metadata['google_drive_link']})",
                    color=discord.Color.green()
                )
                link_embed.set_footer(text=f"Requested by {interaction.user.name}", icon_url=interaction.user.display_avatar.url)

                try:
                    # Send the link embed and schedule its deletion after 300 seconds
                    link_message = await button_interaction.response.send_message(embed=link_embed)
                    await asyncio.sleep(300)  # Wait for 300 seconds  # Delete after 300 seconds (5 minutes)
                    await link_message.delete()  # Delete the message
                except discord.Forbidden:
                    print("Unable to delete the message. Permissions may be insufficient.")
                except discord.HTTPException as e:
                    print(f"Failed to send or delete the message: {e}")
                except Exception as e:
                    print(f"An unexpected error occurred: {e}")
                
            async def cancel_button_callback(button_interaction: discord.Interaction):
                # Ensure only the original user can interact
                if button_interaction.user.id != interaction.user.id:
                    await button_interaction.response.send_message("You cannot interact with this request.", ephemeral=True)
                    return

                # Send the cancellation message
                cancel_embed = discord.Embed(
                    title="Request Cancelled",
                    description="Your get request has been cancelled.",
                    color=discord.Color.red()
                )
                await button_interaction.response.send_message(embed=cancel_embed)

                # Disable buttons after interaction
                view.clear_items()
                await interaction.edit_original_response(embed=embed, view=view)  # Update the original message

            get_button.callback = get_button_callback
            cancel_button.callback = cancel_button_callback

            # Create a view and add the buttons
            view = View(timeout=30)  # Timeout after 60 seconds of inactivity
            view.add_item(get_button)
            view.add_item(cancel_button)

            # Send the embedded message with buttons (visible to everyone)
            await interaction.response.send_message(embed=embed, view=view)  # Not ephemeral; visible to everyone
        
        else:
            # Append the URL to request_urls.json for future processing
            append_url_to_file("request_urls.json", url)

            # Embed message for no metadata found
            no_metadata_embed = discord.Embed(
                title="No Metadata Found! You can try again in a minute.",
                description=f"No metadata was found for the provided URL: {url}. You can try again in a minute.",
                color=0xff0000
            )
            await interaction.response.send_message(embed=no_metadata_embed, ephemeral=True)
            

async def setup(bot):
    await bot.add_cog(GetCommand(bot))
