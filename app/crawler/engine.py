"""Strict Multi-Language & Telegram PTE Core Web Crawler Engine.

Key guarantees:
- Supports English, Persian (فارسی), Chinese (中文真题/机经), Hindi/Indian sites, and public Telegram channels (t.me/s/...)
- Isolates clean English PTE Core exam prompts from multilingual surrounding text
- Runs EVERY candidate through app.validator.validate_pte_core_question() BEFORE downloading media or saving to DB
- Never stores blog banners, founder photos, IELTS/TOEFL content, or tutorial copy
- Dual-stores Mock Tests (mock_tests + questions in exact skill/section) with strict SHA-256 deduplication
"""

import json
import re
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

from app.classifier import classify_question, detect_section
from app.config import REQUEST_TIMEOUT, USER_AGENT
from app.crawler.format_utils import (
    build_format_meta,
    clean_inline,
    extract_dom_options,
    extract_formatted_text,
    extract_inline_options_from_text,
    get_official_instruction,
    normalize_multiline_text,
    sanitize_structural_html,
    split_passage_and_question,
)
from app.crawler.media_store import download_media
from app.crawler.pteking_crawler import crawl_pteking_sitemap
from app.crawler.sources import DEFAULT_SOURCES
from app.database import get_conn, upsert_mock_test, upsert_question, utc_now
from app.pte_taxonomy import SECTIONS
from app.validator import DESCRIBE_IMAGE_VALID_KEYWORDS, validate_pte_core_question, validate_question

# Multilingual cues indicating an actual PTE Core prompt/sample follows
MULTILINGUAL_PROMPT_CUES = (
    # English
    "prompt", "scenario", "situation", "sample question", "practice question",
    "real exam", "question:", "task:", "email prompt", "read aloud", "write an email",
    # Persian
    "نمونه سوال", "سوال آزمون", "متن سوال", "سناریو", "ایمیل", "پاسخ به موقعیت", "روخوانی",
    # Chinese
    "真题", "机经", "题目", "原题", "场景", "邮件", "例题",
    # Hindi
    "प्रश्न", "उदाहरण", "सवाल",
)


def seed_default_sources() -> None:
    """Sync curated multilingual & Telegram PTE Core sources into crawl_sources table."""
    with get_conn() as conn:
        for src in DEFAULT_SOURCES:
            conn.execute(
                """
                INSERT OR IGNORE INTO crawl_sources
                (id, name, url, source_type, is_official, enabled, default_skill, default_section)
                VALUES (?, ?, ?, ?, ?, 1, ?, ?)
                """,
                (
                    src["id"],
                    src["name"],
                    src["url"],
                    src["source_type"],
                    1 if src["is_official"] else 0,
                    src["default_skill"],
                    src["default_section"],
                ),
            )


