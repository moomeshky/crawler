"""Dedicated high-precision crawler for PTEKing.com's public PTE question bank.

Reads pteking.com/sitemap.xml and extracts ONLY official Pearson PTE Core sections
(explicitly excluding PTE Academic-only tasks like Re-tell Lecture, Essay,
Highlight Correct Summary, and Summarize Group Discussion).
"""

import asyncio
import json
import re
from typing import Any, Dict, List, Optional, Tuple

import httpx
from bs4 import BeautifulSoup

from app.classifier import classify_question
from app.config import REQUEST_TIMEOUT, USER_AGENT
from app.crawler.format_utils import (
    build_format_meta,
    extract_formatted_text,
    get_official_instruction,
    normalize_multiline_text,
    normalize_options,
    sanitize_structural_html,
    split_passage_and_question,
)
from app.crawler.media_store import download_media
from app.database import upsert_question
from app.pte_taxonomy import SECTIONS
from app.validator import validate_pte_core_question

PTEKING_STORAGE_BASE = "https://gfenrucspsohiuinshaf.supabase.co/storage/v1/object/public/pteking/"

# Strict mapping: ONLY PTE Core sections (PTE Academic-only sections are excluded)
PTEKING_CORE_PREFIX_MAP: Dict[str, str] = {
    "speaking/respond-to-a-situation/": "respond_to_situation",
    "speaking/describe-image/": "describe_image",
    "writing/summarize-written-text/": "summarize_written_text",
    "reading/fib-select/": "rw_fill_in_blanks",
    "reading/fib-dragndrop/": "r_fill_in_blanks",
    "reading/re-order-paragraphs/": "reorder_paragraphs",
    "reading/multiple-choice/": "r_mc_multiple",
    "reading/multiple-choice-single/": "r_mc_single",
    "listening/summarize-spoken-text/": "summarize_spoken_text",
    "listening/listening-fib/": "l_fill_in_blanks",
    "listening/l-multiple-choice/": "l_mc_multiple",
    "listening/l-multiple-choice-single/": "l_mc_single",
    "listening/select-missing-words/": "select_missing_word",
    "listening/highlight-incorrect-words/": "highlight_incorrect_words",
}


def _clean_delimiters(text: str) -> str:
    """Preserve real HTML paragraphs/bullets and ### paragraph breaks without flattening."""
    raw = str(text or "")
    if "<" in raw and re.search(r"</?[a-zA-Z][^>]*>", raw):
        return extract_formatted_text(re.sub(r"\s*###+\s*", "\n\n", raw))
    return normalize_multiline_text(raw)


def _iu_slug(question: str) -> str:
    """Port of PTEKing's Iu(question) helper for constructing WFD/RS/ASQ .mpeg audio filenames."""
    q = re.sub(r"#\d+\s?", "", question or "").strip()
    words = [re.sub(r"[^a-z0-9]", "", w.lower()) for w in q.split()]
    return "-".join(w for w in words if w)


def _build_pteking_audio_url(section: str, slug: str, question: str) -> Optional[str]:
    base = PTEKING_STORAGE_BASE.rstrip("/")
    slug_Map = {
        "respond_to_situation": f"{base}/respond-to-a-situation/pteking-respond-to-a-situation-{slug}.mpeg",
        "summarize_spoken_text": f"{base}/summarize-spoken-text/pteking-summarize-spoken-text-{slug}.mpeg",
        "l_mc_multiple": f"{base}/listening-multiple-choice/pteking-listening-multiple-choice-{slug}.mpeg",
        "l_fill_in_blanks": f"{base}/listening-fib/pteking-listening-fib-{slug}.mpeg",
        "l_mc_single": f"{base}/listening-multiple-choice-single2/pteking-multiple-choice-single-{slug}.mpeg",
        "select_missing_word": f"{base}/select-missing-word/pteking-select-missing-word-{slug}.mpeg",
        "highlight_incorrect_words": f"{base}/highlight-incorrect-word/pteking-highlight-incorrect-word-{slug}.mpeg",
    }
    if section in slug_Map and slug:
        return slug_Map[section]

    word_slug = _iu_slug(question)
    if not word_slug:
        return None
    if section == "write_from_dictation":
        return f"{base}/wfd/pteking-wfd-{word_slug}.mpeg"
    if section == "repeat_sentence":
        return f"{base}/repeat-sentence/pteking-rs-word-{word_slug}.mpeg"
    if section == "answer_short_question":
        return f"{base}/asq/pteking-asq-{word_slug}.mpeg"
    return None


