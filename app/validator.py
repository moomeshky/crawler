"""Strict Pearson PTE Core Pre-Insertion Quality Gate & Validator.

Ensures that ONLY genuine, Pearson-standard PTE Core exam questions enter the database.
Rejects exam instructions, scoring guides, study plans, common mistakes lists, blog articles,
marketing banners, IELTS/TOEFL/PTE-Academic-only items, non-chart photos, and malformed prompts.
"""

import re
from typing import Any, Dict, Tuple

from app.exams import get_sections
from app.pte_taxonomy import SECTIONS

# Hard-reject phrases in title, prompt, alt text, or URL (never valid PTE Core questions)
BLACKLIST_PHRASES = (
    # Other exams
    "ielts", "toefl", "duolingo", "celpip", "oet ", "gre ", "gmat",
    # Marketing / UI / blog chrome
    "fly with", "one free mock", "free mock test", "sign up", "log in", "login",
    "register now", "book your test", "download app", "download our", "subscribe",
    "privacy policy", "terms of service", "all rights reserved", "cookie",
    "founder", "testimonial", "years-of-impact", "partner-leaf", "official-partner",
    "avatar", "logo", "favicon", "spinner", "placeholder", "banner", "thumbnail",
    "let's practice", "predictive questions", "sample answers", "click here",
    "contact us", "about us", "pricing", "discount", "voucher",
    # Blog tutorial / coaching meta-text & exam instructions (explaining the test instead of BEING a question)
    "tips, template", "tips and tricks", "comprehensive guide", "complete guide",
    "mastering pte", "strategies, practice", "how to score", "scoring criteria",
    "scoring factors", "common mistakes", "daily 15-minute", "read aloud plan",
    "in this blog", "in this article", "in this guide", "in this task",
    "let us look at", "here is an example of a prompt", "you will see on test day",
    "an example of how to use", "4-step method", "write a good summary is set out",
    "student completing pte", "a computer screen showing", "hand holding a pen",
    "what is pte core", "how long is pte core", "pte core vs pte academic",
    "difference between pte", "is pte core easier", "clb score",
    "step 1:", "step 2:", "step 3:", "step 4:", "step 5:",
    "read the prompt carefully", "create your own mock", "scored mock",
    "mock test", "practice test", "practice platform", "question bank",
    "dream score", "scorecard", "ai-powered", "ai-based scoring", "review ai score",
    "timed read aloud attempts", "speak naturally without hesitations",
    "ignoring scenario details", "sounding robotic", "over- or under-reacting",
    "prompt length skills assessed", "no. of question",
    "gurully", "pte classes", "e2language", "alfapte", "apeuni",
    "our website provides", "start practicing", "boost your confidence",
    "exam-day stress", "coach-until-target", "we don't promise",
    "plan your email structure", "focused practice on weak areas",
    "what is pte read aloud", "understanding pte", "conclusion: excelling",
    "score weightage", "real exam conditions", "wear headphones", "keep the timer on",
)

# Phrases inside prompt_text or title that strongly indicate exam instructions / meta-tutorial prose
TUTORIAL_META_PATTERNS = (
    r"\bpte\b",
    r"\bpearson\b",
    r"\bmock\s+tests?\b",
    r"\bpractice\s+tests?\b",
    r"\bquestion\s+types?\b",
    r"\bscoring\s+(system|criteria|factors?)\b",
    r"\bcommon\s+mistakes\b",
    r"\buse\s+this\s+template\b",
    r"\bstep\s+\d+\s*:",
    r"\bpreparation\s+time\s*:",
    r"\brecording\s+time\s*:",
    r"\btask\s+format\b",
    r"\bin\s+this\s+task\b",
    r"\byour\s+response\s+should\s+be\s+\d+",
    r"\bprompt\s+length\b",
    r"\bskills\s+assessed\b",
    r"\bfluency\s*:\s*speak\b",
    r"\bpronunciation\s*:\s*clear\b",
    r"\b(read\s+aloud|write\s+email|repeat\s+sentence|respond\s+to\s+a\s+situation)\s+(task|format|plan|tips|mistakes)\b",
    # PTE Academic-only instructions that violate PTE Core rules (e.g., SWT 5-75 words or SST 50-70 words or WE 80-120 words)
    r"\b5\s*(to|\-|–|—)\s*75\s+words\b",
    r"\b50\s*(to|\-|–|—)\s*70\s+words\b",
    r"\b80\s*(to|\-|–|—)\s*120\s+words\b",
)

