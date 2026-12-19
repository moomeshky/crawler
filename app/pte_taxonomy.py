"""Official Pearson PTE Core Exam Taxonomy & Standards.

PTE Core is Pearson's 2-hour general/workplace English test accepted by IRCC (Canada).
It consists of 4 skills across 3 test parts and 19 scored task types (+ 1 unscored Personal Introduction).
"""

from typing import Dict, List, Any

SKILLS: Dict[str, Dict[str, Any]] = {
    "speaking": {
        "code": "speaking",
        "name_en": "Speaking",
        "name_fa": "اسپیکینگ (مکالمه)",
        "part": 1,
        "order": 1,
        "color": "#6366f1",
    },
    "writing": {
        "code": "writing",
        "name_en": "Writing",
        "name_fa": "رایتینگ (نگارش)",
        "part": 1,
        "order": 2,
        "color": "#ec4899",
    },
    "reading": {
        "code": "reading",
        "name_en": "Reading",
        "name_fa": "ریدینگ (خواندن)",
        "part": 2,
        "order": 3,
        "color": "#10b981",
    },
    "listening": {
        "code": "listening",
        "name_en": "Listening",
        "name_fa": "لیسنینگ (شنیداری)",
        "part": 3,
        "order": 4,
        "color": "#f59e0b",
    },
}

