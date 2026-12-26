"""Telegram + Reddit RSS Exam Recall Ingestor -> data/telegram_predictions.json (quarantined)."""

import argparse
import hashlib
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

try:
    from bs4 import BeautifulSoup
except ImportError:
    BeautifulSoup = None  # type: ignore

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

from reddit_rss_ingestor import DEFAULT_REDDIT_FEEDS, fetch_reddit_feed

SOURCES_FILE = ROOT / "data" / "telegram_sources.json"
SEEN_FILE = ROOT / "data" / "telegram_seen_hashes.json"
OUT_FILE = ROOT / "data" / "telegram_predictions.json"

INVALID_CHANNEL_SLUGS = {"joinchat", "addstickers", "share", "proxy", "socks", "iv", "s"}

EXAM_RULES = {
    "celpip": {
        "label": "CELPIP",
        "codes": '"celpip_w1"|"celpip_w2"|"celpip_s1".."celpip_s8"|"celpip_r1".."celpip_r4"|"celpip_l1".."celpip_l6"',
    },
    "pte_core": {
        "label": "PTE Core",
        "codes": '"write_email"|"summarize_written_text"|"read_aloud"|"repeat_sentence"|"describe_image"|"retell_lecture"|"respond_situation"|"answer_short_question"',
    },
}

# Lightweight pre-filter for obvious Telegram chatter/promo noise before burning Gemini quota
TG_PROMO_NOISE_RE = re.compile(
    r"(?:join\s+our\s+(?:vip|paid|channel)|dm\s+for\s+(?:paid|classes|tutoring)|whatsapp\s*\+?\d|"
    r"contact\s+admin\s+for\s+fees|100%\s+guaranteed\s+score|sell(?:ing)?\s+proxy|good\s+morning\s+everyone|"
    r"happy\s+(?:new\s+year|diwali|eid|christmas)|\bword\s+of\s+the\s+day\b)",
    re.I,
)


def _configure_stdio() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")


def load_env() -> Dict[str, str]:
    env = dict(os.environ)
    for p in [ROOT / ".env", Path(r"D:\AntiGravProj\lang-test-app\.env.local")]:
        try:
            if not p.exists():
                continue
            lines = p.read_text(encoding="utf-8-sig", errors="ignore").splitlines()
        except OSError:
            continue
        for line in lines:
            m = re.match(r"^([^#=]+)=(.*)$", line.strip())
            if m and m.group(1).strip() not in env:
                env[m.group(1).strip()] = m.group(2).strip().strip("\"'")
    return env


def msg_hash(exam_type: str, text: str) -> str:
    norm = re.sub(r"\s+", " ", f"{exam_type}:{text.lower()}").strip()
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()[:16]


def draft_dedup_key(item: Dict[str, Any]) -> Tuple[str, str]:
    """Return (prompt_hash, title_task_hash) for output queue deduplication."""
    ex = str(item.get("exam_type") or "celpip").strip().lower()
    tk = str(item.get("task_code") or "").strip().lower()
    prompt = re.sub(r"\s+", " ", str(item.get("prompt") or item.get("prompt_text") or "").lower()).strip()
    title = re.sub(r"\s+", " ", str(item.get("title") or "").lower()).strip()
    p_hash = hashlib.sha256(f"{ex}:{prompt}".encode("utf-8")).hexdigest()[:20]
    t_hash = hashlib.sha256(f"{ex}:{tk}:{title}".encode("utf-8")).hexdigest()[:20] if title else p_hash
    return p_hash, t_hash


def normalize_entry(item: Any, default_exam: str = "celpip") -> Tuple[str, str]:
    if isinstance(item, str):
        return item.strip(), default_exam
    if isinstance(item, dict):
        name = str(item.get("name") or item.get("path") or "").strip()
        exam = str(item.get("exam_type") or default_exam).strip().lower()
        return name, exam
    return "", default_exam


def clean_channel_username(raw: str) -> str:
    u = (raw or "").strip()
    u = re.sub(r"^https?://(www\.)?(t\.me|telegram\.me)/(s/)?", "", u, flags=re.I)
    u = u.split("?")[0].split("#")[0].strip("/").split("/")[0].lstrip("@").strip()
    if not u or u.lower() in INVALID_CHANNEL_SLUGS:
        return ""
    if not re.match(r"^[A-Za-z0-9_]{3,64}$", u):
        return ""
    return u


