"""FastAPI application for PTE Core Crawler, Question Bank & Admin Dashboard."""

import json
import re
from contextlib import asynccontextmanager
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.capture_watcher import capture_watcher
from app.classifier import classify_question
from app.config import MEDIA_DIR, STATIC_DIR
from app.crawler.celpiphub_parser import ingest_celpiphub_page
from app.crawler.french_tcf_parser import ingest_tcf_series, ingest_tcf_subjects
from app.crawler.engine import purge_non_standard_questions, run_crawl_job, seed_default_sources
from app.crawler.seed_bank import load_curated_pte_core_bank
from app.database import (
    delete_mock_test,
    delete_question,
    export_questions,
    get_conn,
    get_mock_test_detail,
    get_question,
    get_stats,
    init_db,
    list_mock_tests,
    list_questions,
    update_question,
    upsert_mock_test,
    upsert_question,
)
from app.exams import EXAMS, get_sections, get_taxonomy_payload
from app.schemas import (
    BulkCategorizeRequest,
    CrawlTriggerRequest,
    CustomSourceCreate,
    MockTestCreate,
    QuestionCreate,
    QuestionUpdate,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    seed_default_sources()
    yield


app = FastAPI(
    title="PTE Core Crawler & Admin Dashboard",
    description="Official Pearson PTE Core Question Crawler, Classifier, Deduplicator & Management Panel",
    version="1.0.0",
    lifespan=lifespan,
)

ALLOWED_CORS_ORIGINS = [
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "https://lang-test-online.vercel.app",
    "http://localhost:8000",
    "http://127.0.0.1:8000",
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    allow_private_network=True,
)

app.mount("/media", StaticFiles(directory=str(MEDIA_DIR)), name="media")
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/", include_in_schema=False)
async def serve_dashboard():
    return FileResponse(str(STATIC_DIR / "index.html"))


@app.get("/api/taxonomy")
def api_taxonomy(exam_type: str = "pte_core"):
    return get_taxonomy_payload(exam_type)


@app.get("/api/stats")
def api_stats(exam_type: Optional[str] = "pte_core"):
    return get_stats(exam_type=exam_type)


@app.get("/api/export")
def api_export(exam_type: Optional[str] = None):
    items = export_questions(exam_type=exam_type)
    return {"exam_type": exam_type or "all", "count": len(items), "items": items}


# --- QUESTIONS CRUD & CATEGORIZATION ---

@app.get("/api/questions")
def api_list_questions(
    exam_type: Optional[str] = "pte_core",
    skill: Optional[str] = None,
    section: Optional[str] = None,
    difficulty: Optional[str] = None,
    exam_probability: Optional[str] = None,
    frequency_tier: Optional[str] = None,
    validity: Optional[str] = None,
    media_type: Optional[str] = None,
    mock_test_id: Optional[int] = None,
    official_only: Optional[bool] = None,
    search: Optional[str] = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
):
    return list_questions(
        exam_type=exam_type,
        skill=skill,
        section=section,
        difficulty=difficulty,
        exam_probability=exam_probability,
        frequency_tier=frequency_tier,
        validity=validity,
        media_type=media_type,
        mock_test_id=mock_test_id,
        official_only=official_only,
        search=search,
        page=page,
        page_size=page_size,
    )


@app.get("/api/questions/{question_id}")
def api_get_question(question_id: int):
    q = get_question(question_id)
    if not q:
        raise HTTPException(status_code=404, detail="Question not found")
    return q


@app.post("/api/questions")
def api_create_question(payload: QuestionCreate):
    exam_sections = get_sections(payload.exam_type)
    if payload.section not in exam_sections:
        raise HTTPException(status_code=400, detail=f"Invalid section '{payload.section}' for {payload.exam_type}")
    enriched = classify_question(payload.model_dump())
    qid, is_new = upsert_question(enriched)
    return {"id": qid, "is_new": is_new, "question": get_question(qid)}


@app.patch("/api/questions/{question_id}")
def api_update_question(question_id: int, payload: QuestionUpdate):
    data = payload.model_dump(exclude_unset=True)
    if "section" in data:
        existing = get_question(question_id)
        if not existing:
            raise HTTPException(status_code=404, detail="Question not found")
        exam_sections = get_sections(existing.get("exam_type") or "pte_core")
        if data["section"] not in exam_sections:
            raise HTTPException(status_code=400, detail=f"Invalid section: {data['section']}")
    updated = update_question(question_id, data)
    if not updated:
        raise HTTPException(status_code=404, detail="Question not found")
    return updated


@app.post("/api/questions/bulk-categorize")
def api_bulk_categorize(payload: BulkCategorizeRequest):
    updates = payload.model_dump(exclude={"question_ids"}, exclude_none=True)
    updated_count = 0
    for qid in payload.question_ids:
        if update_question(qid, updates):
            updated_count += 1
    return {"updated_count": updated_count}


@app.delete("/api/questions/{question_id}")
def api_delete_question(question_id: int):
    if not delete_question(question_id):
        raise HTTPException(status_code=404, detail="Question not found")
    return {"deleted": True, "id": question_id}


# --- MOCK TESTS ---

@app.get("/api/mock-tests")
def api_list_mock_tests(exam_type: Optional[str] = "pte_core"):
    return {"items": list_mock_tests(exam_type=exam_type)}


@app.get("/api/mock-tests/{mock_test_id}")
def api_get_mock_test(mock_test_id: int):
    mt = get_mock_test_detail(mock_test_id)
    if not mt:
        raise HTTPException(status_code=404, detail="Mock test not found")
    return mt


@app.post("/api/mock-tests")
def api_create_mock_test(payload: MockTestCreate):
    mid, is_new = upsert_mock_test(
        title=payload.title,
        description=payload.description,
        source_name=payload.source_name,
        source_url=payload.source_url,
        is_official=payload.is_official,
        question_ids=payload.question_ids,
        duration_minutes=payload.duration_minutes,
        exam_type=payload.exam_type,
    )
    return {"id": mid, "is_new": is_new, "mock_test": get_mock_test_detail(mid)}


@app.delete("/api/mock-tests/{mock_test_id}")
def api_delete_mock_test(mock_test_id: int):
    if not delete_mock_test(mock_test_id):
        raise HTTPException(status_code=404, detail="Mock test not found")
    return {"deleted": True, "id": mock_test_id}


# --- CRAWLER & SOURCES ---

@app.get("/api/crawler/sources")
def api_list_sources(exam_type: Optional[str] = "pte_core"):
    where_sql = "WHERE exam_type = ?" if exam_type else ""
    params = [exam_type] if exam_type else []
    with get_conn() as conn:
        rows = conn.execute(f"SELECT * FROM crawl_sources {where_sql} ORDER BY is_official DESC, name ASC", params).fetchall()
        items = []
        for r in rows:
            d = dict(r)
            d["is_official"] = bool(d["is_official"])
            d["enabled"] = bool(d["enabled"])
            items.append(d)
    return {"items": items}


# --- SMART SCREENSHOT & CLIPBOARD CAPTURE WATCHER ---

@app.get("/api/capture/status")
def api_capture_status():
    return capture_watcher.status()


@app.post("/api/capture/start")
def api_capture_start(section_hint: str = "auto", exam_type: str = "pte_core"):
    return capture_watcher.start(section_hint=section_hint, exam_type=exam_type)


@app.post("/api/capture/stop")
def api_capture_stop():
    return capture_watcher.stop()


@app.post("/api/capture/section")
def api_capture_section(section_hint: str = "auto", exam_type: Optional[str] = None):
    return capture_watcher.set_section_hint(section_hint=section_hint, exam_type=exam_type)


# --- CELPIPHUB AUTHENTICATED BROWSER INGESTION ---

from pydantic import BaseModel


class CelpipHubIngestRequest(BaseModel):
    url: str
    test_label: str
    skill: str
    html: str
    download_media: bool = True


@app.post("/api/celpiphub/ingest-html")
async def api_celpiphub_ingest_html(payload: CelpipHubIngestRequest):
    return await ingest_celpiphub_page(
        html=payload.html,
        page_url=payload.url,
        test_label=payload.test_label,
        skill=payload.skill,
        download_media_files=payload.download_media,
    )


# --- FRENCH-TCF AUTHENTICATED BROWSER INGESTION ---

class TcfSeriesIngestRequest(BaseModel):
    url: str
    series_label: str
    section: str
    questions_json: List[Dict[str, Any]]
    download_media: bool = True


class TcfSubjectsIngestRequest(BaseModel):
    section: str
    subjects: List[Dict[str, Any]]


@app.post("/api/tcf/ingest-series")
async def api_tcf_ingest_series(payload: TcfSeriesIngestRequest):
    return await ingest_tcf_series(
        url=payload.url,
        series_label=payload.series_label,
        section=payload.section,
        questions_json=payload.questions_json,
        download_media_files=payload.download_media,
    )


@app.post("/api/tcf/ingest-subjects")
async def api_tcf_ingest_subjects(payload: TcfSubjectsIngestRequest):
    return await ingest_tcf_subjects(
        section=payload.section,
        subjects=payload.subjects,
    )


@app.post("/api/crawler/sources")
def api_add_source(payload: CustomSourceCreate):
    slug = re.sub(r"[^a-z0-9]+", "-", payload.name.lower()).strip("-")[:48] or "custom-source"
    with get_conn() as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO crawl_sources
            (id, exam_type, name, url, source_type, is_official, enabled, default_skill, default_section)
            VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?)
            """,
            (
                slug,
                payload.exam_type,
                payload.name,
                payload.url,
                payload.source_type,
                1 if payload.is_official else 0,
                payload.default_skill,
                payload.default_section,
            ),
        )
    return {"id": slug, "added": True}


@app.post("/api/crawler/run")
async def api_run_crawler(payload: CrawlTriggerRequest):
    return await run_crawl_job(
        source_ids=payload.source_ids,
        custom_urls=payload.custom_urls,
        download_media_files=payload.download_media,
        max_pages_per_source=payload.max_pages_per_source,
        per_section_limit=payload.per_section_limit,
    )


@app.post("/api/crawler/seed-standard-bank")
def api_seed_standard_bank():
    return load_curated_pte_core_bank()


@app.post("/api/crawler/purge-non-standard")
def api_purge_non_standard(exam_type: Optional[str] = None):
    return purge_non_standard_questions(exam_type=exam_type)


@app.get("/api/crawler/jobs")
def api_list_crawl_jobs():
    with get_conn() as conn:
        rows = conn.execute("SELECT * FROM crawl_jobs ORDER BY id DESC LIMIT 20").fetchall()
        items = []
        for r in rows:
            d = dict(r)
            d["logs"] = json.loads(d.pop("log_json")) if d.get("log_json") else []
            items.append(d)
    return {"items": items}


# --- TELEGRAM SOURCES (LOCAL) ---

import subprocess
import sys
from pydantic import BaseModel as _TgBaseModel
from app.config import BASE_DIR as _TG_BASE_DIR, DATA_DIR as _TG_DATA_DIR

_TG_SOURCES_FILE = _TG_DATA_DIR / "telegram_sources.json"
_TG_INGESTOR_SCRIPT = _TG_BASE_DIR / "scripts" / "telegram_exam_ingestor.py"


def _normalize_tg_channel(raw: str) -> str:
    s = (raw or "").strip()
    if not s:
        return ""
    s = re.sub(r"^https?://", "", s, flags=re.I)
    s = re.sub(r"^(www\.)?(t\.me|telegram\.me)/(s/)?", "", s, flags=re.I)
    s = s.split("?")[0].split("#")[0].strip("/").split("/")[0]
    s = s.lstrip("@").strip()
    if not re.match(r"^[A-Za-z0-9_]{3,64}$", s):
        return ""
    return s


def _normalize_tg_exam_type(raw: str) -> str:
    v = (raw or "").strip().lower().replace(" ", "_")
    if v in ("celpip", "celpip_general"):
        return "celpip"
    if v in ("pte_core", "ptecore", "pte"):
        return "pte_core"
    raise HTTPException(status_code=400, detail="exam_type must be celpip or pte_core")


def _read_tg_cfg() -> Dict[str, Any]:
    if not _TG_SOURCES_FILE.exists():
        return {"channels": [], "reddit_rss": [], "json_exports": []}
    raw = json.loads(_TG_SOURCES_FILE.read_text(encoding="utf-8-sig"))
    if isinstance(raw, list):
        return {"channels": raw, "reddit_rss": [], "json_exports": []}
    out = dict(raw)
    out.setdefault("channels", [])
    out.setdefault("reddit_rss", [])
    out.setdefault("json_exports", [])
    return out


def _read_tg_sources() -> List[Dict[str, str]]:
    cfg = _read_tg_cfg()
    out: List[Dict[str, str]] = []
    for item in cfg.get("channels", []):
        if isinstance(item, str):
            name = _normalize_tg_channel(item)
            exam = "celpip"
        elif isinstance(item, dict):
            name = _normalize_tg_channel(str(item.get("name", "")))
            exam = str(item.get("exam_type", "celpip")).strip().lower()
        else:
            continue
        if name:
            out.append({"name": name, "exam_type": exam})
    return out


def _write_tg_sources(items: List[Dict[str, str]]) -> None:
    cfg = _read_tg_cfg()
    cfg["channels"] = items
    _TG_SOURCES_FILE.parent.mkdir(parents=True, exist_ok=True)
    _TG_SOURCES_FILE.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")


class TelegramSourceItem(_TgBaseModel):
    name: str
    exam_type: str = "celpip"


class TelegramRunRequest(_TgBaseModel):
    pages: int = 5


@app.get("/api/telegram-sources")
def api_get_telegram_sources():
    items = _read_tg_sources()
    return {"items": items, "count": len(items)}


@app.post("/api/telegram-sources")
def api_add_telegram_source(payload: TelegramSourceItem):
    name = _normalize_tg_channel(payload.name)
    if not name:
        raise HTTPException(status_code=400, detail="Invalid Telegram channel username or URL")
    exam_type = _normalize_tg_exam_type(payload.exam_type)
    items = _read_tg_sources()
    if any(x["name"].lower() == name.lower() and x["exam_type"] == exam_type for x in items):
        return {"added": False, "duplicate": True, "item": {"name": name, "exam_type": exam_type}, "items": items}
    entry = {"name": name, "exam_type": exam_type}
    items.append(entry)
    _write_tg_sources(items)
    return {"added": True, "duplicate": False, "item": entry, "items": items}


@app.delete("/api/telegram-sources")
def api_delete_telegram_source(
    payload: Optional[TelegramSourceItem] = None,
    name: Optional[str] = Query(None),
    exam_type: Optional[str] = Query(None),
):
    norm_name = _normalize_tg_channel(payload.name if payload else (name or ""))
    norm_exam = _normalize_tg_exam_type(payload.exam_type if payload else (exam_type or ""))
    items = _read_tg_sources()
    kept = [x for x in items if not (x["name"].lower() == norm_name.lower() and x["exam_type"] == norm_exam)]
    deleted = len(items) - len(kept)
    if deleted:
        _write_tg_sources(kept)
    return {"deleted": bool(deleted), "removed_count": deleted, "items": kept}


@app.post("/api/telegram-sources/run")
def api_run_telegram_sources(payload: TelegramRunRequest = TelegramRunRequest()):
    pages = max(1, min(int(payload.pages or 5), 50))
    if not _TG_INGESTOR_SCRIPT.exists():
        raise HTTPException(status_code=404, detail=f"Script not found: {_TG_INGESTOR_SCRIPT}")
    proc = subprocess.run(
        [sys.executable, str(_TG_INGESTOR_SCRIPT), "--pages", str(pages)],
        cwd=str(_TG_BASE_DIR),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=300,
    )
    return {
        "ok": proc.returncode == 0,
        "pages": pages,
        "stdout": (proc.stdout or "").strip()[-4000:],
        "stderr": (proc.stderr or "").strip()[-2000:],
    }


# --- STUDIO CAPTURE BRIDGE ---
from fastapi import Header as _StudioHeader
from app.capture_watcher import set_studio_token as _set_studio_token, _STUDIO_QUEUE as _SQ, _STUDIO_STATS as _SS

@app.post("/api/studio-capture/start")
def api_studio_capture_start(
    exam_type: str = Query("auto"),
    section_hint: str = Query("auto"),
    authorization: Optional[str] = _StudioHeader(None),
):
    if authorization and authorization.lower().startswith("bearer "):
        _set_studio_token(authorization.split(" ", 1)[1].strip())
    capture_watcher.start(section_hint=section_hint, exam_type=exam_type)
    return {"running": True, "queued": _SQ.qsize(), "studio_stats": _SS}

@app.get("/api/studio-capture/status")
def api_studio_capture_status():
    return {"running": bool(capture_watcher.status().get("active", False)), "queued": _SQ.qsize(), "studio_stats": _SS}


import subprocess as _sync_sp
import threading as _sync_th
from fastapi import Request as _SyncRequest

_SYNC_LOCK = _sync_th.Lock()
_SYNC_STATE = {"running": False, "last_exit": None, "log": []}

def _run_queue_sync(limit: int, url: str, token: str):
    cmd = [
        sys.executable,
        "-u",
        str(_TG_BASE_DIR / "scripts" / "sync_queue_to_studio.py"),
        "--limit", str(limit),
        "--url", url,
        "--token", token,
    ]
    try:
        proc = _sync_sp.Popen(
            cmd,
            cwd=str(_TG_BASE_DIR),
            stdout=_sync_sp.PIPE,
            stderr=_sync_sp.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )
        for line in proc.stdout:
            clean = line.rstrip()
            if clean:
                with _SYNC_LOCK:
                    _SYNC_STATE["log"].append(clean)
                    if len(_SYNC_STATE["log"]) > 80:
                        _SYNC_STATE["log"] = _SYNC_STATE["log"][-80:]
        rc = proc.wait()
        with _SYNC_LOCK:
            _SYNC_STATE["last_exit"] = rc
    except Exception as e:
        with _SYNC_LOCK:
            _SYNC_STATE["log"].append(f"ERROR: {e}")
            _SYNC_STATE["last_exit"] = -1
    finally:
        with _SYNC_LOCK:
            _SYNC_STATE["running"] = False

@app.post("/api/studio-sync/start")
async def studio_sync_start(request: _SyncRequest, limit: int = 20, url: str = "https://lang-test-online.vercel.app"):
    auth = request.headers.get("authorization", "")
    token = auth.replace("Bearer ", "").replace("bearer ", "").strip()
    if not token:
        return {"ok": False, "error": "Missing Authorization Bearer token"}
    with _SYNC_LOCK:
        if _SYNC_STATE["running"]:
            return {"ok": False, "error": "Sync already running"}
        _SYNC_STATE["running"] = True
        _SYNC_STATE["last_exit"] = None
        _SYNC_STATE["log"] = [f"Starting queue sync: limit={limit}, url={url}"]
    t = _sync_th.Thread(target=_run_queue_sync, args=(max(1, min(limit, 200)), url, token), daemon=True)
    t.start()
    return {"ok": True, "started": True, "limit": limit}

@app.get("/api/studio-sync/status")
def studio_sync_status():
    with _SYNC_LOCK:
        return {
            "running": _SYNC_STATE["running"],
            "last_exit": _SYNC_STATE["last_exit"],
            "log": list(_SYNC_STATE["log"][-30:]),
        }
