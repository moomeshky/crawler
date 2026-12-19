"""Parser & Ingestor for CELPIPHub (celpiphub.com) Listening, Reading, Writing, and Speaking HTML pages."""

import re
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup

from app.classifier import classify_question
from app.config import REQUEST_TIMEOUT, USER_AGENT
from app.crawler.format_utils import (
    build_format_meta,
    extract_formatted_text,
    get_official_instruction,
    sanitize_structural_html,
)
from app.crawler.media_store import download_media
from app.database import upsert_celpip_listening_question, upsert_mock_test, upsert_question
from app.exams import get_sections
from app.validator import validate_question

BASE_URL = "https://www.celpiphub.com"

# Map CELPIPHub part/task header text -> our CELPIP section code
HEADER_TO_SECTION: List[Tuple[str, str]] = [
    ("part 1: listening to problem solving", "celpip_l_part1"),
    ("part 2: listening to a daily life conversation", "celpip_l_part2"),
    ("part 3: listening for information", "celpip_l_part3"),
    ("part 4: listening to a news item", "celpip_l_part4"),
    ("part 5: listening to a discussion", "celpip_l_part5"),
    ("part 6: listening for viewpoints", "celpip_l_part6"),
    ("part 1: reading correspondence", "celpip_r_part1"),
    ("part 2: reading to apply a diagram", "celpip_r_part2"),
    ("part 3: reading for information", "celpip_r_part3"),
    ("part 4: reading for viewpoints", "celpip_r_part4"),
    ("writing task 1", "celpip_w_task1"),
    ("writing task 2", "celpip_w_task2"),
    ("speaking task 1", "celpip_s_task1"),
    ("speaking task 2", "celpip_s_task2"),
    ("speaking task 3", "celpip_s_task3"),
    ("speaking task 4", "celpip_s_task4"),
    ("speaking task 5", "celpip_s_task5"),
    ("speaking task 6", "celpip_s_task6"),
    ("speaking task 7", "celpip_s_task7"),
    ("speaking task 8", "celpip_s_task8"),
]


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip()


def _extract_paragraphs(el: Any) -> str:
    """Extract text while preserving real HTML <p>, <div>, <li>, and <br> paragraph breaks."""
    return extract_formatted_text(el)


def _detect_celpip_section(header_text: str, skill: str) -> Optional[str]:
    hl = (header_text or "").lower()
    for pat, sec in HEADER_TO_SECTION:
        if pat in hl:
            return sec
    # Fallback by skill + part/task number
    m = re.search(r"(?:part|task)\s*(\d+)", hl)
    if m:
        n = m.group(1)
        if skill == "listening" and f"celpip_l_part{n}" in get_sections("celpip"):
            return f"celpip_l_part{n}"
        if skill == "reading" and f"celpip_r_part{n}" in get_sections("celpip"):
            return f"celpip_r_part{n}"
        if skill == "writing" and f"celpip_w_task{n}" in get_sections("celpip"):
            return f"celpip_w_task{n}"
        if skill == "speaking" and f"celpip_s_task{n}" in get_sections("celpip"):
            return f"celpip_s_task{n}"
    return None