def _clean_text(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip()


def _extract_english_prompt_segment(text: str) -> str:
    """If a post mixes Persian/Chinese/Hindi commentary with an English/French exam prompt,
    isolate the target-language prompt lines while preserving paragraph breaks and bullets."""
    raw_lines = (text or "").replace("\r\n", "\n").splitlines()
    eng_lines: List[str] = []
    for raw_ln in raw_lines:
        ln = raw_ln.strip()
        if not ln:
            if eng_lines and eng_lines[-1] != "":
                eng_lines.append("")
            continue
        letters = len(re.findall(r"[A-Za-zÀ-ÿœæ]", ln))
        non_space = len(re.findall(r"\S", ln))
        if non_space > 0 and (letters / non_space) >= 0.55:
            # Strip leading labels like "Prompt:" / "Situation:"
            cleaned = re.sub(r"^(prompt|situation|scenario|question|task)\s*[:\-–]\s*", "", ln, flags=re.I)
            eng_lines.append(cleaned)
    return normalize_multiline_text("\n".join(eng_lines))


def _extract_from_telegram_html(
    html: str,
    page_url: str,
    source_name: str,
    default_section: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Extract PTE Core questions from public Telegram channel web previews (t.me/s/<channel>)."""
    soup = BeautifulSoup(html, "html.parser")
    extracted: List[Dict[str, Any]] = []

    messages = soup.select(".tgme_widget_message_wrap")
    for idx, msg in enumerate(messages, start=1):
        text_el = msg.select_one(".tgme_widget_message_text")
        raw_text = text_el.get_text("\n") if text_el else ""
        if not raw_text:
            continue

        # Must be relevant to PTE (skip unrelated channel promos)
        lower = raw_text.lower()
        if not any(k in lower for k in ("pte", "read aloud", "write email", "respond to a situation", "write from dictation", "repeat sentence", "describe image", "summarize")):
            continue

        eng_prompt = _extract_english_prompt_segment(raw_text)
        if not eng_prompt:
            continue

        # Remove hashtags & telegram handles from English prompt
        eng_prompt = re.sub(r"(@\w+|#\w+|https?://\S+)", "", eng_prompt).strip()
        if len(eng_prompt.split()) < 6:
            continue

        skill, sec = detect_section(raw_text, page_url, hint_section=default_section)

        # Check for photo attachment (only if Describe Image + chart cues)
        img_url = None
        photo_wrap = msg.select_one(".tgme_widget_message_photo_wrap")
        if photo_wrap and photo_wrap.get("style"):
            m = re.search(r"url\(['\"]?(https?://[^'\")]+)['\"]?\)", photo_wrap["style"])
            if m:
                img_url = m.group(1)

        msg_link_el = msg.select_one("a.tgme_widget_message_date")
        msg_url = msg_link_el["href"] if msg_link_el and msg_link_el.get("href") else page_url

        prompt_body, extracted_opts = extract_inline_options_from_text(eng_prompt)
        passage_part, _stem = split_passage_and_question(prompt_body)

        candidate: Dict[str, Any] = {
            "title": f"{SECTIONS[sec]['short_code']} Telegram Sample #{idx} ({source_name})",
            "skill": skill,
            "section": sec,
            "media_type": "image" if (sec == "describe_image" and img_url) else SECTIONS[sec]["media_type"],
            "prompt_text": prompt_body[:2500],
            "instruction_text": get_official_instruction(sec),
            "passage_text": passage_part[:2500] if passage_part else None,
            "prompt_html": sanitize_structural_html(prompt_body),
            "options": extracted_opts,
            "format_meta": build_format_meta("pte_core", sec, option_style="radio" if extracted_opts else None),
            "transcript": prompt_body[:1000] if sec in ("repeat_sentence", "write_from_dictation", "answer_short_question") else None,
            "image_source_url": img_url if sec == "describe_image" else None,
            "appeared_in_official_exam": any(k in lower for k in ("real exam", "exam memory", "repeated", "recent exam", "真题", "آزمون رسمی")),
            "source_name": source_name,
            "source_url": msg_url,
            "tags": ["telegram", "crawled", SECTIONS[sec]["short_code"]],
        }
        extracted.append(candidate)

    return extracted


def _extract_questions_from_html(
    html: str,
    page_url: str,
    source_name: str,
    is_official: bool,
    default_section: Optional[str] = None,
) -> Tuple[List[Dict[str, Any]], List[str]]:
    """Parse HTML page with strict precision for genuine PTE Core prompts and verified chart images."""
    if "t.me/s/" in page_url.lower():
        return _extract_from_telegram_html(html, page_url, source_name, default_section), []

    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "nav", "footer", "header", "aside", "noscript", "iframe", "form"]):
        tag.decompose()

    page_title = _clean_text(soup.title.get_text()) if soup.title else source_name
    extracted: List[Dict[str, Any]] = []
    discovered_links: List[str] = []

    base_domain = urlparse(page_url).netloc.lower()
    for a in soup.find_all("a", href=True):
        href = urljoin(page_url, a["href"])
        parsed = urlparse(href)
        if parsed.netloc.lower() == base_domain and any(
            kw in href.lower()
            for kw in (
                "pte-core", "respond-to-a-situation", "write-email",
                "read-aloud", "describe-image", "write-from-dictation",
                "summarize-written-text", "summarize-spoken-text",
            )
        ):
            clean_href = href.split("#")[0]
            if clean_href not in discovered_links and clean_href != page_url and "ielts" not in clean_href.lower():
                discovered_links.append(clean_href)

    main_container = soup.find("main") or soup.find("article") or soup.body
    if not main_container:
        return [], discovered_links[:8]

    # 1. Explicit audio files (<audio> / .mp3)
    for idx, audio in enumerate(main_container.find_all("audio"), start=1):
        src = audio.get("src") or (audio.find("source").get("src") if audio.find("source") else None)
        if not src:
            continue
        full_audio = urljoin(page_url, src)
        ctx = _clean_text(audio.parent.get_text(" ")) if audio.parent else ""
        eng_ctx = _extract_english_prompt_segment(ctx) or ctx
        skill, sec = detect_section(f"{page_title} {eng_ctx}", page_url, hint_section=default_section)
        extracted.append(
            {
                "title": f"{SECTIONS[sec]['short_code']} Audio Sample #{idx} ({source_name})",
                "skill": skill,
                "section": sec,
                "media_type": "audio",
                "prompt_text": eng_ctx[:600],
                "transcript": eng_ctx[:800] if len(eng_ctx.split()) >= 5 else None,
                "audio_source_url": full_audio,
                "appeared_in_official_exam": is_official,
                "source_name": source_name,
                "source_url": page_url,
                "tags": ["crawled", "audio", SECTIONS[sec]["short_code"]],
            }
        )

    # 2. Strict Describe Image extractor (ONLY genuine chart/graph/diagram/map images inside article body)
    if default_section == "describe_image" or "describe-image" in page_url.lower():
        for idx, img in enumerate(main_container.find_all("img", src=True), start=1):
            alt = _clean_text(img.get("alt") or img.get("title") or "")
            src = urljoin(page_url, img["src"])
            caption_el = img.find_next_sibling("figcaption")
            caption = _clean_text(caption_el.get_text(" ")) if caption_el else ""
            img_meta = f"{alt} {caption} {src}".lower()

            # Must explicitly look like a chart/graph/diagram/map/table and NOT a blog thumbnail or person photo
            if not any(kw in img_meta for kw in DESCRIBE_IMAGE_VALID_KEYWORDS):
                continue
            extracted.append(
                {
                    "title": (caption or alt or f"Describe Image Chart #{idx}")[:130],
                    "skill": "speaking",
                    "section": "describe_image",
                    "media_type": "image",
                    "prompt_text": f"Look at the image below. In 25 seconds, please speak into the microphone and describe in detail what the image is showing. You will have 40 seconds to give your response. Topic: {caption or alt}",
                    "image_source_url": src,
                    "appeared_in_official_exam": is_official,
                    "source_name": source_name,
                    "source_url": page_url,
                    "tags": ["crawled", "image", "DI"],
                }
            )

    # 3. High-precision text prompt extraction (blockquotes & prompt-labeled sections)
    for idx, bq in enumerate(main_container.find_all("blockquote"), start=1):
        raw = extract_formatted_text(bq)
        eng = _extract_english_prompt_segment(raw) or raw
        prompt_body, inline_opts = extract_inline_options_from_text(eng)
        dom_opts, dom_style = extract_dom_options(bq, base_url=page_url)
        opts = dom_opts or inline_opts
        passage_part, _stem = split_passage_and_question(prompt_body)
        prev_h = bq.find_previous(["h2", "h3", "h4"])
        h_txt = clean_inline(prev_h.get_text(" ")) if prev_h else page_title
        skill, sec = detect_section(f"{h_txt} {prompt_body}", page_url, hint_section=default_section)
        extracted.append(
            {
                "title": f"{h_txt[:100]} (#{idx})" if h_txt else f"{SECTIONS[sec]['name_en']} #{idx}",
                "skill": skill,
                "section": sec,
                "media_type": "text",
                "prompt_text": prompt_body[:3000],
                "instruction_text": get_official_instruction(sec),
                "passage_text": passage_part[:3000] if passage_part else None,
                "prompt_html": sanitize_structural_html(bq),
                "options": opts,
                "format_meta": build_format_meta("pte_core", sec, option_style=dom_style or ("radio" if opts else None)),
                "appeared_in_official_exam": is_official,
                "source_name": source_name,
                "source_url": page_url,
                "tags": ["crawled", SECTIONS[sec]["short_code"]],
            }
        )

    for h in main_container.find_all(["h2", "h3", "h4"]):
        h_text = clean_inline(h.get_text(" "))
        if not h_text:
            continue
        if not any(cue in h_text.lower() for cue in MULTILINGUAL_PROMPT_CUES):
            continue

        parts: List[str] = []
        html_parts: List[str] = []
        sib_opts: Optional[List[Any]] = None
        sib_opt_style: Optional[str] = None
        sib = h.find_next_sibling()
        steps = 0
        while sib and steps < 6 and sib.name not in ("h1", "h2", "h3", "h4"):
            if sib.name in ("p", "ul", "ol", "div", "blockquote", "table"):
                d_opts, d_style = extract_dom_options(sib, base_url=page_url)
                if d_opts and not sib_opts:
                    sib_opts, sib_opt_style = d_opts, d_style
                t = extract_formatted_text(sib)
                if len(t) > 15:
                    parts.append(t)
                    html_parts.append(str(sib))
            sib = sib.find_next_sibling()
            steps += 1

        combined_raw = "\n\n".join(parts).strip()
        eng_body = _extract_english_prompt_segment(combined_raw)
        if not eng_body:
            continue

        prompt_body, inline_opts = extract_inline_options_from_text(eng_body)
        opts = sib_opts or inline_opts
        passage_part, _stem = split_passage_and_question(prompt_body)
        skill, sec = detect_section(f"{h_text} {prompt_body}", page_url, hint_section=default_section)
        extracted.append(
            {
                "title": h_text[:130],
                "skill": skill,
                "section": sec,
                "media_type": "text",
                "prompt_text": prompt_body[:3000],
                "instruction_text": get_official_instruction(sec),
                "passage_text": passage_part[:3000] if passage_part else None,
                "prompt_html": sanitize_structural_html("".join(html_parts)),
                "options": opts,
                "format_meta": build_format_meta("pte_core", sec, option_style=sib_opt_style or ("radio" if opts else None)),
                "appeared_in_official_exam": is_official,
                "source_name": source_name,
                "source_url": page_url,
                "tags": ["crawled", SECTIONS[sec]["short_code"]],
            }
        )

    return extracted, discovered_links[:8]


def purge_non_standard_questions(exam_type: Optional[str] = None) -> Dict[str, int]:
    """Audit questions in the DB against the exam-aware validator
    and remove any non-standard / unrelated items."""
    removed = 0
    kept = 0
    where_sql = "WHERE exam_type = ?" if exam_type else ""
    params = [exam_type] if exam_type else []
    with get_conn() as conn:
        rows = conn.execute(f"SELECT * FROM questions {where_sql}", params).fetchall()
        for r in rows:
            d = dict(r)
            d["options"] = json.loads(d["options_json"]) if d.get("options_json") else None
            d["answer_key"] = json.loads(d["answer_key_json"]) if d.get("answer_key_json") else None
            ok, _reason = validate_question(d)
            if not ok:
                conn.execute("DELETE FROM questions WHERE id = ?", (r["id"],))
                removed += 1
            else:
                kept += 1
    return {"removed": removed, "kept": kept}


async def run_crawl_job(
    source_ids: Optional[List[str]] = None,
    custom_urls: Optional[List[str]] = None,
    download_media_files: bool = True,
    max_pages_per_source: int = 2,
    per_section_limit: int = 100,
) -> Dict[str, Any]:
    """Execute strict async crawl across multilingual PTE Core websites & Telegram channels."""
    seed_default_sources()

    started = utc_now()
    with get_conn() as conn:
        cur = conn.execute(
            "INSERT INTO crawl_jobs (status, started_at, log_json) VALUES ('running', ?, '[]')",
            (started,),
        )
        job_id = int(cur.lastrowid)

        if source_ids:
            placeholders = ",".join("?" for _ in source_ids)
            sources = [
                dict(r)
                for r in conn.execute(
                    f"SELECT * FROM crawl_sources WHERE id IN ({placeholders})", source_ids
                ).fetchall()
            ]
        elif custom_urls:
            sources = []
        else:
            sources = [
                dict(r)
                for r in conn.execute("SELECT * FROM crawl_sources WHERE enabled = 1").fetchall()
            ]

    for idx, curl in enumerate(custom_urls or [], start=1):
        u = curl.strip()
        if u.startswith(("http://", "https://")):
            sources.append(
                {
                    "id": f"custom-{idx}",
                    "name": urlparse(u).netloc or "Custom Source",
                    "url": u,
                    "source_type": "telegram" if "t.me/" in u.lower() else "general",
                    "is_official": 1 if "pearson" in u.lower() else 0,
                    "default_skill": None,
                    "default_section": None,
                }
            )

    logs: List[Dict[str, Any]] = []
    pages_fetched = 0
    questions_added = 0
    duplicates_skipped = 0
    rejected_non_standard = 0
    mock_tests_added = 0
    media_downloaded = 0
    sources_processed = 0

    async with httpx.AsyncClient(
        headers={"User-Agent": USER_AGENT, "Accept-Language": "en-US,en;q=0.9,fa;q=0.7,zh-CN;q=0.7,hi;q=0.7"},
        timeout=REQUEST_TIMEOUT,
        follow_redirects=True,
    ) as client:
        for src in sources:
            sources_processed += 1
            src_url = src["url"]
            src_name = src["name"]
            is_official = bool(src.get("is_official"))
            default_section = src.get("default_section")

            to_visit = [src_url]
            visited = set()
            src_question_ids: List[int] = []
            src_added = 0
            src_rejected = 0
            src_status = "ok"

            # Dedicated high-precision sitemap crawler for PTEKing.com
            if "pteking.com/sitemap.xml" in src_url.lower():
                pk_res = await crawl_pteking_sitemap(
                    client=client,
                    per_section_limit=per_section_limit,
                    download_media_files=download_media_files,
                )
                pages_fetched += pk_res["pages_fetched"]
                questions_added += pk_res["questions_added"]
                duplicates_skipped += pk_res["duplicates_skipped"]
                rejected_non_standard += pk_res["rejected_non_standard"]
                media_downloaded += pk_res["media_downloaded"]
                src_added = pk_res["questions_added"]
                logs.extend(pk_res["logs"])
                with get_conn() as conn:
                    conn.execute(
                        """
                        UPDATE crawl_sources
                        SET last_crawled_at = ?, last_status = 'ok', questions_found = questions_found + ?
                        WHERE id = ?
                        """,
                        (utc_now(), src_added, src["id"]),
                    )
                continue

            while to_visit and len(visited) < max(1, max_pages_per_source):
                url = to_visit.pop(0)
                if url in visited:
                    continue
                visited.add(url)

                try:
                    resp = await client.get(url)
                    pages_fetched += 1
                    if resp.status_code in (401, 403, 429):
                        src_status = f"blocked_{resp.status_code}"
                        logs.append({"source": src_name, "url": url, "status": f"HTTP {resp.status_code} (skipped)"})
                        continue
                    if resp.status_code != 200 or "text/html" not in resp.headers.get("content-type", "").lower():
                        src_status = f"http_{resp.status_code}"
                        logs.append({"source": src_name, "url": url, "status": f"HTTP {resp.status_code}"})
                        continue

                    raw_questions, next_links = _extract_questions_from_html(
                        html=resp.text,
                        page_url=str(resp.url),
                        source_name=src_name,
                        is_official=is_official,
                        default_section=default_section,
                    )

                    for lnk in next_links:
                        if lnk not in visited and lnk not in to_visit:
                            to_visit.append(lnk)

                    page_valid = 0
                    page_rejected = 0
                    for raw_q in raw_questions:
                        enriched = classify_question(raw_q)

                        # STRICT PRE-INSERTION PEARSON PTE CORE GATE
                        is_valid, reason = validate_pte_core_question(enriched)
                        if not is_valid:
                            rejected_non_standard += 1
                            src_rejected += 1
                            page_rejected += 1
                            continue

                        # Only download media for questions that PASSED validation!
                        if download_media_files:
                            if enriched.get("image_source_url"):
                                saved_img = await download_media(client, enriched["image_source_url"], "image")
                                if saved_img:
                                    enriched["image_path"] = saved_img
                                    media_downloaded += 1
                                elif enriched["section"] == "describe_image":
                                    # Reject Describe Image if image failed strict exam-image check!
                                    rejected_non_standard += 1
                                    src_rejected += 1
                                    page_rejected += 1
                                    continue
                            if enriched.get("audio_source_url"):
                                saved_aud = await download_media(client, enriched["audio_source_url"], "audio")
                                if saved_aud:
                                    enriched["audio_path"] = saved_aud
                                    media_downloaded += 1

                        qid, is_new = upsert_question(enriched)
                        src_question_ids.append(qid)
                        page_valid += 1
                        if is_new:
                            questions_added += 1
                            src_added += 1
                        else:
                            duplicates_skipped += 1

                    logs.append(
                        {
                            "source": src_name,
                            "url": url,
                            "status": f"OK — accepted {page_valid}, rejected {page_rejected} non-standard",
                        }
                    )
                except Exception as exc:
                    src_status = f"error: {type(exc).__name__}"
                    logs.append({"source": src_name, "url": url, "status": f"Error: {exc}"})

            unique_qids = list(dict.fromkeys(src_question_ids))
            if len(unique_qids) >= 4 and (src.get("source_type") == "mock" or "mock" in src_url.lower()):
                _, mt_new = upsert_mock_test(
                    title=f"{src_name} — Crawled Mock Test",
                    description=f"Verified PTE Core Mock Test crawled from {src_url}. All questions are also stored in their respective PTE Core skill/section banks.",
                    source_name=src_name,
                    source_url=src_url,
                    is_official=is_official,
                    question_ids=unique_qids,
                )
                if mt_new:
                    mock_tests_added += 1

            if not str(src["id"]).startswith("custom-"):
                with get_conn() as conn:
                    conn.execute(
                        """
                        UPDATE crawl_sources
                        SET last_crawled_at = ?, last_status = ?, questions_found = questions_found + ?
                        WHERE id = ?
                        """,
                        (utc_now(), src_status, src_added, src["id"]),
                    )

    finished = utc_now()
    with get_conn() as conn:
        conn.execute(
            """
            UPDATE crawl_jobs
            SET status = 'completed', finished_at = ?, sources_processed = ?,
                pages_fetched = ?, questions_added = ?, duplicates_skipped = ?,
                mock_tests_added = ?, media_downloaded = ?, log_json = ?
            WHERE id = ?
            """,
            (
                finished,
                sources_processed,
                pages_fetched,
                questions_added,
                duplicates_skipped,
                mock_tests_added,
                media_downloaded,
                json.dumps(logs, ensure_ascii=False),
                job_id,
            ),
        )

    return {
        "job_id": job_id,
        "status": "completed",
        "sources_processed": sources_processed,
        "pages_fetched": pages_fetched,
        "questions_added": questions_added,
        "duplicates_skipped": duplicates_skipped,
        "rejected_non_standard": rejected_non_standard,
        "mock_tests_added": mock_tests_added,
        "media_downloaded": media_downloaded,
        "logs": logs,
    }