def _http_get_with_retry(url: str, timeout: int = 20, max_retries: int = 3) -> str:
    last_err: Optional[Exception] = None
    for attempt in range(max_retries):
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
                "Accept-Language": "en-US,en;q=0.9",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as e:
            last_err = e
            if e.code in (429, 500, 502, 503, 504) and attempt + 1 < max_retries:
                wait = 3.0 * (2 ** attempt)
                time.sleep(min(wait, 20.0))
                continue
            raise
        except Exception as e:
            last_err = e
            if attempt + 1 < max_retries:
                time.sleep(2.0 * (attempt + 1))
                continue
            raise
    if last_err:
        raise last_err
    return ""


def _parse_telegram_page(raw_html: str, channel_slug: str) -> Tuple[List[int], List[Dict[str, str]], int]:
    """Parse message IDs and cleaned message texts from a t.me/s/<channel> page."""
    ids = [int(x) for x in re.findall(r'data-post="[^/"]+/(\d+)"', raw_html)]
    page_msgs: List[Dict[str, str]] = []
    filtered_out = 0

    if BeautifulSoup is not None:
        soup = BeautifulSoup(raw_html, "html.parser")
        for wrap in soup.select(".tgme_widget_message"):
            post_ref = wrap.get("data-post") or ""
            text_el = wrap.select_one(".tgme_widget_message_text")
            if not text_el:
                continue
            for br in text_el.find_all("br"):
                br.replace_with("\n")
            txt = re.sub(r"[ \t]+", " ", text_el.get_text(" "))
            txt = re.sub(r"\n{3,}", "\n\n", txt).strip()
            if len(txt) <= 30 or TG_PROMO_NOISE_RE.search(txt):
                filtered_out += 1
                continue
            src_url = f"https://t.me/{post_ref}" if post_ref else f"https://t.me/s/{channel_slug}"
            page_msgs.append(
                {
                    "source": f"t.me/{channel_slug}",
                    "source_url": src_url,
                    "source_type": "recall",
                    "text": txt,
                }
            )
    else:
        blocks = re.findall(r'class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>', raw_html, re.S)
        for b in blocks:
            txt = html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"<br\s*/?>", "\n", b)))
            txt = re.sub(r"\s+", " ", txt).strip()
            if len(txt) <= 30 or TG_PROMO_NOISE_RE.search(txt):
                filtered_out += 1
                continue
            page_msgs.append(
                {
                    "source": f"t.me/{channel_slug}",
                    "source_url": f"https://t.me/s/{channel_slug}",
                    "source_type": "recall",
                    "text": txt,
                }
            )

    return ids, page_msgs, filtered_out


def fetch_public_channel(username: str, pages: int = 10) -> Dict[str, Any]:
    u = clean_channel_username(username)
    if not u:
        return {"channel": username, "fetched": 0, "filtered_out": 0, "items": [], "error": "invalid_channel_slug"}

    before: Optional[int] = None
    all_msgs: List[Dict[str, str]] = []
    total_filtered = 0

    for p in range(max(1, pages)):
        url = f"https://t.me/s/{u}" + (f"?before={before}" if before else "")
        raw = _http_get_with_retry(url, timeout=20, max_retries=3)
        ids, page_msgs, filtered_out = _parse_telegram_page(raw, u)
        all_msgs.extend(page_msgs)
        total_filtered += filtered_out
        print(f"  page {p+1}/{pages}: kept={len(page_msgs)} filtered={filtered_out} (oldest_id={min(ids) if ids else None})")
        if not ids:
            break
        nxt = min(ids)
        if before is not None and nxt >= before:
            break
        before = nxt
        if p + 1 < pages:
            time.sleep(1.0)

    return {
        "channel": u,
        "fetched": len(all_msgs) + total_filtered,
        "filtered_out": total_filtered,
        "items": all_msgs,
        "error": None,
    }


def load_json_export(path_str: str, limit: int = 500) -> Dict[str, Any]:
    p = Path(path_str)
    if not p.exists():
        print(f"SKIP missing JSON: {p}")
        return {"fetched": 0, "filtered_out": 0, "items": []}
    data = json.loads(p.read_text(encoding="utf-8-sig"))
    msgs: List[Dict[str, str]] = []
    filtered = 0
    for m in data.get("messages", []):
        t = m.get("text", "")
        if isinstance(t, list):
            t = "".join(x if isinstance(x, str) else x.get("text", "") for x in t)
        t = re.sub(r"\s+", " ", str(t)).strip()
        if len(t) <= 30 or TG_PROMO_NOISE_RE.search(t):
            filtered += 1
            continue
        msgs.append({"source": p.name, "source_url": "", "source_type": "recall", "text": t})
    sliced = msgs[-limit:]
    return {"fetched": len(msgs) + filtered, "filtered_out": filtered, "items": sliced}


