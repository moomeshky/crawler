"""PTE Core Specialist Classifier & Pearson Standard Evaluator.

Automatically classifies crawled PTE Core items into:
- Official PTE Core skill & section (19 scored tasks + Personal Intro)
- Difficulty level (easy / medium / hard)
- Exam probability (low / medium / high / very_high)
- Historical frequency tier & count
- Validity against Pearson PTE Core standards (official_verified / high_standard / moderate_standard / needs_review)
"""

import re
from typing import Any, Dict, Optional, Tuple
from app.exams import get_exam, get_sections
from app.pte_taxonomy import SECTIONS


OFFICIAL_DOMAINS = (
    "pearsonpte.com",
    "pearson.com",
    "pteacademic.com",
)

HIGH_FREQ_KEYWORDS = (
    "prediction", "high frequency", "repeated", "real exam", "most repeated",
    "weekly prediction", "exam memories", "recent exam", "actual test",
)


def detect_section(
    text: str,
    url: str = "",
    hint_section: Optional[str] = None,
    exam_type: str = "pte_core",
) -> Tuple[str, str]:
    """Detect (skill, section) from hint, URL, or text content for any supported exam."""
    exam_sections = get_sections(exam_type)
    if hint_section and hint_section in exam_sections:
        return exam_sections[hint_section]["skill"], hint_section

    combined = f"{url} {text}".lower()

    if exam_type != "pte_core":
        for sec_code, sec_meta in exam_sections.items():
            if any(kw in combined for kw in sec_meta.get("keywords", ())):
                return sec_meta["skill"], sec_code
        first_sec = next(iter(exam_sections.values()))
        return first_sec["skill"], first_sec["code"]

    # Check most specific PTE Core phrases first
    ordered_checks = [
        ("respond_to_situation", ["respond to a situation", "respond to situation", "rts", "what would you say to"]),
        ("write_email", ["write email", "write an email", "email writing", "dear ", "write a formal email", "write an informal email"]),
        ("summarize_written_text", ["summarize written text", "summarise written text", "read the passage below and summarize", "swt"]),
        ("summarize_spoken_text", ["summarize spoken text", "summarise spoken text", "sst"]),
        ("write_from_dictation", ["write from dictation", "wfd", "dictation"]),
        ("highlight_incorrect_words", ["highlight incorrect words", "hiw"]),
        ("select_missing_word", ["select missing word", "smw", "beep"]),
        ("rw_fill_in_blanks", ["reading & writing: fill in the blanks", "reading and writing fill in the blanks", "rw-fib", "rw fib"]),
        ("r_fill_in_blanks", ["reading: fill in the blanks", "reading fill in the blanks", "r-fib", "drag and drop"]),
        ("l_fill_in_blanks", ["listening: fill in the blanks", "listening fill in the blanks", "l-fib"]),
        ("reorder_paragraphs", ["re-order paragraphs", "reorder paragraphs", "re-order paragraph", "reorder paragraph"]),
        ("describe_image", ["describe image", "describe the image", "bar chart", "pie chart", "line graph", "flow chart", "process diagram"]),
        ("repeat_sentence", ["repeat sentence", "repeat the sentence"]),
        ("answer_short_question", ["answer short question", "asq"]),
        ("read_aloud", ["read aloud", "read the text aloud", "reading aloud"]),
        ("l_mc_multiple", ["listening multiple choice multiple", "l-mcma"]),
        ("l_mc_single", ["listening multiple choice single", "l-mcsa"]),
        ("r_mc_multiple", ["multiple choice, multiple answers", "choose multiple answers", "mcma"]),
        ("r_mc_single", ["multiple choice, single answer", "choose single answer", "mcsa"]),
        ("personal_introduction", ["personal introduction"]),
    ]

    for sec_code, patterns in ordered_checks:
        if any(p in combined for p in patterns):
            return SECTIONS[sec_code]["skill"], sec_code

    return "speaking", "read_aloud"


def estimate_difficulty(text: str, section: str) -> str:
    """Estimate difficulty using lexical complexity, word count, and sentence structure."""
    words = re.findall(r"[A-Za-zÀ-ÿœæ]+", text or "")
    if not words:
        return "medium"

    word_count = len(words)
    avg_word_len = sum(len(w) for w in words) / max(1, word_count)
    long_words_ratio = sum(1 for w in words if len(w) >= 8) / max(1, word_count)

    score = 0
    if avg_word_len >= 5.5:
        score += 2
    elif avg_word_len >= 4.7:
        score += 1

    if long_words_ratio >= 0.22:
        score += 2
    elif long_words_ratio >= 0.13:
        score += 1

    if section in ("repeat_sentence", "write_from_dictation"):
        if word_count >= 13:
            score += 2
        elif word_count >= 10:
            score += 1
    elif section in ("read_aloud", "respond_to_situation"):
        if word_count >= 52:
            score += 1
    elif section in ("summarize_written_text", "rw_fill_in_blanks", "r_mc_multiple", "r_mc_single"):
        if word_count >= 160:
            score += 1

    if score >= 4:
        return "hard"
    if score <= 1:
        return "easy"
    return "medium"


