import os
import re
import logging
from pathlib import Path

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    MessageHandler,
    CommandHandler,
    CallbackQueryHandler,
    ContextTypes,
    filters,
)

import database as db
from downloader import download_mp3, cleanup, format_duration, MAX_FILE_BYTES

# ─────────────────────────────────────────
#  Logging
# ─────────────────────────────────────────
logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

# ─────────────────────────────────────────
#  Config
# ─────────────────────────────────────────
TOKEN       = os.environ.get("TELEGRAM_TOKEN")
WEBHOOK_URL = os.environ.get("WEBHOOK_URL")   # https://your-app.onrender.com
PORT        = int(os.environ.get("PORT", 8443))

YOUTUBE_REGEX = re.compile(
    r"(https?://)?(www\.)?(youtube\.com/watch\?v=|youtu\.be/)[\w\-]+"
)

PAGE_SIZE = 5


# ─────────────────────────────────────────
#  Helpers
# ─────────────────────────────────────────
def extract_youtube_url(text: str) -> str | None:
    match = YOUTUBE_REGEX.search(text or "")
    return match.group(0) if match else None


def track_to_text(track: dict, index: int | None = None) -> str:
    prefix = f"{index}. " if index is not None else ""
    duration = format_duration(track.get("duration", 0))
    title = track.get("title", "Unknown")
    url = track.get("url", "")
    uploader = track.get("uploader", "Unknown")
    requested_by = track.get("requested_by", "Unknown")
    return (
        f"{prefix}🎵 **{title}**\n"
        f"   👤 {uploader} | ⏱ {duration}\n"
        f"   🙋 {requested_by}\n"
        f"   🔗 {url}"
    )


# ─────────────────────────────────────────
#  Auto-download handler (any YouTube link)
# ─────────────────────────────────────────
async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.message or update.channel_post
    if not message:
        return

    text = message.text or message.caption or ""
    url = extract_youtube_url(text)
    if not url:
        return

    # ── Already downloaded? ──────────────
    video_id_match = re.search(r"(?:v=|youtu\.be/)([\w\-]+)", url)
    if video_id_match:
        existing = db.get_track_by_video_id(video_id_match.group(1))
        if existing and existing.get("telegram_file_id"):
            await message.reply_audio(
                audio=existing["telegram_file_id"],
                caption=(
                    f"🎵 **{existing['title']}**\n"
                    f"⏱ {format_duration(existing['duration'])}\n"
                    f"♻️ Cache မှ ပြန်ယူတာ"
                ),
                parse_mode="Markdown",
            )
            return

    status = await message.reply_text("⏳ Downloading …")

    # ── Download ─────────────────────────
    try:
        info = await download_mp3(url)
    except Exception as e:
        await status.edit_text(f"❌ Download မအောင်မြင်ဘူး:\n`{e}`", parse_mode="Markdown")
        return

    filepath: Path = info["filepath"]

    if not filepath.exists():
        await status.edit_text("❌ MP3 ဖိုင် မတွေ့ဘူး။")
        return

    file_size = filepath.stat().st_size
    if file_size > MAX_FILE_BYTES:
        mb = file_size / 1024 / 1024
        cleanup(filepath)
        await status.edit_text(
            f"❌ ဖိုင် {mb:.1f} MB ကြီးလွန်းတယ်။ 50 MB အောက်သာ upload ရမယ်။"
        )
        return

    # ── Upload ───────────────────────────
    await status.edit_text("📤 Uploading …")
    try:
        with open(filepath, "rb") as f:
            sent = await message.reply_audio(
                audio=f,
                title=info["title"],
                performer=info["uploader"],
                duration=info["duration"],
                caption=(
                    f"🎵 **{info['title']}**\n"
                    f"👤 {info['uploader']}\n"
                    f"⏱ {format_duration(info['duration'])}\n"
                    f"🔗 {url}"
                ),
                parse_mode="Markdown",
            )
    except Exception as e:
        await status.edit_text(f"❌ Upload မရဘူး: `{e}`", parse_mode="Markdown")
        cleanup(filepath)
        return

    # ── Save to DB ───────────────────────
    chat = message.chat
    user = message.from_user

    telegram_file_id = sent.audio.file_id if sent.audio else ""

    db.save_track(
        title=info["title"],
        url=url,
        video_id=info["video_id"],
        duration=info["duration"],
        thumbnail=info["thumbnail"],
        uploader=info["uploader"],
        chat_id=str(chat.id),
        requested_by=user.full_name if user else "Channel",
        requested_by_id=str(user.id) if user else "0",
        telegram_file_id=telegram_file_id,
        file_size=file_size,
    )

    await status.delete()
    cleanup(filepath)


