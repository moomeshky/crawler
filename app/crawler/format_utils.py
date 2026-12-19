"""Shared HTML, paragraph, instruction, option, and layout preservation utilities
for all exam crawlers (PTE Core, CELPIP, TCF Canada, TEF Canada).

Guarantees that crawled questions preserve:
- Authentic paragraph breaks, bullet/numbered lists, email headers, and dialogue turns
- Clean semantic HTML snapshots (prompt_html) stripped of scripts/ads/UI chrome
- Official section instructions & context intros (instruction_text)
- Clean separation between reading passage / document (passage_text) and question stem (prompt_text)
- Structured answer options (radio, checkbox, dropdown, drag_drop, reorder, image_radio, text_input)
- Layout, timing, and word-limit metadata (format_meta)
"""

import re
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urljoin

from bs4 import BeautifulSoup, NavigableString, Tag

ALLOWED_STRUCTURAL_TAGS = {
    "p",
    "br",
    "strong",
    "b",
    "em",
    "i",
    "u",
    "ul",
    "ol",
    "li",
    "h2",
    "h3",
    "h4",
    "h5",
    "blockquote",
    "table",
    "thead",
    "tbody",
    "tr",
    "th",
    "td",
}

STRIP_COMPLETELY_TAGS = {
    "script",
    "style",
    "noscript",
    "iframe",
    "svg",
    "button",
    "nav",
    "footer",
    "header",
    "form",
    "input",
    "textarea",
    "select",
    "option",
}