# Valid visual data types for PTE Core Describe Image
DESCRIBE_IMAGE_VALID_KEYWORDS = (
    "bar chart", "bar graph", "line graph", "line chart", "pie chart",
    "table", "map", "process", "flowchart", "flow chart", "diagram",
    "cycle", "floor plan", "schedule", "timeline", "trend", "trends",
    "statistics", "percentage", "population", "commute", "borrowing",
    "sales", "consumption", "production", "temperature", "rainfall",
    "expenditure", "budget", "market share", "energy", "transport",
    "comparison", "distribution", "growth", "survey", "data",
)

# Non-standard Describe Image titles/subjects (random photos without charts/diagrams/maps/tables)
DESCRIBE_IMAGE_INVALID_SUBJECTS = (
    "[di] girl", "small cabin", "skyscraper&temple", "skyscraper & temple",
    "london fleet street", "covid testing", "tree ring (#37)",
)


def _word_count(text: str) -> int:
    cleaned = re.sub(r"\[options\].*$", "", text or "", flags=re.S | re.I)
    return len(re.findall(r"[A-Za-z0-9']+", cleaned))


def _english_ratio(text: str) -> float:
    letters = re.findall(r"[A-Za-z]", text or "")
    non_space = re.findall(r"\S", text or "")
    if not non_space:
        return 0.0
    return len(letters) / max(1, len(non_space))


