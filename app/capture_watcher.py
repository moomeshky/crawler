"""Smart Windows Clipboard & Screenshot Capture Watcher for PTE Core.

When enabled from the dashboard, monitors the Windows clipboard in the background for:
1. Screenshots / Copied Images (Win+Shift+S, PrintScreen, Snipping Tool):
   - Runs built-in Windows WinRT OCR (en-US) to extract visible text
   - Auto-detects the PTE Core task (e.g. Describe Image, Write Email, Read Aloud, RTS, SWT, etc.)
   - For Describe Image: saves the screenshot to data/media/images/ and stores it as an image question
   - For text tasks: cleans UI chrome and extracts the clean English prompt
2. Copied Text (Ctrl+C from any browser tab or app):
   - Auto-detects the PTE Core task from explicit cues or structure

Every captured candidate goes through:
  classify_question() -> validate_pte_core_question() -> upsert_question() (SHA-256 deduplication).
"""

import ctypes
import hashlib
import io
import re
import subprocess
import tempfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image, ImageGrab

from app.classifier import classify_question
from app.config import IMAGES_DIR
from app.database import upsert_question
from app.exams import get_sections
from app.pte_taxonomy import SECTIONS
from app.validator import DESCRIBE_IMAGE_VALID_KEYWORDS, validate_question

CF_UNICODETEXT = 13

# UI chrome lines commonly seen in APEUni / AlfaPTE / PTEKing / web screenshots
UI_NOISE_LINE_PATTERNS = (
    r"^(apeuni|alfapte|pteking|gurully|e2language|pte\s*core|pte\s*academic)\b",
    r"^(freq|predicted|weekly|high\s*freq|tested|ai\s*score|my\s*record|community|answers?)\b",
    r"^(submit|redo|previous|next|play|pause|record|stop|reset|clear|save|bookmark|translate)\b",
    r"^(preparation\s*time|recording\s*time|time\s*remaining|countdown|word\s*count)\b",
    r"^#?\d{1,5}$",
    r"^\d{1,2}:\d{2}(\s*/\s*\d{1,2}:\d{2})?$",
    r"^(speaking|writing|reading|listening)\s*(>|\||/)",
)

TASK_HINT_RULES: List[Tuple[str, Tuple[str, ...]]] = [
    ("describe_image", (
        "describe image", "look at the image below", "speak into the microphone and describe",
        "describe in detail what the image is showing",
    )),
    ("write_email", (
        "write email", "write an email", "50-120 words", "50–120 words",
        "write a formal email", "write a semi-formal email", "write a polite email",
    )),
    ("respond_to_situation", (
        "respond to a situation", "respond to situation", "what would you say",
        "what do you say", "what will you say", "how would you respond",
    )),
    ("summarize_written_text", (
        "summarize written text", "summarise written text",
        "between 25 and 50 words", "25-50 words", "25–50 words",
    )),
    ("summarize_spoken_text", (
        "summarize spoken text", "summarise spoken text",
        "20 to 30 words", "20-30 words", "20–30 words",
    )),
    ("read_aloud", (
        "read aloud", "read the text below aloud", "look at the text below. in 35 seconds",
        "look at the text below. in 40 seconds",
    )),
    ("repeat_sentence", ("repeat sentence", "repeat the sentence exactly as you hear")),
    ("answer_short_question", ("answer short question",)),
    ("write_from_dictation", ("write from dictation", "type the sentence in the box")),
    ("highlight_incorrect_words", ("highlight incorrect words", "click on the words in the transcript")),
    ("select_missing_word", ("select missing word", "replaced by a beep")),
    ("reorder_paragraphs", ("re-order paragraphs", "reorder paragraphs", "correct logical order")),
    ("rw_fill_in_blanks", ("reading & writing: fill in the blanks", "reading and writing: fill in the blanks")),
    ("r_fill_in_blanks", ("reading: fill in the blanks", "drag words from the box below")),
    ("l_fill_in_blanks", ("listening: fill in the blanks", "type the missing words")),
    ("r_mc_multiple", ("multiple choice, multiple answers", "choose multiple answers")),
    ("r_mc_single", ("multiple choice, single answer", "choose single answer")),
]