def _parse_rw_fib(raw_q: str) -> Tuple[str, List[Dict[str, Any]]]:
    """Convert inline JSON dropdowns ["a","b","c","d"] into [BLANK_N] + structured options."""
    options: List[Dict[str, Any]] = []
    idx = 0

    def repl(m: re.Match) -> str:
        nonlocal idx
        idx += 1
        try:
            choices = json.loads(m.group(0))
            if isinstance(choices, list):
                options.append({"blank": idx, "choices": choices})
                return f"[BLANK_{idx}]"
        except Exception:
            pass
        return m.group(0)

    cleaned = re.sub(r'\[\s*"[^"\]]+"(?:\s*,\s*"[^"\]]+")+\s*\]', repl, raw_q)
    return _clean_delimiters(cleaned), options


def _parse_input_blanks(raw_q: str) -> str:
    idx = 0

    def repl(_m: re.Match) -> str:
        nonlocal idx
        idx += 1
        return f"[BLANK_{idx}]"

    return _clean_delimiters(re.sub(r"\[input\]", repl, raw_q, flags=re.I))


def _parse_pteking_page(html: str, url: str, section: str) -> Optional[Dict[str, Any]]:
    soup = BeautifulSoup(html, "html.parser")
    nd = soup.find("script", id="__NEXT_DATA__")
    if not nd or not nd.text:
        return None

    try:
        payload = json.loads(nd.text)
        data = payload.get("props", {}).get("pageProps", {}).get("data")
        if not isinstance(data, dict):
            return None
    except Exception:
        return None

    q_raw = str(data.get("question") or "").strip()
    ans_raw = data.get("answer") or data.get("answer_ai")
    slug = str(data.get("slug") or url.rstrip("/").split("/")[-1])
    raw_title = str(data.get("title") or slug.replace("-", " ").title()).strip()
    qid_num = data.get("id")
    short_code = SECTIONS[section]["short_code"]
    title = f"[{short_code}] {raw_title}" + (f" (#{qid_num})" if qid_num else "")

    item: Dict[str, Any] = {
        "title": title[:250],
        "skill": SECTIONS[section]["skill"],
        "section": section,
        "media_type": SECTIONS[section]["media_type"],
        "prompt_text": "",
        "instruction_text": get_official_instruction(section),
        "passage_text": None,
        "prompt_html": None,
        "format_meta": build_format_meta("pte_core", section),
        "transcript": None,
        "options": None,
        "answer_key": ans_raw,
        "image_source_url": None,
        "audio_source_url": _build_pteking_audio_url(section, slug, q_raw),
        "appeared_in_official_exam": False,
        "exam_probability": "high",
        "frequency_tier": "frequent",
        "historical_count": 5,
        "source_name": "PTEKing Real Exam Bank",
        "source_url": url,
        "tags": ["pteking", "real-exam", "crawled", short_code],
    }

    if section == "write_from_dictation":
        clean_q = _clean_delimiters(q_raw)
        item["prompt_text"] = item["instruction_text"] or "Listen to the spoken sentence and type it accurately into the box."
        item["transcript"] = clean_q
        item["answer_key"] = clean_q
        return item

    if section == "repeat_sentence":
        clean_q = _clean_delimiters(q_raw)
        item["prompt_text"] = item["instruction_text"] or "Listen to the recording and repeat the sentence exactly as you hear it."
        item["transcript"] = clean_q
        item["answer_key"] = clean_q
        return item

    if section == "answer_short_question":
        clean_q = _clean_delimiters(q_raw)
        item["prompt_text"] = clean_q
        item["transcript"] = clean_q
        return item

    if section == "describe_image":
        if not q_raw or not q_raw.lower().endswith((".png", ".jpg", ".jpeg", ".webp")):
            return None
        img_url = q_raw if q_raw.startswith("http") else (PTEKING_STORAGE_BASE + q_raw.lstrip("/"))
        item["media_type"] = "image"
        item["image_source_url"] = img_url
        item["prompt_text"] = (
            f"Look at the chart/diagram below titled '{raw_title}'. In 25 seconds, please speak into the microphone "
            f"and describe in detail what the image is showing. You will have 40 seconds to give your response."
        )
        return item

    if section == "rw_fill_in_blanks":
        prompt, opts = _parse_rw_fib(q_raw)
        item["prompt_text"] = prompt
        item["passage_text"] = prompt
        item["prompt_html"] = sanitize_structural_html(prompt)
        item["options"] = normalize_options(opts, option_style="dropdown") if opts else None
        item["format_meta"] = build_format_meta("pte_core", section, option_style="dropdown", extra={"blank_count": len(opts)})
        return item

    if section in ("r_fill_in_blanks", "l_fill_in_blanks"):
        parsed_p = _parse_input_blanks(q_raw)
        if "[options]" in parsed_p:
            p_part, opt_part = parsed_p.split("[options]", 1)
            item["prompt_text"] = normalize_multiline_text(p_part)
            word_bank = [w.strip() for w in opt_part.split(",") if w.strip()]
            if word_bank:
                item["options"] = word_bank
        else:
            item["prompt_text"] = normalize_multiline_text(parsed_p)
        item["passage_text"] = item["prompt_text"]
        item["prompt_html"] = sanitize_structural_html(item["prompt_text"])
        opt_style = "drag_drop" if section == "r_fill_in_blanks" else "text_input"
        item["format_meta"] = build_format_meta("pte_core", section, option_style=opt_style)
        if section == "l_fill_in_blanks":
            item["transcript"] = item["prompt_text"]
        return item

    if section == "reorder_paragraphs":
        paras = [_clean_delimiters(p) for p in re.split(r"###+", q_raw) if p.strip()]
        if len(paras) < 3:
            return None
        item["prompt_text"] = "Put the following paragraphs into the correct logical order:\n\n" + "\n\n".join(paras)
        item["passage_text"] = "\n\n".join(paras)
        item["prompt_html"] = sanitize_structural_html("\n\n".join(paras))
        item["options"] = paras
        item["format_meta"] = build_format_meta("pte_core", section, option_style="reorder", extra={"paragraph_count": len(paras)})
        return item

    if section in ("r_mc_multiple", "r_mc_single", "l_mc_multiple", "l_mc_single"):
        # Handle Answer: ... ###Transcript: ... in Listening MC items
        ans_str = str(ans_raw or "")
        if "###" in ans_str:
            a_parts = ans_str.split("###", 1)
            item["answer_key"] = a_parts[0].replace("Answer:", "").strip()
            t_part = _clean_delimiters(a_parts[1].replace("Transcript:", ""))
            if t_part:
                item["transcript"] = t_part
        # Strip [options] marker before splitting by ### so Option A is never stuck to passage body
        q_norm = re.sub(r"\s*\[options\]\s*", "###", q_raw, flags=re.I)
        parts = [_clean_delimiters(p) for p in re.split(r"###+", q_norm) if p.strip()]
        opt_style = "checkbox" if section.endswith("_multiple") else "radio"
        raw_opts = [p for p in parts if re.match(r"^[A-G][\)\.\:]\s+", p)]
        body = [p for p in parts if not re.match(r"^[A-G][\)\.\:]\s+", p)]
        full_body = "\n\n".join(body) if body else _clean_delimiters(q_norm)
        passage_part, q_stem = split_passage_and_question(full_body)
        item["prompt_text"] = full_body
        if passage_part:
            item["passage_text"] = passage_part
        item["prompt_html"] = sanitize_structural_html(full_body)
        if raw_opts:
            item["options"] = normalize_options(raw_opts, option_style=opt_style)
        else:
            inline_opts = re.findall(r"(?:^|\n)([A-G][\)\.]\s+[^\n]+)", item["prompt_text"])
            if len(inline_opts) >= 3:
                item["options"] = normalize_options([o.strip() for o in inline_opts], option_style=opt_style)
        item["format_meta"] = build_format_meta(
            "pte_core",
            section,
            option_style=opt_style,
            extra={"question_stem": q_stem if passage_part else None},
        )
        return item

    if section == "select_missing_word":
        # Answer often has "Answer:\nA###Transcript:\n..."
        ans_str = str(ans_raw or "")
        if "###" in ans_str:
            a_parts = ans_str.split("###", 1)
            item["answer_key"] = a_parts[0].replace("Answer:", "").strip()
            item["transcript"] = _clean_delimiters(a_parts[1].replace("Transcript:", ""))
        parts = [_clean_delimiters(p) for p in re.split(r"###+", q_raw) if p.strip()]
        raw_opts = [p for p in parts if re.match(r"^[A-F][\)\.\:]\s+", p)]
        item["prompt_text"] = item["instruction_text"] or "Listen to the recording. At the end, the last word or phrase has been replaced by a beep. Select the correct option."
        item["options"] = normalize_options(raw_opts if raw_opts else parts, option_style="radio")
        return item

    if section == "summarize_spoken_text":
        clean_t = _clean_delimiters(q_raw)
        item["prompt_text"] = item["instruction_text"] or "You will hear a short talk. Write a summary for a fellow listener in 20 to 30 words. You have 8 minutes."
        item["transcript"] = clean_t
        return item

    if section == "highlight_incorrect_words":
        clean_t = _clean_delimiters(q_raw)
        pairs = re.findall(r"([A-Za-z0-9\-']+)\s*\(Answer:\s*([^\)]+)\)", clean_t)
        if pairs:
            item["answer_key"] = [f"{w} -> {c.strip()}" for w, c in pairs]
        shown_text = re.sub(r"\s*\(Answer:\s*[^\)]+\)", "", clean_t)
        spoken_text = re.sub(r"([A-Za-z0-9\-']+)\s*\(Answer:\s*([^\)]+)\)", lambda m: m.group(2).strip(), clean_t)
        item["prompt_text"] = shown_text
        item["passage_text"] = shown_text
        item["prompt_html"] = sanitize_structural_html(shown_text)
        item["transcript"] = spoken_text
        return item

    # respond_to_situation, summarize_written_text, write_email
    cleaned_body = _clean_delimiters(q_raw)
    item["prompt_text"] = cleaned_body
    item["passage_text"] = cleaned_body if section == "summarize_written_text" else None
    item["prompt_html"] = sanitize_structural_html(q_raw if "<" in q_raw else cleaned_body)
    if section == "respond_to_situation":
        item["transcript"] = cleaned_body
    return item


