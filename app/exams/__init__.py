"""Multi-Exam Registry & Taxonomies (PTE Core, CELPIP, TCF, TEF).

Provides a clean, extensible registry so each exam has its own skills,
sections, language/OCR settings, official domains, and metadata while
sharing the same database, media store, capture watcher, and dashboard.
"""

from typing import Any, Dict, List, Optional

from app.pte_taxonomy import (
    DIFFICULTY_LEVELS,
    FREQUENCY_TIERS,
    PROBABILITY_LEVELS,
    SECTIONS as PTE_CORE_SECTIONS,
    SKILLS as PTE_CORE_SKILLS,
    VALIDITY_LEVELS,
)

# --- CELPIP (Canadian English) ---
CELPIP_SKILLS: Dict[str, Dict[str, Any]] = {
    "listening": {"code": "listening", "name_en": "Listening", "name_fa": "لیسنینگ (شنیداری)", "part": 1, "order": 1, "color": "#f59e0b"},
    "reading": {"code": "reading", "name_en": "Reading", "name_fa": "ریدینگ (خواندن)", "part": 2, "order": 2, "color": "#10b981"},
    "writing": {"code": "writing", "name_en": "Writing", "name_fa": "رایتینگ (نگارش)", "part": 3, "order": 3, "color": "#ec4899"},
    "speaking": {"code": "speaking", "name_en": "Speaking", "name_fa": "اسپیکینگ (مکالمه)", "part": 4, "order": 4, "color": "#6366f1"},
}