def _extract_celpiphub_items(
    html: str,
    page_url: str,
    test_label: str,
    skill: str,
) -> List[Dict[str, Any]]:
    """Parse all .tab elements from a CELPIPHub skill page into structured question dicts."""
    soup = BeautifulSoup(html, "html.parser")
    tabs = soup.select(".container.border.p-0.tab, .tab")
    if not tabs:
        return []

    items: List[Dict[str, Any]] = []
    is_golden = "celpip golden" in (test_label or "").lower()
    src_name = "CELPIPHub Golden (Official Past Exam)" if is_golden else "CELPIPHub Mad"
    part_audio: Dict[str, str] = {}
    part_video: Dict[str, str] = {}
    part_transcript: Dict[str, str] = {}
    part_passage: Dict[str, str] = {}
    part_image: Dict[str, str] = {}
    part_context_intro: Dict[str, str] = {}

    for idx, tab in enumerate(tabs):
        full_text = _clean(tab.get_text(" "))
        if not full_text:
            continue
        low = full_text.lower()

        # Skip pure overview / instructional video / test-instructions / end-of-test tabs
        if any(
            skip in low
            for skip in (
                "instructional video",
                "listening test instructions",
                "reading test instructions",
                "writing test instructions",
                "speaking test instructions",
                "end of the speaking test",
                "end of the writing test",
                "end of the reading test",
                "end of the listening test",
                "practice task",
                "this task is made up of three parts",
                "key - tips",
                "mad answer",
            )
        ):
            continue

        # Identify section from header/text
        header_el = tab.find(["h1", "h2", "h3", "h4", "h5", ".card-header"])
        header_txt = _clean(header_el.get_text(" ")) if header_el else full_text[:120]
        section = _detect_celpip_section(f"{header_txt} {full_text[:180]}", skill)
        if not section:
            continue

        # Collect active <audio> URLs (ignore hidden d-none / audio_ex_1..6 filler elements)
        audios: List[str] = []
        for aud_tag in tab.find_all("audio"):
            classes = aud_tag.get("class") or []
            aud_id = (aud_tag.get("id") or "").lower()
            if "d-none" in classes or aud_id.startswith("audio_ex_"):
                continue
            cand_srcs: List[str] = []
            if aud_tag.get("src"):
                cand_srcs.append(aud_tag["src"])
            for s in aud_tag.find_all("source", src=True):
                cand_srcs.append(s["src"])
            for src in cand_srcs:
                sl = src.lower()
                if ".mp3" in sl and "/ex_best/" not in sl and "ce_s_start_" not in sl and "ce_s_finish_" not in sl:
                    full_u = urljoin(BASE_URL, src)
                    if full_u not in audios:
                        audios.append(full_u)

        # Collect <video> URLs (e.g. Part 5 CE_L_vidio_sbo_1.mp4)
        videos: List[str] = []
        for vid_tag in tab.find_all("video"):
            cand_vids: List[str] = []
            if vid_tag.get("src"):
                cand_vids.append(vid_tag["src"])
            for s in vid_tag.find_all("source", src=True):
                cand_vids.append(s["src"])
            for src in cand_vids:
                sl = src.lower()
                if any(ext in sl for ext in (".mp4", ".webm", ".mov", ".m4v")):
                    full_v = urljoin(BASE_URL, src)
                    if full_v not in videos:
                        videos.append(full_v)

        # Separate radio-option images inside <label> from context/passage images
        label_imgs = set()
        for lbl in tab.find_all("label"):
            for img in lbl.find_all("img"):
                label_imgs.add(img)

        context_images: List[str] = [
            urljoin(BASE_URL, img.get("src"))
            for img in tab.find_all("img", src=True)
            if img not in label_imgs and "/video/" not in img.get("src", "").lower()
        ]
        images = context_images

        # Extract transcript if present ("Show Transcript ... This playbar will not appear")
        tr_match = re.search(
            r"Show Transcript\s*(.+?)(?:Show Answer|This playbar will not appear|Answer key|$)",
            full_text,
            flags=re.I,
        )
        tab_transcript = _clean(tr_match.group(1)) if tr_match else ""

        # If this tab is a listening conversation/news/video passage tab (no radio/select inputs)
        radios = tab.select("input[type='radio']")
        selects = tab.select("select")
        textareas = tab.select("textarea")

        if skill == "listening" and not radios and not selects:
            if audios:
                part_audio[section] = audios[0]
            if videos:
                part_video[section] = videos[0]
            if tab_transcript:
                part_transcript[section] = tab_transcript
            if context_images:
                part_image[section] = context_images[0]
            # Capture scenario intro sentence (e.g. "You will hear a conversation between...")
            if not audios and not videos:
                intro_clean = re.sub(
                    r"(Practice Test.*?NEXT|Time remaining:.*?(?:minutes|seconds)|Answer key Reset Test Back|Listening Part\s*\d+[^.]*|Instructions)",
                    " ",
                    full_text,
                    flags=re.I,
                )
                intro_clean = _clean(intro_clean)
                if len(intro_clean.split()) >= 6 and "you will hear" in intro_clean.lower():
                    part_context_intro[section] = intro_clean
            continue

        # --- LISTENING QUESTIONS ---
        if skill == "listening":
            if radios:
                opts: List[Any] = []
                for r_inp in radios:
                    lbl = tab.find("label", attrs={"for": r_inp.get("id")}) if r_inp.get("id") else r_inp.parent
                    opt_val = str(r_inp.get("value") or (len(opts) + 1))
                    opt_img = lbl.find("img", src=True) if lbl else None
                    opt_txt = _clean(lbl.get_text(" ")) if lbl else ""
                    if opt_img:
                        opts.append(
                            {
                                "label": f"Option {opt_val}",
                                "image_source_url": urljoin(BASE_URL, opt_img.get("src")),
                                "text": opt_txt or f"Option {opt_val}",
                            }
                        )
                    elif opt_txt:
                        opts.append(f"{opt_val}) {opt_txt}")

                ans_m = re.search(r"The correct option is:\s*(\d+)", full_text, flags=re.I)
                ans_key = ans_m.group(1) if ans_m else None
                items.append(
                    {
                        "exam_type": "celpip",
                        "title": f"[{get_sections('celpip')[section]['short_code']}] {test_label} — Q{idx}",
                        "skill": "listening",
                        "section": section,
                        "media_type": "audio",
                        "prompt_text": "",
                        "instruction_text": part_context_intro.get(section) or get_official_instruction(section),
                        "format_meta": build_format_meta(
                            "celpip",
                            section,
                            option_style="image_radio" if any(isinstance(o, dict) and o.get("image_source_url") for o in opts) else "radio",
                        ),
                        "transcript": part_transcript.get(section) or None,
                        "question_transcript": tab_transcript or None,
                        "options": opts if opts else None,
                        "answer_key": ans_key,
                        "passage_audio_source_url": part_audio.get(section),
                        "audio_source_url": audios[0] if audios else None,
                        "image_source_url": context_images[0] if context_images else part_image.get(section),
                        "appeared_in_official_exam": is_golden,
                        "source_name": src_name,
                        "source_url": page_url,
                        "tags": ["celpip", "celpiphub", test_label],
                    }
                )
            elif selects:
                opts_list: List[Dict[str, Any]] = []
                for s_idx, sel in enumerate(selects, start=1):
                    choices = [_clean(o.get_text(" ")) for o in sel.find_all("option") if _clean(o.get_text(" "))]
                    if choices:
                        opts_list.append({"question": s_idx, "choices": choices})

                ans_matches = re.findall(r"The correct option is:\s*(\d+)", full_text, flags=re.I)
                tab_clone = BeautifulSoup(str(tab), "html.parser")
                for sel in tab_clone.select("select"):
                    sel.replace_with(" [___] ")
                raw_body = _clean(tab_clone.get_text(" "))
                clean_body = re.sub(
                    r"(Practice Test.*?NEXT|Time remaining:.*?(?:minutes|seconds)|Answer key Reset Test Back|Show Transcript.*$|Show Answer|The correct option is:\s*\d+)",
                    "",
                    raw_body,
                    flags=re.I,
                )

                is_part5 = section == "celpip_l_part5"
                vid_url = (part_video.get(section) or (videos[0] if videos else None)) if is_part5 else None
                p_aud_url = part_audio.get(section) or (audios[0] if (audios and not is_part5) else None)
                q_aud_url = None if is_part5 else p_aud_url

                items.append(
                    {
                        "exam_type": "celpip",
                        "title": f"[{get_sections('celpip')[section]['short_code']}] {test_label} — Set #{idx}",
                        "skill": "listening",
                        "section": section,
                        "media_type": "video" if (is_part5 and vid_url) else "audio",
                        "prompt_text": _clean(clean_body)[:2200],
                        "instruction_text": part_context_intro.get(section) or get_official_instruction(section),
                        "format_meta": build_format_meta("celpip", section, option_style="dropdown"),
                        "transcript": part_transcript.get(section) or tab_transcript or None,
                        "options": opts_list if opts_list else None,
                        "answer_key": ans_matches if ans_matches else None,
                        "passage_audio_source_url": p_aud_url,
                        "audio_source_url": q_aud_url,
                        "video_source_url": vid_url,
                        "appeared_in_official_exam": is_golden,
                        "source_name": src_name,
                        "source_url": page_url,
                        "tags": ["celpip", "celpiphub", test_label],
                    }
                )
            continue

        # --- READING ---
        if skill == "reading":
            opts_list = []
            for s_idx, sel in enumerate(selects, start=1):
                choices = [_clean(o.get_text(" ")) for o in sel.find_all("option") if _clean(o.get_text(" "))]
                if choices:
                    opts_list.append({"question": s_idx, "choices": choices})
            # Extract all Reading answer keys ("The correct option is: X" where X is 1..4 or A..E)
            reading_ans = re.findall(r"The correct option is:\s*([A-E]|\d+)", full_text, flags=re.I)
            # Extract passage + questions while preserving authentic HTML paragraph breaks (no 3500-char truncation!)
            para_text = _extract_paragraphs(tab)
            clean_body = re.sub(
                r"(Practice Test.*?NEXT|Time remaining:.*?(?:minutes|seconds)|Answer key\s*Reset Test\s*Back)",
                "",
                para_text,
                flags=re.I,
            )
            clean_body = re.sub(r"\n{3,}", "\n\n", clean_body).strip()
            if len(clean_body.split()) < 15 and not images:
                continue
            items.append(
                {
                    "exam_type": "celpip",
                    "title": f"[{get_sections('celpip')[section]['short_code']}] {test_label} — Reading #{idx}",
                    "skill": "reading",
                    "section": section,
                    "media_type": "image" if (section == "celpip_r_part2" and images) else "text",
                    "prompt_text": clean_body[:16000],
                    "instruction_text": get_official_instruction(section),
                    "passage_text": clean_body[:16000],
                    "prompt_html": sanitize_structural_html(tab),
                    "format_meta": build_format_meta("celpip", section, option_style="dropdown"),
                    "options": opts_list if opts_list else None,
                    "answer_key": reading_ans if reading_ans else None,
                    "image_source_url": images[0] if images else None,
                    "appeared_in_official_exam": is_golden,
                    "source_name": src_name,
                    "source_url": page_url,
                    "tags": ["celpip", "celpiphub", test_label],
                }
            )
            continue

        # --- WRITING ---
        if skill == "writing" and (textareas or "write" in low):
            # Preserve paragraph breaks and bullet points from Writing prompts & sample responses
            para_full = _extract_paragraphs(tab)
            body = re.split(r"Saved Words:\s*\d+", para_full, maxsplit=1, flags=re.I)[0]
            body = re.sub(
                r"(Practice Test.*?NEXT|Time remaining:.*?(?:minutes|seconds)|Click here to view sample responses\.|Read the following information\.)",
                "",
                body,
                flags=re.I,
            )
            body = re.sub(r"\n{3,}", "\n\n", body).strip()
            sample_part = ""
            if "Saved Words:" in para_full:
                after = re.split(r"Saved Words:\s*\d+", para_full, maxsplit=1, flags=re.I)[1]
                after = re.split(r"\*NOTE:|AI Correction", after, maxsplit=1, flags=re.I)[0]
                sample_part = re.sub(r"\n{3,}", "\n\n", after).strip()
            if len(body.split()) < 15:
                continue
            items.append(
                {
                    "exam_type": "celpip",
                    "title": f"[{get_sections('celpip')[section]['short_code']}] {test_label} — Writing",
                    "skill": "writing",
                    "section": section,
                    "media_type": "text",
                    "prompt_text": body[:2500],
                    "instruction_text": get_official_instruction(section),
                    "prompt_html": sanitize_structural_html(body),
                    "format_meta": build_format_meta("celpip", section, option_style="open_writing"),
                    "answer_key": sample_part[:2500] if len(sample_part.split()) >= 20 else None,
                    "appeared_in_official_exam": is_golden,
                    "source_name": src_name,
                    "source_url": page_url,
                    "tags": ["celpip", "celpiphub", test_label],
                }
            )
            continue

        # --- SPEAKING ---
        if skill == "speaking":
            para_full = _extract_paragraphs(tab)
            body = re.split(r"Preparation Time\s*\d+|Start Recording", para_full, maxsplit=1, flags=re.I)[0]
            body = re.sub(
                r"(Practice Test.*?NEXT|Preparation:\s*\d+\s*seconds|Recording:\s*\d+\s*seconds|NEXT)",
                "",
                body,
                flags=re.I,
            )
            body = re.sub(r"\n{3,}", "\n\n", body).strip()
            if len(body.split()) < 8 and not images:
                continue
            items.append(
                {
                    "exam_type": "celpip",
                    "title": f"[{get_sections('celpip')[section]['short_code']}] {test_label} — Speaking",
                    "skill": "speaking",
                    "section": section,
                    "media_type": "image" if images else "text",
                    "prompt_text": body[:2200],
                    "instruction_text": get_official_instruction(section),
                    "prompt_html": sanitize_structural_html(body),
                    "format_meta": build_format_meta("celpip", section, option_style="audio_record"),
                    "image_source_url": images[0] if images else None,
                    "appeared_in_official_exam": is_golden,
                    "source_name": src_name,
                    "source_url": page_url,
                    "tags": ["celpip", "celpiphub", test_label],
                }
            )

    return items




