"""Respostas e pedidos da API. Viram o OpenAPI, e do OpenAPI saem os tipos do frontend."""

from datetime import datetime
from typing import Generic, Literal, TypeVar
from uuid import UUID

from pydantic import BaseModel, Field

from studio.config import settings
from studio.schemas import ClientProfile, TargetQuestion
from studio.schemas.interview import StorySheet
from studio.schemas.series import EpisodeMode, SeriesBible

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
    archived: bool = Field(description="Arquivada (ela ou a série dela): fora do Painel")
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
    exact: bool = Field(False, description="Duração exata: a edição fecha o vídeo no alvo, ao quadro")
    over: bool = Field(False, description="Passou do alvo além da tolerância")
    short: bool = Field(False, description="Duração exata: curto demais para fechar só com pausas")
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
    source: str = Field(description="manual, freesound ou synth")
    created_at: datetime


# ------------------------------------------------------------------ séries

class ChapterOut(BaseModel):
    number: int
    title: str
    summary: str
    topic: str = Field("", description="Modo pergunta: o tema da questão do capítulo")
    protagonist_right: bool | None = Field(None, description="Modo pergunta: ela acerta a decisão do final?")
    story: StorySummary | None


class SeriesSummary(BaseModel):
    id: UUID
    short_id: str
    title: str
    chapters_done: int
    chapters_total: int
    bible_version: int
    bible_status: Literal["idle", "writing", "failed"]
    approved: bool
    archived: bool
    cost_brl: float
    next_step: str
    created_at: datetime


class SetupUseOut(BaseModel):
    setup_id: str
    action: Literal["planta", "reforça", "colhe"]
    chapter: int
    scene: int
    how: str


class ProposalOut(BaseModel):
    chapter: int = Field(description="O roteiro aprovado que motivou a proposta")
    base_version: int
    created_at: datetime
    stale: bool = Field(description="A bíblia mudou depois da proposta: aceitar é recusado")
    diff: list["DiffEntry"]


class CostEstimate(BaseModel):
    per_chapter_brl: float | None = Field(description="Média dos capítulos prontos (None: nenhum pronto ainda)")
    based_on: int
    low_brl: float | None
    high_brl: float | None
    budget_brl: float = Field(description="Teto de cada capítulo")


class SeriesDetail(SeriesSummary):
    logline: str
    bible: SeriesBible | None
    bible_markdown: str
    bible_error: str
    job_kind: Literal["bible", "proposal"] = Field(description="O último trabalho do Roteirista da Série")
    proposal: ProposalOut | None = Field(description="Proposta de ajuste do arco esperando Aceitar/Descartar")
    replan_chapter: int | None = Field(description="Capítulo com roteiro aprovado que ainda pode gerar proposta")
    cost_estimate: CostEstimate
    briefing: dict
    interview_short_id: str | None
    locked_chapters: list[int] = Field(description="Capítulos que já viraram história (não mudam na bíblia)")
    setup_uses: list[SetupUseOut] = Field(description="O que os roteiros aprovados fizeram com cada plantação")
    chapters: list[ChapterOut]
    canon: dict
    episode_mode: EpisodeMode = Field(description="caso = cada capítulo fecha seu caso; pergunta = termina "
                                      "numa decisão A/B/C que o próximo responde")


class BibleVersionOut(BaseModel):
    version: int
    author: Literal["agent", "user"]
    note: str
    created_at: datetime
    approved_at: datetime | None
    is_current: bool


class BibleVersionDetail(BibleVersionOut):
    data: SeriesBible
    markdown: str


class DiffEntry(BaseModel):
    path: str
    label: str
    change: Literal["added", "removed", "changed"]
    before: object | None
    after: object | None


class Problems(BaseModel):
    problems: list[str]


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


class TranscriptItem(BaseModel):
    role: Literal["agent", "user"]
    text: str
    options: list[str] = []


class InterviewDetail(BaseModel):
    id: UUID
    short_id: str
    idea: str
    status: Literal["open", "done"]
    sheet: StorySheet
    labels: dict[str, str]
    required: list[str]
    missing: list[str]
    transcript: list[TranscriptItem]
    options: list[str] = Field(description="Opções clicáveis da última pergunta")
    series_short_id: str | None
    settings: dict = Field(description="Formato, plataforma, imagens, Revisor e orçamento escolhidos")
    cost_brl: float
    created_at: datetime
    updated_at: datetime


