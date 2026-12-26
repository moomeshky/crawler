"""Lightweight Reddit RSS recall fetcher & filter for CELPIP exam topics."""

import argparse
import html
import json
import re
import sys
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

DEFAULT_USER_AGENT = "python:celpip-recall-rss:v1.0 (by /u/celpip_researcher)"

DEFAULT_REDDIT_FEEDS: List[Dict[str, str]] = [
    {
        "name": "r/CELPIP_Guide",
        "url": "https://www.reddit.com/r/CELPIP_Guide/search.rss?q=recall+OR+%22real+questions%22+OR+%22writing+task%22+OR+%22speaking+task%22+OR+%22gave+it+today%22&restrict_sr=1&sort=new",
        "exam_type": "celpip",
        "source_type": "recall",
    },
    {
        "name": "r/canadaexpressentry",
        "url": "https://www.reddit.com/r/canadaexpressentry/search.rss?q=CELPIP+(recall+OR+topics+OR+questions)&restrict_sr=1&sort=new",
        "exam_type": "celpip",
        "source_type": "recall",
    },
]

# Strong positive cues indicating actual exam questions / task prompts / topic recall
STRONG_RECALL_PATTERNS = [
    re.compile(r"\bwriting\s+task\s*[12]\b", re.I),
    re.compile(r"\bspeaking\s+task\s*[1-8]\b", re.I),
    re.compile(r"\b(?:reading|listening)\s+part\s*[1-6]\b", re.I),
    re.compile(r"\btask\s*[1-8]\s*[:\-–]", re.I),
    re.compile(r"\b(?:write|writing)\s+(?:an?\s+)?email\s+(?:to|about)\b", re.I),
    re.compile(r"\bsurvey\s+(?:question|response|about|topic)\b", re.I),
    re.compile(r"\b(?:topic|prompt|question)s?\s+(?:was|were|asked|i\s+got|today|from\s+today)\b", re.I),
    re.compile(r"\b(?:real|actual|recent|today'?s)\s+(?:exam\s+)?(?:questions?|topics?|prompts?)\b", re.I),
    re.compile(r"\b(?:exam\s+)?recall\b", re.I),
    re.compile(r"\b(?:describe\s+(?:a|the)\s+(?:scene|picture|image)|making\s+predictions|comparing\s+and\s+persuading|difficult\s+situation|unusual\s+situation)\b", re.I),
]

MODERATE_RECALL_PATTERNS = [
    re.compile(r"\bgave\s+(?:my\s+|the\s+)?(?:celpip|exam|test)\s+today\b", re.I),
    re.compile(r"\btook\s+(?:my\s+|the\s+)?celpip\b", re.I),
    re.compile(r"\bjust\s+(?:finished|gave|took)\s+(?:my\s+)?celpip\b", re.I),
    re.compile(r"\bhere\s+(?:are|were)\s+(?:my|the)\s+(?:topics?|questions?)\b", re.I),
    re.compile(r"\bcelpip\s+(?:writing|speaking|reading|listening)\b", re.I),
]

# Negative noise patterns: score-only rants, re-eval asks, IELTS comparisons, memes, immigration admin
NOISE_PATTERNS = [
    re.compile(r"\b(?:re[\-\s]?eval(?:uation)?|revaluation|remark(?:ing)?|re[\-\s]?score|should\s+i\s+re[\-\s]?eval)\b", re.I),
    re.compile(r"\b(?:ielts\s+vs\.?\s+celpip|celpip\s+vs\.?\s+ielts|switch(?:ing|ed)?\s+(?:from|to)\s+ielts|ielts\s+or\s+celpip|pte\s+vs\.?\s+celpip)\b", re.I),
    re.compile(r"\b(?:meme|shitpost|humor|funny|lol\s+celpip)\b", re.I),
    re.compile(r"\b(?:got\s+my\s+(?:celpip\s+)?(?:score|result)s?|finally\s+got\s+(?:clb|my\s+score)|scored\s+(?:clb|1[0-2]|[7-9])\s+in)\b", re.I),
    re.compile(r"\b(?:crs\s+score|ita\s+draw|french\s+draw|cec\s+draw|ecopr|portal\s*2|biometrics|medical\s+passed|pgwp|pnp\s+nomination)\b", re.I),
    re.compile(r"\b(?:how\s+long\s+(?:for|does)\s+results?|when\s+do\s+results?\s+come|promo\s+code|referral\s+code|discount\s+code|selling\s+account)\b", re.I),
]

