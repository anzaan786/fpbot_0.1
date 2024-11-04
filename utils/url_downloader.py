import asyncio
import requests
import json
import os
import uuid
from datetime import datetime
from bson import ObjectId
from pymongo import MongoClient
from playwright.async_api import async_playwright

# Load environment variables
from dotenv import load_dotenv
load_dotenv()

# MongoDB connection
mongo_url = os.getenv("MONGO_DB_URL")
client = MongoClient(mongo_url)
db = client["fpbot_db"]
collection = db["metadata"]

# Freepik API Key
freepik_api_key = os.getenv("FREEPIK_API_KEY")

# Function to load URLs from the JSON file
def load_urls():
    if os.path.exists("request_urls.json"):
        with open("request_urls.json", "r") as f:
            data = json.load(f)
            return data.get("urls", [])
    return []

# Function to save URLs to the JSON file
def save_urls(urls):
    with open("request_urls.json", "w") as f:
        json.dump({"urls": urls}, f)

# Function to load bad URLs from a JSON file
def load_bad_urls():
    if os.path.exists("bad_urls.json"):
        with open("bad_urls.json", "r") as f:
            data = json.load(f)
            return data.get("bad_urls", [])
    return []

# Function to save bad URLs to the JSON file
def save_bad_urls(bad_urls):
    with open("bad_urls.json", "w") as f:
        json.dump({"bad_urls": bad_urls}, f)

# Function to extract resource_id and file_type from the URL
def extract_metadata_from_url(url):
    path_segments = url.split("/")
    file_type = path_segments[3]  # This assumes the file type is always at this position
    resource_id = path_segments[-1].split("_")[-1].split(".")[0]
    return resource_id, file_type

# Function to generate a custom unique ID
def generate_uid():
    return str(uuid.uuid4())

# Function to get the preview image URL from Freepik API
def get_image_url_from_freepik(resource_id):
    url = f"https://api.freepik.com/v1/resources/{resource_id}"
    headers = {
        "Accept-Language": "en-US",
        "x-freepik-api-key": freepik_api_key
    }
    
    response = requests.request("GET", url, headers=headers)
    
    if response.status_code == 200:
        data = response.json()
        preview_image_url = data['data']['preview']['url']
        return preview_image_url
    else:
        print(f"Error fetching data from Freepik API: {response.status_code}")
        return ""

# Function to load cookies from a cookies.json file
async def load_cookies():
    try:
        with open("premium_cookie.json", "r") as f:
            cookies = json.load(f)
        print("Cookies loaded successfully.")
        return cookies
    except Exception as e:
        print(f"Error loading cookies: {e}")
        return []

# Function to check if file has been modified
def has_file_changed(file_path, last_modified_time):
    try:
        current_modified_time = os.path.getmtime(file_path)
        if current_modified_time > last_modified_time:
            return True, current_modified_time
    except Exception as e:
        print(f"Error checking file modification: {e}")
    return False, last_modified_time

async def main_browser():
    cookies = await load_cookies()

    async with async_playwright() as p:
        # Launch browser in headless mode with stealth modifications
        browser = await p.chromium.launch(headless=True)  # Set to True for Docker

        # Define User-Agent and create browser context
        context = await browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36",
            viewport={'width': 1280, 'height': 720},
            java_script_enabled=True,
            bypass_csp=True  # Bypass content security policies
        )

        # Add cookies if they exist
        if cookies:
            await context.add_cookies(cookies)

        # Disable headless detection
        await context.add_init_script("""
            Object.defineProperty(navigator, 'webdriver', { get: () => undefined });
            window.chrome = { runtime: {} };
            Object.defineProperty(navigator, 'plugins', { get: () => [1, 2, 3], });
            Object.defineProperty(navigator, 'languages', { get: () => ['en-US', 'en'], });
        """)

        page = await context.new_page()
        print("Browser session is running...")

        processed_urls = set(load_bad_urls())
        last_modified_time = os.path.getmtime("request_urls.json")  # Track file modification time

        while True:
            file_changed, last_modified_time = has_file_changed("request_urls.json", last_modified_time)
            if file_changed:
                print("File modified. Reloading URLs...")
                urls = load_urls()
            else:
                urls = load_urls() # Re-fetch URLs each time in case they were modified

            if urls:
                url = urls[0]
                print(f"Processing URL: {url}")

                # Extract metadata from URL
                resource_id, file_type = extract_metadata_from_url(url)

                # Attempt to download the file
                success, original_file_name, new_file_name = await download_file(page, url)

                if success:
                    print(f"Successfully downloaded: {url}")

                    uid = generate_uid()
                    preview_img = get_image_url_from_freepik(resource_id)

                    # Prepare metadata
                    metadata = {
                        "uid": uid,
                        "original_filename": original_file_name,
                        "new_file_name": new_file_name,
                        "request_url": url,
                        "resource_id": resource_id,
                        "file_type": file_type,
                        "upload_date": "",
                        "file_location": "",
                        "google_drive_link": "",
                        "preview_image": preview_img,
                        "total_downloads": 0
                    }

                    # Insert metadata into MongoDB
                    collection.insert_one(metadata)
                    print("Metadata saved to MongoDB.")

                    urls.pop(0)
                    save_urls(urls)
                    
                else:
                    print(f"Failed to download: {url}, logging to bad_url.txt")
                    bad_urls = load_bad_urls()
                    bad_urls.append(url)
                    save_bad_urls(urls)

                    urls.pop(0)
                    save_urls(urls)

            await asyncio.sleep(5)

async def download_file(page, url):
    print(f"Downloading from {url}...")

    try:
        await page.goto(url)
        print("Waiting for page to load...")

        await page.wait_for_load_state("domcontentloaded", timeout=60000)
        print("Page loaded successfully.")

        # Check for a "Skip" button
        try:
            skip_button = await page.query_selector('button:has-text("Skip")')
            if skip_button:
                await skip_button.click()
                await page.wait_for_timeout(3000)
        except Exception:
            pass

        # Check for a "Next" button
        try:
            next_button = await page.query_selector('button:has-text("Next")')
            if next_button:
                await next_button.click()
                await page.wait_for_timeout(3000)
        except Exception:
            pass

        # Check for a "Next" button
        try:
            next_button = await page.query_selector('button:has-text("Next")')
            if next_button:
                await next_button.click()
                await page.wait_for_timeout(3000)
        except Exception:
            pass

        # Check for a "Done" button
        try:
            done_button = await page.query_selector('button:has-text("Done")')
            if done_button:
                await done_button.click()
                await page.wait_for_timeout(3000)
        except Exception:
            pass

        # Scroll down and wait for the download button
        await page.evaluate("window.scrollBy(0, 500);")
        await page.wait_for_timeout(2000)

        try:
            download_button = await page.wait_for_selector(
                'a[data-cy="download-button"]',
                state='visible',
                timeout=30000)
            
            if download_button:
                await download_button.click()
                resource_id, file_type = extract_metadata_from_url(url)
                download = await page.wait_for_event("download")
                original_file_name = download.suggested_filename  # Get the suggested file name
                new_file_name = f"{resource_id}_{original_file_name}"  # Rename the file with the resource ID
                await download.save_as(f"./downloads/{new_file_name}")
                print(f"Downloaded and renamed: {new_file_name}")
                return True, original_file_name, new_file_name
            else:
                print("Download button not found.")
                return False, None, None

        except Exception as e:
            print(f"Error clicking Download button or downloading: {e}")
            return False, None, None

    except Exception as e:
        print(f"An error occurred while processing the URL: {e}")
        return False, None, None

if __name__ == "__main__":
    asyncio.run(main_browser())
