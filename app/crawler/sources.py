"""Multilingual curated registry of official, unofficial & Telegram PTE Core sources.

Covers English, Persian, Chinese (真题/机经), Indian/Hindi/Nepal prep portals,
and public Telegram channels (t.me/s/...).
"""

from typing import Dict, List, Any

DEFAULT_SOURCES: List[Dict[str, Any]] = [
    # --- OFFICIAL PEARSON ---
    {
        "id": "pearson-pte-core-home",
        "name": "Pearson Official — PTE Core Overview",
        "url": "https://www.pearsonpte.com/pte-core",
        "source_type": "official",
        "is_official": True,
        "default_skill": None,
        "default_section": None,
    },
    # --- HIGH-PRECISION REAL EXAM BANKS ---
    {
        "id": "pteking-sitemap-core",
        "name": "PTEKing — Real Exam Bank (14 PTE Core Sections + Charts)",
        "url": "https://pteking.com/sitemap.xml",
        "source_type": "practice",
        "is_official": False,
        "default_skill": None,
        "default_section": None,
    },
    # --- ENGLISH GLOBAL PTE CORE PREP PORTALS (VERIFIED LIVE 200 URLs) ---
    {
        "id": "e2language-pte-core-email",
        "name": "E2Language — PTE Core Write Email Samples",
        "url": "https://www.e2language.com/blogs/pte/pte-core-write-email-task-samples-answer",
        "source_type": "practice",
        "is_official": False,
        "default_skill": "writing",
        "default_section": "write_email",
    },
    {
        "id": "e2language-pte-core",
        "name": "E2Language — PTE Core Test Format & Samples",
        "url": "https://blog.e2language.com/pte-core-test-format/",
        "source_type": "practice",
        "is_official": False,
        "default_skill": None,
        "default_section": None,
    },
    {
        "id": "ptecorepractice-home",
        "name": "PTECorePractice — PTE Core Practice & Mock Tests",
        "url": "https://www.ptecorepractice.com/",
        "source_type": "mock",
        "is_official": False,
        "default_skill": None,
        "default_section": None,
    },
    {
        "id": "gurully-pte-core-rts",
        "name": "Gurully — PTE Core Respond to a Situation",
        "url": "https://www.gurully.com/blog/pte-core-respond-to-a-situation/",
        "source_type": "practice",
        "is_official": False,
        "default_skill": "speaking",
        "default_section": "respond_to_situation",
    },
    {
        "id": "gurully-pte-core-email",
        "name": "Gurully — PTE Core Write Email",
        "url": "https://www.gurully.com/blog/pte-core-write-email/",
        "source_type": "practice",
        "is_official": False,
        "default_skill": "writing",
        "default_section": "write_email",
    },
    # --- CHINESE PTE CORE PORTALS (中文真题/机经) ---
    {
        "id": "lengqishui-cn-core",
        "name": "Lengqishui (中文) — PTE Core 机经与真题",
        "url": "https://www.lengqishui.com/",
        "source_type": "practice",
        "is_official": False,
        "default_skill": None,
        "default_section": None,
    },
    # --- PUBLIC TELEGRAM CHANNELS (t.me/s/...) ---
    {
        "id": "tg-language-academy-pte",
        "name": "Telegram — Language Academy PTE (Hindi/English)",
        "url": "https://t.me/s/LanguageAcademyPTE",
        "source_type": "telegram",
        "is_official": False,
        "default_skill": None,
        "default_section": None,
    },
    {
        "id": "tg-pte-apeuni",
        "name": "Telegram — PTE APEUni Community (Global/CN)",
        "url": "https://t.me/s/pteapeuni",
        "source_type": "telegram",
        "is_official": False,
        "default_skill": None,
        "default_section": None,
    },
]