CELPIP_MENTION_RE = re.compile(r"\bcelpip\b", re.I)


def _strip_html(raw_html: str) -> str:
    if not raw_html:
        return ""
    s = html.unescape(raw_html)
    # Remove Reddit RSS footer boilerplate ("submitted by /u/... [link] [comments]")
    s = re.sub(r"<!--\s*SC_OFF\s*-->|<!--\s*SC_ON\s*-->", " ", s, flags=re.I)
    s = re.sub(r"submitted\s+by\s+/u/[^\s<]+.*$", " ", s, flags=re.I | re.S)
    s = re.sub(r"<br\s*/?>", "\n", s, flags=re.I)
    s = re.sub(r"</p\s*>", "\n", s, flags=re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s)
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()


def fetch_rss_xml(url: str, timeout: int = 20, max_retries: int = 3) -> str:
    """Fetch RSS/Atom XML with proper User-Agent and exponential backoff on 429/5xx."""
    last_err: Optional[Exception] = None
    for attempt in range(max_retries):
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": DEFAULT_USER_AGENT,
                "Accept": "application/atom+xml, application/rss+xml, application/xml, text/xml;q=0.9",
                "Accept-Language": "en-US,en;q=0.9",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                final_url = resp.geturl()
                ct = (resp.headers.get("Content-Type") or "").lower()
                body = resp.read().decode("utf-8", errors="replace")
                if "/login" in final_url or "text/html" in ct or body.lstrip().lower().startswith("<!doctype html"):
                    raise RuntimeError(f"Reddit returned HTML/login page instead of RSS XML (final_url={final_url})")
                return body
        except urllib.error.HTTPError as e:
            last_err = e
            if e.code in (429, 500, 502, 503, 504) and attempt + 1 < max_retries:
                retry_after = e.headers.get("Retry-After") if e.headers else None
                wait = float(retry_after) if (retry_after and retry_after.isdigit()) else (3.0 * (2 ** attempt))
                time.sleep(min(wait, 20.0))
                continue
            raise RuntimeError(f"HTTP {e.code} ({e.reason}) fetching Reddit RSS") from e
        except Exception as e:
            last_err = e
            if attempt + 1 < max_retries and "HTML/login" not in str(e):
                time.sleep(2.5 * (attempt + 1))
                continue
            raise
    if last_err:
        raise last_err
    return ""


def parse_rss_entries(xml_text: str) -> List[Dict[str, str]]:
    """Parse Atom (<entry>) or RSS (<item>) XML into normalized post dicts."""
    if not xml_text or not xml_text.strip():
        return []
    root = ET.fromstring(xml_text)
    entries: List[Dict[str, str]] = []

    atom_ns = "{http://www.w3.org/2005/Atom}"
    atom_entries = root.findall(f".//{atom_ns}entry")
    if atom_entries:
        for el in atom_entries:
            title = _strip_html(el.findtext(f"{atom_ns}title") or "")
            content = _strip_html(
                el.findtext(f"{atom_ns}content")
                or el.findtext(f"{atom_ns}summary")
                or ""
            )
            link_el = el.find(f"{atom_ns}link")
            link = (link_el.attrib.get("href") or "") if link_el is not None else ""
            updated = (
                el.findtext(f"{atom_ns}updated")
                or el.findtext(f"{atom_ns}published")
                or ""
            ).strip()
            post_id = (el.findtext(f"{atom_ns}id") or link or title).strip()
            entries.append(
                {
                    "id": post_id,
                    "title": title,
                    "body": content,
                    "url": link.strip(),
                    "published": updated,
                }
            )
        return entries

    # Fallback: RSS 2.0 <item>
    for el in root.findall(".//item"):
        title = _strip_html(el.findtext("title") or "")
        body = _strip_html(el.findtext("description") or "")
        link = (el.findtext("link") or "").strip()
        pub = (el.findtext("pubDate") or "").strip()
        guid = (el.findtext("guid") or link or title).strip()
        entries.append(
            {
                "id": guid,
                "title": title,
                "body": body,
                "url": link,
                "published": pub,
            }
        )
    return entries


