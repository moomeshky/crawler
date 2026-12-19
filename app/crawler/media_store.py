"""Local media downloader & deduplicated storage with strict exam-image validation."""

import hashlib
import mimetypes
import struct
from pathlib import Path
from typing import Optional, Tuple
from urllib.parse import urlparse

import httpx

from app.config import AUDIO_DIR, IMAGES_DIR, MAX_MEDIA_BYTES, MAX_VIDEO_BYTES, REQUEST_TIMEOUT, USER_AGENT, VIDEO_TIMEOUT, VIDEOS_DIR

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg"}
AUDIO_EXTS = {".mp3", ".mpeg", ".wav", ".ogg", ".m4a", ".aac", ".webm"}
VIDEO_EXTS = {".mp4", ".webm", ".mov", ".m4v"}


def _pick_extension(url: str, content_type: str, media_kind: str) -> str:
    parsed = urlparse(url)
    ext = Path(parsed.path).suffix.lower()
    if media_kind == "audio" and ext == ".mpeg":
        return ".mp3"
    if media_kind == "video":
        valid_exts = VIDEO_EXTS
    elif media_kind == "image":
        valid_exts = IMAGE_EXTS
    else:
        valid_exts = AUDIO_EXTS
    if ext in valid_exts:
        return ext

    ct = (content_type or "").split(";")[0].strip().lower()
    if media_kind == "audio" and ct in ("video/mpeg", "audio/mpeg", "audio/mp3"):
        return ".mp3"
    if media_kind == "video":
        if ct == "video/mp4":
            return ".mp4"
        if ct == "video/webm":
            return ".webm"
    guessed = mimetypes.guess_extension(ct) or ""
    if guessed == ".jpe":
        guessed = ".jpg"
    if guessed in valid_exts:
        return guessed

    if media_kind == "image":
        return ".png"
    if media_kind == "video":
        return ".mp4"
    return ".mp3"


def _inspect_image_dimensions(content: bytes) -> Optional[Tuple[int, int]]:
    """Lightweight header inspection for PNG/GIF/JPEG dimensions (no Pillow required)."""
    # PNG
    if len(content) >= 24 and content[:8] == b"\x89PNG\r\n\x1a\n":
        w, h = struct.unpack(">II", content[16:24])
        return w, h
    # GIF
    if len(content) >= 10 and content[:6] in (b"GIF87a", b"GIF89a"):
        w, h = struct.unpack("<HH", content[6:10])
        return w, h
    # JPEG
    if len(content) >= 4 and content[:2] == b"\xff\xd8":
        i = 2
        while i + 9 < len(content):
            if content[i] != 0xFF:
                break
            marker = content[i + 1]
            if marker in (0xC0, 0xC1, 0xC2):
                h, w = struct.unpack(">HH", content[i + 5 : i + 9])
                return w, h
            if i + 4 >= len(content):
                break
            seg_len = struct.unpack(">H", content[i + 2 : i + 4])[0]
            if seg_len < 2:
                break
            i += 2 + seg_len
    return None


def _is_valid_exam_image(content: bytes, ext: str) -> bool:
    """Reject tiny icons, ultra-wide website banners, and non-chart SVGs."""
    if ext == ".svg":
        text = content.decode("utf-8", errors="ignore").lower()
        # Only accept SVG if it actually contains chart/data visual primitives & text labels
        return ("<text" in text) and any(k in text for k in ("<rect", "<polyline", "<path", "<circle"))

    if len(content) < 4096:  # Reject tiny UI icons/badges
        return False

    dims = _inspect_image_dimensions(content)
    if dims:
        w, h = dims
        if w < 240 or h < 150:
            return False
        aspect = max(w / max(1, h), h / max(1, w))
        if aspect > 3.0:  # Reject thin website banners / strips
            return False
    return True


async def _download_video(client: httpx.AsyncClient, url: str) -> Optional[str]:
    """Stream-download a video file into VIDEOS_DIR and return its relative /media/videos/... path."""
    tmp_path: Optional[Path] = None
    try:
        async with client.stream(
            "GET",
            url,
            headers={"User-Agent": USER_AGENT},
            timeout=VIDEO_TIMEOUT,
            follow_redirects=True,
        ) as resp:
            if resp.status_code != 200:
                return None
            ct = resp.headers.get("content-type", "").lower()
            if "text/html" in ct:
                return None
            ext = _pick_extension(url, ct, "video")

            hasher = hashlib.sha256()
            total = 0
            tmp_name = f".tmp_{hashlib.sha256(url.encode('utf-8')).hexdigest()[:16]}{ext}"
            tmp_path = VIDEOS_DIR / tmp_name
            with tmp_path.open("wb") as fh:
                async for chunk in resp.aiter_bytes(chunk_size=65536):
                    if not chunk:
                        continue
                    total += len(chunk)
                    if total > MAX_VIDEO_BYTES:
                        fh.close()
                        tmp_path.unlink(missing_ok=True)
                        return None
                    hasher.update(chunk)
                    fh.write(chunk)

            if total < 1024:
                tmp_path.unlink(missing_ok=True)
                return None

            digest = hasher.hexdigest()[:20]
            filename = f"{digest}{ext}"
            target_path = VIDEOS_DIR / filename
            if target_path.exists():
                tmp_path.unlink(missing_ok=True)
            else:
                tmp_path.replace(target_path)
            return f"/media/videos/{filename}"
    except Exception:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)
        return None


async def download_media(
    client: httpx.AsyncClient,
    url: str,
    media_kind: str,  # "image" | "audio" | "video"
    allow_small_image: bool = False,
) -> Optional[str]:
    """Download an image, audio, or video file and return its relative web path (/media/...)."""
    if not url or not url.startswith(("http://", "https://")):
        return None

    if media_kind == "video":
        return await _download_video(client, url)

    try:
        resp = await client.get(
            url,
            headers={"User-Agent": USER_AGENT},
            timeout=REQUEST_TIMEOUT,
            follow_redirects=True,
        )
        if resp.status_code != 200:
            return None

        content = resp.content
        min_bytes = 1024 if (media_kind == "image" and allow_small_image) else 512
        if not content or len(content) < min_bytes or len(content) > MAX_MEDIA_BYTES:
            return None

        ct = resp.headers.get("content-type", "").lower()
        if "text/html" in ct:
            return None

        ext = _pick_extension(url, ct, media_kind)
        if media_kind == "image" and not allow_small_image and not _is_valid_exam_image(content, ext):
            return None

        digest = hashlib.sha256(content).hexdigest()[:20]
        target_dir = IMAGES_DIR if media_kind == "image" else AUDIO_DIR
        filename = f"{digest}{ext}"
        target_path = target_dir / filename

        if not target_path.exists():
            target_path.write_bytes(content)

        subdir = "images" if media_kind == "image" else "audio"
        return f"/media/{subdir}/{filename}"
    except Exception:
        return None
