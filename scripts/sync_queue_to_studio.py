"""Sync quarantined recall drafts from data/telegram_predictions.json -> /api/admin/studio-generate."""

import argparse
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Set, Tuple

ROOT = Path(__file__).resolve().parent.parent
QUEUE_FILE = ROOT / "data" / "telegram_predictions.json"
STATE_FILE = ROOT / "data" / "studio_sync_state.json"

PTE_TASK_CODES = {
    "write_email",
    "summarize_written_text",
    "read_aloud",
    "repeat_sentence",
    "describe_image",
    "retell_lecture",
    "respond_situation",
    "respond_to_situation",
    "answer_short_question",
}


def _configure_stdio() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")


def load_env() -> Dict[str, str]:
    env = dict(os.environ)
    for p in (ROOT / ".env", Path(r"D:\AntiGravProj\lang-test-app\.env.local")):
        try:
            if not p.exists():
                continue
            lines = p.read_text(encoding="utf-8-sig", errors="ignore").splitlines()
        except OSError:
            continue
        for line in lines:
            s = line.strip()
            if not s or s.startswith("#") or "=" not in s:
                continue
            k, v = s.split("=", 1)
            env.setdefault(k.strip(), v.strip().strip('"').strip("'"))
    return env


def extract_text(item: Any) -> str:
    if isinstance(item, str):
        return item.strip()
    if not isinstance(item, dict):
        return ""
    c = item.get("content") if isinstance(item.get("content"), dict) else {}
    parts = []
    for k in ("title", "task_code", "task_type", "prompt_text", "prompt", "raw_text", "text", "passage_text", "summary"):
        val = item.get(k) or c.get(k)
        if isinstance(val, str) and val.strip():
            parts.append(val.strip())
    # De-duplicate identical lines while keeping order
    seen = set()
    out = []
    for part in parts:
        key = part.lower()
        if key not in seen:
            seen.add(key)
            out.append(part)
    return "\n".join(out).strip()


def extract_task(item: Any) -> str:
    if not isinstance(item, dict):
        return ""
    return str(item.get("task_code") or item.get("task_type") or "").strip().lower()


def extract_exam(item: Any) -> str:
    if not isinstance(item, dict):
        return "auto"
    raw = str(item.get("exam_type") or item.get("exam") or "").lower()
    if "celpip" in raw:
        return "celpip"
    if "pte" in raw:
        return "pte"
    if "tcf" in raw:
        return "tcf"
    if "tef" in raw:
        return "tef"
    tk = extract_task(item)
    if tk.startswith("celpip"):
        return "celpip"
    if tk in PTE_TASK_CODES or tk.startswith("pte"):
        return "pte"
    return "auto"


def item_hash(text: str) -> str:
    """Backwards-compatible hash matching existing data/studio_sync_state.json."""
    return hashlib.sha256(text.lower().strip().encode("utf-8")).hexdigest()[:24]


def norm_text_hash(text: str) -> str:
    """Whitespace-normalized hash to catch near-identical duplicates inside the queue."""
    norm = re.sub(r"\s+", " ", text.lower()).strip()
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()[:24]


def load_state() -> Dict[str, Any]:
    if STATE_FILE.exists():
        try:
            data = json.loads(STATE_FILE.read_text(encoding="utf-8-sig"))
            if isinstance(data, dict) and isinstance(data.get("sent_hashes"), list):
                return data
        except Exception:
            pass
    return {"sent_hashes": [], "sent_count": 0, "error_count": 0}


def save_state(state: Dict[str, Any]) -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE_FILE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, STATE_FILE)


def post_studio(base_url: str, token: str, payload: Dict[str, Any], timeout: int = 120) -> Dict[str, Any]:
    url = base_url.rstrip("/") + "/api/admin/studio-generate"
    # Safety invariant: always route synced items to quarantined
    safe_payload = dict(payload)
    safe_payload["status"] = "quarantined"
    body = json.dumps(safe_payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {token}",
        },
        method="POST",
    )
    last_err: Exception | None = None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8", errors="replace"))
        except urllib.error.HTTPError as e:
            last_err = e
            err_body = ""
            try:
                err_body = e.read().decode("utf-8", errors="replace")[:300]
            except Exception:
                pass
            if e.code in (429, 500, 502, 503, 504) and attempt < 2:
                retry_after = e.headers.get("Retry-After") if e.headers else None
                wait = float(retry_after) if (retry_after and retry_after.isdigit()) else (6.0 * (attempt + 1))
                print(f"    HTTP {e.code}, retrying in {wait:.0f}s...")
                time.sleep(min(wait, 30.0))
                continue
            raise RuntimeError(f"HTTP {e.code}: {err_body}") from e
        except Exception as e:
            last_err = e
            if attempt < 2:
                time.sleep(5 * (attempt + 1))
                continue
            raise
    if last_err:
        raise last_err
    return {}


