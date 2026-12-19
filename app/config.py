from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
MEDIA_DIR = DATA_DIR / "media"
IMAGES_DIR = MEDIA_DIR / "images"
AUDIO_DIR = MEDIA_DIR / "audio"
VIDEOS_DIR = MEDIA_DIR / "videos"
DB_PATH = DATA_DIR / "pte_core.db"
STATIC_DIR = BASE_DIR / "static"

for directory in (DATA_DIR, MEDIA_DIR, IMAGES_DIR, AUDIO_DIR, VIDEOS_DIR, STATIC_DIR):
    directory.mkdir(parents=True, exist_ok=True)

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36 PTECoreResearchCrawler/1.0"
)
REQUEST_TIMEOUT = 20.0
VIDEO_TIMEOUT = 120.0
MAX_MEDIA_BYTES = 25 * 1024 * 1024  # 25 MB safety limit per media file
MAX_VIDEO_BYTES = 120 * 1024 * 1024  # 120 MB safety limit for video files