def _get_clipboard_text() -> Optional[str]:
    """Read Unicode text from Windows clipboard safely via ctypes."""
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    if not user32.IsClipboardFormatAvailable(CF_UNICODETEXT):
        return None
    if not user32.OpenClipboard(None):
        return None
    try:
        handle = user32.GetClipboardData(CF_UNICODETEXT)
        if not handle:
            return None
        ptr = kernel32.GlobalLock(handle)
        if not ptr:
            return None
        try:
            return ctypes.wstring_at(ptr)
        finally:
            kernel32.GlobalUnlock(handle)
    finally:
        user32.CloseClipboard()


def _get_clipboard_image() -> Optional[Image.Image]:
    """Read an image from Windows clipboard (screenshot or copied image file)."""
    try:
        data = ImageGrab.grabclipboard()
        if isinstance(data, Image.Image):
            return data
        if isinstance(data, list):
            for p in data:
                path = Path(p)
                if path.is_file() and path.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp", ".bmp"):
                    return Image.open(path).copy()
    except Exception:
        return None
    return None


def _run_windows_ocr(image_path: Path) -> str:
    """Extract English text from a PNG/JPG image using native Windows WinRT OCR."""
    escaped_path = str(image_path).replace("'", "''")
    ps_script = (
        "$ErrorActionPreference = 'Stop';"
        "Add-Type -AssemblyName System.Runtime.WindowsRuntime;"
        "$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0];"
        "function Await($WinRtTask, $ResultType) { $asTask = $asTaskGeneric.MakeGenericMethod($ResultType); $netTask = $asTask.Invoke($null, @($WinRtTask)); $netTask.Wait(-1) | Out-Null; $netTask.Result };"
        "[Windows.Storage.StorageFile, Windows.Storage, ContentType=WindowsRuntime] | Out-Null;"
        "[Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType=WindowsRuntime] | Out-Null;"
        "[Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime] | Out-Null;"
        f"$file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync('{escaped_path}')) ([Windows.Storage.StorageFile]);"
        "$stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream]);"
        "$decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder]);"
        "$bitmap = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap]);"
        "$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages();"
        "$res = Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult]);"
        "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8;"
        "($res.Lines | ForEach-Object { $_.Text }) -join \"`n\""
    )
    flags = subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0
    proc = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps_script],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=15,
        creationflags=flags,
    )
    if proc.returncode != 0:
        return ""
    return (proc.stdout or "").strip()


def _clean_captured_text(raw_text: str) -> str:
    """Strip common app/web UI chrome lines while preserving genuine PTE Core prompt lines."""
    lines = [ln.strip() for ln in (raw_text or "").splitlines() if ln.strip()]
    kept: List[str] = []
    for ln in lines:
        low = ln.lower()
        if any(re.search(pat, low) for pat in UI_NOISE_LINE_PATTERNS):
            continue
        # Strip short header/navigation lines mentioning platform or exam names (e.g. "APEUni PTE Core Freq")
        if len(low.split()) <= 6 and re.search(r"\b(pte\s*core|pte\s*academic|apeuni|alfapte|pteking|gurully)\b", low):
            continue
        # Remove inline badge prefixes like "#1208 Canada Visitors" -> keep title if meaningful, strip standalone tags
        if re.fullmatch(r"(freq|predicted|real\s*exam|new|vip|hard|medium|easy)(\s+(freq|predicted|real\s*exam|new|vip))*", low):
            continue
        # Strip explicit "Read Aloud" / "Write Email" header lines so tutorial_meta_text in validator doesn't reject
        if re.fullmatch(r"(read\s+aloud|write\s+email|respond\s+to\s+a\s+situation|describe\s+image|summarize\s+written\s+text|summarize\s+spoken\s+text|repeat\s+sentence|answer\s+short\s+question|write\s+from\s+dictation|re-?order\s+paragraphs|fill\s+in\s+the\s+blanks)", low):
            continue
        kept.append(ln)
    return "\n".join(kept).strip()