# Canonical official instructions & format metadata per exam section
SECTION_FORMAT_SPECS: Dict[str, Dict[str, Any]] = {
    # --- PTE Core ---
    "read_aloud": {
        "instruction": "Look at the text below. In 40 seconds, you must read this text aloud as naturally and clearly as possible.",
        "option_style": "audio_record",
        "layout": "stacked",
        "prep_seconds": 40,
        "response_seconds": 40,
    },
    "repeat_sentence": {
        "instruction": "You will hear a sentence. Please repeat the sentence exactly as you hear it. You will hear the sentence only once.",
        "option_style": "audio_record",
        "layout": "audio_first",
        "prep_seconds": 3,
        "response_seconds": 15,
    },
    "describe_image": {
        "instruction": "Look at the image below. In 25 seconds, please speak into the microphone and describe in detail what the image is showing. You will have 40 seconds to give your response.",
        "option_style": "audio_record",
        "layout": "split_50_50",
        "prep_seconds": 25,
        "response_seconds": 40,
    },
    "respond_to_situation": {
        "instruction": "Listen to and read a description of a situation. You will have 10 seconds to think about your answer. Then you will hear a beep. You will have 40 seconds to answer the question.",
        "option_style": "audio_record",
        "layout": "stacked",
        "prep_seconds": 10,
        "response_seconds": 40,
    },
    "answer_short_question": {
        "instruction": "You will hear a question. Please give a simple and short answer. Often just one or a few words is enough.",
        "option_style": "audio_record",
        "layout": "audio_first",
        "prep_seconds": 3,
        "response_seconds": 10,
    },
    "summarize_written_text": {
        "instruction": "Read the passage below and summarize it using between 25 and 50 words. You have 10 minutes to finish this task.",
        "option_style": "open_writing",
        "layout": "stacked",
        "duration_seconds": 600,
        "word_limit": {"min": 25, "max": 50},
    },
    "write_email": {
        "instruction": "Read a description of a situation. Then write an email about the situation. You will have 9 minutes. You should aim to write at least 100 words.",
        "option_style": "open_writing",
        "layout": "split_50_50",
        "duration_seconds": 540,
        "word_limit": {"min": 100, "max": 120},
    },
    "rw_fill_in_blanks": {
        "instruction": "Below is a text with blanks. Click on each blank, a list of choices will appear. Select the appropriate answer choice for each blank.",
        "option_style": "dropdown",
        "layout": "inline_blanks",
    },
    "r_fill_in_blanks": {
        "instruction": "In the text below some words are missing. Drag words from the box below to the appropriate place in the text.",
        "option_style": "drag_drop",
        "layout": "inline_blanks",
    },
    "reorder_paragraphs": {
        "instruction": "The text boxes in the left panel have been placed in a random order. Restore the original order by dragging the text boxes from the left panel to the right panel.",
        "option_style": "reorder",
        "layout": "split_50_50",
    },
    "r_mc_multiple": {
        "instruction": "Read the text and answer the question by selecting all the correct responses. More than one response is correct.",
        "option_style": "checkbox",
        "layout": "split_50_50",
    },
    "r_mc_single": {
        "instruction": "Read the text and answer the multiple-choice question by selecting the correct response. Only one response is correct.",
        "option_style": "radio",
        "layout": "split_50_50",
    },
    "summarize_spoken_text": {
        "instruction": "You will hear a short report. Write a summary for a fellow student who was not present. You should write 20–30 words. You have 8 minutes to finish this task.",
        "option_style": "open_writing",
        "layout": "audio_first",
        "duration_seconds": 480,
        "word_limit": {"min": 20, "max": 30},
    },
    "l_mc_multiple": {
        "instruction": "Listen to the recording and answer the question by selecting all the correct responses. You will need to select more than one response.",
        "option_style": "checkbox",
        "layout": "audio_first",
    },
    "l_fill_in_blanks": {
        "instruction": "You will hear a recording. Type the missing words in each blank.",
        "option_style": "text_input",
        "layout": "inline_blanks",
    },
    "l_mc_single": {
        "instruction": "Listen to the recording and answer the multiple-choice question by selecting the correct response. Only one response is correct.",
        "option_style": "radio",
        "layout": "audio_first",
    },
    "select_missing_word": {
        "instruction": "You will hear a recording. At the end of the recording the last word or group of words has been replaced by a beep. Select the correct option to complete the recording.",
        "option_style": "radio",
        "layout": "audio_first",
    },
    "highlight_incorrect_words": {
        "instruction": "You will hear a recording. Below is a transcription of the recording. Some words in the transcription differ from what the speaker said. Please click on the words that are different.",
        "option_style": "highlight_words",
        "layout": "audio_first",
    },
    "write_from_dictation": {
        "instruction": "You will hear a sentence. Type the sentence in the box below exactly as you hear it. Write as much of the sentence as you can. You will hear the sentence only once.",
        "option_style": "open_writing",
        "layout": "audio_first",
    },
    # --- CELPIP ---
    "celpip_l_part1": {
        "instruction": "You will hear a conversation in 3 sections. You will hear each section only once. After each section, you will hear 2 or 3 questions. Choose the best answer to each question.",
        "option_style": "radio",
        "layout": "audio_first",
    },
    "celpip_l_part2": {
        "instruction": "You will hear a conversation followed by 5 questions. Listen to each question. You will hear the question only once. Choose the best answer to each question.",
        "option_style": "radio",
        "layout": "audio_first",
    },
    "celpip_l_part3": {
        "instruction": "You will hear a conversation followed by 6 questions. Listen to each question. You will hear the question only once. Choose the best answer to each question.",
        "option_style": "radio",
        "layout": "audio_first",
    },
    "celpip_l_part4": {
        "instruction": "You will hear a news item once. It is about 1.5 minutes long. Then 5 questions will appear. Choose the best way to complete each statement from the drop-down menu.",
        "option_style": "dropdown",
        "layout": "audio_first",
    },
    "celpip_l_part5": {
        "instruction": "You will watch a 2-minute video. Then 8 questions will appear. Choose the best way to answer each question.",
        "option_style": "dropdown",
        "layout": "split_50_50",
    },
    "celpip_l_part6": {
        "instruction": "You will hear a report once. It is about 3 minutes long. Then 6 questions will appear. Choose the best way to answer each question from the drop-down menu.",
        "option_style": "dropdown",
        "layout": "audio_first",
    },
    "celpip_r_part1": {
        "instruction": "Read the following message. Using the drop-down menu, choose the best option according to the information given in the message.",
        "option_style": "dropdown",
        "layout": "split_50_50",
    },
    "celpip_r_part2": {
        "instruction": "Read the following email message about the diagram on the left. Complete the email by filling in the blanks. Select the best choice for each blank from the drop-down menu.",
        "option_style": "dropdown",
        "layout": "split_50_50",
    },
    "celpip_r_part3": {
        "instruction": "Read the following passage. Decide which paragraph, A to D, has the information given in each statement below. Select E if the information is not given in any of the paragraphs.",
        "option_style": "dropdown",
        "layout": "split_50_50",
    },
    "celpip_r_part4": {
        "instruction": "Read the following article from a website. Using the drop-down menu, choose the best option according to the information given on the website.",
        "option_style": "dropdown",
        "layout": "split_50_50",
    },
    "celpip_w_task1": {
        "instruction": "Read the following information. Write an email in about 150–200 words. Your email should do all of the following:",
        "option_style": "open_writing",
        "layout": "split_50_50",
        "duration_seconds": 1620,
        "word_limit": {"min": 150, "max": 200},
    },
    "celpip_w_task2": {
        "instruction": "Read the following information. Choose the option that you prefer. Why do you prefer your choice? Explain the reasons for your choice. Write about 150–200 words.",
        "option_style": "open_writing",
        "layout": "split_50_50",
        "duration_seconds": 1560,
        "word_limit": {"min": 150, "max": 200},
    },
    "celpip_s_task1": {"option_style": "audio_record", "layout": "stacked", "prep_seconds": 30, "response_seconds": 90},
    "celpip_s_task2": {"option_style": "audio_record", "layout": "stacked", "prep_seconds": 30, "response_seconds": 60},
    "celpip_s_task3": {"option_style": "audio_record", "layout": "split_50_50", "prep_seconds": 30, "response_seconds": 60},
    "celpip_s_task4": {"option_style": "audio_record", "layout": "split_50_50", "prep_seconds": 30, "response_seconds": 60},
    "celpip_s_task5": {"option_style": "audio_record", "layout": "split_50_50", "prep_seconds": 60, "response_seconds": 60},
    "celpip_s_task6": {"option_style": "audio_record", "layout": "stacked", "prep_seconds": 60, "response_seconds": 60},
    "celpip_s_task7": {"option_style": "audio_record", "layout": "stacked", "prep_seconds": 30, "response_seconds": 90},
    "celpip_s_task8": {"option_style": "audio_record", "layout": "split_50_50", "prep_seconds": 30, "response_seconds": 60},
    # --- TCF Canada ---
    "tcf_ce": {
        "instruction": "Lisez le document ci-dessous et choisissez la bonne réponse parmi les propositions A, B, C ou D.",
        "option_style": "radio",
        "layout": "split_50_50",
    },
    "tcf_co": {
        "instruction": "Écoutez l'enregistrement sonore et la question. Vous n'entendrez l'enregistrement qu'une seule fois. Choisissez la bonne réponse.",
        "option_style": "radio",
        "layout": "audio_first",
    },
    "tcf_sl": {
        "instruction": "Choisissez la proposition qui complète correctement la phrase selon les règles grammaticales et lexicales du français.",
        "option_style": "radio",
        "layout": "stacked",
    },
    "tcf_ee_t1": {
        "instruction": "Écrivez un message pour décrire, raconter ou expliquer (60 à 120 mots).",
        "option_style": "open_writing",
        "layout": "split_50_50",
        "word_limit": {"min": 60, "max": 120},
    },
    "tcf_ee_t2": {
        "instruction": "Écrivez un article, un courrier ou une note pour raconter une expérience ou un événement et donner votre avis (120 à 150 mots).",
        "option_style": "open_writing",
        "layout": "split_50_50",
        "word_limit": {"min": 120, "max": 150},
    },
    "tcf_ee_t3": {
        "instruction": "Rédigez un texte comparant les deux points de vue présentés dans les documents, puis exprimez et justifiez votre opinion personnelle (120 à 180 mots).",
        "option_style": "open_writing",
        "layout": "split_50_50",
        "word_limit": {"min": 120, "max": 180},
    },
    "tcf_eo_t1": {
        "instruction": "Entretien dirigé sans préparation (2 minutes). Présentez-vous et répondez aux questions de l'examinateur.",
        "option_style": "audio_record",
        "layout": "stacked",
        "prep_seconds": 0,
        "response_seconds": 120,
    },
    "tcf_eo_t2": {
        "instruction": "Exercice en interaction avec préparation (2 min de préparation, 3 min 30 d'échange). Posez des questions à l'examinateur pour obtenir les informations nécessaires.",
        "option_style": "audio_record",
        "layout": "stacked",
        "prep_seconds": 120,
        "response_seconds": 210,
    },
    "tcf_eo_t3": {
        "instruction": "Expression d'un point de vue sans préparation (4 min 30). Répondez à la question de l'examinateur de manière structurée et argumentée.",
        "option_style": "audio_record",
        "layout": "stacked",
        "prep_seconds": 0,
        "response_seconds": 270,
    },
    # --- TEF Canada ---
    "tef_ce": {
        "instruction": "Lisez attentivement le document et choisissez la bonne réponse (A, B, C ou D).",
        "option_style": "radio",
        "layout": "split_50_50",
    },
    "tef_co": {
        "instruction": "Écoutez attentivement l'enregistrement et choisissez la bonne réponse.",
        "option_style": "radio",
        "layout": "audio_first",
    },
    "tef_ee_a": {
        "instruction": "Section A — Fait divers : Rédigez la suite de cet article de presse en ajoutant au moins 80 mots et plusieurs paragraphes cohérents.",
        "option_style": "open_writing",
        "layout": "split_50_50",
        "word_limit": {"min": 80, "max": 150},
    },
    "tef_ee_b": {
        "instruction": "Section B — Exprimer un point de vue et le justifier : Rédigez une lettre argumentée d'au moins 200 mots en développant au moins 3 arguments.",
        "option_style": "open_writing",
        "layout": "split_50_50",
        "word_limit": {"min": 200, "max": 300},
    },
    "tef_eo_a": {
        "instruction": "Section A — Obtenir des renseignements (5 minutes). Téléphonez à l'organisme pour poser une dizaine de questions sur l'annonce (registre formel « vous »).",
        "option_style": "audio_record",
        "layout": "split_50_50",
        "prep_seconds": 60,
        "response_seconds": 300,
    },
    "tef_eo_b": {
        "instruction": "Section B — Convaincre un ami (10 minutes). Présentez le document à votre ami(e) et essayez de le/la convaincre malgré ses objections (registre familier « tu »).",
        "option_style": "audio_record",
        "layout": "split_50_50",
        "prep_seconds": 60,
        "response_seconds": 600,
    },
}


