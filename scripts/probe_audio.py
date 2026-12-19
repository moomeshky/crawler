"""Find getMediaUrl definition in pteking's public JS chunks."""

import re
import httpx

with httpx.Client(headers={"User-Agent": "Mozilla/5.0 Chrome/131.0.0.0"}, timeout=15, follow_redirects=True) as c:
    r = c.get("https://pteking.com/listening/write-from-dictation/list")
    scripts = re.findall(r'src="(/_next/static/[^"]+\.js)"', r.text)
    for s in scripts:
        js = c.get("https://pteking.com" + s).text
        if "getMediaUrl" in js:
            print(f"=== Found getMediaUrl in {s} ===")
            for m in re.finditer(r"getMediaUrl", js):
                start = max(0, m.start() - 250)
                end = min(len(js), m.end() + 650)
                print(js[start:end])
                print("-" * 60)