def _detect_section(raw_text: str, cleaned_text: str, is_image: bool, section_hint: str, exam_type: str = "pte_core") -> str:
    """Auto-detect the exam section from explicit cues, instructions, or structure."""
    exam_sections = get_sections(exam_type)
    if section_hint and section_hint != "auto" and section_hint in exam_sections:
        return section_hint

    combined_low = f"{raw_text}\n{cleaned_text}".lower()

    if exam_type != "pte_core":
        for sec_code, sec_meta in exam_sections.items():
            if any(kw in combined_low for kw in sec_meta.get("keywords", ())):
                return sec_code
        # Heuristic fallback for CELPIP / TCF / TEF
        if is_image:
            for sec_code, sec_meta in exam_sections.items():
                if sec_meta.get("media_type") == "image":
                    return sec_code
        if exam_type == "celpip" and any(k in combined_low for k in ("email", "dear ", "150-200 words")):
            return "celpip_w_task1"
        if exam_type == "celpip" and any(k in combined_low for k in ("survey", "option a", "option b")):
            return "celpip_w_task2"
        first_sec = next(iter(exam_sections.values()))
        return first_sec["code"]

    # 1. Explicit task name or Pearson instruction cues
    for sec, cues in TASK_HINT_RULES:
        if any(c in combined_low for c in cues):
            return sec

    # 2. Structural heuristics
    words = re.findall(r"[A-Za-z0-9']+", cleaned_text)
    wc = len(words)

    if is_image:
        # Screenshot with chart/graph keywords or very little prose text -> Describe Image
        if any(kw in combined_low for kw in DESCRIBE_IMAGE_VALID_KEYWORDS) or wc < 25:
            return "describe_image"

    if re.search(r"\[BLANK_\d+\]|____+", cleaned_text):
        return "rw_fill_in_blanks"

    if re.search(r"(^|\n)\s*A[\)\.]\s+", cleaned_text) and re.search(r"(^|\n)\s*B[\)\.]\s+", cleaned_text):
        return "r_mc_single"

    if any(k in combined_low for k in ("write an email", "email to", "include:")) and 25 <= wc <= 145:
        return "write_email"

    if any(k in combined_low for k in ("you ", "your ", "you're", "you've")) and any(
        k in combined_low for k in ("what would you say", "what do you say", "speak to", "call ", "explain ")
    ) and 20 <= wc <= 90:
        return "respond_to_situation"

    if 25 <= wc <= 65 and "\n" not in cleaned_text and (cleaned_text.count(".") + cleaned_text.count("?")) >= 2:
        return "read_aloud"

    if 65 <= wc <= 250 and cleaned_text.count(".") >= 3:
        return "summarize_written_text"

    if 6 <= wc <= 18 and "\n" not in cleaned_text:
        return "write_from_dictation"

    return "read_aloud"