def validate_pte_core_question(item: Dict[str, Any]) -> Tuple[bool, str]:
    """Return (is_valid, reason). Only items returning (True, 'ok') may enter or remain in the DB."""
    section = (item.get("section") or "").strip()
    if section not in SECTIONS:
        return False, f"unknown_section:{section}"

    title = (item.get("title") or "").strip()
    prompt = (item.get("prompt_text") or "").strip()
    transcript = (item.get("transcript") or "").strip()
    options = item.get("options")
    answer_key = item.get("answer_key")
    img_path = item.get("image_path") or ""
    img_url = item.get("image_source_url") or ""
    aud_path = item.get("audio_path") or ""
    aud_url = item.get("audio_source_url") or ""

    combined_meta = f"{title} {img_url} {aud_url}".lower()
    combined_all = f"{title}\n{prompt}\n{transcript}".lower()

    # 1. Hard blacklist check across title, URL, and full prompt/transcript
    for bad in BLACKLIST_PHRASES:
        if bad in combined_meta or bad in combined_all:
            return False, f"blacklisted_phrase:{bad}"

    # 2. Reject tutorial/meta/exam-instruction prose
    for pat in TUTORIAL_META_PATTERNS:
        if re.search(pat, combined_all):
            return False, f"tutorial_meta_text:{pat}"

    # 3. English content requirement (PTE Core exam questions are strictly in English)
    primary_text = transcript if section in ("repeat_sentence", "write_from_dictation", "summarize_spoken_text") and transcript else prompt
    if primary_text and _english_ratio(primary_text) < 0.50:
        return False, "non_english_prompt"

    # Strip any raw [options] suffix before counting words
    prompt_body = re.sub(r"\[options\].*$", "", prompt, flags=re.S | re.I).strip()
    wc = _word_count(prompt_body)
    twc = _word_count(transcript)

    # 4. Strict per-section Pearson PTE Core structural & standard rules
    if section == "describe_image":
        if not (img_path or img_url):
            return False, "describe_image_missing_image"
        img_context = f"{title} {prompt} {img_url} {answer_key or ''}".lower()
        if any(bad_subj in img_context for bad_subj in DESCRIBE_IMAGE_INVALID_SUBJECTS):
            return False, "describe_image_non_chart_photo"
        if "this is a very beautiful picture" in img_context or "it is a beautiful picture" in img_context:
            if "evidence of tree growth rings" not in img_context:
                return False, "describe_image_scenic_photo_not_chart"
        if any(x in img_context for x in ("founder", "student", "teacher", "author", "badge", "leaf", "icon", "logo", "cover", "thumb", " img", "girl with bow")):
            return False, "describe_image_non_exam_graphic"
        if not any(kw in img_context for kw in DESCRIBE_IMAGE_VALID_KEYWORDS):
            return False, "describe_image_no_chart_or_data_context"
        return True, "ok"

    if section == "read_aloud":
        # Official Pearson PTE Core Read Aloud: 25 to 65 words, coherent prose paragraph (not bulleted tips)
        if not (25 <= wc <= 65):
            return False, f"read_aloud_word_count_out_of_range:{wc}"
        if "\n" in prompt_body:
            return False, "read_aloud_multiline_or_list"
        if prompt_body.count(".") + prompt_body.count("?") + prompt_body.count("!") < 2:
            return False, "read_aloud_too_few_sentences"
        return True, "ok"

    if section == "repeat_sentence":
        # Official Pearson PTE Core Repeat Sentence: 5 to 18 words, audio required
        target = transcript or prompt_body
        t_wc = _word_count(target)
        if not (5 <= t_wc <= 18):
            return False, f"repeat_sentence_word_count_out_of_range:{t_wc}"
        if "\n" in target.strip():
            return False, "repeat_sentence_multiline"
        if not (aud_path or aud_url):
            return False, "repeat_sentence_missing_audio"
        return True, "ok"

    if section == "respond_to_situation":
        # Official Pearson PTE Core Respond to a Situation: 20 to 85 words, addresses test-taker ("you/your") with a situation to respond to, audio required
        if not (20 <= wc <= 85):
            return False, f"rts_word_count_out_of_range:{wc}"
        pl = prompt_body.lower()
        if not any(cue in pl for cue in ("you ", "you're", "you've", "your ")):
            return False, "rts_missing_second_person_scenario"
        if not any(
            cue in pl
            for cue in (
                "what would you say",
                "what do you say",
                "what will you say",
                "how do you",
                "how should you",
                "how would you",
                "speak to",
                "call ",
                "tell ",
                "explain ",
                "leave a message",
                "voicemail",
                "complain",
                "ask ",
            )
        ):
            return False, "rts_missing_response_question"
        if not (aud_path or aud_url):
            return False, "rts_missing_audio"
        return True, "ok"

    if section == "answer_short_question":
        # Official Pearson PTE Core ASQ: 4 to 25 words, must be a direct question with '?', audio required
        target = transcript or prompt_body
        t_wc = _word_count(target)
        if not (4 <= t_wc <= 25) or "?" not in target:
            return False, f"asq_invalid_question_format:{t_wc}"
        if not (aud_path or aud_url):
            return False, "asq_missing_audio"
        return True, "ok"

    if section == "summarize_written_text":
        # Official Pearson PTE Core SWT: passage up to 200 words (allow up to 250w with instruction header), summarize in 25-50 words
        # Strip standard instruction line if present before counting passage words
        passage_only = re.sub(
            r"^read the passage below and summarize it using between 25 and 50 words\.\s*you have 10 minutes\.\s*",
            "",
            prompt_body,
            flags=re.I,
        ).strip()
        p_wc = _word_count(passage_only)
        if not (60 <= p_wc <= 250):
            return False, f"swt_word_count_out_of_pte_core_range:{p_wc}"
        if passage_only.count(".") < 3:
            return False, "swt_too_few_sentences"
        return True, "ok"

    if section == "write_email":
        # Official Pearson PTE Core Write Email: 30 to 140 words, scenario + 3 bullet/action points, 50-120 word response standard
        if not (30 <= wc <= 140):
            return False, f"write_email_word_count_out_of_range:{wc}"
        pl = prompt_body.lower()
        if not any(cue in pl for cue in ("write an email", "write a formal email", "write a semi-formal email", "write a polite email", "email to")):
            return False, "write_email_missing_email_prompt_cues"
        if not any(cue in pl for cue in ("include", "points", "to:\n", "- ")):
            return False, "write_email_missing_bullet_points"
        return True, "ok"

    if section == "rw_fill_in_blanks":
        # Official Pearson PTE Core RW-FIB: 60 to 320 words, dropdown options for every blank
        blanks = re.findall(r"\[BLANK_\d+\]", prompt_body)
        if len(blanks) < 2 or not (60 <= wc <= 320):
            return False, f"rw_fib_invalid_length_or_blanks:wc={wc},blanks={len(blanks)}"
        if not isinstance(options, list) or len(options) != len(blanks):
            return False, "rw_fib_options_mismatch"
        return True, "ok"

    if section == "r_fill_in_blanks":
        # Official Pearson PTE Core R-FIB: 40 to 200 words, drag-and-drop word bank options >= blanks, answer count == blanks
        blanks = re.findall(r"\[BLANK_\d+\]", prompt_body)
        if len(blanks) < 2 or not (40 <= wc <= 200):
            return False, f"r_fib_invalid_length_or_blanks:wc={wc},blanks={len(blanks)}"
        if not isinstance(options, list) or len(options) < len(blanks):
            return False, "r_fib_missing_word_bank_options"
        if answer_key:
            ans_cnt = len(answer_key) if isinstance(answer_key, list) else (len(re.findall(r"\d+\.", str(answer_key))) or len([x for x in str(answer_key).split(",") if x.strip()]))
            if ans_cnt != len(blanks):
                return False, f"r_fib_answer_count_mismatch:{ans_cnt}!={len(blanks)}"
        return True, "ok"

    if section == "l_fill_in_blanks":
        # Official Pearson PTE Core L-FIB: 35 to 260 words, audio required, blanks >= 2
        blanks = re.findall(r"\[BLANK_\d+\]", prompt_body)
        if len(blanks) < 2 or not (35 <= wc <= 260):
            return False, f"l_fib_invalid_length_or_blanks:wc={wc},blanks={len(blanks)}"
        if not (aud_path or aud_url):
            return False, "l_fib_missing_audio"
        return True, "ok"

    if section in ("r_mc_multiple", "r_mc_single"):
        if not (60 <= wc <= 335):
            return False, f"r_mc_word_count_out_of_range:{wc}"
        if not isinstance(options, list) or len(options) < 3:
            return False, "r_mc_missing_options"
        if not str(options[0]).strip().startswith("A"):
            return False, "r_mc_missing_option_A"
        return True, "ok"

    if section in ("l_mc_multiple", "l_mc_single"):
        if wc < 5:
            return False, f"l_mc_prompt_too_short:{wc}"
        if not isinstance(options, list) or len(options) < 3:
            return False, "l_mc_missing_options"
        if not (aud_path or aud_url):
            return False, "l_mc_missing_audio"
        return True, "ok"

    if section == "select_missing_word":
        if not isinstance(options, list) or len(options) < 3:
            return False, "smw_missing_options"
        if not (aud_path or aud_url):
            return False, "smw_missing_audio"
        return True, "ok"

    if section == "reorder_paragraphs":
        if not isinstance(options, list) or not (3 <= len(options) <= 6):
            return False, "ro_invalid_paragraphs"
        total_opt_words = sum(_word_count(str(p)) for p in options)
        if not (45 <= total_opt_words <= 220):
            return False, f"ro_word_count_out_of_range:{total_opt_words}"
        return True, "ok"

    if section == "summarize_spoken_text":
        # Official Pearson PTE Core SST: 45-75s audio (~40 to 320 words transcript), summarize in 20-30 words
        if not (aud_path or aud_url):
            return False, "sst_missing_audio"
        if not (35 <= twc <= 320):
            return False, f"sst_transcript_word_count_out_of_range:{twc}"
        return True, "ok"

    if section == "highlight_incorrect_words":
        # Official Pearson PTE Core HIW: 15-50s audio (~30 to 320 words), audio + answer key required
        if not (aud_path or aud_url):
            return False, "hiw_missing_audio"
        clean_p = re.sub(r"\(Answer:\s*[^\)]+\)", "", prompt_body)
        c_wc = _word_count(clean_p)
        if not (30 <= c_wc <= 320):
            return False, f"hiw_word_count_out_of_range:{c_wc}"
        return True, "ok"

    if section == "write_from_dictation":
        # Official Pearson PTE Core WFD: 6 to 18 words, audio required
        target = transcript or prompt_body
        t_wc = _word_count(target)
        if not (6 <= t_wc <= 18):
            return False, f"wfd_word_count_out_of_range:{t_wc}"
        if not (aud_path or aud_url):
            return False, "wfd_missing_audio"
        return True, "ok"

    if section == "personal_introduction":
        if wc < 10:
            return False, "pi_too_short"
        return True, "ok"

    return False, "unhandled_section"


