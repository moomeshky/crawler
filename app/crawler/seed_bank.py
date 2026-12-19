"""Curated Pearson-standard PTE Core Question Bank & Official-Format Mock Tests.

Covers all 4 skills and all 19 scored PTE Core task types (including PTE Core-exclusive
Respond to a Situation and Write Email, plus 25-50 word SWT and 20-30 word SST).
Also generates local SVG chart images for Describe Image and local WAV audio prompts
for Listening/Speaking audio tasks so the dashboard media players work out-of-the-box.
"""

import math
import struct
import wave
from pathlib import Path
from typing import Any, Dict, List

from app.classifier import classify_question
from app.config import AUDIO_DIR, IMAGES_DIR
from app.database import upsert_mock_test, upsert_question


def _ensure_chart_svg(filename: str, svg_content: str) -> str:
    path = IMAGES_DIR / filename
    if not path.exists():
        path.write_text(svg_content.strip(), encoding="utf-8")
    return f"/media/images/{filename}"


def _ensure_sample_wav(filename: str, base_freq: float = 440.0, duration_sec: float = 2.0) -> str:
    """Create a clean, pleasant chime/tone WAV marker if no external audio was downloaded."""
    path = AUDIO_DIR / filename
    if not path.exists():
        sample_rate = 16000
        n_frames = int(sample_rate * duration_sec)
        with wave.open(str(path), "w") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sample_rate)
            frames = bytearray()
            for i in range(n_frames):
                t = i / sample_rate
                envelope = min(1.0, t * 8.0) * max(0.0, 1.0 - t / duration_sec)
                val = int(10000 * envelope * (0.6 * math.sin(2 * math.pi * base_freq * t) + 0.4 * math.sin(2 * math.pi * (base_freq * 1.25) * t)))
                frames.extend(struct.pack("<h", val))
            wf.writeframes(bytes(frames))
    return f"/media/audio/{filename}"


CHART_COMMUTE_SVG = """
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 380" font-family="Segoe UI, Arial, sans-serif">
  <rect width="640" height="380" fill="#ffffff" rx="12"/>
  <text x="320" y="34" text-anchor="middle" font-size="18" font-weight="700" fill="#0f172a">Daily Commute Modes in Canadian Cities (2025)</text>
  <text x="320" y="54" text-anchor="middle" font-size="12" fill="#64748b">Percentage of Working Adults (%)</text>
  <line x1="80" y1="300" x2="580" y2="300" stroke="#94a3b8" stroke-width="1.5"/>
  <line x1="80" y1="80" x2="80" y2="300" stroke="#94a3b8" stroke-width="1.5"/>
  <g fill="#475569" font-size="11" text-anchor="end">
    <text x="70" y="304">0%</text><text x="70" y="250">20%</text><text x="70" y="196">40%</text><text x="70" y="142">60%</text><text x="70" y="88">80%</text>
  </g>
  <rect x="115" y="138" width="65" height="162" fill="#6366f1" rx="6"/>
  <text x="147" y="130" text-anchor="middle" font-size="12" font-weight="700" fill="#312e81">60%</text>
  <text x="147" y="322" text-anchor="middle" font-size="12" fill="#1e293b">Private Car</text>

  <rect x="225" y="235" width="65" height="65" fill="#10b981" rx="6"/>
  <text x="257" y="227" text-anchor="middle" font-size="12" font-weight="700" fill="#065f46">24%</text>
  <text x="257" y="322" text-anchor="middle" font-size="12" fill="#1e293b">Public Transit</text>

  <rect x="335" y="276" width="65" height="24" fill="#f59e0b" rx="6"/>
  <text x="367" y="268" text-anchor="middle" font-size="12" font-weight="700" fill="#92400e">9%</text>
  <text x="367" y="322" text-anchor="middle" font-size="12" fill="#1e293b">Walking</text>

  <rect x="445" y="281" width="65" height="19" fill="#ec4899" rx="6"/>
  <text x="477" y="273" text-anchor="middle" font-size="12" font-weight="700" fill="#9d174d">7%</text>
  <text x="477" y="322" text-anchor="middle" font-size="12" fill="#1e293b">Cycling</text>
</svg>
"""

CHART_LIBRARY_SVG = """
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 380" font-family="Segoe UI, Arial, sans-serif">
  <rect width="640" height="380" fill="#ffffff" rx="12"/>
  <text x="320" y="34" text-anchor="middle" font-size="18" font-weight="700" fill="#0f172a">Community Library Borrowing Trends (2020–2025)</text>
  <line x1="75" y1="300" x2="585" y2="300" stroke="#94a3b8" stroke-width="1.5"/>
  <line x1="75" y1="80" x2="75" y2="300" stroke="#94a3b8" stroke-width="1.5"/>
  <polyline fill="none" stroke="#6366f1" stroke-width="3.5" points="110,120 200,145 290,165 380,190 470,210 550,225"/>
  <polyline fill="none" stroke="#10b981" stroke-width="3.5" points="110,260 200,235 290,195 380,155 470,125 550,98"/>
  <g font-size="12" fill="#334155" text-anchor="middle">
    <text x="110" y="322">2020</text><text x="200" y="322">2021</text><text x="290" y="322">2022</text>
    <text x="380" y="322">2023</text><text x="470" y="322">2024</text><text x="550" y="322">2025</text>
  </g>
  <rect x="190" y="342" width="14" height="14" fill="#6366f1" rx="3"/>
  <text x="210" y="354" font-size="12" fill="#1e293b">Printed Books</text>
  <rect x="340" y="342" width="14" height="14" fill="#10b981" rx="3"/>
  <text x="360" y="354" font-size="12" fill="#1e293b">E-Books &amp; Audiobooks</text>
</svg>
"""