# ─────────────────────────────────────────
#  /search command
# ─────────────────────────────────────────
async def cmd_search(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.message or update.channel_post
    if not message:
        return

    if not context.args:
        await message.reply_text("❓ Usage: `/search <keyword>`", parse_mode="Markdown")
        return

    keyword = " ".join(context.args)
    results = db.search_tracks(keyword)

    if not results:
        await message.reply_text(f"🔍 **'{keyword}'** နဲ့ မတွေ့ဘူး။", parse_mode="Markdown")
        return

    lines = [f"🔍 **'{keyword}'** ရှာဖွေမှု ({len(results)} ခု):\n"]
    for i, track in enumerate(results, 1):
        lines.append(track_to_text(track, i))

    await message.reply_text("\n\n".join(lines), parse_mode="Markdown")


# ─────────────────────────────────────────
#  /list command  (paginated)
# ─────────────────────────────────────────
async def cmd_list(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.message or update.channel_post
    if not message:
        return
    await send_list_page(message, context, page=0)


async def send_list_page(message, context, page: int):
    total = db.count_tracks()
    if total == 0:
        await message.reply_text("📭 မှတ်တမ်းမရှိသေးဘူး။")
        return

    offset = page * PAGE_SIZE
    tracks = db.list_tracks(limit=PAGE_SIZE, offset=offset)
    total_pages = (total + PAGE_SIZE - 1) // PAGE_SIZE

    lines = [f"📋 **MP3 List** (စာမျက်နှာ {page + 1}/{total_pages} | စုစုပေါင်း {total} ခု)\n"]
    for i, track in enumerate(tracks, offset + 1):
        lines.append(track_to_text(track, i))

    # Pagination buttons
    buttons = []
    if page > 0:
        buttons.append(InlineKeyboardButton("⬅️ ယခင်", callback_data=f"list:{page - 1}"))
    if (page + 1) < total_pages:
        buttons.append(InlineKeyboardButton("နောက် ➡️", callback_data=f"list:{page + 1}"))

    keyboard = InlineKeyboardMarkup([buttons]) if buttons else None

    await message.reply_text(
        "\n\n".join(lines),
        parse_mode="Markdown",
        reply_markup=keyboard,
    )


async def callback_list(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    page = int(query.data.split(":")[1])

    total = db.count_tracks()
    total_pages = (total + PAGE_SIZE - 1) // PAGE_SIZE
    offset = page * PAGE_SIZE
    tracks = db.list_tracks(limit=PAGE_SIZE, offset=offset)

    lines = [f"📋 **MP3 List** (စာမျက်နှာ {page + 1}/{total_pages} | စုစုပေါင်း {total} ခု)\n"]
    for i, track in enumerate(tracks, offset + 1):
        lines.append(track_to_text(track, i))

    buttons = []
    if page > 0:
        buttons.append(InlineKeyboardButton("⬅️ ယခင်", callback_data=f"list:{page - 1}"))
    if (page + 1) < total_pages:
        buttons.append(InlineKeyboardButton("နောက် ➡️", callback_data=f"list:{page + 1}"))

    keyboard = InlineKeyboardMarkup([buttons]) if buttons else None

    await query.edit_message_text(
        "\n\n".join(lines),
        parse_mode="Markdown",
        reply_markup=keyboard,
    )


# ─────────────────────────────────────────
#  /stats command
# ─────────────────────────────────────────
async def cmd_stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.message or update.channel_post
    if not message:
        return
    total = db.count_tracks()
    await message.reply_text(
        f"📊 **Statistics**\n🎵 စုစုပေါင်း MP3: **{total}** ခု",
        parse_mode="Markdown",
    )


# ─────────────────────────────────────────
#  /help command
# ─────────────────────────────────────────
async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.message or update.channel_post
    if not message:
        return
    text = (
        "🤖 **YouTube → MP3 Bot**\n\n"
        "**သုံးနည်း:**\n"
        "• YouTube link ကို channel/group ထဲ ပို့လိုက်ရုံ → Bot က MP3 ပြောင်းပေးမယ်\n\n"
        "**Commands:**\n"
        "`/search <keyword>` — သီချင်းရှာမယ်\n"
        "`/list` — MP3 အားလုံး ကြည့်မယ် (page ခွဲ)\n"
        "`/stats` — စုစုပေါင်း အရေအတွက်\n"
        "`/help` — ဒီ help ကြည့်မယ်\n\n"
        "**Note:** 50MB ကျော်တဲ့ ဖိုင်တွေ upload မရဘူး"
    )
    await message.reply_text(text, parse_mode="Markdown")


# ─────────────────────────────────────────
#  Main
# ─────────────────────────────────────────
def main():
    if not TOKEN:
        raise ValueError("TELEGRAM_TOKEN မရှိဘူး။")
    if not WEBHOOK_URL:
        raise ValueError("WEBHOOK_URL မရှိဘူး။")

    db.init()

    app = Application.builder().token(TOKEN).build()

    app.add_handler(CommandHandler("help",   cmd_help))
    app.add_handler(CommandHandler("search", cmd_search))
    app.add_handler(CommandHandler("list",   cmd_list))
    app.add_handler(CommandHandler("stats",  cmd_stats))
    app.add_handler(CallbackQueryHandler(callback_list, pattern=r"^list:\d+$"))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    app.add_handler(MessageHandler(filters.UpdateType.CHANNEL_POSTS, handle_message))

    logger.info(f"🚀 Webhook mode | {WEBHOOK_URL} | port {PORT}")

    # ★ Webhook mode — Python 3.12+ compatible
    app.run_webhook(
        listen="0.0.0.0",
        port=PORT,
        webhook_url=f"{WEBHOOK_URL}/webhook",
        url_path="/webhook",
        stop_signals=[],
    )


if __name__ == "__main__":
    main()
