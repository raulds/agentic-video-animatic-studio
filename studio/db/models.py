"""Modelo de dados. O Postgres é a fonte da verdade do estúdio.

- Artefatos (concept, script, style_bible, storyboard, casting, timeline) ficam em JSONB e são
  versionados: uma nova versão nunca apaga a anterior, só troca o `is_current`.
- Assets (imagens, áudios, vídeo) guardam só metadados e o caminho do arquivo no storage.
- Jobs são as unidades de trabalho enfileiradas no Dramatiq. O índice parcial único garante que
  a mesma tarefa nunca fica ativa duas vezes (orquestrador idempotente).
"""

import uuid
from datetime import datetime

from sqlalchemy import (JSON, Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text,
                        func, text)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

JsonB = JSON().with_variant(JSONB(), "postgresql")


class Base(DeclarativeBase):
    pass


def _uuid() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)


def _created() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now())


class Client(Base):
    __tablename__ = "client"
    id: Mapped[uuid.UUID] = _uuid()
    slug: Mapped[str] = mapped_column(String(80), unique=True)
    profile: Mapped[dict] = mapped_column(JsonB)          # ClientProfile serializado
    created_at: Mapped[datetime] = _created()


class Series(Base):
    """Uma série de capítulos com a mesma bíblia (personagens, mundo, estilo)."""

    __tablename__ = "series"
    id: Mapped[uuid.UUID] = _uuid()
    client_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("client.id"))
    title: Mapped[str] = mapped_column(String(200), default="")
    briefing: Mapped[dict] = mapped_column(JsonB)          # ideia, nº de capítulos, duração, formato
    options: Mapped[dict] = mapped_column(JsonB, default=dict)
    bible: Mapped[dict | None] = mapped_column(JsonB)       # SeriesBible atual
    bible_version: Mapped[int] = mapped_column(Integer, default=0)
    approved: Mapped[bool] = mapped_column(Boolean, default=False)
    # Cânone: o que os capítulos aprovados fixaram e os próximos herdam
    # {"style": {...}, "looks": {nome: desc}, "refs": {nome: path}, "voices": {falante: voz}, "from": {...}}
    canon: Mapped[dict] = mapped_column(JsonB, default=dict)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)   # chamadas do Roteirista da série
    # Escrita da bíblia em segundo plano (fila "series"): idle | writing | failed
    bible_status: Mapped[str] = mapped_column(String(20), default="idle", server_default="idle")
    bible_error: Mapped[str] = mapped_column(Text, default="", server_default="")
    bible_job: Mapped[dict] = mapped_column(JsonB, default=dict, server_default="{}")  # último pedido
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))     # fora do Painel
    # Proposta de replanejamento do arco depois de um roteiro aprovado (aceitar vira versão nova):
    # {"status": "pending|accepted|discarded", "chapter": N, "base_version": v, "bible": {...}, "created_at"}
    proposal: Mapped[dict | None] = mapped_column(JsonB)
    created_at: Mapped[datetime] = _created()


class BibleVersion(Base):
    """Histórico da bíblia: cada versão, quem fez (agente ou você) e o pedido que a gerou."""

    __tablename__ = "bible_version"
    id: Mapped[uuid.UUID] = _uuid()
    series_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("series.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    data: Mapped[dict] = mapped_column(JsonB)                     # SeriesBible
    author: Mapped[str] = mapped_column(String(10), default="agent")   # agent | user
    note: Mapped[str] = mapped_column(Text, default="")          # feedback do pedido ou nota da edição
    created_at: Mapped[datetime] = _created()
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (Index("uq_bible_version", "series_id", "version", unique=True),)


class Interview(Base):
    """A entrevista que abre toda história nova: conversa com o usuário até a ficha ficar completa.

    Guarda a ficha (StorySheet), o histórico do Pydantic AI (para continuar de onde parou) e uma
    transcrição legível. Ao terminar, vira (ou atualiza) uma série com a bíblia escrita a partir da ficha.
    """

    __tablename__ = "interview"
    id: Mapped[uuid.UUID] = _uuid()
    client_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("client.id"))
    status: Mapped[str] = mapped_column(String(20), default="open")   # open | done
    idea: Mapped[str] = mapped_column(Text, default="")
    sheet: Mapped[dict] = mapped_column(JsonB, default=dict)          # StorySheet
    messages: Mapped[list] = mapped_column(JsonB, default=list)       # histórico do Pydantic AI
    transcript: Mapped[list] = mapped_column(JsonB, default=list)     # [{"role": "agent"|"user", "text": ...}]
    options: Mapped[dict] = mapped_column(JsonB, default=dict)        # formato, plataforma, imagens, orçamento
    series_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("series.id"), index=True)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(),
                                                 onupdate=func.now())


