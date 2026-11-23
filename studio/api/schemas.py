"""Respostas e pedidos da API. Viram o OpenAPI, e do OpenAPI saem os tipos do frontend."""

from datetime import datetime
from typing import Generic, Literal, TypeVar
from uuid import UUID

from pydantic import BaseModel, Field

T = TypeVar("T")

StageState = Literal["done", "current", "waiting", "failed", "todo"]


# ------------------------------------------------------------------ histórias

class SeriesRef(BaseModel):
    id: UUID
    short_id: str
    title: str
    chapter: int
    chapters: int


class StageInfo(BaseModel):
    key: str
    name: str
    checkpoint: bool
    state: StageState


class StorySummary(BaseModel):
    id: UUID
    short_id: str
    title: str
    idea: str
    stage: str
    stage_name: str
    status: Literal["running", "awaiting_approval", "failed", "done"]
    status_reason: str
    next_step: str
    series: SeriesRef | None
    client: str
    cost_brl: float
    created_at: datetime
    updated_at: datetime


class JobCounts(BaseModel):
    queued: int = 0
    running: int = 0
    done: int = 0
    failed: int = 0


class FailedJob(BaseModel):
    key: str
    error: str
    attempts: int
    finished_at: datetime | None


class Cost(BaseModel):
    by_category_usd: dict[str, float]
    total_usd: float
    total_brl: float
    budget_brl: float


class Duration(BaseModel):
    target_s: int
    script_estimate_s: float | None = Field(None, description="Estimativa pelo texto do roteiro")
    speech_s: float | None = Field(None, description="Soma das falas gravadas (None se falta alguma)")
    estimated_s: float | None = Field(None, description="Vídeo estimado pelas falas gravadas")
    over: bool = Field(False, description="Passou do alvo além da tolerância")
    auto_revisions: int = 0


class ReviewWarning(BaseModel):
    shot: int
    issues: list[str]


class Video(BaseModel):
    url: str
    version: int
    duration_s: float | None
    credits_url: str | None


class ArtifactMeta(BaseModel):
    kind: str
    version: int
    approved_at: datetime | None
    created_at: datetime
    feedback: str


class ChapterSetup(BaseModel):
    id: str
    what: str
    how: Literal["visual", "fala"]
    action: Literal["planta", "reforça", "colhe"]
    done_scene: int | None = Field(None, description="Cena do roteiro atual que fez (None = ainda não fez)")


class StoryDetail(StorySummary):
    briefing: dict
    options: dict
    pending_feedback: str
    stages: list[StageInfo]
    cost: Cost
    duration: Duration
    jobs: JobCounts
    failed_jobs: list[FailedJob]
    review_warnings: list[ReviewWarning]
    video: Video | None
    artifacts: dict[str, ArtifactMeta]
    chapter_setups: list[ChapterSetup]


class ArtifactOut(BaseModel, Generic[T]):
    kind: str
    version: int
    is_current: bool
    approved_at: datetime | None
    created_at: datetime
    feedback: str
    data: T


class ArtifactVersion(BaseModel):
    version: int
    is_current: bool
    approved_at: datetime | None
    created_at: datetime
    feedback: str


class AssetOut(BaseModel):
    owner: str
    kind: str
    version: int
    url: str
    meta: dict
    cost_usd: float
    is_current: bool
    created_at: datetime


class EventOut(BaseModel):
    id: str
    type: str
    story_id: str
    entity_id: str
    payload: dict
    ts: datetime


class AgentRunOut(BaseModel):
    agent: str
    model: str
    input_tokens: int
    output_tokens: int
    cost_usd: float
    duration_ms: int
    error: str
    created_at: datetime


class SoundOut(BaseModel):
    id: int
    kind: str
    name: str
    description: str
    tags: list[str]
    duration_s: float
    url: str
    license: str
    author: str
    source_url: str
    needs_credit: bool


# ------------------------------------------------------------------ séries

class ChapterOut(BaseModel):
    number: int
    title: str
    summary: str
    story: StorySummary | None


class SeriesSummary(BaseModel):
    id: UUID
    short_id: str
    title: str
    chapters_done: int
    chapters_total: int
    bible_version: int
    approved: bool
    cost_brl: float
    next_step: str
    created_at: datetime


class SeriesDetail(SeriesSummary):
    logline: str
    bible: dict | None
    bible_markdown: str
    chapters: list[ChapterOut]
    canon: dict


# ------------------------------------------------------------------ painel

class WaitingItem(BaseModel):
    kind: Literal["story", "bible"]
    title: str
    label: str = Field(description="O que espera você, ex.: 'Roteiro', 'Bíblia v2'")
    story: StorySummary | None = None
    series_id: UUID | None = None
    series_short_id: str | None = None
    since: datetime


class RunningItem(BaseModel):
    story: StorySummary
    active_jobs: int
    remaining: int
    last_event: str | None


class ProblemItem(BaseModel):
    kind: Literal["failed", "budget", "reviewer"]
    story: StorySummary
    reason: str
    budget_brl: float


class InterviewItem(BaseModel):
    id: UUID
    short_id: str
    idea: str
    missing: int
    updated_at: datetime


class Dashboard(BaseModel):
    waiting: list[WaitingItem]
    running: list[RunningItem]
    problems: list[ProblemItem]
    interviews: list[InterviewItem]
    series: list[SeriesSummary]
    total_cost_brl: float


# ------------------------------------------------------------------ sistema

class ServiceStatus(BaseModel):
    ok: bool
    detail: str


class Health(BaseModel):
    level: Literal["green", "yellow", "red"]
    message: str
    postgres: ServiceStatus
    redis: ServiceStatus
    orchestrator: ServiceStatus
    workers: ServiceStatus
    gemini: ServiceStatus
    freesound: ServiceStatus
    fake_models: bool


# ------------------------------------------------------------------ pedidos

class CreateStory(BaseModel):
    idea: str = Field(min_length=3)
    duration: int = Field(40, ge=10, le=600)
    format: Literal["9:16", "16:9"] = "9:16"
    platform: Literal["instagram", "youtube_shorts", "youtube"] = "instagram"
    notes: str = ""
    images: Literal["gemini", "placeholder"] = "gemini"
    review: bool = True
    budget_brl: float = Field(8.0, gt=0)
    client: str = "revisio"


class Feedback(BaseModel):
    feedback: str = Field(min_length=3)


class Redo(BaseModel):
    owner: str = Field(description="shot:N, line:ID, ref:Nome, sound ou timeline")


class Retry(BaseModel):
    budget_brl: float | None = Field(None, gt=0)


class ApproveBible(BaseModel):
    start: bool = True


class StartChapter(BaseModel):
    number: int = Field(ge=1)


class Started(BaseModel):
    story_id: UUID | None
    short_id: str | None


class ClientOut(BaseModel):
    slug: str
    name: str