SECTIONS: Dict[str, Dict[str, Any]] = {
    # --- SPEAKING (Part 1) ---
    "personal_introduction": {
        "code": "personal_introduction",
        "short_code": "PI",
        "skill": "speaking",
        "name_en": "Personal Introduction",
        "name_fa": "معرفی شخصی (بدون نمره)",
        "scored": False,
        "media_type": "text",
        "order": 0,
        "pearson_standard": {
            "prep_seconds": 25,
            "response_seconds": 30,
            "description": "Unscored warm-up task to introduce yourself.",
        },
        "keywords": ["personal introduction", "introduce yourself"],
    },
    "read_aloud": {
        "code": "read_aloud",
        "short_code": "RA",
        "skill": "speaking",
        "name_en": "Read Aloud",
        "name_fa": "روخوانی متن",
        "scored": True,
        "media_type": "text",
        "order": 1,
        "pearson_standard": {
            "prompt_words_min": 25,
            "prompt_words_max": 65,
            "prep_seconds": 35,
            "response_seconds": 40,
            "description": "Read a short text (up to 60 words) clearly and naturally aloud.",
        },
        "keywords": ["read aloud", "reading aloud", "ra"],
    },
    "repeat_sentence": {
        "code": "repeat_sentence",
        "short_code": "RS",
        "skill": "speaking",
        "name_en": "Repeat Sentence",
        "name_fa": "تکرار جمله",
        "scored": True,
        "media_type": "audio",
        "order": 2,
        "pearson_standard": {
            "prompt_words_min": 5,
            "prompt_words_max": 18,
            "audio_seconds_max": 9,
            "response_seconds": 15,
            "description": "Listen to a spoken sentence (3-9s) and repeat it verbatim.",
        },
        "keywords": ["repeat sentence", "repeat the sentence", "rs"],
    },
    "describe_image": {
        "code": "describe_image",
        "short_code": "DI",
        "skill": "speaking",
        "name_en": "Describe Image",
        "name_fa": "توصیف تصویر",
        "scored": True,
        "media_type": "image",
        "order": 3,
        "pearson_standard": {
            "prep_seconds": 25,
            "response_seconds": 40,
            "description": "Examine an image, chart, map, or graph and describe key details.",
        },
        "keywords": ["describe image", "describe the image", "di", "bar chart", "pie chart", "line graph"],
    },
    "respond_to_situation": {
        "code": "respond_to_situation",
        "short_code": "RTS",
        "skill": "speaking",
        "name_en": "Respond to a Situation",
        "name_fa": "پاسخ به یک موقعیت",
        "scored": True,
        "media_type": "audio",
        "order": 4,
        "pearson_standard": {
            "prompt_words_min": 20,
            "prompt_words_max": 85,
            "prep_seconds": 20,
            "response_seconds": 40,
            "description": "PTE Core exclusive: Listen/read an everyday scenario and respond appropriately.",
        },
        "keywords": ["respond to a situation", "respond to situation", "rts", "what would you say"],
    },
    "answer_short_question": {
        "code": "answer_short_question",
        "short_code": "ASQ",
        "skill": "speaking",
        "name_en": "Answer Short Question",
        "name_fa": "پاسخ به سوال کوتاه",
        "scored": True,
        "media_type": "audio",
        "order": 5,
        "pearson_standard": {
            "prompt_words_min": 4,
            "prompt_words_max": 25,
            "audio_seconds_max": 9,
            "response_seconds": 10,
            "description": "Listen to a short question and give a simple one- or few-word answer.",
        },
        "keywords": ["answer short question", "short question", "asq"],
    },

    # --- WRITING (Part 1) ---
    "summarize_written_text": {
        "code": "summarize_written_text",
        "short_code": "SWT",
        "skill": "writing",
        "name_en": "Summarize Written Text",
        "name_fa": "خلاصه‌نویسی متن نوشتاری",
        "scored": True,
        "media_type": "text",
        "order": 6,
        "pearson_standard": {
            "prompt_words_min": 60,
            "prompt_words_max": 250,
            "target_words_min": 25,
            "target_words_max": 50,
            "time_minutes": 10,
            "description": "PTE Core: Read a passage (up to 200 words) and summarize in 25-50 words.",
        },
        "keywords": ["summarize written text", "summarise written text", "swt"],
    },
    "write_email": {
        "code": "write_email",
        "short_code": "WE",
        "skill": "writing",
        "name_en": "Write Email",
        "name_fa": "نوشتن ایمیل",
        "scored": True,
        "media_type": "text",
        "order": 7,
        "pearson_standard": {
            "prompt_words_min": 20,
            "prompt_words_max": 140,
            "target_words_min": 50,
            "target_words_max": 120,
            "time_minutes": 9,
            "description": "PTE Core exclusive: Write an email (50-120 words) addressing 3 bullet points.",
        },
        "keywords": ["write email", "write an email", "email writing", "we"],
    },

    # --- READING (Part 2) ---
    "rw_fill_in_blanks": {
        "code": "rw_fill_in_blanks",
        "short_code": "RW-FIB",
        "skill": "reading",
        "name_en": "Reading & Writing: Fill in the Blanks",
        "name_fa": "پر کردن جای خالی (ریدینگ و رایتینگ)",
        "scored": True,
        "media_type": "text",
        "order": 8,
        "pearson_standard": {
            "prompt_words_min": 60,
            "prompt_words_max": 320,
            "description": "Select the best word from dropdown lists to complete a passage.",
        },
        "keywords": ["reading & writing: fill in the blanks", "reading and writing fill in the blanks", "rw fib", "rw-fib"],
    },
    "r_mc_multiple": {
        "code": "r_mc_multiple",
        "short_code": "R-MCMA",
        "skill": "reading",
        "name_en": "Multiple Choice, Multiple Answers (Reading)",
        "name_fa": "چندگزینه‌ای با چند پاسخ (ریدینگ)",
        "scored": True,
        "media_type": "text",
        "order": 9,
        "pearson_standard": {
            "prompt_words_min": 60,
            "prompt_words_max": 320,
            "description": "Read a passage and select all correct options.",
        },
        "keywords": ["multiple choice, multiple answers", "multiple choice choose multiple", "r-mcma", "mcma"],
    },
    "reorder_paragraphs": {
        "code": "reorder_paragraphs",
        "short_code": "RO",
        "skill": "reading",
        "name_en": "Re-order Paragraphs",
        "name_fa": "مرتب‌سازی پاراگراف‌ها",
        "scored": True,
        "media_type": "text",
        "order": 10,
        "pearson_standard": {
            "prompt_words_min": 40,
            "prompt_words_max": 200,
            "description": "Arrange scrambled text boxes into the correct logical order.",
        },
        "keywords": ["re-order paragraphs", "reorder paragraphs", "reorder paragraph", "ro"],
    },
    "r_fill_in_blanks": {
        "code": "r_fill_in_blanks",
        "short_code": "R-FIB",
        "skill": "reading",
        "name_en": "Reading: Fill in the Blanks",
        "name_fa": "پر کردن جای خالی (ریدینگ - کشیدن و رها کردن)",
        "scored": True,
        "media_type": "text",
        "order": 11,
        "pearson_standard": {
            "prompt_words_min": 40,
            "prompt_words_max": 150,
            "description": "Drag and drop words from a word bank into gaps in a short text.",
        },
        "keywords": ["reading: fill in the blanks", "reading fill in the blanks", "r-fib", "drag and drop"],
    },
    "r_mc_single": {
        "code": "r_mc_single",
        "short_code": "R-MCSA",
        "skill": "reading",
        "name_en": "Multiple Choice, Single Answer (Reading)",
        "name_fa": "چندگزینه‌ای با یک پاسخ (ریدینگ)",
        "scored": True,
        "media_type": "text",
        "order": 12,
        "pearson_standard": {
            "prompt_words_min": 60,
            "prompt_words_max": 320,
            "description": "Read a passage and choose the single best answer.",
        },
        "keywords": ["multiple choice, single answer", "multiple choice choose single", "r-mcsa", "mcsa"],
    },

    # --- LISTENING (Part 3) ---
    "summarize_spoken_text": {
        "code": "summarize_spoken_text",
        "short_code": "SST",
        "skill": "listening",
        "name_en": "Summarize Spoken Text",
        "name_fa": "خلاصه‌نویسی متن گفتاری",
        "scored": True,
        "media_type": "audio",
        "order": 13,
        "pearson_standard": {
            "audio_seconds_min": 45,
            "audio_seconds_max": 75,
            "target_words_min": 20,
            "target_words_max": 30,
            "time_minutes": 8,
            "description": "PTE Core: Listen to an audio clip (45-75s) and write a 20-30 word summary.",
        },
        "keywords": ["summarize spoken text", "summarise spoken text", "sst"],
    },
    "l_mc_multiple": {
        "code": "l_mc_multiple",
        "short_code": "L-MCMA",
        "skill": "listening",
        "name_en": "Multiple Choice, Multiple Answers (Listening)",
        "name_fa": "چندگزینه‌ای با چند پاسخ (لیسنینگ)",
        "scored": True,
        "media_type": "audio",
        "order": 14,
        "pearson_standard": {
            "audio_seconds_min": 30,
            "audio_seconds_max": 75,
            "description": "Listen to a recording and select all correct options.",
        },
        "keywords": ["listening multiple choice multiple", "l-mcma"],
    },
    "l_fill_in_blanks": {
        "code": "l_fill_in_blanks",
        "short_code": "L-FIB",
        "skill": "listening",
        "name_en": "Listening: Fill in the Blanks",
        "name_fa": "پر کردن جای خالی (لیسنینگ)",
        "scored": True,
        "media_type": "audio",
        "order": 15,
        "pearson_standard": {
            "audio_seconds_min": 30,
            "audio_seconds_max": 60,
            "description": "Listen to audio and type missing words into the transcript.",
        },
        "keywords": ["listening: fill in the blanks", "listening fill in the blanks", "l-fib"],
    },
    "l_mc_single": {
        "code": "l_mc_single",
        "short_code": "L-MCSA",
        "skill": "listening",
        "name_en": "Multiple Choice, Single Answer (Listening)",
        "name_fa": "چندگزینه‌ای با یک پاسخ (لیسنینگ)",
        "scored": True,
        "media_type": "audio",
        "order": 16,
        "pearson_standard": {
            "audio_seconds_min": 30,
            "audio_seconds_max": 60,
            "description": "Listen to audio and select the single correct answer.",
        },
        "keywords": ["listening multiple choice single", "l-mcsa"],
    },
    "select_missing_word": {
        "code": "select_missing_word",
        "short_code": "SMW",
        "skill": "listening",
        "name_en": "Select Missing Word",
        "name_fa": "انتخاب کلمه جاافتاده",
        "scored": True,
        "media_type": "audio",
        "order": 17,
        "pearson_standard": {
            "audio_seconds_min": 20,
            "audio_seconds_max": 70,
            "description": "Listen to a clip ending in a beep and select the missing final word/phrase.",
        },
        "keywords": ["select missing word", "smw"],
    },
    "highlight_incorrect_words": {
        "code": "highlight_incorrect_words",
        "short_code": "HIW",
        "skill": "listening",
        "name_en": "Highlight Incorrect Words",
        "name_fa": "مشخص کردن کلمات نادرست",
        "scored": True,
        "media_type": "audio",
        "order": 18,
        "pearson_standard": {
            "audio_seconds_min": 15,
            "audio_seconds_max": 50,
            "description": "Listen to a recording and click words in the transcript that differ.",
        },
        "keywords": ["highlight incorrect words", "hiw"],
    },
    "write_from_dictation": {
        "code": "write_from_dictation",
        "short_code": "WFD",
        "skill": "listening",
        "name_en": "Write from Dictation",
        "name_fa": "نوشتن از روی فایل صوتی (دیکته)",
        "scored": True,
        "media_type": "audio",
        "order": 19,
        "pearson_standard": {
            "prompt_words_min": 6,
            "prompt_words_max": 18,
            "audio_seconds_max": 7,
            "description": "Listen to a short sentence and type it accurately.",
        },
        "keywords": ["write from dictation", "wfd", "dictation"],
    },
}

