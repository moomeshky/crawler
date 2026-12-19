"""Clean non-standard items, run strict multilingual + Telegram crawl, and audit 100% of stored items."""

import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import IMAGES_DIR
from app.crawler.engine import purge_non_standard_questions, run_crawl_job, seed_default_sources
from app.crawler.seed_bank import load_curated_pte_core_bank
from app.database import get_conn, get_stats, init_db
from app.validator import validate_pte_core_question


def main() -> None:
    init_db()

    # 1. Clean reset of old polluted tables & stale crawl_sources so only verified sources + questions exist
    with get_conn() as conn:
        conn.execute("DELETE FROM mock_test_questions")
        conn.execute("DELETE FROM mock_tests")
        conn.execute("DELETE FROM questions")
        conn.execute("DELETE FROM crawl_sources")
        conn.execute("DELETE FROM crawl_jobs")

    # Remove old unrelated downloaded blog images (keep only files re-created/verified below)
    for img_file in IMAGES_DIR.glob("*"):
        if img_file.is_file():
            img_file.unlink()

    seed_default_sources()

    # 2. Load curated official-standard PTE Core bank (and verify 0 duplicates on pass 2)
    s1 = load_curated_pte_core_bank()
    s2 = load_curated_pte_core_bank()
    assert s2["questions_added"] == 0, f"Dedup failed: {s2}"
    print("Curated Standard Bank:", s1, "| Dedup pass 2:", s2)

    # 3. Run strict live multilingual + Telegram crawler
    print("\n=== Running Strict Multilingual + Telegram Live Crawl ===")
    crawl = asyncio.run(run_crawl_job(download_media_files=True, max_pages_per_source=2))
    print("Crawl Summary:", {k: v for k, v in crawl.items() if k != "logs"})
    for lg in crawl["logs"]:
        print(f"  - [{lg['source']}] {lg['url']} -> {lg['status']}")

    # 4. Run full DB audit against strict Pearson PTE Core validator
    audit = purge_non_standard_questions()
    print("\nPost-Crawl Strict Audit:", audit)
    assert audit["removed"] == 0, "Validator let a non-standard item slip through!"

    # 5. Print EVERY SINGLE stored question & image for 100% transparent verification
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT id, section, media_type, validity, source_name, title, image_path, audio_path FROM questions ORDER BY id"
        ).fetchall()
        print(f"\n=== FULL AUDIT OF ALL {len(rows)} STORED QUESTIONS ===")
        for r in rows:
            print(
                f"#{r['id']:02d} [{r['section']:<25} | {r['media_type']:<5} | {r['validity']:<17}] "
                f"{r['title'][:58]:<58} | img={r['image_path'] or '-'} | src={r['source_name']}"
            )

    print("\nFinal Stats:", json.dumps(get_stats(), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