def _strip_json_fences(raw_text: str) -> str:
    s = (raw_text or "").strip()
    if s.startswith("```"):
        s = re.sub(r"^```(?:json)?\s*", "", s, flags=re.I)
        s = re.sub(r"\s*```$", "", s)
    return s.strip()


def call_gemini(api_key: str, exam_type: str, items: List[Dict[str, Any]], model: str = "gemini-2.5-flash") -> List[Dict[str, Any]]:
    rule = EXAM_RULES.get(exam_type, EXAM_RULES["celpip"])
    prompt = (
        f"You are an official-style {rule['label']} exam content designer. Below are community exam-recall messages (Telegram/Reddit).\n"
        "1) Ignore greetings, ads, score-only rants, re-eval asks, IELTS comparisons, memes, and general chatter.\n"
        "2) Keep ONLY genuine exam-day topic/question reports.\n"
        f"3) For each unique report, write a COMPLETELY ORIGINAL {rule['label']}-style prediction question "
        "(do NOT copy verbatim).\n"
        "Return ONLY a JSON array of objects with keys:\n"
        f'exam_type ("{exam_type}"), '
        'skill ("writing"|"speaking"|"reading"|"listening"), '
        f'task_code ({rule["codes"]}), '
        'title (concise English topic title), '
        'prompt (full original prompt), '
        'source_summary (1 line), '
        'source (verbatim source label from input), '
        'source_type ("recall"), '
        'is_prediction (true), '
        'status ("quarantined").\n\nMessages:\n' +
        "\n---\n".join(f"[{i+1}] ({it['source']}) {it['text'][:1800]}" for i, it in enumerate(items))
    )
    body = json.dumps({
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.2, "responseMimeType": "application/json"},
    }).encode("utf-8")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"

    last_err: Optional[Exception] = None
    for attempt in range(4):
        req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=75) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
            raw_out = data["candidates"][0]["content"]["parts"][0]["text"]
            parsed = json.loads(_strip_json_fences(raw_out))
            if not isinstance(parsed, list):
                return []
            # Strictly enforce safety & metadata invariants
            cleaned: List[Dict[str, Any]] = []
            now_iso = datetime.now(timezone.utc).isoformat()
            for obj in parsed:
                if not isinstance(obj, dict):
                    continue
                if not str(obj.get("prompt") or "").strip():
                    continue
                obj["exam_type"] = exam_type
                obj["source_type"] = "recall"
                obj["is_prediction"] = True
                obj["status"] = "quarantined"  # NEVER auto-publish
                obj.setdefault("ingested_at", now_iso)
                cleaned.append(obj)
            return cleaned
        except urllib.error.HTTPError as e:
            last_err = e
            err_body = ""
            try:
                err_body = e.read().decode("utf-8", errors="replace")[:300]
            except Exception:
                pass
            if e.code in (429, 500, 502, 503, 504) and attempt < 3:
                wait = 5.0 * (2 ** attempt)
                print(f"    Gemini HTTP {e.code}, retrying in {wait:.0f}s...")
                time.sleep(wait)
                continue
            raise RuntimeError(f"Gemini HTTP {e.code}: {err_body}") from e
        except Exception as e:
            last_err = e
            if attempt < 3:
                wait = 4.0 * (attempt + 1)
                print(f"    Gemini error ({e}), retrying in {wait:.0f}s...")
                time.sleep(wait)
                continue
            raise
    if last_err:
        raise last_err
    return []


