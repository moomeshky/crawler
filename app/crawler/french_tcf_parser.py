"""Parser & Ingestor for french-tcf.com (TCF Compréhension écrite, orale, Structures, Expression écrite & orale)."""

import re
from typing import Any, Dict, List, Optional
from urllib.parse import quote, urljoin

import httpx

from app.classifier import classify_question
from app.config import REQUEST_TIMEOUT, USER_AGENT
from app.crawler.format_utils import (
    build_format_meta,
    clean_inline,
    extract_formatted_text,
    get_official_instruction,
    normalize_multiline_text,
    normalize_options,
    sanitize_structural_html,
    split_passage_and_question,
)
from app.crawler.media_store import download_media
from app.database import upsert_mock_test, upsert_question
from app.exams import get_sections
from app.validator import validate_question

BASE_URL = "https://www.french-tcf.com"


def _map_cefr_difficulty(diff: Optional[str]) -> str:
    d = (diff or "").strip().upper()
    if d in ("A1", "A2"):
        return "easy"
    if d in ("C1", "C2"):
        return "hard"
    return "medium"


def _full_media_url(rel_or_abs: Optional[str]) -> Optional[str]:
    if not rel_or_abs:
        return None
    u = str(rel_or_abs).strip()
    if u.startswith(("http://", "https://")):
        return u
    # Encode spaces in paths like "/media/CO/audio/Q1/1 (1).mp3"
    if not u.startswith("/"):
        u = "/" + u
    return BASE_URL + quote(u, safe="/:-_.~()")


def _clean_transcript(tr: Any) -> Optional[str]:
    """Preserve speaker turns, paragraph breaks, and HTML formatting inside French transcripts/passages."""
    if not tr:
        return None
    if isinstance(tr, list):
        parts = [extract_formatted_text(str(x)) for x in tr if str(x).strip()]
        txt = "\n\n".join(p for p in parts if p)
    else:
        txt = extract_formatted_text(str(tr))
    return txt or None


async def ingest_tcf_series(
    url: str,
    series_label: str,
    section: str,
    questions_json: List[Dict[str, Any]],
    download_media_files: bool = True,
) -> Dict[str, Any]:
    """Ingest a TCF MCQ series (CE, CO, SL) extracted from `const questions = [...]`."""
    sections = get_sections("tcf")
    if section not in sections:
        return {"parsed": 0, "added": 0, "duplicates": 0, "rejected": 0, "media_saved": 0}

    sec_meta = sections[section]
    short_code = sec_meta["short_code"]
    skill = sec_meta["skill"]

    added = 0
    duplicates = 0
    rejected = 0
    media_saved = 0
    qids: List[int] = []

    async with httpx.AsyncClient(
        headers={"User-Agent": USER_AGENT},
        timeout=REQUEST_TIMEOUT,
        follow_redirects=True,
    ) as client:
        for q in questions_json:
            num = q.get("number") or q.get("id") or ""
            raw_content = str(q.get("content") or "")
            content = extract_formatted_text(raw_content)
            transcript = _clean_transcript(q.get("transcript"))
            raw_instruction = extract_formatted_text(str(q.get("instruction") or q.get("consigne") or ""))

            # Cleanly separate reading passage vs question stem while preserving paragraph breaks
            passage_text: Optional[str] = None
            if section == "tcf_ce" and transcript and transcript not in content:
                passage_text = transcript
                prompt_text = f"{transcript}\n\nQuestion: {content}" if content else transcript
                tr_field = None
                source_html_block = str(q.get("transcript") or "") + (f"\n<p>{raw_content}</p>" if raw_content else "")
            else:
                if section == "tcf_ce":
                    split_p, split_q = split_passage_and_question(content)
                    passage_text = split_p
                    prompt_text = content
                else:
                    prompt_text = content or (transcript or "")
                tr_field = transcript
                source_html_block = raw_content or (str(q.get("transcript") or ""))

            opts_raw = q.get("options") or []
            opts = normalize_options(opts_raw, option_style="radio")

            img_url = _full_media_url(q.get("image_url"))
            aud_urls = q.get("audio_urls") or []
            if not aud_urls and q.get("audios"):
                aud_urls = [a.get("file_path") for a in q["audios"] if isinstance(a, dict) and a.get("file_path")]
            aud_url = _full_media_url(aud_urls[0]) if aud_urls else None

            appearance = q.get("appearance") or []
            hist_count = len(appearance) if isinstance(appearance, list) else 0

            raw_explanation = (
                q.get("correct_reason_french")
                or q.get("correct_reason_english")
                or q.get("summary_french")
                or None
            )
            explanation = extract_formatted_text(str(raw_explanation)) if raw_explanation else None
            instruction_text = get_official_instruction(section, raw_instruction or None)
            prompt_html = sanitize_structural_html(source_html_block)
            cefr_level = str(q.get("difficulty") or "").strip().upper() or None
            format_meta = build_format_meta(
                exam_type="tcf",
                section=section,
                option_style="radio",
                extra={
                    "cefr_level": cefr_level,
                    "question_number": num,
                    "has_passage": bool(passage_text),
                    "question_stem": content if passage_text else None,
                    "audio_urls": [_full_media_url(u) for u in aud_urls if _full_media_url(u)] if len(aud_urls) > 1 else None,
                },
            )

            item: Dict[str, Any] = {
                "exam_type": "tcf",
                "title": f"[{short_code}] {series_label} — Q{num}",
                "skill": skill,
                "section": section,
                "media_type": "audio" if aud_url else ("image" if img_url else "text"),
                "prompt_text": prompt_text[:4500],
                "instruction_text": instruction_text,
                "passage_text": passage_text[:4500] if passage_text else None,
                "prompt_html": prompt_html,
                "format_meta": format_meta,
                "transcript": tr_field[:3500] if tr_field else None,
                "options": opts,
                "answer_key": q.get("correct_answer"),
                "explanation": explanation[:2000] if explanation else None,
                "image_source_url": img_url,
                "audio_source_url": aud_url,
                "difficulty": _map_cefr_difficulty(q.get("difficulty")),
                "historical_count": hist_count,
                "appeared_in_official_exam": False,
                "source_name": "French-TCF",
                "source_url": url,
                "tags": ["tcf", "french-tcf", short_code, str(q.get("difficulty") or "")],
            }

            enriched = classify_question(item)
            ok, _reason = validate_question(enriched)
            if not ok:
                rejected += 1
                continue

            if download_media_files:
                if enriched.get("image_source_url"):
                    saved_img = await download_media(client, enriched["image_source_url"], "image")
                    if saved_img:
                        enriched["image_path"] = saved_img
                        media_saved += 1
                if enriched.get("audio_source_url"):
                    saved_aud = await download_media(client, enriched["audio_source_url"], "audio")
                    if saved_aud:
                        enriched["audio_path"] = saved_aud
                        media_saved += 1

            qid, is_new = upsert_question(enriched)
            qids.append(qid)
            if is_new:
                added += 1
            else:
                duplicates += 1

    if qids and series_label:
        upsert_mock_test(
            title=f"TCF — {series_label}",
            description=f"TCF {sec_meta['name_en']} series from french-tcf.com ({url})",
            source_name="French-TCF",
            source_url=url,
            is_official=False,
            question_ids=qids,
            duration_minutes=60,
            exam_type="tcf",
        )

    return {
        "parsed": len(questions_json),
        "added": added,
        "duplicates": duplicates,
        "rejected": rejected,
        "media_saved": media_saved,
    }


