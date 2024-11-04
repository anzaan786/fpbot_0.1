import os
import discord
import json
from discord import app_commands
from discord.ext import commands
from dotenv import load_dotenv
from pymongo import MongoClient

# Load environment variables
load_dotenv()
OWNER_ID = int(os.getenv("DISCORD_OWNER_ID"))
REQUEST_CHANNEL_ID = int(os.getenv("BOT_CHANNEL_ID"))

# MongoDB setup
mongo_url = os.getenv("MONGO_DB_URL")
client = MongoClient(mongo_url)
db = client["fpbot_db"]
collection = db["metadata"]

# Define valid file types
VALID_FILE_TYPES = ["premium-vector", "premium-psd", "premium-ai-image", "premium-photo", "premium-video", "premium-disney-template"]

# Function to extract file type from URL
def extract_file_type(url):
    try:
        path_segments = url.split("/")
        file_type = path_segments[3]  # Extract file type from the 4th segment
        return file_type
    except IndexError:
        return None

# Function to check if URL exists in MongoDB
def url_exists_in_db(url):
    return collection.find_one({"request_url": url}) is not None

# Unified function to read, update, and save JSON data safely
def append_url_to_file(file_path, url):
    """This function ensures data consistency by loading, appending and saving JSON data in one flow."""
    # Load the existing data
    if os.path.exists(file_path):
        with open(file_path, "r") as f:
            try:
                data = json.load(f)
            except json.JSONDecodeError:
                data = {"urls": []}
    else:
        data = {"urls": []}

    # Add the new URL to the list if it's not already present
    if url not in data["urls"]:
        data["urls"].append(url)

    # Write the updated data back to the file
    with open(file_path, "w") as f:
        json.dump(data, f, indent=4)

class Requests(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    # Command to handle single URL requests
    @app_commands.command(name="request_url", description="(Owner) Send a request to download a file by providing a URL")
    async def request_url(self, interaction: discord.Interaction, url: str):
        """Handle single URL requests."""
        # Check if the command is used in the correct channel
        if interaction.channel_id != REQUEST_CHANNEL_ID:
            await interaction.response.send_message(f"This command can only be used in <#{REQUEST_CHANNEL_ID}>.", ephemeral=True)
            return

        # Check if the user is the owner
        if interaction.user.id != OWNER_ID:
            await interaction.response.send_message("You do not have permission to use this command.", ephemeral=True)
            return

        try:
            # Extract file type from URL
            file_type = extract_file_type(url)

            # Check if the file type is valid
            if file_type not in VALID_FILE_TYPES:
                # Append to invalid URLs JSON
                append_url_to_file("invalid_urls.json", url)

                embed = discord.Embed(
                    title="Invalid URL",
                    description=f"Invalid file type '{file_type}' in URL: {url}. URL has been logged.",
                    color=0xff1100)
                await interaction.response.send_message(embed=embed, ephemeral=True)
                return

            # Check if the URL exists in the MongoDB database
            if url_exists_in_db(url):
                # Append to bad URLs JSON
                append_url_to_file("bad_urls.json", url)

                embed = discord.Embed(
                    title="Duplicate URL",
                    description=f"The URL already exists in the database: {url}. URL has been logged.",
                    color=0xff1100)
                await interaction.response.send_message(embed=embed, ephemeral=True)
                return

            # Append to request URLs JSON
            append_url_to_file("request_urls.json", url)

            embed = discord.Embed(
                title="Request Received",
                description=f"Download request for {url} has been received.",
                color=0x00ff00)
            await interaction.response.send_message(embed=embed)
        except Exception as e:
            embed = discord.Embed(
                title="Error",
                description=f"An error occurred: {str(e)}",
                color=0xff1100)
            await interaction.response.send_message(embed=embed)

    # Command to handle file uploads containing URLs
    @app_commands.command(name="request_file", description="(Owner) Upload a file with multiple URLs for download")
    async def request_file(self, interaction: discord.Interaction, file: discord.Attachment):
        """Handle file uploads with multiple URLs."""
        # Check if the command is used in the correct channel
        if interaction.channel_id != REQUEST_CHANNEL_ID:
            await interaction.response.send_message(f"This command can only be used in <#{REQUEST_CHANNEL_ID}>.", ephemeral=True)
            return

        # Check if the user is the owner
        if interaction.user.id != OWNER_ID:
            await interaction.response.send_message("You do not have permission to use this command.", ephemeral=True)
            return

        try:
            file_path = f"./reqst_files/{file.filename}"
            await file.save(file_path)

            # Extract URLs from the uploaded file
            with open(file_path, "r") as f:
                urls = f.readlines()

            # Process each URL in the uploaded file
            for url in urls:
                url = url.strip()
                file_type = extract_file_type(url)

                if file_type in VALID_FILE_TYPES:
                    if url_exists_in_db(url):
                        # Append to bad URLs JSON
                        append_url_to_file("bad_urls.json", url)
                    else:
                        # Append to request URLs JSON
                        append_url_to_file("request_urls.json", url)
                else:
                    # Append to invalid URLs JSON
                    append_url_to_file("invalid_urls.json", url)
            
            embed = discord.Embed(
                title="Request Processed",
                description=f"Download request from file {file.filename} has been processed. Invalid and duplicate URLs have been logged.",
                color=0x00ff00)
            await interaction.response.send_message(embed=embed)

            # Auto-delete the file after successful processing
            os.remove(file_path)
        except Exception as e:
            embed = discord.Embed(
                title="Error",
                description=f"An error occurred: {str(e)}",
                color=0xff1100)
            await interaction.response.send_message(embed=embed)

async def setup(bot):
    await bot.add_cog(Requests(bot))