def _atomic_write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def main() -> None:
    _configure_stdio()
    ap = argparse.ArgumentParser(description="Ingest Telegram + Reddit RSS exam recall into quarantined queue")
    ap.add_argument("--pages", type=int, default=10, help="Pages per public Telegram channel (~20 msgs/page)")
    ap.add_argument("--batch-size", type=int, default=20, help="Non-overlapping messages per Gemini batch")
    ap.add_argument("--model", default="", help="Gemini model override (default: env GEMINI_MODEL or gemini-2.5-flash)")
    ap.add_argument("--skip-telegram", action="store_true", help="Skip Telegram channels")
    ap.add_argument("--skip-reddit", action="store_true", help="Skip Reddit RSS feeds")
    ap.add_argument("--dry-run", action="store_true", help="Fetch, filter, and dedup without calling Gemini or writing files")
    args = ap.parse_args()

    env = load_env()
    key = (env.get("GEMINI_API_KEY") or "").strip()
    model = (args.model or env.get("GEMINI_MODEL") or "gemini-2.5-flash").strip()
    if not args.dry_run and not key:
        raise SystemExit("Missing GEMINI_API_KEY in .env or lang-test-app/.env.local")

    cfg = json.loads(SOURCES_FILE.read_text(encoding="utf-8-sig")) if SOURCES_FILE.exists() else {}
    seen: Set[str] = set(json.loads(SEEN_FILE.read_text(encoding="utf-8-sig"))) if SEEN_FILE.exists() else set()
    existing: List[Dict[str, Any]] = json.loads(OUT_FILE.read_text(encoding="utf-8-sig")) if OUT_FILE.exists() else []

    existing_prompt_hashes: Set[str] = set()
    existing_title_hashes: Set[str] = set()
    for ex_item in existing:
        if isinstance(ex_item, dict):
            ph, th = draft_dedup_key(ex_item)
            existing_prompt_hashes.add(ph)
            existing_title_hashes.add(th)

    by_exam: Dict[str, List[Dict[str, Any]]] = {}
    source_stats: List[Dict[str, Any]] = []

    # 1. Telegram public channels
    if not args.skip_telegram:
        for ch_item in cfg.get("channels", []):
            name, exam_type = normalize_entry(ch_item)
            if not name:
                continue
            slug = clean_channel_username(name)
            if not slug:
                print(f"SKIP invalid Telegram channel entry: {name}")
                source_stats.append({
                    "source": f"t.me/{name}", "kind": "telegram", "exam_type": exam_type,
                    "fetched": 0, "filtered_out": 0, "deduplicated": 0, "valid_new": 0, "error": "invalid_channel_slug",
                })
                continue
            try:
                print(f"Fetching Telegram channel t.me/s/{slug} ({exam_type}), pages={args.pages}...")
                res = fetch_public_channel(slug, args.pages)
                items = res["items"]
                deduped = 0
                valid_new: List[Dict[str, Any]] = []
                local_seen: Set[str] = set()
                for it in items:
                    h = msg_hash(exam_type, it["text"])
                    if h in seen or h in local_seen:
                        deduped += 1
                        continue
                    local_seen.add(h)
                    it["hash"] = h
                    it["exam_type"] = exam_type
                    valid_new.append(it)
                by_exam.setdefault(exam_type, []).extend(valid_new)
                source_stats.append({
                    "source": f"t.me/{slug}", "kind": "telegram", "exam_type": exam_type,
                    "fetched": res["fetched"], "filtered_out": res["filtered_out"],
                    "deduplicated": deduped, "valid_new": len(valid_new), "error": res.get("error"),
                })
            except Exception as e:
                print(f"Channel {slug} error: {e}")
                source_stats.append({
                    "source": f"t.me/{slug}", "kind": "telegram", "exam_type": exam_type,
                    "fetched": 0, "filtered_out": 0, "deduplicated": 0, "valid_new": 0, "error": str(e),
                })

        for jp_item in cfg.get("json_exports", []):
            jp, exam_type = normalize_entry(jp_item)
            if not jp:
                continue
            res = load_json_export(jp)
            deduped = 0
            valid_new = []
            local_seen = set()
            for it in res["items"]:
                h = msg_hash(exam_type, it["text"])
                if h in seen or h in local_seen:
                    deduped += 1
                    continue
                local_seen.add(h)
                it["hash"] = h
                it["exam_type"] = exam_type
                valid_new.append(it)
            by_exam.setdefault(exam_type, []).extend(valid_new)
            source_stats.append({
                "source": f"json:{jp}", "kind": "json_export", "exam_type": exam_type,
                "fetched": res["fetched"], "filtered_out": res["filtered_out"],
                "deduplicated": deduped, "valid_new": len(valid_new), "error": None,
            })

    # 2. Reddit RSS recall feeds
    if not args.skip_reddit:
        reddit_feeds = cfg.get("reddit_rss") or DEFAULT_REDDIT_FEEDS
        for idx, feed in enumerate(reddit_feeds):
            feed_name = feed.get("name") or f"reddit_{idx+1}"
            exam_type = str(feed.get("exam_type") or "celpip").strip().lower()
            try:
                print(f"Fetching Reddit RSS {feed_name} ({exam_type})...")
                res = fetch_reddit_feed(feed, timeout=20)
                deduped = 0
                valid_new = []
                local_seen = set()
                for it in res["items"]:
                    h = msg_hash(exam_type, it["text"])
                    if h in seen or h in local_seen:
                        deduped += 1
                        continue
                    local_seen.add(h)
                    it["hash"] = h
                    it["exam_type"] = exam_type
                    it["source_type"] = "recall"
                    valid_new.append(it)
                by_exam.setdefault(exam_type, []).extend(valid_new)
                source_stats.append({
                    "source": f"reddit:{feed_name}", "kind": "reddit_rss", "exam_type": exam_type,
                    "fetched": res["fetched"], "filtered_out": res["filtered_out"],
                    "deduplicated": deduped, "valid_new": len(valid_new),
                    "filtered_reasons": res.get("filtered_reasons", {}), "error": None,
                })
                print(f"  {feed_name}: fetched={res['fetched']} filtered={res['filtered_out']} deduped={deduped} new={len(valid_new)}")
            except Exception as e:
                print(f"Reddit RSS {feed_name} error: {e}")
                source_stats.append({
                    "source": f"reddit:{feed_name}", "kind": "reddit_rss", "exam_type": exam_type,
                    "fetched": 0, "filtered_out": 0, "deduplicated": 0, "valid_new": 0, "error": str(e),
                })
            if idx + 1 < len(reddit_feeds):
                time.sleep(1.5)

    # Cross-source dedup within this run per exam_type
    final_by_exam: Dict[str, List[Dict[str, Any]]] = {}
    cross_source_deduped = 0
    for exam_type, items in by_exam.items():
        run_seen: Set[str] = set()
        uniq: List[Dict[str, Any]] = []
        for it in items:
            h = it["hash"]
            if h in run_seen:
                cross_source_deduped += 1
                continue
            run_seen.add(h)
            uniq.append(it)
        final_by_exam[exam_type] = uniq

    print("\n=== INGESTOR SUMMARY BY SOURCE ===")
    tot_fetched = tot_filtered = tot_deduped = tot_valid = 0
    for st in source_stats:
        tot_fetched += st["fetched"]
        tot_filtered += st["filtered_out"]
        tot_deduped += st["deduplicated"]
        tot_valid += st["valid_new"]
        err_str = f" | ERROR={st['error']}" if st.get("error") else ""
        print(
            f"  [{st['exam_type']}] {st['source']:28s} | fetched={st['fetched']:4d} "
            f"| filtered={st['filtered_out']:4d} | deduped={st['deduplicated']:4d} "
            f"| valid_new={st['valid_new']:4d}{err_str}"
        )
    print(
        f"  TOTAL: fetched={tot_fetched} | filtered_out={tot_filtered} "
        f"| deduplicated={tot_deduped + cross_source_deduped} | valid_new={sum(len(v) for v in final_by_exam.values())}"
    )

    if args.dry_run:
        for exam_type, items in final_by_exam.items():
            print(f"\n[DRY-RUN] Preview of new {exam_type} recall items (up to 5 of {len(items)}):")
            for i, it in enumerate(items[:5], 1):
                preview = it["text"].replace("\n", " ")[:120]
                print(f"  [{i}] ({it['source']}) hash={it['hash'][:8]} | {preview}...")
        print("\nDRY-RUN complete. No Gemini calls made and no files modified.")
        return

    batch_size = max(1, min(int(args.batch_size or 20), 30))
    created_total: List[Dict[str, Any]] = []
    draft_dups_skipped = 0

    for exam_type, new_msgs in final_by_exam.items():
        if not new_msgs:
            continue
        print(f"\n[{exam_type}] Processing {len(new_msgs)} new unseen items in batches of {batch_size} (model={model})...")
        batches = [new_msgs[i:i + batch_size] for i in range(0, len(new_msgs), batch_size)]
        for bi, batch in enumerate(batches):
            print(f"  Gemini batch {bi+1}/{len(batches)} ({len(batch)} items)...")
            try:
                drafts = call_gemini(key, exam_type, batch, model=model)
                # Mark batch messages as seen ONLY after Gemini succeeds
                for it in batch:
                    seen.add(it["hash"])
                for d in drafts:
                    ph, th = draft_dedup_key(d)
                    if ph in existing_prompt_hashes or th in existing_title_hashes:
                        draft_dups_skipped += 1
                        continue
                    existing_prompt_hashes.add(ph)
                    existing_title_hashes.add(th)
                    created_total.append(d)
            except Exception as e:
                print(f"  batch error (messages kept unseen for retry): {e}")
            if bi + 1 < len(batches):
                time.sleep(4.0)

    _atomic_write_json(SEEN_FILE, sorted(seen))
    if not created_total:
        print(f"Nothing new to add (draft_dups_skipped={draft_dups_skipped}). Seen hashes updated.")
        return

    existing.extend(created_total)
    _atomic_write_json(OUT_FILE, existing)
    print(
        f"Added {len(created_total)} quarantined drafts -> {OUT_FILE} "
        f"(total={len(existing)}, draft_dups_skipped={draft_dups_skipped})"
    )


if __name__ == "__main__":
    main()
