import os
import shutil
import instaloader
from instagrapi import Client
from telegram import Update
from telegram.ext import Application, MessageHandler, filters, ContextTypes
import logging
import random
import sys

# --- Configuration ---
# Set up logging for console output
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

# Telegram Credentials
TELEGRAM_BOT_TOKEN = "REPLACE THIS"
ALLOWED_CHAT_ID = REPLACE THIS

# ✅ YOUR INSTAGRAM CREDENTIALS
INSTAGRAM_USERNAME = "REPLACE THIS"
INSTAGRAM_PASSWORD = "REPLACE THIS" # ⚠️ REPLACE THIS WITH YOUR ACTUAL PASSWORD

# ❌ PROXY CONFIGURATION REMOVED ❌
INSTAGRAM_PROXY = None

# Global Client Storage
INSTAGRAM_CLIENT = None

# Internal File Paths
DOWNLOAD_TEMP_DIR = "temp_reel_download"
FINAL_REEL_PATH = "downloaded_reel.mp4"

# Clean Lists for Random Caption Generation
BASE_CAPTIONS = [
    "Just dropped this banger for the feed! 🔥",
    "Had to share this one. Enjoy! 😉",
    "Caught this on camera—pure gold. 🏆",
    "Mood: Unstoppable. 💪",
    "Watch until the end! 😂",
    "Check out this hilarious reel! 🤣",
    "Viral content incoming... prepare yourselves. 👀",
    "This is too good not to share."
]

VIRAL_HASHTAGS = [
    "#reelsinstagram", "#viralreels", "#explorepage", "#instareels",
    "#reelsvideo", "#fyp", "#foryou", "#trending",
    "#reelkarofeelkaro", "#memes", "#comedy", "#lifestyle",
    "#instadaily", "#reelsit"
]
MAX_HASHTAGS = 5


# --- 1. Instagram Login Function (Executed Once at Startup) ---

def login_instagram():
    """Initializes and logs in the global Instagrapi client."""
    global INSTAGRAM_CLIENT

    if INSTAGRAM_PASSWORD == "YOUR_INSTAGRAM_PASSWORD":
        logging.error("FATAL: Instagram password is not configured. Aborting startup.")
        sys.exit(1)

    try:
        cl = Client()

        # ❌ PROXY REMOVED: Instagrapi client login now direct

        logging.info("Attempting Instagrapi login for persistent session...")
        cl.login(INSTAGRAM_USERNAME, INSTAGRAM_PASSWORD)
        logging.info("Instagrapi login successful. Session established.")
        INSTAGRAM_CLIENT = cl
        return True
    except Exception as e:
        logging.critical(f"FATAL: Initial Instagram Login Failed: {e}")
        sys.exit(1)

# --- 2. Instagram Reel Download (Instaloader) ---

def download_reel(reel_url: str, output_dir: str, output_path: str) -> bool:
    """Downloads an Instagram Reel using Instaloader, logging in temporarily."""
    logging.info(f"Starting download process for URL: {reel_url}")

    if os.path.exists(output_dir):
        shutil.rmtree(output_dir)
        logging.info("Cleaned up old temporary directory.")

    try:
        L = instaloader.Instaloader(
            dirname_pattern=output_dir,
            filename_pattern="{shortcode}",
            quiet=True
            # ❌ PROXY REMOVED: No 'proxy' argument passed here
        )

        logging.info("Attempting temporary Instaloader login...")
        L.login(INSTAGRAM_USERNAME, INSTAGRAM_PASSWORD)
        logging.info("Instaloader login successful.")

        shortcode = reel_url.strip('/').split('/')[-2]
        post = instaloader.Post.from_shortcode(L.context, shortcode)

        L.download_post(post, target=output_dir)
        logging.info(f"Instaloader completed download to directory: {output_dir}")

        video_file = next(
            (f for f in os.listdir(output_dir) if f.endswith('.mp4')),
            None
        )

        if video_file:
            os.rename(os.path.join(output_dir, video_file), output_path)
            logging.info(f"Video saved as: {output_path}")
            return True
        else:
            logging.warning("Download successful, but no .mp4 file was found. Assuming usable file was downloaded.")
            return True

    except Exception as e:
        logging.error(f"Instaloader Download Error: {e}")
        return False
    finally:
        if os.path.exists(output_dir):
            shutil.rmtree(output_dir)
            logging.info(f"Removed temporary directory: {output_dir}")


# --- 3. Instagram Video Upload (using global instagrapi client) ---

def generate_caption() -> str:
    """Generates a random caption and appends random viral hashtags."""
    base_caption = random.choice(BASE_CAPTIONS)
    chosen_hashtags = random.sample(VIRAL_HASHTAGS, min(MAX_HASHTAGS, len(VIRAL_HASHTAGS)))
    hashtag_string = " ".join(chosen_hashtags)

    return f"{base_caption}\n\n{hashtag_string}"