def _normalize_celpip_mock_label(raw_label: str) -> str:
    """Normalize a CELPIP test label into a canonical mock-set title.

    Strips per-skill/per-task/per-part suffixes so Listening, Reading, Writing,
    and Speaking pages for the same Set/Test merge into a single mock_tests row.
    """
    label = re.sub(r"\s+", " ", (raw_label or "")).strip()
    if not label:
        return ""

    # Canonical form for "CELPIP Golden — Set X Test Y ..."
    m_set = re.search(r"\bset\s*(\d+)\s*(?:[-–—:,]?\s*test\s*([a-z0-9]+))?", label, flags=re.I)
    if m_set:
        set_num = m_set.group(1)
        test_var = m_set.group(2).upper() if m_set.group(2) else ""
        if "celpip golden" in label.lower():
            return f"CELPIP Golden — Set {set_num} Test {test_var}".strip() if test_var else f"CELPIP Golden — Set {set_num}"
        if "celpip" in label.lower():
            return f"CELPIP — Set {set_num} Test {test_var}".strip() if test_var else f"CELPIP — Set {set_num}"

    # Strip trailing skill / task / part / practice suffixes
    cleaned = re.sub(
        r"\s*(?:[-–—:|/\(]+\s*)?(?:listening|reading|writing|speaking|task\s*\d+|part\s*\d+|practice(?:\s*test)?|mock\s*test|full\s*test|sample)\b.*$",
        "",
        label,
        flags=re.I,
    ).strip(" -–—:|/")
    return cleaned or label