async def ingest_tcf_subjects(
    section: str,
    subjects: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Ingest a batch of TCF Expression écrite / Expression orale subjects."""
    sections = get_sections("tcf")
    if section not in sections:
        return {"parsed": 0, "added": 0, "duplicates": 0, "rejected": 0}

    sec_meta = sections[section]
    short_code = sec_meta["short_code"]
    skill = sec_meta["skill"]

    added = 0
    duplicates = 0
    rejected = 0

    for subj in subjects:
        title_txt = clean_inline(str(subj.get("title") or ""))
        raw_prompt = str(subj.get("prompt_text") or "")
        prompt_txt = extract_formatted_text(raw_prompt)
        if not prompt_txt:
            rejected += 1
            continue
        raw_instr = extract_formatted_text(str(subj.get("instruction") or subj.get("consigne") or ""))
        instruction_text = get_official_instruction(section, raw_instr or None)
        doc1 = extract_formatted_text(str(subj.get("doc1") or "")) or None
        doc2 = extract_formatted_text(str(subj.get("doc2") or "")) or None
        passage_parts = []
        if doc1:
            passage_parts.append(f"Document 1:\n{doc1}")
        if doc2:
            passage_parts.append(f"Document 2:\n{doc2}")
        passage_text = "\n\n".join(passage_parts) if passage_parts else None
        raw_ans = subj.get("answer_key")
        formatted_ans = extract_formatted_text(str(raw_ans)) if isinstance(raw_ans, str) and raw_ans.strip() else raw_ans
        freq = int(subj.get("frequency_count") or 0)
        item: Dict[str, Any] = {
            "exam_type": "tcf",
            "title": f"[{short_code}] {title_txt or prompt_txt.splitlines()[0][:60]}",
            "skill": skill,
            "section": section,
            "media_type": "text",
            "prompt_text": prompt_txt[:4000],
            "instruction_text": instruction_text,
            "passage_text": passage_text,
            "prompt_html": sanitize_structural_html(raw_prompt),
            "format_meta": build_format_meta(
                exam_type="tcf",
                section=section,
                extra={"has_dual_documents": bool(doc1 and doc2)},
            ),
            "answer_key": formatted_ans,
            "historical_count": freq,
            "appeared_in_official_exam": False,
            "source_name": "French-TCF",
            "source_url": subj.get("url") or BASE_URL,
            "tags": ["tcf", "french-tcf", short_code],
        }
        enriched = classify_question(item)
        ok, _ = validate_question(enriched)
        if not ok:
            rejected += 1
            continue
        _qid, is_new = upsert_question(enriched)
        if is_new:
            added += 1
        else:
            duplicates += 1

    return {"parsed": len(subjects), "added": added, "duplicates": duplicates, "rejected": rejected}