def clean_inline(text: str) -> str:
    """Collapse whitespace on a single-line string (titles, labels, short options)."""
    return re.sub(r"[ \t\r\n]+", " ", (text or "")).strip()


def normalize_multiline_text(text: str) -> str:
    """Clean horizontal whitespace while strictly preserving paragraph breaks and bullet lists."""
    if not text:
        return ""
    # Normalize Windows/Mac line endings and non-breaking/ideographic spaces
    s = text.replace("\r\n", "\n").replace("\r", "\n").replace("\u00a0", " ").replace("\u3000", " ")
    # Convert ### delimiters used by PTEKing / scraped banks into paragraph breaks
    s = re.sub(r"\s*###+\s*", "\n\n", s)
    lines: List[str] = []
    for raw_ln in s.splitlines():
        ln = re.sub(r"[ \t]+", " ", raw_ln).strip()
        lines.append(ln)
    joined = "\n".join(lines)
    # Collapse 3+ consecutive newlines to a single blank line (double newline)
    joined = re.sub(r"\n{3,}", "\n\n", joined)
    return joined.strip()


def extract_formatted_text(html_or_el: Any) -> str:
    """Extract readable text from an HTML string or BeautifulSoup Tag while preserving:
    - Real <p>, <div>, <h1>-<h6>, <blockquote> paragraph breaks
    - <br> line breaks
    - <ul><li> as '- ' bullets and <ol><li> as '1. ' numbered items
    - <table> rows separated by ' | '
    """
    if html_or_el is None:
        return ""
    if isinstance(html_or_el, str):
        # If plain text without HTML tags, preserve its line breaks directly
        if "<" not in html_or_el or not re.search(r"</?[a-zA-Z][^>]*>", html_or_el):
            return normalize_multiline_text(html_or_el)
        clone = BeautifulSoup(html_or_el, "html.parser")
    else:
        clone = BeautifulSoup(str(html_or_el), "html.parser")

    for bad in clone.find_all(["script", "style", "noscript", "svg"]):
        bad.decompose()

    for br in clone.find_all("br"):
        br.replace_with("\n")

    # Preserve ordered lists as "1. ...", "2. ..."
    for ol in clone.find_all("ol"):
        for idx, li in enumerate(ol.find_all("li", recursive=False), start=1):
            prefix = f"{idx}. "
            li.insert(0, NavigableString(prefix))
            li.append(NavigableString("\n"))
        ol.append(NavigableString("\n"))

    # Preserve unordered lists as "- ..."
    for ul in clone.find_all("ul"):
        for li in ul.find_all("li", recursive=False):
            li.insert(0, NavigableString("- "))
            li.append(NavigableString("\n"))
        ul.append(NavigableString("\n"))

    # Preserve tables as pipe-delimited rows
    for tr in clone.find_all("tr"):
        cells = [clean_inline(td.get_text(" ")) for td in tr.find_all(["th", "td"], recursive=False)]
        if any(cells):
            tr.replace_with(NavigableString(" | ".join(cells) + "\n"))

    # Add paragraph breaks after block elements (except li already handled)
    for block in clone.find_all(["p", "div", "blockquote", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article"]):
        block.append(NavigableString("\n\n"))

    raw = clone.get_text(" ")
    return normalize_multiline_text(raw)


def sanitize_structural_html(html_or_el: Any, max_len: int = 8000) -> Optional[str]:
    """Return a clean, safe structural HTML snippet preserving paragraphs, lists, bold/italic,
    headings, and tables while stripping scripts, styles, classes, inputs, and buttons."""
    if html_or_el is None:
        return None
    if isinstance(html_or_el, str):
        if not html_or_el.strip():
            return None
        if "<" not in html_or_el or not re.search(r"</?[a-zA-Z][^>]*>", html_or_el):
            # Convert plain multiline text into clean <p> / <ul> blocks
            norm = normalize_multiline_text(html_or_el)
            if not norm:
                return None
            blocks = norm.split("\n\n")
            out_parts: List[str] = []
            for blk in blocks:
                lines = [ln.strip() for ln in blk.splitlines() if ln.strip()]
                if lines and all(re.match(r"^[-•*]\s+", ln) for ln in lines):
                    lis = "".join(f"<li>{re.sub(r'^[-•*]\\s+', '', ln)}</li>" for ln in lines)
                    out_parts.append(f"<ul>{lis}</ul>")
                else:
                    out_parts.append("<p>" + "<br/>".join(lines) + "</p>")
            return "".join(out_parts)[:max_len]
        soup = BeautifulSoup(html_or_el, "html.parser")
    else:
        soup = BeautifulSoup(str(html_or_el), "html.parser")

    for bad in soup.find_all(list(STRIP_COMPLETELY_TAGS)):
        bad.decompose()

    # Unwrap disallowed tags while keeping their text/children
    for tag in list(soup.find_all(True)):
        if tag.name not in ALLOWED_STRUCTURAL_TAGS:
            tag.unwrap()
        else:
            # Strip all attributes (classes, inline styles, onclicks)
            tag.attrs = {}

    # Remove empty paragraphs / containers
    for tag in list(soup.find_all(["p", "li", "blockquote", "h2", "h3", "h4", "h5"])):
        if not clean_inline(tag.get_text(" ")):
            tag.decompose()

    rendered = str(soup).strip()
    rendered = re.sub(r"\s{2,}", " ", rendered)
    if not rendered or not clean_inline(soup.get_text(" ")):
        return None
    return rendered[:max_len]


def normalize_options(raw_options: Any, option_style: str = "radio") -> Optional[List[Any]]:
    """Normalize MCQ/dropdown/image options without losing labels, images, or structure."""
    if not raw_options or not isinstance(raw_options, list):
        return None

    letters = ["A", "B", "C", "D", "E", "F", "G", "H"]
    normalized: List[Any] = []

    for idx, opt in enumerate(raw_options):
        if isinstance(opt, dict):
            # Already structured (dropdown {"question"/"blank", "choices"} or image {"label", "image_source_url", "text"})
            item = dict(opt)
            if "text" in item and isinstance(item["text"], str):
                item["text"] = clean_inline(item["text"])
            if "choices" in item and isinstance(item["choices"], list):
                item["choices"] = [clean_inline(str(c)) for c in item["choices"] if clean_inline(str(c))]
            normalized.append(item)
            continue

        s = extract_formatted_text(str(opt)) if "<" in str(opt) else clean_inline(str(opt))
        if not s:
            continue
        # Fix accidental double prefixes like "A) A) text"
        s = re.sub(r"^([A-H][\)\.\:])\s*\1\s*", r"\1 ", s)
        if option_style in ("radio", "checkbox"):
            if not re.match(r"^[A-H][\)\.\:]\s+", s) and idx < len(letters):
                s = f"{letters[idx]}) {s}"
        normalized.append(s)

    return normalized or None


def extract_inline_options_from_text(text: str) -> Tuple[str, Optional[List[str]]]:
    """Split a block containing inline 'A) ... B) ... C) ... D) ...' options into (body, options)."""
    if not text:
        return "", None
    lines = text.splitlines()
    body_lines: List[str] = []
    opt_lines: List[str] = []
    opt_pat = re.compile(r"^\s*([A-G])[\)\.\:]\s+(.+)$")

    for ln in lines:
        m = opt_pat.match(ln)
        if m:
            opt_lines.append(f"{m.group(1)}) {clean_inline(m.group(2))}")
        else:
            body_lines.append(ln)

    if len(opt_lines) >= 2:
        return normalize_multiline_text("\n".join(body_lines)), opt_lines
    return text, None


def extract_dom_options(container: Tag, base_url: str = "") -> Tuple[Optional[List[Any]], Optional[str]]:
    """Extract structured options directly from HTML <select>, <input type='radio'>, or <input type='checkbox'>."""
    if not container:
        return None, None

    selects = container.select("select")
    if selects:
        opts_list: List[Dict[str, Any]] = []
        for s_idx, sel in enumerate(selects, start=1):
            choices = []
            for o in sel.find_all("option"):
                txt = clean_inline(o.get_text(" "))
                has_val = o.has_attr("value")
                val = (o.get("value") or "").strip().lower() if has_val else txt.lower()
                if txt and (not has_val or val not in ("", "none", "select")) and not txt.lower().startswith(("select", "choose", "---")):
                    choices.append(txt)
            if choices:
                opts_list.append({"question": s_idx, "choices": choices})
        if opts_list:
            return opts_list, "dropdown"

    checkboxes = container.select("input[type='checkbox']")
    radios = container.select("input[type='radio']")
    inputs = checkboxes if checkboxes else radios
    if inputs:
        style = "checkbox" if checkboxes else "radio"
        letters = ["A", "B", "C", "D", "E", "F", "G", "H"]
        opts: List[Any] = []
        has_img = False
        for idx, inp in enumerate(inputs):
            lbl = container.find("label", attrs={"for": inp.get("id")}) if inp.get("id") else inp.parent
            opt_img = lbl.find("img", src=True) if lbl else None
            opt_txt = clean_inline(lbl.get_text(" ")) if lbl else clean_inline(str(inp.get("value") or ""))
            letter = letters[idx] if idx < len(letters) else str(idx + 1)
            if opt_img and base_url:
                has_img = True
                opts.append(
                    {
                        "label": f"Option {letter}",
                        "image_source_url": urljoin(base_url, opt_img.get("src")),
                        "text": opt_txt or f"Option {letter}",
                    }
                )
            elif opt_txt:
                clean_opt = re.sub(r"^[A-H1-8][\)\.\:]\s*", "", opt_txt)
                opts.append(f"{letter}) {clean_opt}")
        if opts:
            return opts, ("image_radio" if has_img else style)

    return None, None


def split_passage_and_question(text: str) -> Tuple[Optional[str], str]:
    """If a Reading/MCQ block combines a multi-paragraph passage and a trailing question stem,
    split them cleanly into (passage_text, question_stem)."""
    norm = normalize_multiline_text(text)
    if not norm:
        return None, ""

    # Explicit "Question:" marker
    m = re.search(r"\n\s*(?:Question\s*\d*\s*[:\-]|Q\d+\s*[:\.])\s*(.+)$", norm, flags=re.I | re.S)
    if m:
        passage = norm[: m.start()].strip()
        q_stem = m.group(1).strip()
        if len(passage.split()) >= 15 and len(q_stem.split()) >= 3:
            return passage, q_stem

    # Multiple paragraphs where the last paragraph is a short question ending with '?'
    paras = [p.strip() for p in norm.split("\n\n") if p.strip()]
    if len(paras) >= 2 and paras[-1].endswith("?") and len(paras[-1].split()) <= 35:
        passage = "\n\n".join(paras[:-1]).strip()
        if len(passage.split()) >= 20:
            return passage, paras[-1]

    return None, norm


def get_official_instruction(section: str, custom_instruction: Optional[str] = None) -> Optional[str]:
    """Return custom extracted instruction if present, else canonical official instruction for the section."""
    if custom_instruction and clean_inline(custom_instruction):
        return normalize_multiline_text(custom_instruction)
    spec = SECTION_FORMAT_SPECS.get(section) or {}
    return spec.get("instruction")


def build_format_meta(
    exam_type: str,
    section: str,
    option_style: Optional[str] = None,
    extra: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Build structured format metadata dict for storage in format_meta_json."""
    spec = SECTION_FORMAT_SPECS.get(section) or {}
    meta: Dict[str, Any] = {
        "exam_type": exam_type,
        "section": section,
        "option_style": option_style or spec.get("option_style") or "radio",
        "layout": spec.get("layout") or "stacked",
    }
    for key in ("prep_seconds", "response_seconds", "duration_seconds", "word_limit"):
        if key in spec:
            meta[key] = spec[key]
    if extra:
        for k, v in extra.items():
            if v is not None:
                meta[k] = v
    return meta