def evaluate_validity(
    section: str,
    prompt_text: str,
    source_url: Optional[str] = None,
    appeared_in_official_exam: bool = False,
    has_media: bool = False,
    exam_type: str = "pte_core",
) -> Tuple[str, int, bool]:
    """Evaluate question validity against official exam standards.

    Returns (validity_code, validity_score_0_100, appeared_in_official_exam).
    """
    url_lower = (source_url or "").lower()
    official_domains = get_exam(exam_type).get("official_domains", OFFICIAL_DOMAINS)
    is_official_domain = any(dom in url_lower for dom in official_domains)

    if appeared_in_official_exam and (is_official_domain or (exam_type == "celpip")):
        return "official_verified", 100, True

    sec_meta = get_sections(exam_type).get(section, {})
    std = sec_meta.get("pearson_standard", {})
    words = re.findall(r"[A-Za-z0-9À-ÿœæ']+", prompt_text or "")
    word_count = len(words)

    score = 65  # Baseline for structured PTE Core question

    min_w = std.get("prompt_words_min")
    max_w = std.get("prompt_words_max")
    if min_w is not None and max_w is not None:
        if min_w <= word_count <= max_w:
            score += 25
        elif word_count >= int(min_w * 0.6) and word_count <= int(max_w * 1.4):
            score += 12
        else:
            score -= 15
    elif has_media:
        score += 25

    # PTE Core specific format bonuses
    if section == "write_email" and ("email" in prompt_text.lower() or "write" in prompt_text.lower()):
        score += 5
    if section == "respond_to_situation" and ("?" in prompt_text or "situation" in prompt_text.lower()):
        score += 5

    score = max(10, min(95, score))
    if score >= 82:
        return "high_standard", score, False
    if score >= 55:
        return "moderate_standard", score, False
    return "needs_review", score, False


def classify_question(raw: Dict[str, Any]) -> Dict[str, Any]:
    """Enrich a raw crawled/captured question dictionary with full exam classifications."""
    exam_type = (raw.get("exam_type") or "pte_core").strip()
    exam_sections = get_sections(exam_type)
    prompt_text = (raw.get("prompt_text") or "").strip()
    transcript = (raw.get("transcript") or "").strip() or None
    source_url = raw.get("source_url") or ""
    title = (raw.get("title") or "").strip()

    skill, section = detect_section(
        text=f"{title} {prompt_text} {transcript or ''}",
        url=source_url,
        hint_section=raw.get("section"),
        exam_type=exam_type,
    )
    if raw.get("skill") and raw.get("section") in exam_sections:
        skill = exam_sections[raw["section"]]["skill"]

    eval_text = prompt_text or transcript or title
    difficulty = raw.get("difficulty") or estimate_difficulty(eval_text, section)

    has_media = bool(raw.get("image_path") or raw.get("audio_path") or raw.get("image_source_url") or raw.get("audio_source_url"))
    url_lower = source_url.lower()
    official_domains = get_exam(exam_type).get("official_domains", OFFICIAL_DOMAINS)
    is_official_domain = any(dom in url_lower for dom in official_domains)
    src_low = (raw.get("source_name") or "").lower()
    is_official_bank = "pearson pte core official" in src_low
    is_celpip_golden = exam_type == "celpip" and (
        "celpip golden" in title.lower() or "celpiphub golden" in src_low
    )
    appeared = bool(raw.get("appeared_in_official_exam", False)) and (
        is_official_domain or is_official_bank or is_celpip_golden
    )

    combined_meta = f"{title} {raw.get('source_name', '')} {' '.join(raw.get('tags') or [])} {source_url}".lower()
    if (is_official_domain and is_official_bank) or is_celpip_golden:
        appeared = True

    validity, validity_score, appeared = evaluate_validity(
        section=section,
        prompt_text=eval_text,
        source_url=source_url,
        appeared_in_official_exam=appeared,
        has_media=has_media,
        exam_type=exam_type,
    )
    if raw.get("validity"):
        validity = raw["validity"]
    if raw.get("validity_score"):
        validity_score = int(raw["validity_score"])

    hist_count = int(raw.get("historical_count") or 0)
    freq_tier = raw.get("frequency_tier")
    if not freq_tier:
        if "insider" in combined_meta:
            freq_tier = "very_frequent"
        elif hist_count >= 15:
            freq_tier = "very_frequent"
        elif hist_count >= 7:
            freq_tier = "frequent"
        elif hist_count >= 3:
            freq_tier = "occasional"
        elif hist_count >= 1:
            freq_tier = "rare"
        else:
            freq_tier = "unknown"

    prob = raw.get("exam_probability")
    if not prob:
        if freq_tier == "very_frequent" or "insider" in combined_meta or any(k in combined_meta for k in HIGH_FREQ_KEYWORDS):
            prob = "very_high"
        elif freq_tier == "frequent" or appeared:
            prob = "high"
        elif freq_tier == "occasional":
            prob = "medium"
        else:
            prob = "medium"

    media_type = raw.get("media_type")
    if not media_type:
        if raw.get("image_path") or raw.get("image_source_url"):
            media_type = "image"
        elif raw.get("audio_path") or raw.get("audio_source_url"):
            media_type = "audio"
        else:
            media_type = exam_sections.get(section, {}).get("media_type", "text")

    enriched = dict(raw)
    enriched.update(
        {
            "exam_type": exam_type,
            "skill": skill,
            "section": section,
            "media_type": media_type,
            "difficulty": difficulty,
            "exam_probability": prob,
            "frequency_tier": freq_tier,
            "historical_count": hist_count,
            "validity": validity,
            "validity_score": validity_score,
            "appeared_in_official_exam": appeared,
        }
    )
    return enriched