CELPIP_SECTIONS: Dict[str, Dict[str, Any]] = {
    "celpip_l_part1": {"code": "celpip_l_part1", "short_code": "L1", "skill": "listening", "name_en": "Part 1: Listening to Problem Solving", "name_fa": "بخش ۱: حل مسئله", "scored": True, "media_type": "audio", "order": 1, "keywords": ["problem solving", "listening part 1"]},
    "celpip_l_part2": {"code": "celpip_l_part2", "short_code": "L2", "skill": "listening", "name_en": "Part 2: Listening to a Daily Life Conversation", "name_fa": "بخش ۲: مکالمه روزمره", "scored": True, "media_type": "audio", "order": 2, "keywords": ["daily life conversation", "listening part 2"]},
    "celpip_l_part3": {"code": "celpip_l_part3", "short_code": "L3", "skill": "listening", "name_en": "Part 3: Listening for Information", "name_fa": "بخش ۳: شنیدن برای اطلاعات", "scored": True, "media_type": "audio", "order": 3, "keywords": ["listening for information", "listening part 3"]},
    "celpip_l_part4": {"code": "celpip_l_part4", "short_code": "L4", "skill": "listening", "name_en": "Part 4: Listening to a News Item", "name_fa": "بخش ۴: خبر", "scored": True, "media_type": "audio", "order": 4, "keywords": ["news item", "listening part 4"]},
    "celpip_l_part5": {"code": "celpip_l_part5", "short_code": "L5", "skill": "listening", "name_en": "Part 5: Listening to a Discussion", "name_fa": "بخش ۵: بحث و گفتگو", "scored": True, "media_type": "audio", "order": 5, "keywords": ["listening to a discussion", "listening part 5"]},
    "celpip_l_part6": {"code": "celpip_l_part6", "short_code": "L6", "skill": "listening", "name_en": "Part 6: Listening for Viewpoints", "name_fa": "بخش ۶: دیدگاه‌ها", "scored": True, "media_type": "audio", "order": 6, "keywords": ["viewpoints", "listening part 6"]},
    "celpip_r_part1": {"code": "celpip_r_part1", "short_code": "R1", "skill": "reading", "name_en": "Part 1: Reading Correspondence", "name_fa": "بخش ۱: خواندن مکاتبات/ایمیل", "scored": True, "media_type": "text", "order": 7, "keywords": ["reading correspondence", "reading part 1"]},
    "celpip_r_part2": {"code": "celpip_r_part2", "short_code": "R2", "skill": "reading", "name_en": "Part 2: Reading to Apply a Diagram", "name_fa": "بخش ۲: کاربرد دیاگرام", "scored": True, "media_type": "image", "order": 8, "keywords": ["apply a diagram", "reading part 2"]},
    "celpip_r_part3": {"code": "celpip_r_part3", "short_code": "R3", "skill": "reading", "name_en": "Part 3: Reading for Information", "name_fa": "بخش ۳: خواندن برای اطلاعات", "scored": True, "media_type": "text", "order": 9, "keywords": ["reading for information", "reading part 3"]},
    "celpip_r_part4": {"code": "celpip_r_part4", "short_code": "R4", "skill": "reading", "name_en": "Part 4: Reading for Viewpoints", "name_fa": "بخش ۴: دیدگاه‌ها", "scored": True, "media_type": "text", "order": 10, "keywords": ["reading for viewpoints", "reading part 4"]},
    "celpip_w_task1": {"code": "celpip_w_task1", "short_code": "W1", "skill": "writing", "name_en": "Task 1: Writing an Email", "name_fa": "تسک ۱: نوشتن ایمیل (۱۵۰-۲۰۰ کلمه)", "scored": True, "media_type": "text", "order": 11, "keywords": ["writing an email", "write an email", "150-200 words", "writing task 1"]},
    "celpip_w_task2": {"code": "celpip_w_task2", "short_code": "W2", "skill": "writing", "name_en": "Task 2: Responding to Survey Questions", "name_fa": "تسک ۲: پاسخ به نظرسنجی (۱۵۰-۲۰۰ کلمه)", "scored": True, "media_type": "text", "order": 12, "keywords": ["survey questions", "opinion survey", "writing task 2"]},
    "celpip_s_task1": {"code": "celpip_s_task1", "short_code": "S1", "skill": "speaking", "name_en": "Task 1: Giving Advice", "name_fa": "تسک ۱: توصیه کردن", "scored": True, "media_type": "text", "order": 13, "keywords": ["giving advice", "give advice", "speaking task 1"]},
    "celpip_s_task2": {"code": "celpip_s_task2", "short_code": "S2", "skill": "speaking", "name_en": "Task 2: Talking about a Personal Experience", "name_fa": "تسک ۲: تجربه شخصی", "scored": True, "media_type": "text", "order": 14, "keywords": ["personal experience", "speaking task 2"]},
    "celpip_s_task3": {"code": "celpip_s_task3", "short_code": "S3", "skill": "speaking", "name_en": "Task 3: Describing a Scene", "name_fa": "تسک ۳: توصیف صحنه", "scored": True, "media_type": "image", "order": 15, "keywords": ["describing a scene", "describe the scene", "speaking task 3"]},
    "celpip_s_task4": {"code": "celpip_s_task4", "short_code": "S4", "skill": "speaking", "name_en": "Task 4: Making Predictions", "name_fa": "تسک ۴: پیش‌بینی", "scored": True, "media_type": "image", "order": 16, "keywords": ["making predictions", "what will happen next", "speaking task 4"]},
    "celpip_s_task5": {"code": "celpip_s_task5", "short_code": "S5", "skill": "speaking", "name_en": "Task 5: Comparing and Persuading", "name_fa": "تسک ۵: مقایسه و متقاعدسازی", "scored": True, "media_type": "image", "order": 17, "keywords": ["comparing and persuading", "persuade", "speaking task 5"]},
    "celpip_s_task6": {"code": "celpip_s_task6", "short_code": "S6", "skill": "speaking", "name_en": "Task 6: Dealing with a Difficult Situation", "name_fa": "تسک ۶: موقعیت دشوار", "scored": True, "media_type": "text", "order": 18, "keywords": ["difficult situation", "speaking task 6"]},
    "celpip_s_task7": {"code": "celpip_s_task7", "short_code": "S7", "skill": "speaking", "name_en": "Task 7: Expressing Opinions", "name_fa": "تسک ۷: بیان نظر", "scored": True, "media_type": "text", "order": 19, "keywords": ["expressing opinions", "speaking task 7"]},
    "celpip_s_task8": {"code": "celpip_s_task8", "short_code": "S8", "skill": "speaking", "name_en": "Task 8: Describing an Unusual Situation", "name_fa": "تسک ۸: توصیف موقعیت غیرعادی", "scored": True, "media_type": "image", "order": 20, "keywords": ["unusual situation", "speaking task 8"]},
}

# --- TCF (Test de connaissance du français) ---
TCF_SKILLS: Dict[str, Dict[str, Any]] = {
    "listening": {"code": "listening", "name_en": "Compréhension orale", "name_fa": "درک شنیداری (CO)", "part": 1, "order": 1, "color": "#f59e0b"},
    "reading": {"code": "reading", "name_en": "Compréhension écrite & Structures", "name_fa": "درک نوشتاری و ساختار (CE/SL)", "part": 2, "order": 2, "color": "#10b981"},
    "writing": {"code": "writing", "name_en": "Expression écrite", "name_fa": "نگارش (EE)", "part": 3, "order": 3, "color": "#ec4899"},
    "speaking": {"code": "speaking", "name_en": "Expression orale", "name_fa": "مکالمه (EO)", "part": 4, "order": 4, "color": "#6366f1"},
}

