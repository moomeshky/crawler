"""SQLite database layer with built-in content deduplication and Mock Test dual-storage."""

import hashlib
import json
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from app.config import DB_PATH
from app.exams import get_sections, get_skills
from app.pte_taxonomy import SECTIONS, SKILLS


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def normalize_for_hash(text: str) -> str:
    """Normalize text for reliable duplicate detection across formatting/whitespace differences (supports EN & FR)."""
    if not text:
        return ""
    cleaned = text.lower().strip()
    cleaned = re.sub(r"[^a-z0-9à-ÿœæ\s]", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned.strip()


def compute_content_hash(
    section: str,
    prompt_text: str = "",
    transcript: Optional[str] = None,
    image_source_url: Optional[str] = None,
    audio_source_url: Optional[str] = None,
    title: str = "",
    exam_type: str = "pte_core",
    question_transcript: Optional[str] = None,
    options: Optional[Any] = None,
) -> str:
    """Generate a deterministic SHA-256 hash for strict normalized deduplication.

    Fingerprints exam_type + section + lowercased/punctuation-stripped/whitespace-collapsed
    prompt (and transcript/options when needed) so identical or near-identical duplicates
    collapse to the same row.
    """
    effective_prompt = prompt_text or question_transcript or ""
    norm_prompt = normalize_for_hash(effective_prompt)
    norm_transcript = normalize_for_hash(transcript or "")
    norm_title = normalize_for_hash(title)

    if norm_transcript and norm_prompt and norm_transcript != norm_prompt:
        primary = f"{norm_prompt}|{norm_transcript}"
    else:
        primary = norm_transcript or norm_prompt
    if not primary:
        primary = (image_source_url or audio_source_url or norm_title).strip().lower()

    # Preserve distinctness for image-based tasks whose prompt text is generic instructions
    if image_source_url and (not primary or "look at the image" in primary or "describe in detail" in primary):
        primary = f"{primary}|img:{image_source_url.strip().lower().split('?')[0]}"

    # Include normalized options when present so distinct MCQs sharing boilerplate stems don't collide
    if options and isinstance(options, list):
        norm_opts = "|".join(
            normalize_for_hash(json.dumps(o, ensure_ascii=False, sort_keys=True) if isinstance(o, dict) else str(o))
            for o in options
        )
        if norm_opts:
            primary = f"{primary}|opts:{norm_opts}"

    prefix = f"{(exam_type or 'pte_core').strip().lower()}::"
    fingerprint = f"{prefix}{section.strip().lower()}::{primary}"
    return hashlib.sha256(fingerprint.encode("utf-8")).hexdigest()


@contextmanager
def get_conn():
    conn = sqlite3.connect(str(DB_PATH), timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    with get_conn() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS questions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                content_hash TEXT UNIQUE NOT NULL,
                title TEXT NOT NULL,
                skill TEXT NOT NULL,
                section TEXT NOT NULL,
                media_type TEXT NOT NULL DEFAULT 'text',
                prompt_text TEXT NOT NULL DEFAULT '',
                transcript TEXT,
                options_json TEXT,
                answer_key_json TEXT,
                explanation TEXT,
                image_path TEXT,
                image_source_url TEXT,
                audio_path TEXT,
                audio_source_url TEXT,
                difficulty TEXT NOT NULL DEFAULT 'medium',
                exam_probability TEXT NOT NULL DEFAULT 'medium',
                frequency_tier TEXT NOT NULL DEFAULT 'unknown',
                historical_count INTEGER NOT NULL DEFAULT 0,
                last_seen_exam_date TEXT,
                validity TEXT NOT NULL DEFAULT 'high_standard',
                validity_score INTEGER NOT NULL DEFAULT 80,
                appeared_in_official_exam INTEGER NOT NULL DEFAULT 0,
                source_name TEXT NOT NULL DEFAULT 'Unknown',
                source_url TEXT,
                tags_json TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_questions_skill ON questions(skill);
            CREATE INDEX IF NOT EXISTS idx_questions_section ON questions(section);
            CREATE INDEX IF NOT EXISTS idx_questions_difficulty ON questions(difficulty);
            CREATE INDEX IF NOT EXISTS idx_questions_probability ON questions(exam_probability);
            CREATE INDEX IF NOT EXISTS idx_questions_frequency ON questions(frequency_tier);
            CREATE INDEX IF NOT EXISTS idx_questions_validity ON questions(validity);
            CREATE INDEX IF NOT EXISTS idx_questions_hash ON questions(content_hash);

            CREATE TABLE IF NOT EXISTS mock_tests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                slug TEXT UNIQUE NOT NULL,
                title TEXT NOT NULL,
                description TEXT,
                source_name TEXT NOT NULL DEFAULT 'Unknown',
                source_url TEXT,
                is_official INTEGER NOT NULL DEFAULT 0,
                duration_minutes INTEGER NOT NULL DEFAULT 120,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS mock_test_questions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                mock_test_id INTEGER NOT NULL,
                question_id INTEGER NOT NULL,
                part_number INTEGER NOT NULL DEFAULT 1,
                order_index INTEGER NOT NULL DEFAULT 0,
                UNIQUE(mock_test_id, question_id),
                FOREIGN KEY (mock_test_id) REFERENCES mock_tests(id) ON DELETE CASCADE,
                FOREIGN KEY (question_id) REFERENCES questions(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS crawl_sources (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                url TEXT NOT NULL,
                source_type TEXT NOT NULL DEFAULT 'general',
                is_official INTEGER NOT NULL DEFAULT 0,
                enabled INTEGER NOT NULL DEFAULT 1,
                default_skill TEXT,
                default_section TEXT,
                last_crawled_at TEXT,
                last_status TEXT,
                questions_found INTEGER NOT NULL DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS crawl_jobs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                status TEXT NOT NULL DEFAULT 'running',
                started_at TEXT NOT NULL,
                finished_at TEXT,
                sources_processed INTEGER NOT NULL DEFAULT 0,
                pages_fetched INTEGER NOT NULL DEFAULT 0,
                questions_added INTEGER NOT NULL DEFAULT 0,
                duplicates_skipped INTEGER NOT NULL DEFAULT 0,
                mock_tests_added INTEGER NOT NULL DEFAULT 0,
                media_downloaded INTEGER NOT NULL DEFAULT 0,
                log_json TEXT
            );
            """
        )

        # Safe Multi-Exam migration for existing DBs
        for tbl in ("questions", "mock_tests", "crawl_sources"):
            cols = {r["name"] for r in conn.execute(f"PRAGMA table_info({tbl})").fetchall()}
            if "exam_type" not in cols:
                conn.execute(f"ALTER TABLE {tbl} ADD COLUMN exam_type TEXT NOT NULL DEFAULT 'pte_core'")
        q_cols = {r["name"] for r in conn.execute("PRAGMA table_info(questions)").fetchall()}
        for col_name in (
            "passage_audio_path",
            "passage_audio_source_url",
            "question_transcript",
            "video_path",
            "video_source_url",
            "instruction_text",
            "passage_text",
            "prompt_html",
            "format_meta_json",
        ):
            if col_name not in q_cols:
                conn.execute(f"ALTER TABLE questions ADD COLUMN {col_name} TEXT")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_questions_exam_type ON questions(exam_type)")


def _row_to_question(row: sqlite3.Row, mock_tests: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    d = dict(row)
    d["options"] = json.loads(d.pop("options_json")) if d.get("options_json") else None
    d["answer_key"] = json.loads(d.pop("answer_key_json")) if d.get("answer_key_json") else None
    d["tags"] = json.loads(d.pop("tags_json")) if d.get("tags_json") else []
    d["format_meta"] = json.loads(d.pop("format_meta_json")) if d.get("format_meta_json") else None
    d["appeared_in_official_exam"] = bool(d.get("appeared_in_official_exam", 0))
    if mock_tests is not None:
        d["mock_tests"] = mock_tests
    return d


def upsert_question(data: Dict[str, Any]) -> Tuple[int, bool]:
    """Insert a question if not duplicate; otherwise return existing ID.

    Returns (question_id, is_new).
    If a duplicate is found and the new crawl provides richer media or official verification,
    we enrich the existing record without creating a duplicate.
    """
    exam_type = (data.get("exam_type") or "pte_core").strip()
    exam_sections = get_sections(exam_type)
    section = data["section"]
    skill = data.get("skill") or exam_sections.get(section, {}).get("skill", "reading")
    content_hash = compute_content_hash(
        section=section,
        prompt_text=data.get("prompt_text", ""),
        transcript=data.get("transcript"),
        image_source_url=data.get("image_source_url"),
        audio_source_url=data.get("audio_source_url"),
        title=data.get("title", ""),
        exam_type=exam_type,
        question_transcript=data.get("question_transcript"),
        options=data.get("options"),
    )

    now = utc_now()
    with get_conn() as conn:
        existing = conn.execute(
            "SELECT * FROM questions WHERE content_hash = ?", (content_hash,)
        ).fetchone()
        if existing:
            # Enrich existing record if new record has media or higher validity/frequency
            updates: Dict[str, Any] = {}
            if not existing["image_path"] and data.get("image_path"):
                updates["image_path"] = data["image_path"]
            if not existing["image_source_url"] and data.get("image_source_url"):
                updates["image_source_url"] = data["image_source_url"]
            if not existing["audio_path"] and data.get("audio_path"):
                updates["audio_path"] = data["audio_path"]
            if not existing["audio_source_url"] and data.get("audio_source_url"):
                updates["audio_source_url"] = data["audio_source_url"]
            if not existing["passage_audio_path"] and data.get("passage_audio_path"):
                updates["passage_audio_path"] = data["passage_audio_path"]
            if not existing["passage_audio_source_url"] and data.get("passage_audio_source_url"):
                updates["passage_audio_source_url"] = data["passage_audio_source_url"]
            if not existing["video_path"] and data.get("video_path"):
                updates["video_path"] = data["video_path"]
            if not existing["video_source_url"] and data.get("video_source_url"):
                updates["video_source_url"] = data["video_source_url"]
            if not existing["question_transcript"] and data.get("question_transcript"):
                updates["question_transcript"] = data["question_transcript"]
            if data.get("instruction_text") and not existing["instruction_text"]:
                updates["instruction_text"] = data["instruction_text"]
            if data.get("passage_text") and not existing["passage_text"]:
                updates["passage_text"] = data["passage_text"]
            if data.get("prompt_html") and not existing["prompt_html"]:
                updates["prompt_html"] = data["prompt_html"]
            if data.get("format_meta") is not None and not existing["format_meta_json"]:
                updates["format_meta_json"] = json.dumps(data["format_meta"], ensure_ascii=False)
            if data.get("media_type") == "video" and existing["media_type"] != "video":
                updates["media_type"] = "video"
            if data.get("options") is not None:
                has_opt_imgs = isinstance(data["options"], list) and any(
                    isinstance(o, dict) and (o.get("image_source_url") or o.get("image_path"))
                    for o in data["options"]
                )
                if not existing["options_json"] or has_opt_imgs:
                    updates["options_json"] = json.dumps(data["options"], ensure_ascii=False)
            if not existing["answer_key_json"] and data.get("answer_key") is not None:
                updates["answer_key_json"] = json.dumps(data["answer_key"], ensure_ascii=False)
            if data.get("_update_prompt_text") and "prompt_text" in data:
                updates["prompt_text"] = data["prompt_text"]
            if not existing["appeared_in_official_exam"] and data.get("appeared_in_official_exam"):
                updates["appeared_in_official_exam"] = 1
                # Only upgrade to official_verified/100 when explicitly verified by classifier
                if data.get("validity") == "official_verified":
                    updates["validity"] = "official_verified"
                    updates["validity_score"] = int(data.get("validity_score") or 100)
            if (data.get("historical_count") or 0) > (existing["historical_count"] or 0):
                updates["historical_count"] = data["historical_count"]
                updates["frequency_tier"] = data.get("frequency_tier", existing["frequency_tier"])
            if updates:
                updates["updated_at"] = now
                set_clause = ", ".join(f"{k} = ?" for k in updates.keys())
                conn.execute(
                    f"UPDATE questions SET {set_clause} WHERE id = ?",
                    (*updates.values(), existing["id"]),
                )
            return int(existing["id"]), False

        cur = conn.execute(
            """
            INSERT INTO questions (
                content_hash, exam_type, title, skill, section, media_type,
                prompt_text, instruction_text, passage_text, prompt_html, format_meta_json,
                transcript, question_transcript, options_json, answer_key_json, explanation,
                image_path, image_source_url, audio_path, audio_source_url,
                passage_audio_path, passage_audio_source_url, video_path, video_source_url,
                difficulty, exam_probability, frequency_tier, historical_count, last_seen_exam_date,
                validity, validity_score, appeared_in_official_exam,
                source_name, source_url, tags_json, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                content_hash,
                exam_type,
                data.get("title", "Untitled Question")[:300],
                skill,
                section,
                data.get("media_type") or exam_sections.get(section, {}).get("media_type", "text"),
                data.get("prompt_text", ""),
                data.get("instruction_text"),
                data.get("passage_text"),
                data.get("prompt_html"),
                json.dumps(data["format_meta"], ensure_ascii=False) if data.get("format_meta") is not None else None,
                data.get("transcript"),
                data.get("question_transcript"),
                json.dumps(data["options"], ensure_ascii=False) if data.get("options") is not None else None,
                json.dumps(data["answer_key"], ensure_ascii=False) if data.get("answer_key") is not None else None,
                data.get("explanation"),
                data.get("image_path"),
                data.get("image_source_url"),
                data.get("audio_path"),
                data.get("audio_source_url"),
                data.get("passage_audio_path"),
                data.get("passage_audio_source_url"),
                data.get("video_path"),
                data.get("video_source_url"),
                data.get("difficulty", "medium"),
                data.get("exam_probability", "medium"),
                data.get("frequency_tier", "unknown"),
                int(data.get("historical_count") or 0),
                data.get("last_seen_exam_date"),
                data.get("validity", "high_standard"),
                int(data.get("validity_score") or 80),
                1 if data.get("appeared_in_official_exam") else 0,
                data.get("source_name", "Unknown"),
                data.get("source_url"),
                json.dumps(data.get("tags") or [], ensure_ascii=False),
                now,
                now,
            ),
        )
        return int(cur.lastrowid), True


def upsert_celpip_listening_question(data: Dict[str, Any]) -> Tuple[int, bool]:
    """Update an existing CELPIPHub Listening question in place (preserving ID & mock links), or insert via upsert_question."""
    section = data.get("section", "")
    source_url = data.get("source_url")
    aud_url = data.get("audio_source_url")

    with get_conn() as conn:
        existing = None
        if section in ("celpip_l_part1", "celpip_l_part2", "celpip_l_part3") and source_url and aud_url:
            existing = conn.execute(
                "SELECT * FROM questions WHERE exam_type='celpip' AND source_url=? AND section=? AND audio_source_url=? LIMIT 1",
                (source_url, section, aud_url),
            ).fetchone()
        elif section in ("celpip_l_part4", "celpip_l_part5", "celpip_l_part6") and source_url:
            existing = conn.execute(
                "SELECT * FROM questions WHERE exam_type='celpip' AND source_url=? AND section=? LIMIT 1",
                (source_url, section),
            ).fetchone()

        if existing:
            qid = int(existing["id"])
            new_hash = compute_content_hash(
                section=section,
                prompt_text=data.get("prompt_text", ""),
                transcript=data.get("transcript"),
                image_source_url=data.get("image_source_url"),
                audio_source_url=aud_url,
                title=data.get("title", existing["title"]),
                exam_type="celpip",
                question_transcript=data.get("question_transcript"),
            )
            updates: Dict[str, Any] = {
                "title": data.get("title", existing["title"])[:300],
                "media_type": data.get("media_type") or existing["media_type"],
                "prompt_text": data.get("prompt_text", ""),
                "instruction_text": data.get("instruction_text") or existing["instruction_text"],
                "passage_text": data.get("passage_text") or existing["passage_text"],
                "prompt_html": data.get("prompt_html") or existing["prompt_html"],
                "format_meta_json": json.dumps(data["format_meta"], ensure_ascii=False) if data.get("format_meta") is not None else existing["format_meta_json"],
                "transcript": data.get("transcript"),
                "question_transcript": data.get("question_transcript"),
                "options_json": json.dumps(data["options"], ensure_ascii=False) if data.get("options") is not None else existing["options_json"],
                "answer_key_json": json.dumps(data["answer_key"], ensure_ascii=False) if data.get("answer_key") is not None else existing["answer_key_json"],
                "passage_audio_source_url": data.get("passage_audio_source_url") or existing["passage_audio_source_url"],
                "audio_source_url": aud_url or existing["audio_source_url"],
                "video_source_url": data.get("video_source_url") or existing["video_source_url"],
                "image_source_url": data.get("image_source_url") or existing["image_source_url"],
                "updated_at": utc_now(),
            }
            if data.get("passage_audio_path"):
                updates["passage_audio_path"] = data["passage_audio_path"]
            if data.get("audio_path"):
                updates["audio_path"] = data["audio_path"]
            if data.get("video_path"):
                updates["video_path"] = data["video_path"]
            if data.get("image_path"):
                updates["image_path"] = data["image_path"]

            dup = conn.execute("SELECT id FROM questions WHERE content_hash=? AND id!=?", (new_hash, qid)).fetchone()
            if not dup:
                updates["content_hash"] = new_hash

            set_clause = ", ".join(f"{k} = ?" for k in updates.keys())
            conn.execute(f"UPDATE questions SET {set_clause} WHERE id = ?", (*updates.values(), qid))
            return qid, False

    return upsert_question(data)


def upsert_mock_test(
    title: str,
    description: Optional[str],
    source_name: str,
    source_url: Optional[str],
    is_official: bool,
    question_ids: List[int],
    duration_minutes: int = 120,
    exam_type: str = "pte_core",
) -> Tuple[int, bool]:
    """Create or update a Mock Test and link all its questions (dual storage)."""
    prefix = "" if exam_type == "pte_core" else f"{exam_type}::"
    slug = hashlib.sha256(f"{prefix}{source_name.lower()}::{title.lower().strip()}".encode("utf-8")).hexdigest()[:16]
    now = utc_now()
    with get_conn() as conn:
        existing = conn.execute("SELECT id FROM mock_tests WHERE slug = ?", (slug,)).fetchone()
        if not existing:
            existing = conn.execute(
                "SELECT id FROM mock_tests WHERE exam_type = ? AND LOWER(TRIM(title)) = ? LIMIT 1",
                (exam_type, title.lower().strip()),
            ).fetchone()
        if existing:
            mock_id = int(existing["id"])
            is_new = False
            conn.execute(
                "UPDATE mock_tests SET updated_at = ?, description = COALESCE(?, description) WHERE id = ?",
                (now, description, mock_id),
            )
        else:
            cur = conn.execute(
                """
                INSERT INTO mock_tests (slug, exam_type, title, description, source_name, source_url, is_official, duration_minutes, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (slug, exam_type, title, description, source_name, source_url, 1 if is_official else 0, duration_minutes, now, now),
            )
            mock_id = int(cur.lastrowid)
            is_new = True

        exam_skills = get_skills(exam_type)
        for idx, qid in enumerate(question_ids):
            qrow = conn.execute("SELECT skill FROM questions WHERE id = ?", (qid,)).fetchone()
            part_num = exam_skills.get(qrow["skill"], {}).get("part", 1) if qrow else 1
            conn.execute(
                """
                INSERT OR IGNORE INTO mock_test_questions (mock_test_id, question_id, part_number, order_index)
                VALUES (?, ?, ?, ?)
                """,
                (mock_id, qid, part_num, idx + 1),
            )
        return mock_id, is_new


def list_questions(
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
    page: int = 1,
    page_size: int = 25,
) -> Dict[str, Any]:
    where: List[str] = []
    params: List[Any] = []

    if exam_type:
        where.append("q.exam_type = ?")
        params.append(exam_type)
    if skill:
        where.append("q.skill = ?")
        params.append(skill)
    if section:
        where.append("q.section = ?")
        params.append(section)
    if difficulty:
        where.append("q.difficulty = ?")
        params.append(difficulty)
    if exam_probability:
        where.append("q.exam_probability = ?")
        params.append(exam_probability)
    if frequency_tier:
        where.append("q.frequency_tier = ?")
        params.append(frequency_tier)
    if validity:
        where.append("q.validity = ?")
        params.append(validity)
    if media_type:
        where.append("q.media_type = ?")
        params.append(media_type)
    if official_only:
        where.append("q.appeared_in_official_exam = 1")
    if search:
        like = f"%{search.strip()}%"
        where.append("(q.title LIKE ? OR q.prompt_text LIKE ? OR q.transcript LIKE ? OR q.source_name LIKE ?)")
        params.extend([like, like, like, like])

    join_clause = ""
    if mock_test_id is not None:
        join_clause = "INNER JOIN mock_test_questions mtq ON mtq.question_id = q.id"
        where.append("mtq.mock_test_id = ?")
        params.append(mock_test_id)

    where_sql = f"WHERE {' AND '.join(where)}" if where else ""
    order_sql = "ORDER BY mtq.order_index ASC" if mock_test_id is not None else "ORDER BY q.id DESC"
    offset = (max(1, page) - 1) * page_size

    with get_conn() as conn:
        total = conn.execute(
            f"SELECT COUNT(DISTINCT q.id) AS c FROM questions q {join_clause} {where_sql}",
            params,
        ).fetchone()["c"]

        rows = conn.execute(
            f"SELECT q.* FROM questions q {join_clause} {where_sql} {order_sql} LIMIT ? OFFSET ?",
            (*params, page_size, offset),
        ).fetchall()

        items = []
        for r in rows:
            mt_rows = conn.execute(
                """
                SELECT m.id, m.title, m.is_official
                FROM mock_tests m
                INNER JOIN mock_test_questions mtq ON mtq.mock_test_id = m.id
                WHERE mtq.question_id = ?
                """,
                (r["id"],),
            ).fetchall()
            items.append(_row_to_question(r, [dict(m) for m in mt_rows]))

    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": items,
    }


def get_question(question_id: int) -> Optional[Dict[str, Any]]:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM questions WHERE id = ?", (question_id,)).fetchone()
        if not row:
            return None
        mt_rows = conn.execute(
            """
            SELECT m.id, m.title, m.is_official
            FROM mock_tests m
            INNER JOIN mock_test_questions mtq ON mtq.mock_test_id = m.id
            WHERE mtq.question_id = ?
            """,
            (question_id,),
        ).fetchall()
        return _row_to_question(row, [dict(m) for m in mt_rows])


def update_question(question_id: int, updates: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    with get_conn() as conn:
        existing = conn.execute("SELECT * FROM questions WHERE id = ?", (question_id,)).fetchone()
        if not existing:
            return None

        allowed = {
            "title", "skill", "section", "media_type", "prompt_text", "transcript",
            "question_transcript", "passage_audio_path", "passage_audio_source_url",
            "video_path", "video_source_url",
            "explanation", "difficulty", "exam_probability", "frequency_tier",
            "historical_count", "last_seen_exam_date", "validity", "validity_score",
            "appeared_in_official_exam",
        }
        db_updates: Dict[str, Any] = {}
        for k, v in updates.items():
            if v is None:
                continue
            if k == "options":
                db_updates["options_json"] = json.dumps(v, ensure_ascii=False)
            elif k == "answer_key":
                db_updates["answer_key_json"] = json.dumps(v, ensure_ascii=False)
            elif k == "tags":
                db_updates["tags_json"] = json.dumps(v, ensure_ascii=False)
            elif k == "appeared_in_official_exam":
                db_updates[k] = 1 if v else 0
                # Do NOT blindly stamp official_verified / 100 on manual flag toggle;
                # preserve current validity/score or default to needs_review when unverified.
                if v and updates.get("validity") == "official_verified":
                    db_updates["validity"] = "official_verified"
                    db_updates["validity_score"] = int(updates.get("validity_score") or 100)
                elif not v and existing["validity"] == "official_verified":
                    db_updates["validity"] = "needs_review"
                    db_updates["validity_score"] = min(int(existing["validity_score"] or 50), 50)
            elif k in allowed:
                db_updates[k] = v

        # Auto-sync skill if section changed
        row_exam = existing["exam_type"] if "exam_type" in existing.keys() else "pte_core"
        exam_sections = get_sections(row_exam)
        if "section" in db_updates and db_updates["section"] in exam_sections:
            db_updates["skill"] = exam_sections[db_updates["section"]]["skill"]

        if not db_updates:
            return get_question(question_id)

        # Recompute content hash if prompt_text or section changed
        new_section = db_updates.get("section", existing["section"])
        new_prompt = db_updates.get("prompt_text", existing["prompt_text"])
        new_transcript = db_updates.get("transcript", existing["transcript"])
        new_q_transcript = db_updates.get(
            "question_transcript",
            existing["question_transcript"] if "question_transcript" in existing.keys() else None,
        )
        new_title = db_updates.get("title", existing["title"])
        new_hash = compute_content_hash(
            section=new_section,
            prompt_text=new_prompt,
            transcript=new_transcript,
            image_source_url=existing["image_source_url"],
            audio_source_url=existing["audio_source_url"],
            title=new_title,
            exam_type=row_exam,
            question_transcript=new_q_transcript,
        )
        # Check if new hash collides with another question
        dup = conn.execute(
            "SELECT id FROM questions WHERE content_hash = ? AND id != ?",
            (new_hash, question_id),
        ).fetchone()
        if not dup:
            db_updates["content_hash"] = new_hash

        db_updates["updated_at"] = utc_now()
        set_clause = ", ".join(f"{k} = ?" for k in db_updates.keys())
        conn.execute(
            f"UPDATE questions SET {set_clause} WHERE id = ?",
            (*db_updates.values(), question_id),
        )
    return get_question(question_id)


def delete_question(question_id: int) -> bool:
    with get_conn() as conn:
        cur = conn.execute("DELETE FROM questions WHERE id = ?", (question_id,))
        return cur.rowcount > 0


def list_mock_tests(exam_type: Optional[str] = "pte_core") -> List[Dict[str, Any]]:
    where_sql = "WHERE m.exam_type = ?" if exam_type else ""
    params = [exam_type] if exam_type else []
    with get_conn() as conn:
        rows = conn.execute(
            f"""
            SELECT m.*, COUNT(mtq.question_id) AS question_count
            FROM mock_tests m
            LEFT JOIN mock_test_questions mtq ON mtq.mock_test_id = m.id
            {where_sql}
            GROUP BY m.id
            ORDER BY m.is_official DESC, m.id DESC
            """,
            params,
        ).fetchall()
        result = []
        for r in rows:
            d = dict(r)
            d["is_official"] = bool(d["is_official"])
            # Breakdown by skill
            skill_rows = conn.execute(
                """
                SELECT q.skill, COUNT(*) AS cnt
                FROM mock_test_questions mtq
                INNER JOIN questions q ON q.id = mtq.question_id
                WHERE mtq.mock_test_id = ?
                GROUP BY q.skill
                """,
                (r["id"],),
            ).fetchall()
            d["skill_breakdown"] = {sr["skill"]: sr["cnt"] for sr in skill_rows}
            d["skill_count"] = len(d["skill_breakdown"])
            d["is_full_mock"] = d["skill_count"] >= 4
            result.append(d)
        return result


def get_mock_test_detail(mock_test_id: int) -> Optional[Dict[str, Any]]:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM mock_tests WHERE id = ?", (mock_test_id,)).fetchone()
        if not row:
            return None
        d = dict(row)
        d["is_official"] = bool(d["is_official"])
        q_rows = conn.execute(
            """
            SELECT q.*, mtq.part_number, mtq.order_index
            FROM mock_test_questions mtq
            INNER JOIN questions q ON q.id = mtq.question_id
            WHERE mtq.mock_test_id = ?
            ORDER BY mtq.part_number ASC, mtq.order_index ASC
            """,
            (mock_test_id,),
        ).fetchall()
        d["questions"] = [_row_to_question(qr) for qr in q_rows]
        d["question_count"] = len(d["questions"])
        return d


def delete_mock_test(mock_test_id: int) -> bool:
    with get_conn() as conn:
        cur = conn.execute("DELETE FROM mock_tests WHERE id = ?", (mock_test_id,))
        return cur.rowcount > 0


def get_stats(exam_type: Optional[str] = "pte_core") -> Dict[str, Any]:
    w_q = "WHERE exam_type = ?" if exam_type else ""
    a_q = "AND exam_type = ?" if exam_type else ""
    p = [exam_type] if exam_type else []
    with get_conn() as conn:
        total_questions = conn.execute(f"SELECT COUNT(*) AS c FROM questions {w_q}", p).fetchone()["c"]
        m_where = "WHERE m.exam_type = ?" if exam_type else ""
        mock_skill_rows = conn.execute(
            f"""
            SELECT m.id, COUNT(DISTINCT q.skill) AS skill_count
            FROM mock_tests m
            LEFT JOIN mock_test_questions mtq ON mtq.mock_test_id = m.id
            LEFT JOIN questions q ON q.id = mtq.question_id
            {m_where}
            GROUP BY m.id
            """,
            p,
        ).fetchall()
        total_mocks = sum(1 for r in mock_skill_rows if r["skill_count"] >= 4)
        total_practice_sets = sum(1 for r in mock_skill_rows if r["skill_count"] < 4)
        official_count = conn.execute(
            f"SELECT COUNT(*) AS c FROM questions WHERE appeared_in_official_exam = 1 {a_q}", p
        ).fetchone()["c"]
        with_images = conn.execute(
            f"SELECT COUNT(*) AS c FROM questions WHERE image_path IS NOT NULL AND image_path != '' {a_q}", p
        ).fetchone()["c"]
        with_audio = conn.execute(
            f"SELECT COUNT(*) AS c FROM questions WHERE ((audio_path IS NOT NULL AND audio_path != '') OR (passage_audio_path IS NOT NULL AND passage_audio_path != '')) {a_q}", p
        ).fetchone()["c"]
        with_videos = conn.execute(
            f"SELECT COUNT(*) AS c FROM questions WHERE video_path IS NOT NULL AND video_path != '' {a_q}", p
        ).fetchone()["c"]

        def group_counts(col: str) -> Dict[str, int]:
            rows = conn.execute(f"SELECT {col}, COUNT(*) AS c FROM questions {w_q} GROUP BY {col}", p).fetchall()
            return {r[col]: r["c"] for r in rows}

        return {
            "exam_type": exam_type or "all",
            "total_questions": total_questions,
            "total_mock_tests": total_mocks,
            "total_practice_sets": total_practice_sets,
            "official_verified_count": official_count,
            "images_stored": with_images,
            "audio_stored": with_audio,
            "videos_stored": with_videos,
            "by_skill": group_counts("skill"),
            "by_section": group_counts("section"),
            "by_difficulty": group_counts("difficulty"),
            "by_probability": group_counts("exam_probability"),
            "by_frequency": group_counts("frequency_tier"),
            "by_validity": group_counts("validity"),
            "by_media_type": group_counts("media_type"),
        }


def export_questions(exam_type: Optional[str] = None) -> List[Dict[str, Any]]:
    """Export clean, standardized questions for syncing into an external training/exam website."""
    where_sql = "WHERE exam_type = ?" if exam_type else ""
    params = [exam_type] if exam_type else []
    with get_conn() as conn:
        rows = conn.execute(f"SELECT * FROM questions {where_sql} ORDER BY exam_type, section, id", params).fetchall()
        return [_row_to_question(r) for r in rows]