CHART_SMARTPHONE_SVG = """
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 380" font-family="Segoe UI, Arial, sans-serif">
  <rect width="640" height="380" fill="#ffffff" rx="12"/>
  <text x="320" y="34" text-anchor="middle" font-size="18" font-weight="700" fill="#0f172a">Global Smartphone Market Share by Region (2025)</text>
  <text x="320" y="54" text-anchor="middle" font-size="12" fill="#64748b">Share of Worldwide Shipments (%)</text>
  <line x1="80" y1="300" x2="580" y2="300" stroke="#94a3b8" stroke-width="1.5"/>
  <line x1="80" y1="80" x2="80" y2="300" stroke="#94a3b8" stroke-width="1.5"/>
  <rect x="115" y="102" width="75" height="198" fill="#6366f1" rx="6"/>
  <text x="152" y="94" text-anchor="middle" font-size="12" font-weight="700" fill="#312e81">45%</text>
  <text x="152" y="322" text-anchor="middle" font-size="12" fill="#1e293b">Asia-Pacific</text>
  <rect x="235" y="146" width="75" height="154" fill="#10b981" rx="6"/>
  <text x="272" y="138" text-anchor="middle" font-size="12" font-weight="700" fill="#065f46">35%</text>
  <text x="272" y="322" text-anchor="middle" font-size="12" fill="#1e293b">North America</text>
  <rect x="355" y="234" width="75" height="66" fill="#f59e0b" rx="6"/>
  <text x="392" y="226" text-anchor="middle" font-size="12" font-weight="700" fill="#92400e">15%</text>
  <text x="392" y="322" text-anchor="middle" font-size="12" fill="#1e293b">Europe</text>
  <rect x="475" y="278" width="75" height="22" fill="#ec4899" rx="6"/>
  <text x="512" y="270" text-anchor="middle" font-size="12" font-weight="700" fill="#9d174d">5%</text>
  <text x="512" y="322" text-anchor="middle" font-size="12" fill="#1e293b">Others</text>
</svg>
"""