def is_genuine_celpip_recall(
    title: str,
    body: str,
    feed_name: str = "",
) -> Tuple[bool, str]:
    """Filter out score-only rants, re-eval asks, IELTS comparisons, and memes."""
    combined = f"{title}\n{body}".strip()
    if len(combined) < 40:
        return False, "too_short"

    # Non-CELPIP subreddits must explicitly mention CELPIP
    if "celpip" not in feed_name.lower() and not CELPIP_MENTION_RE.search(combined):
        return False, "no_celpip_mention"

    strong_hits = sum(1 for p in STRONG_RECALL_PATTERNS if p.search(combined))
    moderate_hits = sum(1 for p in MODERATE_RECALL_PATTERNS if p.search(combined))
    noise_hits = [p.pattern for p in NOISE_PATTERNS if p.search(combined)]

    # Reject clear noise unless the post ALSO contains >= 2 strong question/task recall signals
    if noise_hits and strong_hits < 2:
        return False, "noise_filtered"

    # Must have at least 1 strong recall cue, OR 2 moderate cues with enough body detail
    if strong_hits >= 1:
        return True, f"strong_recall({strong_hits})"
    if moderate_hits >= 2 and len(body) >= 120:
        return True, f"moderate_recall({moderate_hits})"

    return False, "not_exam_recall"


def fetch_reddit_feed(
    feed: Dict[str, str],
    timeout: int = 20,
) -> Dict[str, Any]:
    """Fetch, parse, and filter a single Reddit RSS feed."""
    name = feed.get("name") or "reddit"
    url = feed["url"]
    exam_type = feed.get("exam_type") or "celpip"
    source_type = feed.get("source_type") or "recall"

    xml_text = fetch_rss_xml(url, timeout=timeout)
    entries = parse_rss_entries(xml_text)

    kept: List[Dict[str, Any]] = []
    filtered_reasons: Dict[str, int] = {}

    for entry in entries:
        ok, reason = is_genuine_celpip_recall(entry["title"], entry["body"], feed_name=name)
        if not ok:
            filtered_reasons[reason] = filtered_reasons.get(reason, 0) + 1
            continue
        text_blob = f"{entry['title']}\n\n{entry['body']}".strip() if entry["body"] else entry["title"]
        kept.append(
            {
                "source": f"reddit:{name}",
                "source_url": entry["url"],
                "source_type": source_type,
                "exam_type": exam_type,
                "status": "quarantined",
                "title": entry["title"],
                "text": text_blob,
                "published": entry["published"],
                "match_reason": reason,
            }
        )

    return {
        "name": name,
        "url": url,
        "exam_type": exam_type,
        "source_type": source_type,
        "fetched": len(entries),
        "filtered_out": len(entries) - len(kept),
        "filtered_reasons": filtered_reasons,
        "items": kept,
    }


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description="Standalone Reddit RSS CELPIP recall fetcher")
    ap.add_argument("--dry-run", action="store_true", help="Fetch and filter feeds without writing files")
    ap.add_argument("--timeout", type=int, default=20, help="HTTP timeout in seconds")
    args = ap.parse_args()

    for feed in DEFAULT_REDDIT_FEEDS:
        try:
            res = fetch_reddit_feed(feed, timeout=args.timeout)
            print(
                f"[reddit] {res['name']}: fetched={res['fetched']} "
                f"filtered_out={res['filtered_out']} kept={len(res['items'])} "
                f"reasons={res['filtered_reasons']}"
            )
            for i, it in enumerate(res["items"][:5], 1):
                print(f"  [{i}] ({it['match_reason']}) {it['title'][:100]} | {it['source_url']}")
        except Exception as e:
            print(f"[reddit] {feed['name']} ERROR: {e}")
        time.sleep(1.5)


if __name__ == "__main__":
    main()