TCF_SECTIONS: Dict[str, Dict[str, Any]] = {
    "tcf_co": {"code": "tcf_co", "short_code": "CO", "skill": "listening", "name_en": "Compréhension orale", "name_fa": "درک شنیداری (CO)", "scored": True, "media_type": "audio", "order": 1, "keywords": ["compréhension orale", "comprehension orale", "écoutez"]},
    "tcf_ce": {"code": "tcf_ce", "short_code": "CE", "skill": "reading", "name_en": "Compréhension écrite", "name_fa": "درک نوشتاری (CE)", "scored": True, "media_type": "text", "order": 2, "keywords": ["compréhension écrite", "comprehension ecrite", "lisez le texte"]},
    "tcf_sl": {"code": "tcf_sl", "short_code": "SL", "skill": "reading", "name_en": "Maîtrise des structures de la langue", "name_fa": "ساختارهای زبان و گرامر (SL)", "scored": True, "media_type": "text", "order": 3, "keywords": ["structures de la langue", "maîtrise des structures"]},
    "tcf_ee_t1": {"code": "tcf_ee_t1", "short_code": "EE1", "skill": "writing", "name_en": "Expression écrite — Tâche 1 (Message)", "name_fa": "نگارش تسک ۱ (پیام ۶۰-۱۲۰ کلمه)", "scored": True, "media_type": "text", "order": 4, "keywords": ["tâche 1", "tache 1", "expression écrite 1"]},
    "tcf_ee_t2": {"code": "tcf_ee_t2", "short_code": "EE2", "skill": "writing", "name_en": "Expression écrite — Tâche 2 (Récit / Article)", "name_fa": "نگارش تسک ۲ (مقاله/گزارش ۱۲۰-۱۵۰ کلمه)", "scored": True, "media_type": "text", "order": 5, "keywords": ["tâche 2", "tache 2", "expression écrite 2"]},
    "tcf_ee_t3": {"code": "tcf_ee_t3", "short_code": "EE3", "skill": "writing", "name_en": "Expression écrite — Tâche 3 (Synthèse & Avis)", "name_fa": "نگارش تسک ۳ (تحلیل و نظر ۱۲۰-۱۸۰ کلمه)", "scored": True, "media_type": "text", "order": 6, "keywords": ["tâche 3", "tache 3", "expression écrite 3", "deux documents"]},
    "tcf_eo_t1": {"code": "tcf_eo_t1", "short_code": "EO1", "skill": "speaking", "name_en": "Expression orale — Tâche 1 (Entretien)", "name_fa": "مکالمه تسک ۱ (مصاحبه)", "scored": True, "media_type": "text", "order": 7, "keywords": ["entretien dirigé", "expression orale 1"]},
    "tcf_eo_t2": {"code": "tcf_eo_t2", "short_code": "EO2", "skill": "speaking", "name_en": "Expression orale — Tâche 2 (Interaction)", "name_fa": "مکالمه تسک ۲ (تعامل و سوال)", "scored": True, "media_type": "text", "order": 8, "keywords": ["exercice en interaction", "expression orale 2"]},
    "tcf_eo_t3": {"code": "tcf_eo_t3", "short_code": "EO3", "skill": "speaking", "name_en": "Expression orale — Tâche 3 (Point de vue)", "name_fa": "مکالمه تسک ۳ (بیان دیدگاه)", "scored": True, "media_type": "text", "order": 9, "keywords": ["expression d'un point de vue", "expression orale 3"]},
}

# --- TEF (Test d'évaluation de français) ---
TEF_SKILLS: Dict[str, Dict[str, Any]] = {
    "listening": {"code": "listening", "name_en": "Compréhension orale", "name_fa": "درک شنیداری (CO)", "part": 1, "order": 1, "color": "#f59e0b"},
    "reading": {"code": "reading", "name_en": "Compréhension écrite & Lexique", "name_fa": "درک نوشتاری و واژگان (CE/LS)", "part": 2, "order": 2, "color": "#10b981"},
    "writing": {"code": "writing", "name_en": "Expression écrite", "name_fa": "نگارش (EE)", "part": 3, "order": 3, "color": "#ec4899"},
    "speaking": {"code": "speaking", "name_en": "Expression orale", "name_fa": "مکالمه (EO)", "part": 4, "order": 4, "color": "#6366f1"},
}

