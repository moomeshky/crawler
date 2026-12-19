from typing import Optional, List, Any, Dict
from pydantic import BaseModel, Field


class QuestionCreate(BaseModel):
    exam_type: str = "pte_core"
    title: str = Field(..., min_length=1, max_length=300)
    skill: str
    section: str
    media_type: str = "text"  # text | image | audio | video
    prompt_text: str = ""
    instruction_text: Optional[str] = None
    passage_text: Optional[str] = None
    prompt_html: Optional[str] = None
    format_meta: Optional[Dict[str, Any]] = None
    transcript: Optional[str] = None
    question_transcript: Optional[str] = None
    options: Optional[List[Any]] = None
    answer_key: Optional[Any] = None
    explanation: Optional[str] = None
    image_path: Optional[str] = None
    image_source_url: Optional[str] = None
    audio_path: Optional[str] = None
    audio_source_url: Optional[str] = None
    passage_audio_path: Optional[str] = None
    passage_audio_source_url: Optional[str] = None
    video_path: Optional[str] = None
    video_source_url: Optional[str] = None
    difficulty: str = "medium"
    exam_probability: str = "medium"
    frequency_tier: str = "unknown"
    historical_count: int = 0
    last_seen_exam_date: Optional[str] = None
    validity: str = "high_standard"
    validity_score: int = 80
    appeared_in_official_exam: bool = False
    source_name: str = "Manual"
    source_url: Optional[str] = None
    tags: Optional[List[str]] = None


class QuestionUpdate(BaseModel):
    title: Optional[str] = None
    skill: Optional[str] = None
    section: Optional[str] = None
    media_type: Optional[str] = None
    prompt_text: Optional[str] = None
    instruction_text: Optional[str] = None
    passage_text: Optional[str] = None
    prompt_html: Optional[str] = None
    format_meta: Optional[Dict[str, Any]] = None
    transcript: Optional[str] = None
    question_transcript: Optional[str] = None
    options: Optional[List[Any]] = None
    answer_key: Optional[Any] = None
    explanation: Optional[str] = None
    passage_audio_path: Optional[str] = None
    passage_audio_source_url: Optional[str] = None
    video_path: Optional[str] = None
    video_source_url: Optional[str] = None
    difficulty: Optional[str] = None
    exam_probability: Optional[str] = None
    frequency_tier: Optional[str] = None
    historical_count: Optional[int] = None
    last_seen_exam_date: Optional[str] = None
    validity: Optional[str] = None
    validity_score: Optional[int] = None
    appeared_in_official_exam: Optional[bool] = None
    tags: Optional[List[str]] = None


class BulkCategorizeRequest(BaseModel):
    question_ids: List[int]
    skill: Optional[str] = None
    section: Optional[str] = None
    difficulty: Optional[str] = None
    exam_probability: Optional[str] = None
    frequency_tier: Optional[str] = None
    validity: Optional[str] = None
    appeared_in_official_exam: Optional[bool] = None


class MockTestCreate(BaseModel):
    exam_type: str = "pte_core"
    title: str
    description: Optional[str] = None
    source_name: str = "Manual"
    source_url: Optional[str] = None
    is_official: bool = False
    duration_minutes: int = 120
    question_ids: List[int] = Field(default_factory=list)


class CrawlTriggerRequest(BaseModel):
    source_ids: Optional[List[str]] = None
    custom_urls: Optional[List[str]] = None
    download_media: bool = True
    max_pages_per_source: int = 12
    per_section_limit: int = 100  # 0 = unlimited for sitemap banks


class CustomSourceCreate(BaseModel):
    exam_type: str = "pte_core"
    name: str
    url: str
    source_type: str = "general"  # official | practice | mock | general
    is_official: bool = False
    default_skill: Optional[str] = None
    default_section: Optional[str] = None