class TurnOut(BaseModel):
    message: str
    options: list[str]
    ready: bool
    interview: InterviewDetail


class InterviewItem(BaseModel):
    id: UUID
    short_id: str
    idea: str
    status: Literal["open", "done"]
    missing: int
    series_short_id: str | None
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
    exact_duration: bool = Field(False, description="O vídeo fecha exatamente na duração (ao quadro)")
    client: str = Field(default_factory=lambda: settings.default_client)


class Feedback(BaseModel):
    feedback: str = Field(min_length=3)


class Redo(BaseModel):
    owner: str = Field(description="shot:N, line:ID, ref:Nome, sound ou timeline")
    instruction: str | None = Field(None, max_length=1000, description="Shot: o que mudar na imagem. Fala: como deve soar")


class EditLine(BaseModel):
    text: str | None = Field(None, description="O texto novo da fala (vazio = mantém)")
    emotion: str | None = Field(None, description="Como deve soar (vazio = mantém)")


class SeriesDuration(BaseModel):
    duration_s: int = Field(ge=10, le=600)
    exact: bool = True
    apply_to_chapters: bool = Field(False, description="Muda também os capítulos já criados")
    episode_mode: EpisodeMode | None = Field(None, description="Formato dos capítulos (vazio = mantém). Mudar "
                                             "pede ao Roteirista da Série uma bíblia nova nesse formato")


class SeriesDurationOut(BaseModel):
    series: SeriesDetail
    reopen_chapters: list[int] = Field(description="Capítulos que já têm roteiro: só mudam reabrindo o roteiro")


class Reopen(BaseModel):
    feedback: str = Field(min_length=3, description="O que mudar no roteiro")
    duration_s: int | None = Field(None, ge=10, le=600, description="Nova duração (vazio = mantém)")
    exact: bool | None = Field(None, description="Duração exata (vazio = mantém)")


class Retry(BaseModel):
    budget_brl: float | None = Field(None, gt=0)


class Archive(BaseModel):
    archived: bool = True


class FreesoundFetch(BaseModel):
    query: str = Field(min_length=2)
    kind: Literal["sfx", "music"] = "sfx"
    limit: int = Field(3, ge=1, le=10)


class InterviewInput(BaseModel):
    kind: Literal["message", "decide", "start"] = "message"
    text: str | None = None


class ApproveBible(BaseModel):
    start: bool = True


class StartChapter(BaseModel):
    number: int = Field(ge=1)
    force: bool = Field(False, description="Começa mesmo sem a arte do capítulo anterior aprovada")
    question: TargetQuestion | None = Field(None, description="Questão-alvo do capítulo (enunciado, gabarito "
                                            "e comentário): vira o caso e, no modo pergunta, a decisão do final")


class CreateInterview(BaseModel):
    idea: str = Field(min_length=3)
    kind: Literal["avulsa", "serie"] | None = Field(None, description="Vazio = a entrevista pergunta")
    chapters: int | None = Field(None, ge=1, le=20)
    duration: int | None = Field(None, ge=10, le=600, description="Vazio = a entrevista pergunta")
    format: Literal["9:16", "16:9"] = "9:16"
    platform: Literal["instagram", "youtube_shorts", "youtube"] = "instagram"
    notes: str = ""
    images: Literal["gemini", "placeholder"] = "gemini"
    review: bool = True
    budget_brl: float = Field(8.0, gt=0)
    exact_duration: bool = Field(False, description="O vídeo fecha exatamente na duração (ao quadro)")
    episode_mode: EpisodeMode | None = Field(None, description="Formato dos capítulos (vazio = caso; na entrevista, "
                                             "vazio = o Estrategista pergunta)")
    client: str = Field(default_factory=lambda: settings.default_client)


class Message(BaseModel):
    text: str = Field(min_length=1)


class Finished(BaseModel):
    series_id: UUID
    short_id: str


