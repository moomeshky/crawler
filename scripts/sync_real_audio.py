"""Crawl real WFD/RS/ASQ questions + download real spoken English .mp3 audio for PTE Core audio sections."""

import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import httpx

from app.classifier import classify_question
from app.config import REQUEST_TIMEOUT, USER_AGENT
from app.crawler.media_store import download_media
from app.crawler.pteking_crawler import _build_pteking_audio_url, _parse_pteking_page
from app.database import get_conn, get_stats, upsert_question
from app.validator import validate_pte_core_question


async def main() -> None:
    sem = asyncio.Semaphore(10)
    added_q = 0
    downloaded_mp3 = 0

    async with httpx.AsyncClient(
        headers={"User-Agent": USER_AGENT},
        timeout=REQUEST_TIMEOUT,
        follow_redirects=True,
    ) as client:
        # 1. Crawl 25 WFD + 25 RS + 25 ASQ with their real .mp3 audio
        id_tasks = []
        for i in range(1, 26):
            id_tasks.append((f"https://pteking.com/listening/write-from-dictation/{i}", "write_from_dictation"))
            id_tasks.append((f"https://pteking.com/speaking/repeat-sentence/{i}", "repeat_sentence"))
            id_tasks.append((f"https://pteking.com/speaking/answer-short-question/{i}", "answer_short_question"))

        async def fetch_and_save(url: str, sec: str) -> None:
            nonlocal added_q, downloaded_mp3
            async with sem:
                try:
                    r = await client.get(url)
                    if r.status_code != 200:
                        return
                    item = _parse_pteking_page(r.text, url, sec)
                    if not item:
                        return
                    enriched = classify_question(item)
                    ok, _ = validate_pte_core_question(enriched)
                    if not ok:
                        return
                    if enriched.get("audio_source_url"):
                        saved_aud = await download_media(client, enriched["audio_source_url"], "audio")
                        if saved_aud:
                            enriched["audio_path"] = saved_aud
                            downloaded_mp3 += 1
                        else:
                            return
                    _, is_new = upsert_question(enriched)
                    if is_new:
                        added_q += 1
                except Exception:
                    pass

        print("=== 1. Crawling 75 WFD / RS / ASQ questions with real MP3 audio ===")
        await asyncio.gather(*(fetch_and_save(u, s) for u, s in id_tasks))
        print(f"  Added {added_q} new WFD/RS/ASQ questions, downloaded {downloaded_mp3} real MP3 files.")

        # 2. Backfill real .mp3 audio for existing PTEKing audio questions in DB
        with get_conn() as conn:
            rows = conn.execute(
                """
                SELECT id, section, source_url, prompt_text, transcript
                FROM questions
                WHERE media_type = 'audio'
                  AND (audio_path IS NULL OR audio_path = '')
                  AND source_url LIKE 'https://pteking.com/%'
                """
            ).fetchall()

        print(f"=== 2. Backfilling real MP3 audio for {len(rows)} existing audio questions ===")
        backfilled = 0

        async def backfill_one(row) -> None:
            nonlocal backfilled, downloaded_mp3
            sec = row["section"]
            surl = row["source_url"] or ""
            slug = surl.rstrip("/").split("/")[-1]
            q_text = row["transcript"] or row["prompt_text"] or ""
            aud_url = _build_pteking_audio_url(sec, slug, q_text)
            if not aud_url:
                return
            async with sem:
                saved = await download_media(client, aud_url, "audio")
                if saved:
                    with get_conn() as conn:
                        conn.execute(
                            "UPDATE questions SET audio_path = ?, audio_source_url = ? WHERE id = ?",
                            (saved, aud_url, row["id"]),
                        )
                    backfilled += 1
                    downloaded_mp3 += 1

        # Backfill in chunks of 60
        for start in range(0, len(rows), 60):
            chunk = rows[start : start + 60]
            await asyncio.gather(*(backfill_one(r) for r in chunk))
            print(f"  Progress: {min(start + 60, len(rows))}/{len(rows)} checked -> {backfilled} real MP3s attached...")

    stats = get_stats()
    print("\n=== FINAL AUDIO & DB STATS ===")
    print(json.dumps(stats, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