TEF_SECTIONS: Dict[str, Dict[str, Any]] = {
    "tef_co": {"code": "tef_co", "short_code": "CO", "skill": "listening", "name_en": "Compréhension orale", "name_fa": "درک شنیداری (CO)", "scored": True, "media_type": "audio", "order": 1, "keywords": ["compréhension orale", "comprehension orale"]},
    "tef_ce": {"code": "tef_ce", "short_code": "CE", "skill": "reading", "name_en": "Compréhension écrite", "name_fa": "درک نوشتاری (CE)", "scored": True, "media_type": "text", "order": 2, "keywords": ["compréhension écrite", "comprehension ecrite"]},
    "tef_ls": {"code": "tef_ls", "short_code": "LS", "skill": "reading", "name_en": "Lexique et structure", "name_fa": "واژگان و ساختار (LS)", "scored": True, "media_type": "text", "order": 3, "keywords": ["lexique et structure"]},
    "tef_ee_a": {"code": "tef_ee_a", "short_code": "EEA", "skill": "writing", "name_en": "Expression écrite — Section A (Fait divers)", "name_fa": "نگارش بخش A (ادامه خبر - ۸۰+ کلمه)", "scored": True, "media_type": "text", "order": 4, "keywords": ["fait divers", "section a", "suite de l'article"]},
    "tef_ee_b": {"code": "tef_ee_b", "short_code": "EEB", "skill": "writing", "name_en": "Expression écrite — Section B (Argumentation)", "name_fa": "نگارش بخش B (نامه استدلالی - ۲۰۰+ کلمه)", "scored": True, "media_type": "text", "order": 5, "keywords": ["section b", "courrier des lecteurs", "lettre d'argumentation"]},
    "tef_eo_a": {"code": "tef_eo_a", "short_code": "EOA", "skill": "speaking", "name_en": "Expression orale — Section A (Information)", "name_fa": "مکالمه بخش A (کسب اطلاعات)", "scored": True, "media_type": "text", "order": 6, "keywords": ["section a", "obtenir des informations"]},
    "tef_eo_b": {"code": "tef_eo_b", "short_code": "EOB", "skill": "speaking", "name_en": "Expression orale — Section B (Convaincre)", "name_fa": "مکالمه بخش B (متقاعد کردن)", "scored": True, "media_type": "text", "order": 7, "keywords": ["section b", "convaincre"]},
}

EXAMS: Dict[str, Dict[str, Any]] = {
    "pte_core": {
        "code": "pte_core",
        "name_en": "PTE Core",
        "name_fa": "آزمون PTE Core (پیرسون)",
        "language": "en",
        "ocr_lang": "en-US",
        "official_domains": ("pearsonpte.com", "pearson.com", "pteacademic.com"),
        "skills": PTE_CORE_SKILLS,
        "sections": PTE_CORE_SECTIONS,
    },
    "celpip": {
        "code": "celpip",
        "name_en": "CELPIP General",
        "name_fa": "آزمون CELPIP (کانادا)",
        "language": "en",
        "ocr_lang": "en-US",
        "official_domains": ("celpip.ca", "paragontesting.ca"),
        "skills": CELPIP_SKILLS,
        "sections": CELPIP_SECTIONS,
    },
    "tcf": {
        "code": "tcf",
        "name_en": "TCF (Français)",
        "name_fa": "آزمون TCF (فرانسوی)",
        "language": "fr",
        "ocr_lang": "fr-FR",
        "official_domains": ("france-education-international.fr", "ciep.fr"),
        "skills": TCF_SKILLS,
        "sections": TCF_SECTIONS,
    },
    "tef": {
        "code": "tef",
        "name_en": "TEF (Français)",
        "name_fa": "آزمون TEF (فرانسوی)",
        "language": "fr",
        "ocr_lang": "fr-FR",
        "official_domains": ("lefrancaisdesaffaires.fr", "cci-paris-idf.fr"),
        "skills": TEF_SKILLS,
        "sections": TEF_SECTIONS,
    },
}


def get_exam(exam_type: str = "pte_core") -> Dict[str, Any]:
    return EXAMS.get(exam_type, EXAMS["pte_core"])


def get_sections(exam_type: str = "pte_core") -> Dict[str, Dict[str, Any]]:
    return get_exam(exam_type)["sections"]


def get_skills(exam_type: str = "pte_core") -> Dict[str, Dict[str, Any]]:
    return get_exam(exam_type)["skills"]


def get_taxonomy_payload(exam_type: str = "pte_core") -> Dict[str, Any]:
    exam = get_exam(exam_type)
    skills_dict = exam["skills"]
    sections_dict = exam["sections"]
    skills_list: List[Dict[str, Any]] = []
    for skill_code, skill in sorted(skills_dict.items(), key=lambda kv: kv[1]["order"]):
        skill_sections = [sec for sec in sections_dict.values() if sec["skill"] == skill_code]
        skill_sections.sort(key=lambda s: s["order"])
        skills_list.append({**skill, "sections": skill_sections})
    return {
        "exam_type": exam["code"],
        "exam": {
            "code": exam["code"],
            "name_en": exam["name_en"],
            "name_fa": exam["name_fa"],
            "language": exam["language"],
        },
        "available_exams": [
            {"code": e["code"], "name_en": e["name_en"], "name_fa": e["name_fa"], "language": e["language"]}
            for e in EXAMS.values()
        ],
        "skills": skills_list,
        "sections": sections_dict,
        "difficulty_levels": DIFFICULTY_LEVELS,
        "probability_levels": PROBABILITY_LEVELS,
        "frequency_tiers": FREQUENCY_TIERS,
        "validity_levels": VALIDITY_LEVELS,
    }