class CreateSeries(BaseModel):
    idea: str = Field(min_length=3)
    chapters: int = Field(5, ge=1, le=30)
    duration: int = Field(45, ge=10, le=600)
    format: Literal["9:16", "16:9"] = "9:16"
    platform: Literal["instagram", "youtube_shorts", "youtube"] = "instagram"
    notes: str = ""
    images: Literal["gemini", "placeholder"] = "gemini"
    review: bool = True
    budget_brl: float = Field(8.0, gt=0)
    exact_duration: bool = Field(False, description="O vídeo fecha exatamente na duração (ao quadro)")
    episode_mode: EpisodeMode | None = Field(None, description="Formato dos capítulos (vazio = caso; na entrevista, "
                                             "vazio = o Estrategista pergunta)")
    client: str = Field(default_factory=lambda: settings.default_client)


class SaveBible(BaseModel):
    bible: dict
    note: str = ""


class CheckBible(BaseModel):
    bible: dict


class RestoreBible(BaseModel):
    version: int = Field(ge=1)


class Started(BaseModel):
    story_id: UUID | None
    short_id: str | None


class ClientOut(BaseModel):
    slug: str
    name: str
    draft: bool = Field(description="Ainda tem campos marcados como HIPÓTESE")


class ClientDetail(ClientOut):
    profile: ClientProfile
    draft_fields: list[str]
    stories: int = Field(description="Histórias já feitas para este cliente")


class CreateClient(BaseModel):
    slug: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{1,39}$", description="Identificador do arquivo clients/<slug>.toml")
    profile: ClientProfile


ProposalOut.model_rebuild()


# ------------------------------------------------------------------ workers

class WorkerTask(BaseModel):
    thread: int
    actor: str
    queue: str
    started_at: datetime
    retries: int = Field(description="Quantas vezes esta mensagem já foi tentada antes")
    label: str = Field(description="O que está sendo feito, em português")
    story_short_id: str | None
    story_title: str | None
    series_short_id: str | None


class WorkerProcess(BaseModel):
    id: str
    host: str
    pid: int | None
    threads: int | None
    queues: list[str]
    started_at: datetime | None
    seen_at: datetime
    alive: bool
    detailed: bool = Field(description="False: só o sinal de vida do Dramatiq (worker de antes desta versão)")
    processed: int | None
    failed: int | None
    current: list[WorkerTask]
    supervisor: str | None = Field(None, description="Supervisor que reinicia este worker (studio up / studio worker)")
    restartable: bool = Field(False, description="Dá para reiniciar pela página (o supervisor está vivo)")


class SupervisorOut(BaseModel):
    id: str
    host: str
    pid: int
    worker_pid: int | None
    started_at: datetime
    worker_started_at: datetime | None
    restarts: int = Field(description="Quantas vezes o worker foi reiniciado desde que o supervisor subiu")
    last_restart_at: datetime | None
    last_restart_reason: str | None


class RestartOut(BaseModel):
    message: str


class QueueOut(BaseModel):
    name: str
    label: str
    waiting: int = Field(description="Mensagens na fila, esperando um worker")
    retrying: int = Field(description="Mensagens esperando o tempo para tentar de novo")
    fetched: int = Field(description="Mensagens já pegas por workers (executando ou na mão deles)")
    dead: int = Field(description="Mensagens que esgotaram as tentativas")


class JobOut(BaseModel):
    id: UUID
    key: str
    label: str
    kind: str
    queue: str
    status: str
    state: Literal["executing", "retrying", "queued", "orphan", "done", "failed"] = Field(
        description="executing: numa thread agora · retrying: falhou e espera nova tentativa · "
                    "orphan: marcado como rodando, mas nenhum worker está com ele")
    attempts: int
    error: str
    story_short_id: str
    story_title: str
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class KindStats(BaseModel):
    kind: str
    label: str
    done: int
    failed: int
    avg_s: float | None


class SeriesWork(BaseModel):
    short_id: str
    title: str
    kind: Literal["bible", "proposal"]


class WorkersOverview(BaseModel):
    orchestrator: ServiceStatus
    processes: list[WorkerProcess]
    supervisors: list[SupervisorOut] = []
    queues: list[QueueOut]
    running: list[JobOut]
    queued: list[JobOut]
    failed: list[JobOut] = Field(description="Falhas das últimas 24 h")
    last_hour: list[KindStats]
    series_writing: list[SeriesWork]
    generated_at: datetime
