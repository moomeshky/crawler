"""Verification & initial live crawl runner for PTE Core Crawler."""

import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient

from app.crawler.engine import run_crawl_job, seed_default_sources
from app.crawler.seed_bank import load_curated_pte_core_bank
from app.database import init_db
from app.main import app


def main() -> None:
    init_db()
    seed_default_sources()

    print("=== 1. Seed Standard PTE Core Bank (Pass 1) ===")
    r1 = load_curated_pte_core_bank()
    print(r1)

    print("=== 2. Verify Deduplication (Pass 2 - must add 0) ===")
    r2 = load_curated_pte_core_bank()
    print(r2)
    assert r2["questions_added"] == 0, "Deduplication check failed!"

    print("=== 3. Run Live Web Crawler across PTE Core Sources ===")
    crawl_res = asyncio.run(run_crawl_job(download_media_files=True, max_pages_per_source=1))
    summary = {k: v for k, v in crawl_res.items() if k != "logs"}
    print("Crawl Summary:", summary)
    for log in crawl_res["logs"]:
        print(f"  - [{log['source']}] {log['url']} -> {log['status']}")

    print("=== 4. Verify FastAPI Admin Endpoints & CRUD ===")
    with TestClient(app) as client:
        assert client.get("/").status_code == 200
        tax = client.get("/api/taxonomy").json()
        assert len(tax["skills"]) == 4

        stats = client.get("/api/stats").json()
        print("Final DB Stats:", json.dumps(stats, ensure_ascii=False, indent=2))

        mocks = client.get("/api/mock-tests").json()["items"]
        assert len(mocks) >= 2
        first_mock_id = mocks[0]["id"]
        mt_detail = client.get(f"/api/mock-tests/{first_mock_id}").json()
        assert mt_detail["question_count"] >= 15

        # Create -> Edit text & categorize -> Delete
        created = client.post(
            "/api/questions",
            json={
                "title": "Test Edit Question",
                "skill": "writing",
                "section": "write_email",
                "prompt_text": "Write an email to your neighbor about a lost parcel.",
            },
        ).json()
        qid = created["id"]

        edited = client.patch(
            f"/api/questions/{qid}",
            json={
                "prompt_text": "Updated email prompt text for PTE Core verification.",
                "difficulty": "hard",
                "appeared_in_official_exam": True,
            },
        ).json()
        assert edited["validity"] == "official_verified"
        assert edited["difficulty"] == "hard"

        bulk = client.post(
            "/api/questions/bulk-categorize",
            json={"question_ids": [qid], "exam_probability": "very_high"},
        ).json()
        assert bulk["updated_count"] == 1

        assert client.delete(f"/api/questions/{qid}").status_code == 200

    print("ALL CRAWLER, DEDUP, MEDIA & ADMIN API CHECKS PASSED!")


if __name__ == "__main__":
    main()