DIFFICULTY_LEVELS = {
    "easy": {"code": "easy", "name_en": "Easy", "name_fa": "آسان"},
    "medium": {"code": "medium", "name_en": "Medium", "name_fa": "متوسط"},
    "hard": {"code": "hard", "name_en": "Hard", "name_fa": "سخت"},
}

PROBABILITY_LEVELS = {
    "low": {"code": "low", "name_en": "Low", "name_fa": "کم"},
    "medium": {"code": "medium", "name_en": "Medium", "name_fa": "متوسط"},
    "high": {"code": "high", "name_en": "High", "name_fa": "زیاد"},
    "very_high": {"code": "very_high", "name_en": "Very High (Prediction)", "name_fa": "بسیار زیاد (پیش‌بینی)"},
}

FREQUENCY_TIERS = {
    "unknown": {"code": "unknown", "name_en": "Unknown", "name_fa": "نامشخص"},
    "rare": {"code": "rare", "name_en": "Rare", "name_fa": "نادر"},
    "occasional": {"code": "occasional", "name_en": "Occasional", "name_fa": "گاه‌به‌گاه"},
    "frequent": {"code": "frequent", "name_en": "Frequent", "name_fa": "پرتکرار"},
    "very_frequent": {"code": "very_frequent", "name_en": "Very Frequent", "name_fa": "بسیار پرتکرار"},
}