def upload_to_instagram(video_path: str) -> bool:
    """Uploads a video file using the pre-logged-in global instagrapi client."""
    global INSTAGRAM_CLIENT
    logging.info("Starting Instagram upload process using persistent session...")

    if INSTAGRAM_CLIENT is None:
        logging.error("Upload failed: Global Instagram client is not initialized.")
        return False

    try:
        final_caption = generate_caption()
        logging.info(f"Final caption: {final_caption}")

        logging.info(f"Uploading file: {video_path}")
        INSTAGRAM_CLIENT.clip_upload(
            path=video_path,
            caption=final_caption,
            usertags=[],
        )

        logging.info("Clip upload successful.")
        return True

    except Exception as e:
        if "validation errors for Media" in str(e):
             logging.warning("Benign Pydantic Validation Error detected. Post is SUCCESSFUL.")
             return True

        logging.error(f"Instagrapi Upload Error: {e}")
        return False

# --- 4. Telegram Bot Handler ---

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handles incoming Telegram messages and orchestrates the workflow."""

    chat_id = update.effective_chat.id
    message_text = update.message.text

    logging.info(f"Received message from chat ID {chat_id}.")

    if chat_id != ALLOWED_CHAT_ID:
        logging.warning(f"Unauthorized access attempt from Chat ID: {chat_id}. Ignoring message.")
        return

    if "instagram.com/reel/" in message_text:
        await context.bot.send_chat_action(chat_id=chat_id, action="typing")

        reel_url = message_text.split()[0].strip()
        await context.bot.send_message(chat_id, f"🔗 Link detected: `{reel_url}`\n\n**1/3: Starting download...**", parse_mode='Markdown')

        try:
            # --- STEP 1: DOWNLOAD ---
            download_success = download_reel(reel_url, DOWNLOAD_TEMP_DIR, FINAL_REEL_PATH)

            if download_success and os.path.exists(FINAL_REEL_PATH) and os.path.getsize(FINAL_REEL_PATH) > 0:
                file_size_mb = os.path.getsize(FINAL_REEL_PATH) / (1024 * 1024)
                await context.bot.send_message(chat_id, "✅ Download complete! File size: {:.2f} MB\n\n**2/3: Starting upload to Instagram...**".format(file_size_mb))

                # --- STEP 2: UPLOAD ---
                upload_success = upload_to_instagram(FINAL_REEL_PATH)

                if upload_success:
                    await context.bot.send_message(chat_id, " 🎉 **3/3: SUCCESS!** Reel uploaded to your Instagram account.")
                else:
                    await context.bot.send_message(chat_id, " ❌ **3/3: UPLOAD FAILED.** Review console log for fatal errors.")

            else:
                await context.bot.send_message(chat_id, "❌ **2/3: DOWNLOAD FAILED.** Instaloader failed to retrieve a usable file.")

        except Exception as e:
            logging.critical(f"Critical error during workflow: {e}")
            await context.bot.send_message(chat_id, f"🔥 **CRITICAL ERROR:** An unexpected issue occurred. Details: `{e}`")

        finally:
            # --- STEP 3: CLEANUP ---
            logging.info("Starting file cleanup.")
            if os.path.exists(FINAL_REEL_PATH):
                os.remove(FINAL_REEL_PATH)
                logging.info(f"Removed final file: {FINAL_REEL_PATH}")

    else:
        await context.bot.send_message(chat_id, "Awaiting an Instagram Reel link to start the upload workflow.")


def main() -> None:
    """Start the bot."""
    global INSTAGRAM_CLIENT

    # 🟢 STEP 1: LOGIN ONCE
    login_instagram()

    # 🟢 STEP 2: RUN THE APPLICATION
    try:
        logging.info("Initializing Telegram Bot Application...")
        application = Application.builder().token(TELEGRAM_BOT_TOKEN).build()
        application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))

        logging.info("Bot is ready. Starting polling.")
        print("\n🤖 Telegram Bot is running. Send a Reel link to your bot to start the process.\n")
        application.run_polling(poll_interval=1)

    except Exception as e:
        logging.critical(f"Telegram Bot Run Error: {e}")

    finally:
        # 🟢 STEP 3: LOGOUT ON EXIT (Guaranteed Cleanup)
        if INSTAGRAM_CLIENT is not None:
            logging.info("Program exiting. Logging out of the persistent Instagram session...")
            try:
                INSTAGRAM_CLIENT.logout()
                logging.info("Instagram session logged out successfully.")
            except Exception as e:
                logging.warning(f"Error during final logout: {e}")


if __name__ == "__main__":
    main()
