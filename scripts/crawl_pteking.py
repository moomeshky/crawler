"""Run high-precision PTEKing PTE Core crawl + strict Pearson audit."""

import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.crawler.engine import purge_non_standard_questions, run_crawl_job, seed_default_sources
from app.database import get_conn, get_stats


def main() -> None:
    seed_default_sources()
    res = asyncio.run(
        run_crawl_job(
            source_ids=["pteking-sitemap-core"],
            download_media_files=True,
            max_pages_per_source=3,  # 12 questions per section across all 14 PTE Core sections
        )
    )
    print("PTEKing Crawl Result:", {k: v for k, v in res.items() if k != "logs"})
    for lg in res["logs"]:
        print("  LOG:", lg)

    audit = purge_non_standard_questions()
    print("Post-Crawl Strict Audit:", audit)

    stats = get_stats()
    print("\nUpdated DB Stats:", json.dumps(stats, ensure_ascii=False, indent=2))

    with get_conn() as conn:
        di_rows = conn.execute(
            "SELECT id, title, image_path FROM questions WHERE section = 'describe_image' ORDER BY id"
        ).fetchall()
        print(f"\nDescribe Image questions ({len(di_rows)}):")
        for r in di_rows:
            print(f"  #{r['id']} | {r['title']} | {r['image_path']}")

        rts_rows = conn.execute(
            "SELECT id, title FROM questions WHERE section = 'respond_to_situation' ORDER BY id"
        ).fetchall()
        print(f"\nRespond to a Situation questions ({len(rts_rows)}):")
        for r in rts_rows:
            print(f"  #{r['id']} | {r['title']}")


if __name__ == "__main__":
    main()
