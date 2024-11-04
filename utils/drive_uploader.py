import os
import asyncio
import json
import time
import pickle
import requests  # For sending logs to Discord
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from google_auth_oauthlib.flow import InstalledAppFlow
from pymongo import MongoClient
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler
from dotenv import load_dotenv
import logging

# Load environment variables
load_dotenv()

# Configure logging
logging.basicConfig(level=logging.ERROR)
logger = logging.getLogger(__name__)

# Discord webhook setup
DISCORD_WEBHOOK_URL = os.getenv("DISCORD_WEBHOOK_URL")

# Google Drive API setup
SCOPES = ['https://www.googleapis.com/auth/drive.file']
CREDENTIALS_FILE = 'credentials.json'
TOKEN_FILE = 'token.pickle'

# MongoDB setup
mongo_url = os.getenv("MONGO_DB_URL")
client = MongoClient(mongo_url)
db = client["fpbot_db"]
collection = db["metadata"]

# Define folder structure for Google Drive
FOLDER_NAMES = {
    'premium-vector': os.getenv('PREMIUM_VECTOR'),
    'premium-psd': os.getenv('PREMIUM_PSD'),
    'premium-photo': os.getenv('PREMIUM_PHOTO'),
    'premium-ai-image': os.getenv('PREMIUM_AI_IMAGE'),
    'premium-video': os.getenv('PREMIUM_VIDEO'),
    'premium-disney-template': os.getenv('PREMIUM_DISNEY_TEMPLATE'),
    'file_type_error': os.getenv('FILE_TYPE_ERROR')
}

def authenticate_google_drive():
    """Authenticate and return the Google Drive service."""
    creds = None
    if os.path.exists(TOKEN_FILE):
        with open(TOKEN_FILE, 'rb') as token:
            creds = pickle.load(token)

    if not creds or not creds.valid:
        logger.info("No valid credentials found. Re-authenticating...")
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(CREDENTIALS_FILE, SCOPES)
            creds = flow.run_local_server(port=8080)

        with open(TOKEN_FILE, 'wb') as token:
            pickle.dump(creds, token)
            logger.debug("Credentials saved to token.pickle.")

    drive_service = build('drive', 'v3', credentials=creds)
    logger.debug("Successfully authenticated with Google Drive.")
    return drive_service

def send_error_to_discord(message, error_details):
    """Send an error message to Discord webhook in an embedded format."""
    if not DISCORD_WEBHOOK_URL:
        logger.error("Discord webhook URL not found.")
        return
    
    # Mention the owner
    owner_id = os.getenv("DISCORD_OWNER_ID")
    mention = f"<@{owner_id}>" if owner_id else "Owner"
    
    embed = {
        "title": "Error Log - Google Drive Upload",
        "description": message,
        "color": 16711680,  # Red color for error
        "fields": [
            {
                "name": "Error Details",
                "value": error_details
            },
            {
                "name": "Attention",
                "value": f"{mention}, please review the issue."
            }
        ],
        "timestamp": time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
    }
    
    data = {
        "embeds": [embed]
    }
    
    try:
        result = requests.post(DISCORD_WEBHOOK_URL, json=data)
        if result.status_code == 204:
            logger.info("Error sent to Discord.")
        else:
            logger.error(f"Failed to send error to Discord: {result.status_code}")
    except Exception as e:
        logger.error(f"Exception when sending error to Discord: {str(e)}")

def get_file_metadata(new_file_name):
    """Fetch metadata from MongoDB for the given file name."""
    metadata = collection.find_one({'new_file_name': new_file_name})
    return metadata if metadata else None

def get_drive_folder_id(file_type):
    """Determine the correct Google Drive folder ID based on file type."""
    return FOLDER_NAMES.get(file_type, FOLDER_NAMES['file_type_error'])

def create_drive_file(drive_service, file_path, folder_id):
    """Create a file on Google Drive in the correct folder."""
    file_metadata = {
        'name': os.path.basename(file_path),
        'parents': [folder_id]
    }
    media = MediaFileUpload(file_path, resumable=True)
    file = drive_service.files().create(body=file_metadata, media_body=media, fields='id').execute()
    logger.debug(f"Uploaded file '{file_path}' with ID: {file['id']}")

    drive_service.permissions().create(
        fileId=file['id'],
        body={'role': 'reader', 'type': 'anyone'}
    ).execute()

    shareable_link = f"https://drive.google.com/file/d/{file['id']}/view?usp=sharing"
    return shareable_link