class Story(Base):
    __tablename__ = "story"
    id: Mapped[uuid.UUID] = _uuid()
    client_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("client.id"))
    title: Mapped[str] = mapped_column(String(200), default="")
    briefing: Mapped[dict] = mapped_column(JsonB)         # Briefing serializado
    options: Mapped[dict] = mapped_column(JsonB, default=dict)   # ex.: {"images": "placeholder"}
    stage: Mapped[str] = mapped_column(String(40), default="concept")
    status: Mapped[str] = mapped_column(String(40), default="running")  # running | awaiting_approval | failed | done
    status_reason: Mapped[str] = mapped_column(Text, default="")
    pending_feedback: Mapped[str] = mapped_column(Text, default="")     # feedback humano ainda não usado
    series_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("series.id"), index=True)
    chapter: Mapped[int | None] = mapped_column(Integer)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))     # fora do Painel
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(),
                                                 onupdate=func.now())

    client: Mapped[Client] = relationship()


class Artifact(Base):
    __tablename__ = "artifact"
    id: Mapped[uuid.UUID] = _uuid()
    story_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("story.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(40))         # concept | script | style_bible | storyboard | casting | timeline
    version: Mapped[int] = mapped_column(Integer)
    data: Mapped[dict] = mapped_column(JsonB)
    is_current: Mapped[bool] = mapped_column(Boolean, default=True)
    feedback: Mapped[str] = mapped_column(Text, default="")   # feedback que gerou esta versão
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created()

    __table_args__ = (Index("ix_artifact_story_kind", "story_id", "kind"),)


class Asset(Base):
    __tablename__ = "asset"
    id: Mapped[uuid.UUID] = _uuid()
    story_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("story.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(20))         # image | audio | video
    owner: Mapped[str] = mapped_column(String(80))        # ex.: "ref:Bia", "shot:7", "line:2.1", "video"
    version: Mapped[int] = mapped_column(Integer)
    path: Mapped[str] = mapped_column(Text)               # relativo a settings.data_dir
    meta: Mapped[dict] = mapped_column(JsonB, default=dict)   # duração, dimensões, prompt, modelo, review
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    is_current: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = _created()

    __table_args__ = (Index("ix_asset_story_owner", "story_id", "owner"),)


class Job(Base):
    __tablename__ = "job"
    id: Mapped[uuid.UUID] = _uuid()
    story_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("story.id", ondelete="CASCADE"), index=True)
    key: Mapped[str] = mapped_column(String(120))         # ex.: "agent:script", "image:shot:7"
    actor: Mapped[str] = mapped_column(String(60))
    status: Mapped[str] = mapped_column(String(20), default="queued")   # queued | running | done | failed
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = _created()
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))    # última tentativa
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        # No máximo um job ativo por chave: o orquestrador pode rodar quantas vezes quiser.
        Index("uq_job_active", "story_id", "key", unique=True,
              postgresql_where=text("status IN ('queued', 'running')")),
    )


class AgentRun(Base):
    __tablename__ = "agent_run"
    id: Mapped[uuid.UUID] = _uuid()
    story_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("story.id", ondelete="CASCADE"), index=True)
    agent: Mapped[str] = mapped_column(String(60))
    model: Mapped[str] = mapped_column(String(80), default="")
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    requests: Mapped[int] = mapped_column(Integer, default=0)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    error: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = _created()


class EventLog(Base):
    __tablename__ = "event_log"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)    # id do evento (dedup)
    type: Mapped[str] = mapped_column(String(80), index=True)
    story_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), index=True)
    entity_id: Mapped[str] = mapped_column(String(80), default="")
    payload: Mapped[dict] = mapped_column(JsonB, default=dict)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Sound(Base):
    """Biblioteca de sons (SFX e trilhas), compartilhada entre todas as histórias."""

    __tablename__ = "sound"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    kind: Mapped[str] = mapped_column(String(10), index=True)     # sfx | music
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    tags: Mapped[list] = mapped_column(JsonB, default=list)
    duration_s: Mapped[float] = mapped_column(Float)
    path: Mapped[str] = mapped_column(Text)                        # relativo a settings.library_dir
    source: Mapped[str] = mapped_column(String(40), default="manual")   # manual | freesound | synth
    source_id: Mapped[str] = mapped_column(String(80), default="")
    url: Mapped[str] = mapped_column(Text, default="")
    license: Mapped[str] = mapped_column(String(120), default="")
    author: Mapped[str] = mapped_column(String(120), default="")
    created_at: Mapped[datetime] = _created()

    __table_args__ = (Index("uq_sound_source", "source", "source_id", unique=True,
                            postgresql_where=text("source_id <> ''")),)

    @property
    def needs_credit(self) -> bool:
        """CC0 e licenças tipo Pixabay não exigem crédito; CC BY exige."""
        return "attribution" in self.license.lower() or self.license.upper().startswith("CC BY")