def _build_candidate_from_capture(
    raw_text: str,
    is_image: bool,
    saved_image_rel: Optional[str],
    section_hint: str,
    exam_type: str = "pte_core",
) -> Dict[str, Any]:
    """Construct a structured exam question dictionary from captured text or screenshot."""
    cleaned = _clean_captured_text(raw_text)
    section = _detect_section(raw_text, cleaned, is_image=is_image, section_hint=section_hint, exam_type=exam_type)
    exam_sections = get_sections(exam_type)
    sec_meta = exam_sections.get(section, {})
    short_code = sec_meta.get("short_code", "Q")

    if section == "describe_image" or (is_image and sec_meta.get("media_type") == "image"):
        # Extract a descriptive topic from OCR lines if available
        topic_line = ""
        for ln in cleaned.splitlines():
            if len(ln.split()) >= 2 and "look at the image" not in ln.lower() and "40 seconds" not in ln.lower():
                topic_line = ln.strip()
                break
        if not topic_line:
            topic_line = "Captured Chart / Scene"
        title = f"[{short_code}] {topic_line[:80]} (Captured)"
        prompt = (
            f"Look at the chart/diagram below ({topic_line[:100]}). In 25 seconds, please speak into the microphone "
            f"and describe in detail what the image is showing. You will have 40 seconds to give your response."
        ) if exam_type == "pte_core" else (cleaned or f"Describe / apply the image shown ({topic_line[:100]}).")
        return {
            "exam_type": exam_type,
            "title": title,
            "skill": sec_meta.get("skill", "speaking"),
            "section": section,
            "media_type": "image",
            "prompt_text": prompt,
            "image_path": saved_image_rel,
            "appeared_in_official_exam": False,
            "source_name": "Screen/Clipboard Capture",
            "tags": ["captured", "screenshot", exam_type, short_code],
        }

    # For text-based capture: remove standard Read Aloud / SWT wrapper instructions if OCR picked them up
    body = re.sub(
        r"^(look at the text below\.[^\n]*\n*|read the passage below and summarize[^\n]*\n*)",
        "",
        cleaned,
        flags=re.I,
    ).strip()

    # For Read Aloud, collapse OCR line breaks inside a paragraph into a single clean paragraph
    if section == "read_aloud":
        body = re.sub(r"\s*\n+\s*", " ", body).strip()

    first_words = " ".join(body.split()[:7])
    title = f"[{short_code}] {first_words} (Captured)"

    item: Dict[str, Any] = {
        "exam_type": exam_type,
        "title": title[:200],
        "skill": sec_meta.get("skill", "reading"),
        "section": section,
        "media_type": sec_meta.get("media_type", "text"),
        "prompt_text": body[:2000],
        "appeared_in_official_exam": False,
        "source_name": "Screen/Clipboard Capture",
        "tags": ["captured", "screenshot" if is_image else "clipboard", exam_type, short_code],
    }

    if section in ("repeat_sentence", "write_from_dictation", "answer_short_question"):
        item["transcript"] = body[:500]
        item["answer_key"] = body[:500] if section != "answer_short_question" else None

    return item