class FileUploadHandler(FileSystemEventHandler):
    def __init__(self, drive_service):
        self.drive_service = drive_service
        self.files_to_upload = set()

    def on_created(self, event):
        if not event.is_directory:
            self.files_to_upload.add(event.src_path)

    async def upload_files(self):
        while True:
            if self.files_to_upload:
                for file_path in list(self.files_to_upload):
                    file_name = os.path.basename(file_path)
                    retries = 2
                    wait_time = 3
                    metadata = get_file_metadata(file_name)

                    # Retry up to 2 times if metadata is missing
                    while retries > 0 and metadata is None:
                        logger.info(f"Metadata not found for '{file_name}'. Retrying in {wait_time} seconds...")
                        await asyncio.sleep(wait_time)  # Delay for metadata update
                        metadata = get_file_metadata(file_name)
                        retries -= 1

                    if not metadata:
                        error_msg = f"Metadata still not found for '{file_name}' after retries."
                        logger.error(error_msg)
                        send_error_to_discord("Metadata Error", error_msg)

                        # Move the file to the lost_metadata folder
                        lost_metadata_folder = "./lost_metadata/"
                        os.makedirs(lost_metadata_folder, exist_ok=True)
                        lost_metadata_path = os.path.join(lost_metadata_folder, file_name)
                        os.rename(file_path, lost_metadata_path)
                        self.files_to_upload.remove(file_path)
                        continue

                    file_type = metadata.get('file_type', 'file_type_error')
                    folder_id = get_drive_folder_id(file_type)

                    retries = 3  # Retries for upload failures
                    while retries > 0:
                        try:
                            shareable_link = create_drive_file(self.drive_service, file_path, folder_id)
                            collection.update_one(
                                {'uid': metadata['uid']},
                                {'$set': {
                                    'upload_date': time.strftime('%Y-%m-%d %H:%M:%S'),
                                    'file_location': file_type,
                                    'google_drive_link': shareable_link
                                }}
                            )

                            os.remove(file_path)
                            self.files_to_upload.remove(file_path)
                            break

                        except Exception as e:
                            retries -= 1
                            error_msg = f"Error uploading '{file_path}': {str(e)}"
                            logger.error(error_msg)
                            send_error_to_discord("Upload Error", error_msg)
                            if retries == 0:
                                final_error_msg = f"Failed to upload '{file_path}' after 3 retries."
                                logger.error(final_error_msg)
                                send_error_to_discord("Upload Failure", final_error_msg)
                            else:
                                await asyncio.sleep(10)

            await asyncio.sleep(5)

async def upload_existing_files(drive_service, download_dir):
    for file_name in os.listdir(download_dir):
        if not file_name.endswith(".meta.json"):
            file_path = os.path.join(download_dir, file_name)
            file_metadata = get_file_metadata(file_name)

            if file_metadata:
                file_type = file_metadata.get('file_type', 'file_type_error')
                folder_id = get_drive_folder_id(file_type)
                try:
                    shareable_link = create_drive_file(drive_service, file_path, folder_id)
                    os.remove(file_path)

                    collection.update_one(
                        {'uid': file_metadata['uid']},
                        {'$set': {
                            'upload_date': time.strftime('%Y-%m-%d %H:%M:%S'),
                            'file_location': file_type,
                            'google_drive_link': shareable_link
                        }}
                    )
                except Exception as e:
                    error_msg = f"Error uploading existing file '{file_path}': {str(e)}"
                    logger.error(error_msg)
                    send_error_to_discord("Upload Error", error_msg)

async def main():
    download_dir = "./downloads/"
    drive_service = authenticate_google_drive()

    event_handler = FileUploadHandler(drive_service)
    observer = Observer()
    observer.schedule(event_handler, download_dir, recursive=False)
    observer.start()

    await upload_existing_files(drive_service, download_dir)
    await event_handler.upload_files()

    try:
        while True:
            await asyncio.sleep(10)
    except KeyboardInterrupt:
        observer.stop()
    observer.join()

if __name__ == "__main__":
    asyncio.run(main())
