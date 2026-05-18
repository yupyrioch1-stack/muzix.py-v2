import os
from supabase import create_client, Client

SUPABASE_URL = os.environ.get("SUPABASE_URL")
SUPABASE_KEY = os.environ.get("SUPABASE_KEY")

_client: Client = None


def get_client() -> Client:
    global _client
    if _client is None:
        if not SUPABASE_URL or not SUPABASE_KEY:
            raise ValueError("SUPABASE_URL နဲ့ SUPABASE_KEY environment variable မရှိဘူး။")
        _client = create_client(SUPABASE_URL, SUPABASE_KEY)
    return _client


def init():
    """Test connection on startup."""
    try:
        client = get_client()
        client.table("tracks").select("id").limit(1).execute()
        print("✅ Supabase connected.")
    except Exception as e:
        print(f"❌ Supabase connection failed: {e}")


# ─────────────────────────────────────────
#  Write
# ─────────────────────────────────────────
def save_track(
    title: str,
    url: str,
    video_id: str,
    duration: int,
    thumbnail: str,
    uploader: str,
    chat_id: str,
    requested_by: str,
    requested_by_id: str,
    telegram_file_id: str,
    file_size: int,
):
    client = get_client()
    data = {
        "title": title,
        "url": url,
        "video_id": video_id,
        "duration": duration,
        "thumbnail": thumbnail,
        "uploader": uploader,
        "chat_id": chat_id,
        "requested_by": requested_by,
        "requested_by_id": requested_by_id,
        "telegram_file_id": telegram_file_id,
        "file_size": file_size,
    }
    client.table("tracks").insert(data).execute()


# ─────────────────────────────────────────
#  Read
# ─────────────────────────────────────────
def search_tracks(keyword: str, limit: int = 10) -> list:
    client = get_client()
    response = (
        client.table("tracks")
        .select("*")
        .ilike("title", f"%{keyword}%")
        .order("created_at", desc=True)
        .limit(limit)
        .execute()
    )
    return response.data or []


def list_tracks(limit: int = 10, offset: int = 0) -> list:
    client = get_client()
    response = (
        client.table("tracks")
        .select("*")
        .order("created_at", desc=True)
        .range(offset, offset + limit - 1)
        .execute()
    )
    return response.data or []


def count_tracks() -> int:
    client = get_client()
    response = client.table("tracks").select("id", count="exact").execute()
    return response.count or 0


def get_track_by_video_id(video_id: str) -> dict | None:
    client = get_client()
    response = (
        client.table("tracks")
        .select("*")
        .eq("video_id", video_id)
        .limit(1)
        .execute()
    )
    data = response.data
    return data[0] if data else None


def delete_track(video_id: str):
    client = get_client()
    client.table("tracks").delete().eq("video_id", video_id).execute()