VALIDITY_LEVELS = {
    "official_verified": {
        "code": "official_verified",
        "name_en": "Official Verified (Real Exam / Pearson)",
        "name_fa": "کاملاً معتبر (آزمون رسمی / پیرسون)",
    },
    "high_standard": {
        "code": "high_standard",
        "name_en": "High Standard (Pearson Compliant)",
        "name_fa": "استاندارد بالا (منطبق با پیرسون)",
    },
    "moderate_standard": {
        "code": "moderate_standard",
        "name_en": "Moderate Standard",
        "name_fa": "استاندارد متوسط",
    },
    "needs_review": {
        "code": "needs_review",
        "name_en": "Needs Review",
        "name_fa": "نیازمند بررسی",
    },
}


def get_taxonomy_payload() -> Dict[str, Any]:
    skills_list: List[Dict[str, Any]] = []
    for skill_code, skill in sorted(SKILLS.items(), key=lambda kv: kv[1]["order"]):
        skill_sections = [
            sec for sec in SECTIONS.values() if sec["skill"] == skill_code
        ]
        skill_sections.sort(key=lambda s: s["order"])
        skills_list.append({**skill, "sections": skill_sections})
    return {
        "skills": skills_list,
        "sections": SECTIONS,
        "difficulty_levels": DIFFICULTY_LEVELS,
        "probability_levels": PROBABILITY_LEVELS,
        "frequency_tiers": FREQUENCY_TIERS,
        "validity_levels": VALIDITY_LEVELS,
    }