class CaptureWatcher:
    """Singleton background watcher for Windows clipboard screenshots & copied text."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._active = False
        self._exam_type = "pte_core"
        self._section_hint = "auto"
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._last_text_hash: Optional[str] = None
        self._last_img_hash: Optional[str] = None
        self._stats = {"captured": 0, "added": 0, "duplicates": 0, "rejected": 0}
        self._events: List[Dict[str, Any]] = []

    def _record_event(self, status: str, section: str, title: str, detail: str, kind: str) -> None:
        ev = {
            "time": datetime.now(timezone.utc).strftime("%H:%M:%S"),
            "status": status,  # added | duplicate | rejected
            "section": section,
            "title": title,
            "detail": detail,
            "kind": kind,  # screenshot | text
        }
        with self._lock:
            self._events.insert(0, ev)
            self._events = self._events[:30]

    def _snapshot_current_clipboard(self) -> None:
        txt = _get_clipboard_text()
        self._last_text_hash = hashlib.sha256(txt.encode("utf-8")).hexdigest() if txt else None
        img = _get_clipboard_image()
        if img is not None:
            buf = io.BytesIO()
            img.save(buf, format="PNG")
            self._last_img_hash = hashlib.sha256(buf.getvalue()).hexdigest()
        else:
            self._last_img_hash = None

    def start(self, section_hint: str = "auto", exam_type: str = "pte_core") -> Dict[str, Any]:
        with self._lock:
            self._exam_type = exam_type or "pte_core"
            self._section_hint = section_hint or "auto"
            if self._active:
                return self.status()
            self._snapshot_current_clipboard()
            self._stop_event.clear()
            self._active = True
            self._thread = threading.Thread(target=self._loop, daemon=True, name="pte-capture-watcher")
            self._thread.start()
        return self.status()

    def stop(self) -> Dict[str, Any]:
        with self._lock:
            self._active = False
            self._stop_event.set()
        return self.status()

    def set_section_hint(self, section_hint: str, exam_type: Optional[str] = None) -> Dict[str, Any]:
        with self._lock:
            if exam_type:
                self._exam_type = exam_type
            self._section_hint = section_hint or "auto"
        return self.status()

    def status(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "active": self._active,
                "exam_type": self._exam_type,
                "section_hint": self._section_hint,
                "stats": dict(self._stats),
                "events": list(self._events),
            }

    def process_image(self, img: Image.Image, img_hash: str) -> None:
        with self._lock:
            exam_type = self._exam_type
            hint = self._section_hint
            self._stats["captured"] += 1

        # Save temp PNG for Windows OCR
        IMAGES_DIR.mkdir(parents=True, exist_ok=True)
        fname = f"cap_{img_hash[:18]}.png"
        target_path = IMAGES_DIR / fname
        img.save(target_path, format="PNG")

        ocr_text = _run_windows_ocr(target_path)
        candidate = _build_candidate_from_capture(
            raw_text=ocr_text,
            is_image=True,
            saved_image_rel=f"/media/images/{fname}",
            section_hint=hint,
            exam_type=exam_type,
        )
        enriched = classify_question(candidate)
        ok, reason = validate_question(enriched)
        if not ok:
            # Not a valid question -> remove saved image
            try:
                target_path.unlink(missing_ok=True)
            except Exception:
                pass
            with self._lock:
                self._stats["rejected"] += 1
            self._record_event("rejected", enriched.get("section", "?"), enriched.get("title", "Screenshot"), reason, "screenshot")
            return

        # Keep image on disk only if this section uses images
        if enriched.get("media_type") != "image":
            try:
                target_path.unlink(missing_ok=True)
            except Exception:
                pass
            enriched.pop("image_path", None)

        qid, is_new = upsert_question(enriched)
        with self._lock:
            if is_new:
                self._stats["added"] += 1
            else:
                self._stats["duplicates"] += 1
        self._record_event(
            "added" if is_new else "duplicate",
            enriched["section"],
            enriched["title"],
            f"ID #{qid}" if is_new else f"Already in DB (#{qid})",
            "screenshot",
        )

    def process_text(self, text: str) -> None:
        with self._lock:
            exam_type = self._exam_type
            hint = self._section_hint
            self._stats["captured"] += 1

        candidate = _build_candidate_from_capture(
            raw_text=text,
            is_image=False,
            saved_image_rel=None,
            section_hint=hint,
            exam_type=exam_type,
        )
        enriched = classify_question(candidate)
        ok, reason = validate_question(enriched)
        if not ok:
            with self._lock:
                self._stats["rejected"] += 1
            self._record_event("rejected", enriched.get("section", "?"), enriched.get("title", "Copied Text"), reason, "text")
            return

        qid, is_new = upsert_question(enriched)
        with self._lock:
            if is_new:
                self._stats["added"] += 1
            else:
                self._stats["duplicates"] += 1
        self._record_event(
            "added" if is_new else "duplicate",
            enriched["section"],
            enriched["title"],
            f"ID #{qid}" if is_new else f"Already in DB (#{qid})",
            "text",
        )

    def _loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                img = _get_clipboard_image()
                if img is not None:
                    buf = io.BytesIO()
                    img.save(buf, format="PNG")
                    ih = hashlib.sha256(buf.getvalue()).hexdigest()
                    if ih != self._last_img_hash:
                        self._last_img_hash = ih
                        self.process_image(img, ih)
                else:
                    txt = _get_clipboard_text()
                    if txt and len(txt.strip()) >= 12:
                        th = hashlib.sha256(txt.encode("utf-8")).hexdigest()
                        if th != self._last_text_hash:
                            self._last_text_hash = th
                            self.process_text(txt)
            except Exception:
                pass
            self._stop_event.wait(0.9)


capture_watcher = CaptureWatcher()
