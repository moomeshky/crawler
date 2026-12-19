"""Purge all non-standard 'about-the-exam' rows and inspect PTEKing list pages for RA/RS/ASQ/WFD."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import httpx
from bs4 import BeautifulSoup

from app.crawler.engine import purge_non_standard_questions
from app.database import get_conn, get_stats


def main() -> None:
    res = purge_non_standard_questions()
    print("1. Purge Non-Standard Result:", res)

    with get_conn() as conn:
        ra = conn.execute(
            "SELECT id, source_name, title, substr(prompt_text, 1, 90) FROM questions WHERE section = 'read_aloud' ORDER BY id"
        ).fetchall()
        print(f"2. Remaining Read Aloud rows ({len(ra)}):")
        for r in ra:
            print(f"   #{r['id']} [{r['source_name']}] {r['title']} -> {r[' substr(prompt_text, 1, 90)'] if ' substr(prompt_text, 1, 90)' in r.keys() else r[3]!r}")

    stats = get_stats()
    print("3. Clean DB Stats by_section:", json.dumps(stats["by_section"], ensure_ascii=False))

    # 4. Probe PTEKing RA / RS / ASQ / WFD pages to see how their questions are served
    urls = [
        "https://pteking.com/speaking/read-aloud",
        "https://pteking.com/speaking/repeat-sentence/list",
        "https://pteking.com/speaking/answer-short-question/list",
        "https://pteking.com/listening/write-from-dictation/list",
    ]
    with httpx.Client(headers={"User-Agent": "Mozilla/5.0 Chrome/131.0.0.0"}, timeout=15, follow_redirects=True) as c:
        for u in urls:
            r = c.get(u)
            soup = BeautifulSoup(r.text, "html.parser")
            nd = soup.find("script", id="__NEXT_DATA__")
            print(f"\n=== Probe {u} (status={r.status_code}, len={len(r.text)}) ===")
            if nd:
                d = json.loads(nd.text)
                pp = d.get("props", {}).get("pageProps", {})
                print("  pageProps keys:", list(pp.keys()), "len:", len(json.dumps(pp)))
                print("  sample:", json.dumps(pp, ensure_ascii=False)[:350])


if __name__ == "__main__":
    main()
