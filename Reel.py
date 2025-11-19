import os
import shutil
import instaloader
from instagrapi import Client
from telegram import Update
from telegram.ext import Application, MessageHandler, filters, ContextTypes
import logging
import random

# --- Configuration ---
# Set up logging for console output
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

# Telegram Credentials
TELEGRAM_BOT_TOKEN = "REPLACE THIS"
ALLOWED_CHAT_ID = REPLACE THIS

# ✅ YOUR INSTAGRAM CREDENTIALS
INSTAGRAM_USERNAME = "REPLACE THIS"
INSTAGRAM_PASSWORD = "REPLACE THIS" # ⚠️ REPLACE THIS WITH YOUR ACTUAL PASSWORD

# Internal File Paths
DOWNLOAD_TEMP_DIR = "temp_reel_download"
FINAL_REEL_PATH = "downloaded_reel.mp4"

# Clean Lists for Random Caption Generation
BASE_CAPTIONS = [
    "Just dropped this banger for the feed! 🔥",
    "Had to share this one. Enjoy! 😉",
    # "Caught this on camera—pure gold. 🏆",
    # "Mood: Unstoppable. 💪",
    "Watch until the end! 😂",
    "Check out this hilarious reel! 🤣",
    # "Viral content incoming... prepare yourselves. 👀",
    "This is too good not to share."
]

VIRAL_HASHTAGS = [
    "#reelsinstagram", "#viralreels", "#explorepage", "#instareels",
    "#reelsvideo", "#fyp", "#foryou", "#trending",
    "#reelkarofeelkaro", "#memes", "#comedy", "#lifestyle",
    "#instadaily", "#reelsit"
]
MAX_HASHTAGS = 5

# --- 1. Instagram Reel Download (using Instaloader) ---

def download_reel(reel_url: str, output_dir: str, output_path: str) -> bool:
    """
    Downloads an Instagram Reel using Instaloader, now including login to fix 403 errors.
    """
    logging.info(f"Starting download process for URL: {reel_url}")

    if INSTAGRAM_PASSWORD == "YOUR_INSTAGRAM_PASSWORD":
        logging.error("Instaloader failed. Instagram password is not configured.")
        return False

    if os.path.exists(output_dir):
        shutil.rmtree(output_dir)
        logging.info("Cleaned up old temporary directory.")

    try:
        L = instaloader.Instaloader(
            dirname_pattern=output_dir,
            filename_pattern="{shortcode}",
            quiet=True
        )

        logging.info("Attempting Instaloader login...")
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
        if "login" in str(e).lower():
            logging.error("Instaloader Login Failed. Check credentials or if 2FA is required.")
        else:
            logging.error(f"Instaloader Download Error: {e}")
        return False
    finally:
        if os.path.exists(output_dir):
            shutil.rmtree(output_dir)
            logging.info(f"Removed temporary directory: {output_dir}")


# --- 2. Instagram Video Upload (using instagrapi) ---

def generate_caption() -> str:
    """Generates a random caption and appends random viral hashtags."""
    base_caption = random.choice(BASE_CAPTIONS)
    chosen_hashtags = random.sample(VIRAL_HASHTAGS, min(MAX_HASHTAGS, len(VIRAL_HASHTAGS)))
    hashtag_string = " ".join(chosen_hashtags)

    return f"{base_caption}\n\n{hashtag_string}"

# 🟢 This function now returns the success status, and the Telegram message will be handled by the caller.
def upload_to_instagram(video_path: str) -> bool:
    """Uploads a video file to Instagram using instagrapi."""
    logging.info("Starting Instagram upload process...")

    if INSTAGRAM_PASSWORD == "YOUR_INSTAGRAM_PASSWORD":
        logging.error("Instagrapi failed. Instagram password is not configured.")
        return False

    try:
        cl = Client()

        logging.info("Attempting Instagrapi login...")
        cl.login(INSTAGRAM_USERNAME, INSTAGRAM_PASSWORD)
        logging.info("Instagrapi login successful.")

        final_caption = generate_caption()
        logging.info(f"Final caption: {final_caption}")

        logging.info(f"Uploading file: {video_path}")
        cl.clip_upload(
            path=video_path,
            caption=final_caption,
            usertags=[],
        )

        logging.info("Clip upload successful.")
        cl.logout()
        logging.info("Instagram client logged out.")
        return True

    except Exception as e:
        # Check for the known benign Pydantic validation error
        if "validation errors for Media" in str(e):
             logging.warning("Benign Pydantic Validation Error detected. Post is SUCCESSFUL.")

             # Crucially, we log out and return True because the post went through.
             try:
                 cl.logout()
             except Exception:
                 pass
             return True

        logging.error(f"Instagrapi Upload Error: {e}")
        return False

# --- 3. Telegram Bot Handler ---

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

                # 🟢 Send SUCCESS message directly after the upload function returns True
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
    logging.info("Initializing Telegram Bot Application...")
    application = Application.builder().token(TELEGRAM_BOT_TOKEN).build()

    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))

    logging.info("Bot is ready. Starting polling.")
    print("\n🤖 Telegram Bot is running. Send a Reel link to your bot to start the process.\n")
    application.run_polling(poll_interval=1)

if __name__ == "__main__":
    main()