async def crawl_pteking_sitemap(
    client: httpx.AsyncClient,
    per_section_limit: int = 100,
    download_media_files: bool = True,
) -> Dict[str, Any]:
    """Crawl verified PTE Core sections from pteking.com/sitemap.xml.

    per_section_limit=0 means unlimited (crawl every available PTE Core URL in the sitemap).
    """
    resp = await client.get("https://pteking.com/sitemap.xml")
    if resp.status_code != 200:
        return {
            "pages_fetched": 1,
            "questions_added": 0,
            "duplicates_skipped": 0,
            "rejected_non_standard": 0,
            "media_downloaded": 0,
            "logs": [{"source": "PTEKing Sitemap", "url": "https://pteking.com/sitemap.xml", "status": f"HTTP {resp.status_code}"}],
        }

    all_locs = re.findall(r"<loc>(https://pteking\.com/[^<]+)</loc>", resp.text)
    selected: List[Tuple[str, str]] = []
    counts: Dict[str, int] = {sec: 0 for sec in PTEKING_CORE_PREFIX_MAP.values()}
    unlimited = per_section_limit <= 0

    for loc in all_locs:
        for prefix, sec in PTEKING_CORE_PREFIX_MAP.items():
            if f"/{prefix}" in loc and not loc.rstrip("/").endswith("/list"):
                if unlimited or counts[sec] < per_section_limit:
                    selected.append((loc, sec))
                    counts[sec] += 1
                break

    # Also include ID-based audio tasks (Write from Dictation, Repeat Sentence, Answer Short Question)
    id_limit = 40 if unlimited else min(per_section_limit, 40)
    for i in range(1, id_limit + 1):
        selected.append((f"https://pteking.com/listening/write-from-dictation/{i}", "write_from_dictation"))
        selected.append((f"https://pteking.com/speaking/repeat-sentence/{i}", "repeat_sentence"))
        selected.append((f"https://pteking.com/speaking/answer-short-question/{i}", "answer_short_question"))

    pages_fetched = 1
    questions_added = 0
    duplicates_skipped = 0
    rejected_non_standard = 0
    media_downloaded = 0
    logs: List[Dict[str, Any]] = []

    sem = asyncio.Semaphore(8)

    async def fetch_one(url: str, sec: str) -> Tuple[str, str, Optional[str], int]:
        async with sem:
            try:
                r = await client.get(url)
                return url, sec, r.text if r.status_code == 200 else None, r.status_code
            except Exception:
                return url, sec, None, 0

    # Process in polite chunks of 50 so DB saves incrementally
    chunk_size = 50
    for start in range(0, len(selected), chunk_size):
        chunk = selected[start : start + chunk_size]
        results = await asyncio.gather(*(fetch_one(u, s) for u, s in chunk))

        for url, sec, html, status in results:
            pages_fetched += 1
            if not html:
                continue
            raw_item = _parse_pteking_page(html, url, sec)
            if not raw_item:
                rejected_non_standard += 1
                continue

            enriched = classify_question(raw_item)
            ok, _reason = validate_pte_core_question(enriched)
            if not ok:
                rejected_non_standard += 1
                continue

            if download_media_files and enriched.get("image_source_url"):
                saved_img = await download_media(client, enriched["image_source_url"], "image")
                if saved_img:
                    enriched["image_path"] = saved_img
                    media_downloaded += 1
                elif sec == "describe_image":
                    rejected_non_standard += 1
                    continue

            if download_media_files and enriched.get("audio_source_url"):
                saved_aud = await download_media(client, enriched["audio_source_url"], "audio")
                if saved_aud:
                    enriched["audio_path"] = saved_aud
                    media_downloaded += 1

            _qid, is_new = upsert_question(enriched)
            if is_new:
                questions_added += 1
            else:
                duplicates_skipped += 1

    logs.append(
        {
            "source": "PTEKing Real Exam Bank (Sitemap)",
            "url": "https://pteking.com/sitemap.xml",
            "status": f"OK — fetched {len(selected)} PTE Core pages, added {questions_added}, dup {duplicates_skipped}, rejected {rejected_non_standard}, charts {media_downloaded}",
        }
    )

    return {
        "pages_fetched": pages_fetched,
        "questions_added": questions_added,
        "duplicates_skipped": duplicates_skipped,
        "rejected_non_standard": rejected_non_standard,
        "media_downloaded": media_downloaded,
        "logs": logs,
    }
