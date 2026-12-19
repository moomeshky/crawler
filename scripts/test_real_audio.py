"""Test fetching real WFD/RS/ASQ pages and downloading real .mpeg (MP3) audio from pteking."""

import json
import re
import httpx
from bs4 import BeautifulSoup

T = "https://gfenrucspsohiuinshaf.supabase.co/storage/v1/object/public/pteking"


def iu_slug(question: str) -> str:
    q = re.sub(r"#\d+\s?", "", question or "").strip()
    words = [re.sub(r"[^a-z0-9]", "", w.lower()) for w in q.split()]
    return "-".join(w for w in words if w)


with httpx.Client(headers={"User-Agent": "Mozilla/5.0 Chrome/131.0.0.0"}, timeout=15, follow_redirects=True) as c:
    for path in (
        "/listening/write-from-dictation/10",
        "/speaking/repeat-sentence/10",
        "/speaking/answer-short-question/10",
        "/speaking/respond-to-a-situation/a-spa-day",
        "/listening/summarize-spoken-text/mindsets",
    ):
        r = c.get("https://pteking.com" + path)
        print(f"=== {path} -> HTTP {r.status_code} ===")
        if r.status_code == 200:
            soup = BeautifulSoup(r.text, "html.parser")
            nd = soup.find("script", id="__NEXT_DATA__")
            d = json.loads(nd.text)["props"]["pageProps"].get("data", {}) if nd else {}
            print("  data:", {k: str(v)[:80] for k, v in d.items()})
            q = str(d.get("question") or "")
            slug = str(d.get("slug") or "")
            if "write-from-dictation" in path:
                aud_url = f"{T}/wfd/pteking-wfd-{iu_slug(q)}.mpeg"
            elif "repeat-sentence" in path:
                aud_url = f"{T}/repeat-sentence/pteking-rs-word-{iu_slug(q)}.mpeg"
            elif "answer-short-question" in path:
                aud_url = f"{T}/asq/pteking-asq-{iu_slug(q)}.mpeg"
            elif "respond-to-a-situation" in path:
                aud_url = f"{T}/respond-to-a-situation/pteking-respond-to-a-situation-{slug}.mpeg"
            else:
                aud_url = f"{T}/summarize-spoken-text/pteking-summarize-spoken-text-{slug}.mpeg"
            ar = c.head(aud_url)
            print(f"  AUDIO {aud_url} -> HTTP {ar.status_code} type={ar.headers.get('content-type')} len={ar.headers.get('content-length')}")