def main() -> None:
    _configure_stdio()
    ap = argparse.ArgumentParser(description="Sync quarantined queue items to /admin/studio")
    ap.add_argument("--limit", type=int, default=5, help="Max new items to send per run")
    ap.add_argument("--delay", type=float, default=3.0, help="Seconds between items")
    ap.add_argument("--url", default="https://lang-test-online.vercel.app", help="Base URL of site")
    ap.add_argument("--token", default="", help="Admin Supabase access token (Bearer)")
    ap.add_argument("--dry-run", action="store_true", help="Preview pending items without calling API")
    args = ap.parse_args()

    if not QUEUE_FILE.exists():
        raise SystemExit(f"Queue file not found: {QUEUE_FILE}")

    raw_data = json.loads(QUEUE_FILE.read_text(encoding="utf-8-sig"))
    items = raw_data if isinstance(raw_data, list) else raw_data.get("items") or raw_data.get("drafts") or []
    print(f"Loaded {len(items)} items from {QUEUE_FILE.name}")

    state = load_state()
    sent: Set[str] = set(state["sent_hashes"])

    seen_in_queue_raw: Set[str] = set()
    seen_in_queue_norm: Set[str] = set()
    too_short = 0
    already_synced = 0
    in_queue_dups = 0
    pending: List[Tuple[str, str, str, str, str]] = []
    by_exam: Dict[str, int] = {}
    by_source_type: Dict[str, int] = {}

    for it in items:
        txt = extract_text(it)
        if len(txt) < 15:
            too_short += 1
            continue
        h = item_hash(txt)
        nh = norm_text_hash(txt)
        if h in sent:
            already_synced += 1
            seen_in_queue_raw.add(h)
            seen_in_queue_norm.add(nh)
            continue
        if h in seen_in_queue_raw or nh in seen_in_queue_norm:
            in_queue_dups += 1
            continue
        seen_in_queue_raw.add(h)
        seen_in_queue_norm.add(nh)

        ex = extract_exam(it)
        tk = extract_task(it)
        src_type = str(it.get("source_type") or "recall") if isinstance(it, dict) else "recall"
        by_exam[ex] = by_exam.get(ex, 0) + 1
        by_source_type[src_type] = by_source_type.get(src_type, 0) + 1
        pending.append((h, txt, ex, tk, src_type))

    print(
        f"Already synced: {already_synced} (state hashes: {len(sent)}) | "
        f"In-queue dups skipped: {in_queue_dups} | Too short: {too_short} | "
        f"Pending unique: {len(pending)}"
    )
    print(f"Pending by exam: {by_exam} | By source_type: {by_source_type}")
    batch = pending[: max(0, args.limit)]

    if args.dry_run:
        for i, (h, txt, ex, tk, stype) in enumerate(batch, 1):
            preview = txt.replace("\n", " ")[:110]
            print(f"  [{i}] hash={h[:8]} exam={ex} task={tk or 'auto'} source_type={stype} status=quarantined | {preview}...")
        print("DRY-RUN complete. No API calls made.")
        return

    env = load_env()
    token = (args.token or env.get("ADMIN_BEARER_TOKEN") or "").strip()
    if not token:
        raise SystemExit(
            "Missing admin Bearer token. Pass --token <JWT> or set ADMIN_BEARER_TOKEN in .env."
        )

    ok = 0
    for i, (h, txt, ex, tk, stype) in enumerate(batch, 1):
        print(f"[{i}/{len(batch)}] Sending hash={h[:8]} exam={ex} task={tk or 'auto'} status=quarantined...")
        payload: Dict[str, Any] = {
            "text": txt,
            "examOverride": ex,
            "status": "quarantined",
            "sourceType": stype,
        }
        if tk:
            payload["taskOverride"] = tk
        try:
            res = post_studio(args.url, token, payload)
            rows = res.get("rows") or []
            warns = res.get("warnings") or []
            print(f"    OK -> created {len(rows)} row(s)" + (f" | warnings: {len(warns)}" if warns else ""))
            for w in warns[:2]:
                print(f"      warn: {w}")
            sent.add(h)
            state["sent_hashes"] = sorted(sent)
            state["sent_count"] = state.get("sent_count", 0) + len(rows)
            save_state(state)
            ok += 1
        except Exception as e:
            state["error_count"] = state.get("error_count", 0) + 1
            save_state(state)
            print(f"    FAIL -> {e}")
        if i < len(batch):
            time.sleep(args.delay)

    print(f"DONE: {ok}/{len(batch)} items synced (all quarantined). Total unique sent hashes: {len(sent)}")


if __name__ == "__main__":
    main()