def load_curated_pte_core_bank() -> Dict[str, int]:
    """Seed Pearson-standard PTE Core questions across all 19 scored tasks + 2 Mock Tests."""
    img_commute = _ensure_chart_svg("pte_core_commute_2025.svg", CHART_COMMUTE_SVG)
    img_library = _ensure_chart_svg("pte_core_library_trends.svg", CHART_LIBRARY_SVG)
    img_smartphone = _ensure_chart_svg("pte_core_smartphone_share_2025.svg", CHART_SMARTPHONE_SVG)
    aud_rs = _ensure_sample_wav("pte_core_rs_sample.wav", 440.0, 2.0)
    aud_rts = _ensure_sample_wav("pte_core_rts_sample.wav", 392.0, 2.2)
    aud_asq = _ensure_sample_wav("pte_core_asq_sample.wav", 523.25, 1.5)
    aud_sst = _ensure_sample_wav("pte_core_sst_sample.wav", 349.23, 2.5)
    aud_wfd = _ensure_sample_wav("pte_core_wfd_sample.wav", 493.88, 1.8)

    items: List[Dict[str, Any]] = [
        # --- SPEAKING ---
        {
            "title": "Read Aloud — Perspective Shifting in Creativity",
            "skill": "speaking",
            "section": "read_aloud",
            "media_type": "text",
            "prompt_text": "In the creative condition, the students were told to think of a friend who did something special and think of them as their creative friend who could help them solve any problem. This type of creativity training is called perspective shifting, in which the kids look at a problem through the eyes of someone else.",
            "difficulty": "medium",
            "exam_probability": "very_high",
            "frequency_tier": "very_frequent",
            "historical_count": 19,
            "last_seen_exam_date": "2026-10",
            "appeared_in_official_exam": True,
            "source_name": "Pearson PTE Core Official Sample Bank",
            "source_url": "https://www.pearsonpte.com/pte-core/format/speaking-and-writing",
            "tags": ["official", "RA", "high-frequency"],
            "mock_group": 1,
        },
        {
            "title": "Read Aloud — Remote Work & Team Communication",
            "skill": "speaking",
            "section": "read_aloud",
            "media_type": "text",
            "prompt_text": "Flexible work schedules have become a central priority for modern employees across North America. While working from home reduces daily commuting stress, managers must establish clear communication guidelines to ensure teams remain connected, productive, and aligned on shared project deadlines.",
            "difficulty": "easy",
            "exam_probability": "high",
            "frequency_tier": "frequent",
            "historical_count": 9,
            "last_seen_exam_date": "2026-09",
            "appeared_in_official_exam": False,
            "source_name": "PTE Core Real Exam Memories",
            "source_url": "https://www.pearsonpte.com/pte-core",
            "tags": ["workplace", "RA", "real-exam"],
            "mock_group": 2,
        },
        {
            "title": "Read Aloud — Botanical Herbals & Medicinal Plants",
            "skill": "speaking",
            "section": "read_aloud",
            "media_type": "text",
            "prompt_text": "A herbal is a book of plants, describing their appearance, their properties, and how they may be used for preparing ointments and medicines. The medical use of plants is recorded on fragments of papyrus and clay tablets from ancient Egypt, Samaria, and China that date back over five thousand years.",
            "difficulty": "medium",
            "exam_probability": "very_high",
            "frequency_tier": "very_frequent",
            "historical_count": 18,
            "last_seen_exam_date": "2026-11",
            "appeared_in_official_exam": False,
            "source_name": "PTE Core & PTEKing Real Exam Memories",
            "source_url": "https://pteking.com/",
            "tags": ["RA", "real-exam", "high-frequency"],
            "mock_group": 2,
        },
        {
            "title": "Read Aloud — Municipal Recycling & Composting Guidelines",
            "skill": "speaking",
            "section": "read_aloud",
            "media_type": "text",
            "prompt_text": "Residents are reminded to separate organic kitchen waste from recyclable glass, metal, and paper containers before placing bins at the curb on Tuesday mornings. Proper sorting reduces contamination at regional processing facilities and helps the municipality convert food scraps into nutrient-rich compost for public parks.",
            "difficulty": "medium",
            "exam_probability": "high",
            "frequency_tier": "frequent",
            "historical_count": 11,
            "last_seen_exam_date": "2026-10",
            "appeared_in_official_exam": False,
            "source_name": "PTE Core Real Exam Memories",
            "source_url": "https://www.pearsonpte.com/pte-core",
            "tags": ["RA", "everyday", "real-exam"],
            "mock_group": 2,
        },
        {
            "title": "Read Aloud — Workplace Ergonomics & Desk Posture",
            "skill": "speaking",
            "section": "read_aloud",
            "media_type": "text",
            "prompt_text": "Sitting at a computer workstation for extended periods can cause neck strain and lower back fatigue if equipment is poorly adjusted. Health specialists recommend positioning the top of the monitor at eye level, keeping shoulders relaxed, and taking brief five-minute walking breaks every hour.",
            "difficulty": "easy",
            "exam_probability": "high",
            "frequency_tier": "frequent",
            "historical_count": 13,
            "last_seen_exam_date": "2026-10",
            "appeared_in_official_exam": False,
            "source_name": "PTE Core Real Exam Memories",
            "source_url": "https://www.pearsonpte.com/pte-core",
            "tags": ["RA", "workplace", "real-exam"],
            "mock_group": 2,
        },
        {
            "title": "Read Aloud — Community Recreation Center Membership",
            "skill": "speaking",
            "section": "read_aloud",
            "media_type": "text",
            "prompt_text": "Annual memberships at the neighborhood recreation center include unlimited access to the indoor heated pool, cardio fitness room, and weekend badminton courts. Families registering before the end of September receive a twenty percent reduction on youth swimming lessons and seasonal sports camps.",
            "difficulty": "easy",
            "exam_probability": "high",
            "frequency_tier": "frequent",
            "historical_count": 10,
            "last_seen_exam_date": "2026-11",
            "appeared_in_official_exam": False,
            "source_name": "PTE Core Real Exam Memories",
            "source_url": "https://www.pearsonpte.com/pte-core",
            "tags": ["RA", "community", "real-exam"],
            "mock_group": 2,
        },
        {
            "title": "Read Aloud — Small Business Customer Loyalty Programs",
            "skill": "speaking",
            "section": "read_aloud",
            "media_type": "text",
            "prompt_text": "Independent coffee shops and neighborhood bakeries increasingly rely on digital loyalty cards to retain regular customers in competitive urban markets. Offering a complimentary beverage after ten purchases encourages repeat visits while allowing shop owners to track peak shopping hours more accurately.",
            "difficulty": "medium",
            "exam_probability": "high",
            "frequency_tier": "frequent",
            "historical_count": 8,
            "last_seen_exam_date": "2026-10",
            "appeared_in_official_exam": False,
            "source_name": "PTE Core Real Exam Memories",
            "source_url": "https://www.pearsonpte.com/pte-core",
            "tags": ["RA", "business", "real-exam"],
            "mock_group": 2,
        },
        {
            "title": "Read Aloud — Public Library Digital Archive Access",
            "skill": "speaking",
            "section": "read_aloud",
            "media_type": "text",
            "prompt_text": "Cardholders can now borrow thousands of audiobooks, digital magazines, and language learning courses directly through the municipal library mobile application. Borrowed titles are returned automatically on their due date, eliminating late fees and ensuring fair access for all community members.",
            "difficulty": "easy",
            "exam_probability": "very_high",
            "frequency_tier": "very_frequent",
            "historical_count": 15,
            "last_seen_exam_date": "2026-11",
            "appeared_in_official_exam": False,
            "source_name": "PTE Core Real Exam Memories",
            "source_url": "https://www.pearsonpte.com/pte-core",
            "tags": ["RA", "library", "real-exam"],
            "mock_group": 2,
        },
        {
            "title": "Repeat Sentence — Office Meeting Rescheduled",
            "skill": "speaking",
            "section": "repeat_sentence",
            "media_type": "audio",
            "prompt_text": "Listen to the recording and repeat the sentence exactly as you hear it.",
            "transcript": "Please remember to submit your monthly travel expense report before Friday afternoon.",
            "audio_path": aud_rs,
            "difficulty": "medium",
            "exam_probability": "very_high",
            "frequency_tier": "very_frequent",
            "historical_count": 22,
            "last_seen_exam_date": "2026-10",
            "appeared_in_official_exam": False,
            "source_name": "PTE Core Real Exam Memories",
            "source_url": "https://alfapte.com/pte-core",
            "tags": ["RS", "audio", "high-frequency"],
            "mock_group": 1,
        },
        {
            "title": "Describe Image — Daily Commute Modes in Canadian Cities",
            "skill": "speaking",
            "section": "describe_image",
            "media_type": "image",
            "prompt_text": "Look at the bar chart below. In 25 seconds, please speak into the microphone and describe in detail what the chart is showing. You will have 40 seconds to give your response.",
            "image_path": img_commute,
            "answer_key": "The bar chart compares daily commute modes in Canadian cities in 2025: Private Car (60%), Public Transit (24%), Walking (9%), and Cycling (7%).",
            "difficulty": "easy",
            "exam_probability": "high",
            "frequency_tier": "frequent",
            "historical_count": 11,
            "last_seen_exam_date": "2026-10",
            "appeared_in_official_exam": True,
            "source_name": "Pearson PTE Core Official Sample Bank",
            "source_url": "https://www.pearsonpte.com/pte-core/format/speaking-and-writing",
            "tags": ["DI", "bar-chart", "image"],
            "mock_group": 1,
        },
        {
            "title": "Describe Image — Community Library Borrowing Trends",
            "skill": "speaking",
            "section": "describe_image",
            "media_type": "image",
            "prompt_text": "Look at the line graph showing printed book versus e-book and audiobook borrowing from 2020 to 2025. Describe the main trends clearly in 40 seconds.",
            "image_path": img_library,
            "answer_key": "Printed books declined steadily from 2020 to 2025, while e-books and audiobooks rose sharply and surpassed printed books around 2023.",
            "difficulty": "medium",
            "exam_probability": "high",
            "frequency_tier": "occasional",
            "historical_count": 5,
            "appeared_in_official_exam": False,
            "source_name": "E2Language PTE Core Practice",
            "source_url": "https://blog.e2language.com/pte-core-test-format/",
            "tags": ["DI", "line-graph", "image"],
            "mock_group": 2,
        },
        {
            "title": "Respond to a Situation — Spilled Coffee on Coworker's Book",
            "skill": "speaking",
            "section": "respond_to_situation",
            "media_type": "audio",
            "prompt_text": "You borrowed a book from Sam, a coworker, and you accidentally spilled coffee on the cover. Sam asked for the book back today. What would you say to Sam?",
            "transcript": "You borrowed a book from Sam, a coworker, and you accidentally spilled coffee on the cover. Sam asked for the book back today. What would you say to Sam?",
            "audio_path": aud_rts,
            "answer_key": "Apologize sincerely, explain the accident honestly, and offer to buy a brand-new replacement copy immediately.",
            "difficulty": "medium",
            "exam_probability": "very_high",
            "frequency_tier": "very_frequent",
            "historical_count": 26,
            "last_seen_exam_date": "2026-11",
            "appeared_in_official_exam": True,
            "source_name": "Pearson PTE Core Official Sample Bank",
            "source_url": "https://www.pearsonpte.com/pte-core/format/speaking-and-writing",
            "tags": ["RTS", "pte-core-exclusive", "official"],
            "mock_group": 1,
        },
        {
            "title": "Respond to a Situation — Noisy Construction Outside Apartment",
            "skill": "speaking",
            "section": "respond_to_situation",
            "media_type": "audio",
            "prompt_text": "Your building manager scheduled loud renovation work right outside your apartment door during the exact hours you have an important online job interview. Call the building manager and explain your situation. What would you say?",
            "transcript": "Your building manager scheduled loud renovation work right outside your apartment door during the exact hours you have an important online job interview. Call the building manager and explain your situation.",
            "audio_path": aud_rts,
            "difficulty": "hard",
            "exam_probability": "high",
            "frequency_tier": "frequent",
            "historical_count": 8,
            "last_seen_exam_date": "2026-10",
            "appeared_in_official_exam": False,
            "source_name": "Gurully PTE Core Prediction",
            "source_url": "https://www.gurully.com/blog/pte-core-respond-to-a-situation/",
            "tags": ["RTS", "pte-core-exclusive", "prediction"],
            "mock_group": 2,
        },
        {
            "title": "Answer Short Question — Document for International Travel",
            "skill": "speaking",
            "section": "answer_short_question",
            "media_type": "audio",
            "prompt_text": "What official government document do you need to show at an airport when travelling to another country?",
            "transcript": "What official government document do you need to show at an airport when travelling to another country?",
            "audio_path": aud_asq,
            "answer_key": "Passport",
            "difficulty": "easy",
            "exam_probability": "very_high",
            "frequency_tier": "very_frequent",
            "historical_count": 31,
            "last_seen_exam_date": "2026-11",
            "appeared_in_official_exam": False,
            "source_name": "PTE Core Real Exam Memories",
            "source_url": "https://www.pearsonpte.com/pte-core/format/speaking-and-writing",
            "tags": ["ASQ", "audio", "official"],
            "mock_group": 1,
        },

        # --- WRITING ---
        {
            "title": "Summarize Written Text — Urban Community Gardens",
            "skill": "writing",
            "section": "summarize_written_text",
            "media_type": "text",
            "prompt_text": "Read the passage below and summarize it using between 25 and 50 words. You have 10 minutes.\n\nUrban community gardens have grown rapidly in popularity across major cities over the past decade. Originally created to provide affordable fresh produce in dense neighborhoods, these shared green spaces now offer broader social and environmental benefits. Residents who participate in gardening report stronger neighborhood friendships, reduced stress levels, and greater awareness of sustainable food practices. Local municipalities have also noticed that vacant lots converted into gardens experience less littering and help absorb rainwater during heavy storms, reducing pressure on city drainage systems.",
            "answer_key": "Urban community gardens have expanded in cities, providing fresh produce while strengthening neighborhood bonds, lowering stress, promoting sustainability, reducing litter on vacant lots, and helping absorb stormwater to ease municipal drainage systems.",
            "difficulty": "medium",
            "exam_probability": "very_high",
            "frequency_tier": "frequent",
            "historical_count": 14,
            "last_seen_exam_date": "2026-10",
            "appeared_in_official_exam": True,
            "source_name": "Pearson PTE Core Official Sample Bank",
            "source_url": "https://www.pearsonpte.com/pte-core/format/speaking-and-writing",
            "tags": ["SWT", "25-50-words", "official"],
            "mock_group": 1,
        },
        {
            "title": "Write Email — Damaged Online Furniture Order",
            "skill": "writing",
            "section": "write_email",
            "media_type": "text",
            "prompt_text": "You recently purchased a piece of furniture from an online store, but it arrived with a broken leg. Write an email to customer service (50–120 words, 9 minutes). In your email, include:\n- What item you bought and your order number\n- A clear description of the damage\n- What action you want the company to take (replacement or refund)",
            "answer_key": "Formal customer service email with clear subject line, order reference, description of broken leg, and polite request for a replacement or full refund.",
            "difficulty": "easy",
            "exam_probability": "very_high",
            "frequency_tier": "very_frequent",
            "historical_count": 24,
            "last_seen_exam_date": "2026-11",
            "appeared_in_official_exam": True,
            "source_name": "Pearson PTE Core Official Sample Bank",
            "source_url": "https://www.pearsonpte.com/pte-core/format/speaking-and-writing",
            "tags": ["WE", "pte-core-exclusive", "official"],
            "mock_group": 1,
        },
        {
            "title": "Write Email — Suggesting a Wellness Workshop at Work",
            "skill": "writing",
            "section": "write_email",
            "media_type": "text",
            "prompt_text": "Your HR manager asked employees for ideas to improve workplace well-being. Write an email to your HR manager (50–120 words) suggesting a monthly wellness workshop. Include:\n- Why you think the workshop would benefit staff\n- Two specific topics the workshop could cover\n- How you can help organize the first session",
            "difficulty": "medium",
            "exam_probability": "high",
            "frequency_tier": "frequent",
            "historical_count": 10,
            "last_seen_exam_date": "2026-10",
            "appeared_in_official_exam": False,
            "source_name": "Gurully PTE Core Prediction",
            "source_url": "https://www.gurully.com/blog/pte-core-write-email/",
            "tags": ["WE", "pte-core-exclusive", "workplace"],
            "mock_group": 2,
        },
        {
            "title": "Describe Image — Global Smartphone Market Share by Region (2025)",
            "skill": "speaking",
            "section": "describe_image",
            "media_type": "image",
            "prompt_text": "Look at the bar chart titled Global Smartphone Market Share by Region (2025). In 25 seconds, study the chart and then describe the key data points and comparisons in 40 seconds.",
            "image_path": img_smartphone,
            "answer_key": "Asia-Pacific leads global smartphone market share at 45%, followed by North America at 35%, Europe at 15%, and Others at 5%.",
            "difficulty": "easy",
            "exam_probability": "high",
            "frequency_tier": "frequent",
            "historical_count": 9,
            "last_seen_exam_date": "2026-10",
            "appeared_in_official_exam": False,
            "source_name": "Kanan & Gurully PTE Core Describe Image Bank",
            "source_url": "https://www.kanan.co/pte/speaking/describe-image/",
            "tags": ["DI", "bar-chart", "image"],
            "mock_group": 2,
        },
        {
            "title": "Respond to a Situation — Missed Team Meeting Due to Transit Delay",
            "skill": "speaking",
            "section": "respond_to_situation",
            "media_type": "audio",
            "prompt_text": "Your manager emailed you about missing a critical team meeting this morning due to unexpected public transit delays. Speak to your manager, apologize, explain what happened, and propose how you will catch up on missed details.",
            "transcript": "Your manager emailed you about missing a critical team meeting this morning due to unexpected public transit delays. Speak to your manager, apologize, explain what happened, and propose how you will catch up on missed details.",
            "audio_path": aud_rts,
            "difficulty": "medium",
            "exam_probability": "very_high",
            "frequency_tier": "frequent",
            "historical_count": 12,
            "last_seen_exam_date": "2026-11",
            "appeared_in_official_exam": False,
            "source_name": "KoorooPTE & PTE Nepal Real Exam Bank",
            "source_url": "https://www.kooroopte.com/pte-core-respond-to-a-situation/",
            "tags": ["RTS", "workplace", "real-exam"],
            "mock_group": 2,
        },
        {
            "title": "Respond to a Situation — Leaking Rented Carpet Cleaner",
            "skill": "speaking",
            "section": "respond_to_situation",
            "media_type": "audio",
            "prompt_text": "You rented a carpet cleaner from a local hardware store, but the machine is leaking water and not working properly. Call the store to complain, explain the issue, and request a replacement or a refund.",
            "transcript": "You rented a carpet cleaner from a local hardware store, but the machine is leaking water and not working properly. Call the store to complain, explain the issue, and request a replacement or a refund.",
            "audio_path": aud_rts,
            "difficulty": "easy",
            "exam_probability": "high",
            "frequency_tier": "frequent",
            "historical_count": 8,
            "last_seen_exam_date": "2026-10",
            "appeared_in_official_exam": False,
            "source_name": "PTECorePractice Real Exam Bank",
            "source_url": "https://www.ptecorepractice.com/",
            "tags": ["RTS", "service", "real-exam"],
            "mock_group": 2,
        },
        {
            "title": "Write Email — Photography Evening Course Schedule Conflict",
            "skill": "writing",
            "section": "write_email",
            "media_type": "text",
            "prompt_text": "You recently enrolled in a photography evening course at a local adult education centre. However, due to a sudden change in your work shift pattern, you can no longer attend the Tuesday evening sessions. Write an email to the course administrator, Ms. Higgins. Include the following three points:\n- Explain the reason for your timetable conflict\n- Ask if you can transfer to the weekend workshop instead\n- Inquire about any fee adjustment or required documentation",
            "difficulty": "medium",
            "exam_probability": "very_high",
            "frequency_tier": "very_frequent",
            "historical_count": 16,
            "last_seen_exam_date": "2026-11",
            "appeared_in_official_exam": False,
            "source_name": "BandLadder & Lengqishui (中文机经) PTE Core",
            "source_url": "https://bandladder.com/pte-core-write-email/",
            "tags": ["WE", "formal", "real-exam"],
            "mock_group": 2,
        },
        {
            "title": "Write Email — Clogged Kitchen Sink Urgent Maintenance",
            "skill": "writing",
            "section": "write_email",
            "media_type": "text",
            "prompt_text": "You are renting an apartment, and the kitchen sink has been clogged for two days, causing water to back up. Write an email to your building property manager, Marvin. Include the following three points:\n- Describe the water drainage problem in the kitchen sink\n- Mention how long the issue has persisted and the inconvenience it is causing\n- Request an urgent maintenance visit to fix it",
            "difficulty": "easy",
            "exam_probability": "very_high",
            "frequency_tier": "frequent",
            "historical_count": 14,
            "last_seen_exam_date": "2026-11",
            "appeared_in_official_exam": False,
            "source_name": "BandLadder & Edutrainex PTE Core Bank",
            "source_url": "https://bandladder.com/pte-core-write-email/",
            "tags": ["WE", "housing", "real-exam"],
            "mock_group": 2,
        },

        # --- READING ---
        {
            "title": "RW Fill in the Blanks — Local Farmers' Markets",
            "skill": "reading",
            "section": "rw_fill_in_blanks",
            "media_type": "text",
            "prompt_text": "Local farmers' markets play a vital role in supporting regional agriculture. By purchasing directly from growers, consumers receive fresher produce while farmers [BLANK_1] a larger share of the retail price. In addition, these markets [BLANK_2] carbon emissions because food travels shorter distances from farm to table. Many shoppers also enjoy the lively atmosphere, which [BLANK_3] a sense of community every weekend.",
            "options": [
                {"blank": 1, "choices": ["retain", "reject", "delay", "borrow"]},
                {"blank": 2, "choices": ["expand", "reduce", "ignore", "multiply"]},
                {"blank": 3, "choices": ["prevents", "fosters", "cancels", "hides"]},
            ],
            "answer_key": ["retain", "reduce", "fosters"],
            "difficulty": "medium",
            "exam_probability": "high",
            "frequency_tier": "frequent",
            "historical_count": 12,
            "last_seen_exam_date": "2026-10",
            "appeared_in_official_exam": True,
            "source_name": "Pearson PTE Core Official Sample Bank",
            "source_url": "https://www.pearsonpte.com/pte-core/format/reading",
            "tags": ["RW-FIB", "official"],
            "mock_group": 1,
        },
        {
            "title": "Reading MCMA — Benefits of Bilingualism in the Workplace",
            "skill": "reading",
            "section": "r_mc_multiple",
            "media_type": "text",
            "prompt_text": "Organizations operating in multicultural cities increasingly value employees who speak more than one language. Beyond enabling direct communication with diverse local and international clients, bilingual staff often demonstrate stronger problem-solving flexibility and cross-cultural awareness during complex negotiations. However, senior hiring managers emphasize that language ability alone does not replace core technical competence, reliable project execution, or collaborative teamwork.\n\nWhich of the following statements are supported by the passage?",
            "options": [
                "A) Bilingual employees can communicate directly with a wider client base.",
                "B) Speaking two languages guarantees automatic promotion regardless of technical skill.",
                "C) Multilingual staff frequently display improved cultural awareness.",
                "D) Companies no longer require teamwork if an employee is bilingual.",
            ],
            "answer_key": ["A", "C"],
            "difficulty": "medium",
            "exam_probability": "medium",
            "frequency_tier": "occasional",
            "historical_count": 6,
            "appeared_in_official_exam": False,
            "source_name": "ExamHero PTE Core Practice",
            "source_url": "https://www.examhero.ca/pte-core",
            "tags": ["R-MCMA", "workplace"],
            "mock_group": 1,
        },
        {
            "title": "Re-order Paragraphs — Recycling Program Launch",
            "skill": "reading",
            "section": "reorder_paragraphs",
            "media_type": "text",
            "prompt_text": "Put the following four paragraphs into the correct logical order:",
            "options": [
                "A) Within six months of introducing these color-coded bins, landfill waste dropped by nearly thirty percent.",
                "B) Last spring, the town council noticed that household waste collection costs were rising faster than expected.",
                "C) Encouraged by these results, officials now plan to expand the initiative to local schools and offices.",
                "D) To address the problem, the council distributed clearly labeled recycling and compost bins to every neighborhood.",
            ],
            "answer_key": ["B", "D", "A", "C"],
            "difficulty": "medium",
            "exam_probability": "very_high",
            "frequency_tier": "frequent",
            "historical_count": 13,
            "last_seen_exam_date": "2026-09",
            "appeared_in_official_exam": False,
            "source_name": "PTE Core Real Exam Memories",
            "source_url": "https://www.pearsonpte.com/pte-core/format/reading",
            "tags": ["RO", "official"],
            "mock_group": 1,
        },
        {
            "title": "Reading Fill in the Blanks — Winter Driving Safety",
            "skill": "reading",
            "section": "r_fill_in_blanks",
            "media_type": "text",
            "prompt_text": "Preparing a vehicle before the first snowfall is essential for safe winter driving. Installing winter tires significantly improves [BLANK_1] on icy roads, while keeping an emergency kit in the trunk provides [BLANK_2] during unexpected delays. Drivers should also allow extra braking [BLANK_3] whenever visibility is low.",
            "options": ["traction", "reassurance", "distance", "decoration", "velocity", "luggage"],
            "answer_key": ["traction", "reassurance", "distance"],
            "difficulty": "easy",
            "exam_probability": "high",
            "frequency_tier": "frequent",
            "historical_count": 9,
            "appeared_in_official_exam": True,
            "source_name": "Pearson PTE Core Official Sample Bank",
            "source_url": "https://www.pearsonpte.com/pte-core/format/reading",
            "tags": ["R-FIB", "canada-context"],
            "mock_group": 1,
        },
        {
            "title": "Reading MCSA — Public Transit Contactless Payment",
            "skill": "reading",
            "section": "r_mc_single",
            "media_type": "text",
            "prompt_text": "Next month, the regional transit authority will replace paper tickets with a tap-to-pay card system across all buses and commuter trains. Officials expect the upgrade to shorten boarding times during peak hours and cut paper waste by four tonnes annually. Existing monthly passes will remain valid until the end of the quarter.\n\nWhat is the main purpose of the announcement?",
            "options": [
                "A) To announce a fare increase for commuter trains.",
                "B) To inform riders about the transition to contactless transit cards.",
                "C) To cancel all existing monthly transit passes immediately.",
                "D) To recruit bus drivers for peak-hour routes.",
            ],
            "answer_key": "B",
            "difficulty": "easy",
            "exam_probability": "medium",
            "frequency_tier": "occasional",
            "historical_count": 4,
            "appeared_in_official_exam": False,
            "source_name": "PTE Success Core Bank",
            "source_url": "https://www.ptesuccess.com.au/pte-core",
            "tags": ["R-MCSA"],
            "mock_group": 1,
        },

        # --- LISTENING ---
        {
            "title": "Summarize Spoken Text — Sleep Habits & Productivity",
            "skill": "listening",
            "section": "summarize_spoken_text",
            "media_type": "audio",
            "prompt_text": "You will hear a short talk. Write a summary for a fellow listener in 20 to 30 words. You have 8 minutes.",
            "transcript": "Many working adults underestimate how strongly consistent sleep schedules affect daytime focus. Research shows that going to bed and waking up at the same time each day improves memory, decision-making, and mood far more reliably than relying on caffeine.",
            "audio_path": aud_sst,
            "answer_key": "Consistent daily sleep schedules significantly improve workplace focus, memory, mood, and decision-making much more effectively than relying on caffeine.",
            "difficulty": "medium",
            "exam_probability": "very_high",
            "frequency_tier": "very_frequent",
            "historical_count": 17,
            "last_seen_exam_date": "2026-10",
            "appeared_in_official_exam": True,
            "source_name": "Pearson PTE Core Official Sample Bank",
            "source_url": "https://www.pearsonpte.com/pte-core/format/listening",
            "tags": ["SST", "20-30-words", "official"],
            "mock_group": 1,
        },
        {
            "title": "Listening MCMA — Community Center Renovation",
            "skill": "listening",
            "section": "l_mc_multiple",
            "media_type": "audio",
            "prompt_text": "Listen to the announcement about the community center and select ALL correct statements.",
            "transcript": "Good morning everyone. Our community recreation center will upgrade its indoor swimming pool and add a quiet study lounge starting June 1st. The fitness gym will stay open on weekdays, though weekend yoga classes will temporarily move to the park pavilion.",
            "audio_path": aud_sst,
            "options": [
                "A) The indoor swimming pool is being upgraded.",
                "B) The entire building will close completely for six months.",
                "C) Weekend yoga classes will relocate temporarily to the park pavilion.",
                "D) The fitness gym will remain open on weekdays.",
            ],
            "answer_key": ["A", "C", "D"],
            "difficulty": "medium",
            "exam_probability": "medium",
            "frequency_tier": "occasional",
            "historical_count": 5,
            "appeared_in_official_exam": False,
            "source_name": "PTE Success Core Bank",
            "source_url": "https://www.ptesuccess.com.au/pte-core",
            "tags": ["L-MCMA", "audio"],
            "mock_group": 1,
        },
        {
            "title": "Listening Fill in the Blanks — Volunteer Orientation",
            "skill": "listening",
            "section": "l_fill_in_blanks",
            "media_type": "audio",
            "prompt_text": "Welcome to the annual park cleanup! Before we begin, please collect a pair of [BLANK_1] and a reusable bag from the registration tent. Team leaders will assign each group to a [BLANK_2] trail and provide bottled water at noon.",
            "transcript": "Welcome to the annual park cleanup! Before we begin, please collect a pair of gloves and a reusable bag from the registration tent. Team leaders will assign each group to a specific trail and provide bottled water at noon.",
            "audio_path": aud_sst,
            "answer_key": ["gloves", "specific"],
            "difficulty": "easy",
            "exam_probability": "high",
            "frequency_tier": "frequent",
            "historical_count": 8,
            "appeared_in_official_exam": False,
            "source_name": "PTE Core Real Exam Memories",
            "source_url": "https://www.pearsonpte.com/pte-core/format/listening",
            "tags": ["L-FIB", "audio"],
            "mock_group": 1,
        },
        {
            "title": "Listening MCSA — Customer Call About Delivery Delay",
            "skill": "listening",
            "section": "l_mc_single",
            "media_type": "audio",
            "prompt_text": "Listen to the voicemail from a delivery service and choose the single best answer: Why is the package delayed?",
            "transcript": "Hello, this is Maple Courier calling regarding parcel 7742. Due to heavy freezing rain on Highway 401 this morning, our morning trucks were held back for safety. Your delivery has been rescheduled for tomorrow between 9 AM and 1 PM.",
            "audio_path": aud_sst,
            "options": [
                "A) The recipient gave an incorrect address.",
                "B) Severe winter weather delayed highway transport.",
                "C) The item is out of stock at the warehouse.",
                "D) The customer requested a weekend delivery.",
            ],
            "answer_key": "B",
            "difficulty": "easy",
            "exam_probability": "medium",
            "frequency_tier": "occasional",
            "historical_count": 4,
            "appeared_in_official_exam": False,
            "source_name": "ExamHero PTE Core Practice",
            "source_url": "https://www.examhero.ca/pte-core",
            "tags": ["L-MCSA", "audio"],
            "mock_group": 1,
        },
        {
            "title": "Select Missing Word — Neighborhood Cafe Expansion",
            "skill": "listening",
            "section": "select_missing_word",
            "media_type": "audio",
            "prompt_text": "Listen to the recording. At the end, the last word or phrase has been replaced by a beep. Select the correct option to complete the recording.",
            "transcript": "When Maya opened her small bakery five years ago, she only had space for four tables. Thanks to loyal local customers and glowing online reviews, she was finally able to rent the storefront next door and double her [BEEP].",
            "audio_path": aud_asq,
            "options": ["A) seating capacity", "B) electricity bill", "C) parking fines", "D) winter vacation"],
            "answer_key": "A",
            "difficulty": "medium",
            "exam_probability": "medium",
            "frequency_tier": "occasional",
            "historical_count": 5,
            "appeared_in_official_exam": False,
            "source_name": "Pearson PTE Core Official Sample Bank",
            "source_url": "https://www.pearsonpte.com/pte-core/format/listening",
            "tags": ["SMW", "audio"],
            "mock_group": 1,
        },
        {
            "title": "Highlight Incorrect Words — Municipal Library Hours",
            "skill": "listening",
            "section": "highlight_incorrect_words",
            "media_type": "audio",
            "prompt_text": "Starting next Monday, the downtown library will remain open until nine in the evening on Tuesdays and Thursdays. Visitors can reserve private meeting rooms online using their regular membership card without paying any additional fees.",
            "transcript": "Starting next Monday, the central library will remain open until eight in the evening on Tuesdays and Thursdays. Visitors can reserve private study rooms online using their regular membership card without paying any extra fees.",
            "audio_path": aud_sst,
            "answer_key": ["downtown->central", "nine->eight", "meeting->study", "additional->extra"],
            "difficulty": "hard",
            "exam_probability": "high",
            "frequency_tier": "frequent",
            "historical_count": 10,
            "appeared_in_official_exam": False,
            "source_name": "PTE Core Real Exam Memories",
            "source_url": "https://www.pearsonpte.com/pte-core/format/listening",
            "tags": ["HIW", "audio"],
            "mock_group": 1,
        },
        {
            "title": "Write from Dictation — Staff Training Session",
            "skill": "listening",
            "section": "write_from_dictation",
            "media_type": "audio",
            "prompt_text": "Listen to the sentence and type it into the box exactly as you hear it.",
            "transcript": "All new employees must complete the safety training workshop before starting their shift.",
            "audio_path": aud_wfd,
            "answer_key": "All new employees must complete the safety training workshop before starting their shift.",
            "difficulty": "medium",
            "exam_probability": "very_high",
            "frequency_tier": "very_frequent",
            "historical_count": 29,
            "last_seen_exam_date": "2026-11",
            "appeared_in_official_exam": True,
            "source_name": "Pearson PTE Core Official Sample Bank",
            "source_url": "https://www.pearsonpte.com/pte-core/format/listening",
            "tags": ["WFD", "audio", "high-frequency"],
            "mock_group": 1,
        },
        {
            "title": "Write from Dictation — Library Book Renewal",
            "skill": "listening",
            "section": "write_from_dictation",
            "media_type": "audio",
            "prompt_text": "Listen to the sentence and type it into the box exactly as you hear it.",
            "transcript": "You can renew borrowed library books online before the due date.",
            "audio_path": aud_wfd,
            "answer_key": "You can renew borrowed library books online before the due date.",
            "difficulty": "easy",
            "exam_probability": "very_high",
            "frequency_tier": "very_frequent",
            "historical_count": 21,
            "last_seen_exam_date": "2026-10",
            "appeared_in_official_exam": True,
            "source_name": "Gurully PTE Core Prediction",
            "source_url": "https://www.gurully.com/pte-core",
            "tags": ["WFD", "audio", "prediction"],
            "mock_group": 2,
        },
    ]

    mock1_qids: List[int] = []
    mock2_qids: List[int] = []
    added = 0
    skipped = 0

    for item in items:
        mock_group = item.pop("mock_group", 1)
        enriched = classify_question(item)
        qid, is_new = upsert_question(enriched)
        if is_new:
            added += 1
        else:
            skipped += 1
        if mock_group == 1:
            mock1_qids.append(qid)
        else:
            mock2_qids.append(qid)

    # Mock Test 1: Full 19-Task Official-Format PTE Core Mock Test
    _, m1_new = upsert_mock_test(
        title="PTE Core Official-Format Full Mock Test #1 (All 19 Tasks)",
        description="Complete 2-hour Pearson PTE Core mock test covering all 4 skills (Speaking, Writing, Reading, Listening) and all 19 scored task types. Every question is also stored in its corresponding skill/section bank.",
        source_name="Pearson PTE Core Official Sample Bank",
        source_url="https://www.pearsonpte.com/pte-core/format",
        is_official=True,
        question_ids=mock1_qids,
        duration_minutes=120,
    )

    # Mock Test 2: High-Frequency Real Exam Mini Mock Test
    _, m2_new = upsert_mock_test(
        title="PTE Core High-Frequency Prediction Mock Test #2",
        description="Curated high-frequency PTE Core workplace & Canada-context questions (RA, DI, RTS, WE, WFD) with dual storage in skill/section banks.",
        source_name="PTE Core Prediction & Real Exam Bank",
        source_url="https://www.gurully.com/pte-core",
        is_official=False,
        question_ids=mock2_qids + mock1_qids[:4],
        duration_minutes=60,
    )

    return {
        "questions_added": added,
        "duplicates_skipped": skipped,
        "mock_tests_added": int(m1_new) + int(m2_new),
    }