def validate_question(item: Dict[str, Any]) -> Tuple[bool, str]:
    """Multi-Exam quality gate: dispatches to strict PTE Core or CELPIP/TCF/TEF validators."""
    exam_type = (item.get("exam_type") or "pte_core").strip()
    if exam_type == "pte_core":
        return validate_pte_core_question(item)

    sections = get_sections(exam_type)
    section = (item.get("section") or "").strip()
    if section not in sections:
        return False, f"unknown_section_for_{exam_type}:{section}"

    title = (item.get("title") or "").strip()
    prompt = (item.get("prompt_text") or "").strip()
    transcript = (item.get("transcript") or "").strip()
    q_transcript = (item.get("question_transcript") or "").strip()
    img_path = item.get("image_path") or ""
    img_url = item.get("image_source_url") or ""
    aud_path = item.get("audio_path") or ""
    aud_url = item.get("audio_source_url") or ""
    p_aud_path = item.get("passage_audio_path") or ""
    p_aud_url = item.get("passage_audio_source_url") or ""
    vid_path = item.get("video_path") or ""
    vid_url = item.get("video_source_url") or ""

    combined_all = f"{title}\n{prompt}\n{transcript}\n{q_transcript}".lower()
    # Reject marketing / UI chrome (avoid everyday words like cookie/discount/subscribe that appear in real transcripts)
    for bad in (
        "privacy policy",
        "cookie policy",
        "accept cookies",
        "register now",
        "one free mock",
        "click here to sign up",
        "please log in",
        "login to continue",
    ):
        if bad in combined_all:
            return False, f"blacklisted_phrase:{bad}"

    text_body = transcript or prompt or q_transcript
    letters = re.findall(r"[A-Za-zÀ-ÿœæ]", text_body or "")
    non_space = re.findall(r"\S", text_body or "")
    if non_space and (len(letters) / max(1, len(non_space))) < 0.45:
        return False, "non_latin_or_garbled_text"

    wc = len(re.findall(r"[A-Za-z0-9À-ÿœæ']+", text_body or ""))
    expected_media = sections[section].get("media_type", "text")
    if expected_media == "image" and not (img_path or img_url) and wc < 15:
        return False, "missing_image"
    if expected_media == "audio" and not any((aud_path, aud_url, p_aud_path, p_aud_url, vid_path, vid_url)) and wc < 12:
        return False, "missing_audio_or_transcript"
    if expected_media == "text" and wc < 10:
        return False, f"prompt_too_short:{wc}"

    return True, "ok"
