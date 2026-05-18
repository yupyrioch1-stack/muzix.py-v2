import yt_dlp
import asyncio
import os
from pathlib import Path

DOWNLOAD_DIR = Path("downloads")
DOWNLOAD_DIR.mkdir(exist_ok=True)

MAX_FILE_BYTES = 50 * 1024 * 1024  # 50MB (Telegram bot limit)

YDL_OPTS = {
    "format": "bestaudio/best",
    "outtmpl": str(DOWNLOAD_DIR / "%(id)s.%(ext)s"),
    "postprocessors": [
        {
            "key": "FFmpegExtractAudio",
            "preferredcodec": "mp3",
            "preferredquality": "128",
        }
    ],
    "quiet": True,
    "no_warnings": True,
}


def format_duration(seconds: int) -> str:
    m, s = divmod(int(seconds), 60)
    h, m = divmod(m, 60)
    if h:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m}:{s:02d}"


def _sync_download(url: str) -> dict:
    with yt_dlp.YoutubeDL(YDL_OPTS) as ydl:
        info = ydl.extract_info(url, download=True)
        video_id = info["id"]
        filepath = DOWNLOAD_DIR / f"{video_id}.mp3"
        return {
            "filepath": filepath,
            "title": info.get("title", "Unknown"),
            "duration": info.get("duration", 0),
            "thumbnail": info.get("thumbnail", ""),
            "video_id": video_id,
            "uploader": info.get("uploader", "Unknown"),
        }


async def download_mp3(url: str) -> dict:
    """Async wrapper for yt-dlp download. Returns metadata dict."""
    loop = asyncio.get_event_loop()
    result = await loop.run_in_executor(None, _sync_download, url)
    return result


def cleanup(filepath: Path):
    try:
        if filepath and filepath.exists():
            filepath.unlink()
    except Exception:
        pass