async def ingest_celpiphub_page(
    html: str,
    page_url: str,
    test_label: str,
    skill: str,
    download_media_files: bool = True,
) -> Dict[str, Any]:
    """Parse, validate, download media, and dual-store a CELPIPHub page into DB + Mock Test."""
    raw_items = _extract_celpiphub_items(html=html, page_url=page_url, test_label=test_label, skill=skill)
    added = 0
    duplicates = 0
    rejected = 0
    media_saved = 0
    qids: List[int] = []

    if download_media_files and raw_items:
        url_cache: Dict[Tuple[str, str, bool], Optional[str]] = {}

        async def _cached_dl(
            client: httpx.AsyncClient, url: Optional[str], kind: str, allow_small: bool = False
        ) -> Optional[str]:
            if not url:
                return None
            key = (url, kind, allow_small)
            if key not in url_cache:
                url_cache[key] = await download_media(client, url, kind, allow_small_image=allow_small)
            return url_cache[key]

        async with httpx.AsyncClient(
            headers={"User-Agent": USER_AGENT},
            timeout=REQUEST_TIMEOUT,
            follow_redirects=True,
        ) as client:
            for item in raw_items:
                enriched = classify_question(item)
                ok, _ = validate_question(enriched)
                if not ok:
                    rejected += 1
                    continue

                saved_img = await _cached_dl(client, enriched.get("image_source_url"), "image")
                if saved_img:
                    enriched["image_path"] = saved_img
                    media_saved += 1

                saved_p_aud = await _cached_dl(client, enriched.get("passage_audio_source_url"), "audio")
                if saved_p_aud:
                    enriched["passage_audio_path"] = saved_p_aud
                    media_saved += 1

                saved_aud = await _cached_dl(client, enriched.get("audio_source_url"), "audio")
                if saved_aud:
                    enriched["audio_path"] = saved_aud
                    media_saved += 1

                saved_vid = await _cached_dl(client, enriched.get("video_source_url"), "video")
                if saved_vid:
                    enriched["video_path"] = saved_vid
                    media_saved += 1

                if isinstance(enriched.get("options"), list):
                    for opt in enriched["options"]:
                        if isinstance(opt, dict) and opt.get("image_source_url"):
                            saved_opt_img = await _cached_dl(client, opt["image_source_url"], "image", True)
                            if saved_opt_img:
                                opt["image_path"] = saved_opt_img
                                media_saved += 1

                if enriched.get("skill") == "listening":
                    qid, is_new = upsert_celpip_listening_question(enriched)
                else:
                    qid, is_new = upsert_question(enriched)
                qids.append(qid)
                if is_new:
                    added += 1
                else:
                    duplicates += 1
    else:
        for item in raw_items:
            enriched = classify_question(item)
            ok, _ = validate_question(enriched)
            if not ok:
                rejected += 1
                continue
            if enriched.get("skill") == "listening":
                qid, is_new = upsert_celpip_listening_question(enriched)
            else:
                qid, is_new = upsert_question(enriched)
            qids.append(qid)
            if is_new:
                added += 1
            else:
                duplicates += 1

    # Dual-store into a single canonical Mock Test grouped by normalized set label
    # (prevents splitting Listening/Reading/Writing/Speaking pages into separate mock_tests rows)
    canonical_label = _normalize_celpip_mock_label(test_label)
    if qids and canonical_label:
        is_golden = "celpip golden" in canonical_label.lower()
        upsert_mock_test(
            title=canonical_label,
            description=f"CELPIP Practice Test crawled from CELPIPHub ({page_url})",
            source_name="CELPIPHub Golden (Official Past Exam)" if is_golden else "CELPIPHub Mad",
            source_url=page_url,
            is_official=is_golden,
            question_ids=qids,
            duration_minutes=180,
            exam_type="celpip",
        )

    return {
        "parsed": len(raw_items),
        "added": added,
        "duplicates": duplicates,
        "rejected": rejected,
        "media_saved": media_saved,
    }