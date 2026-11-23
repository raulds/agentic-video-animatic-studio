"""Desenvolvimento: tudo o que acontece antes da produção.

    Entrevista (conversa com você) → Ficha → Bíblia ⏸ (você lê e aprova) → Capítulo 1 → produção

Toda história nova começa aqui. Uma história avulsa é uma série de 1 capítulo. Estas funções não
dependem da CLI: a futura UI web usa as mesmas.
"""

import asyncio
import uuid

from pydantic_ai.messages import ModelMessagesTypeAdapter
from pydantic_core import to_jsonable_python
from sqlalchemy import String, cast, func, select
from sqlalchemy.dialects.postgresql import insert

from studio import costs, events, observability, storage
from studio.config import settings
from studio.agents import interviewer, series_writer
from studio.agents.interviewer import InterviewDeps
from studio.agents.series_writer import SeriesDeps
from studio.db import session
from studio.db.models import Client, Interview, Series, Story
from studio.pipeline import repo
from studio.schemas import Briefing, ClientProfile
from studio.schemas.interview import InterviewTurn, StorySheet
from studio.schemas.series import SeriesBible

DEFAULT_DURATION_S = 45
DEFAULT_CHAPTERS = 5


class DevelopmentError(ValueError):
    pass


def upsert_client(slug: str) -> uuid.UUID:
    """Lê clients/<slug>.toml e grava (ou atualiza) o perfil no banco."""
    path = settings.clients_dir / f"{slug}.toml"
    if not path.exists():
        raise DevelopmentError(f"Não existe o perfil clients/{slug}.toml")
    profile = ClientProfile.load(path).model_dump(mode="json")
    with session() as s:
        stmt = insert(Client).values(id=uuid.uuid4(), slug=slug, profile=profile)
        s.execute(stmt.on_conflict_do_update(index_elements=[Client.slug], set_={"profile": profile}))
        return s.scalar(select(Client.id).where(Client.slug == slug))


def _cost(result) -> float:
    usage, model = result.usage, result.response.model_name or ""
    return costs.tokens(model, usage.input_tokens or 0, usage.output_tokens or 0)


def _find(model, ref: str, what: str) -> uuid.UUID:
    with session() as s:
        rows = s.scalars(select(model.id).where(cast(model.id, String).like(f"{ref}%"))).all()
    if len(rows) != 1:
        raise DevelopmentError(f"{'Nenhuma' if not rows else 'Mais de uma'} {what} com id '{ref}'")
    return rows[0]


def find_interview(ref: str) -> uuid.UUID:
    return _find(Interview, ref, "entrevista")


def find_series(ref: str) -> uuid.UUID:
    return _find(Series, ref, "série")


# ------------------------------------------------------------------ entrevista

def start_interview(client_id: uuid.UUID, idea: str, options: dict, prefill: StorySheet) -> uuid.UUID:
    with session() as s:
        iv = Interview(client_id=client_id, idea=idea, sheet=prefill.model_dump(mode="json"), options=options,
                       messages=[], transcript=[])
        s.add(iv)
        s.flush()
        return iv.id


def interview_turn(interview_id: uuid.UUID, text: str) -> InterviewTurn:
    """Uma rodada: a sua mensagem vai para o Entrevistador, que atualiza a ficha e responde."""
    observability.setup("cli")
    with session() as s:
        iv = s.get(Interview, interview_id)
        client = ClientProfile.model_validate(s.get(Client, iv.client_id).profile)
        sheet = StorySheet.model_validate(iv.sheet)
        history = ModelMessagesTypeAdapter.validate_python(iv.messages) if iv.messages else None
    result = asyncio.run(interviewer.run(InterviewDeps(client=client, sheet=sheet), text, history))
    turn = result.output
    with session() as s:
        iv = s.get(Interview, interview_id, with_for_update=True)
        iv.sheet = turn.sheet.model_dump(mode="json")
        iv.messages = to_jsonable_python(result.all_messages())
        iv.transcript = [*iv.transcript, {"role": "user", "text": text}, {"role": "agent", "text": turn.message}]
        iv.cost_usd += _cost(result)
        iv.status = "open"
    return turn


def finish_interview(interview_id: uuid.UUID) -> tuple[uuid.UUID, str]:
    """Fecha a entrevista: cria a série (ou atualiza, se a entrevista foi retomada) e escreve a bíblia.

    Retorna o id da série e o caminho do arquivo da bíblia.
    """
    with session() as s:
        iv = s.get(Interview, interview_id, with_for_update=True)
        sheet = StorySheet.model_validate(iv.sheet)
        kind = sheet.kind or ("serie" if (sheet.chapters or 1) > 1 else "avulsa")
        chapters = 1 if kind == "avulsa" else (sheet.chapters or DEFAULT_CHAPTERS)
        o = iv.options
        briefing = {"idea": iv.idea or sheet.premise, "chapters": chapters,
                    "duration": sheet.duration_s or DEFAULT_DURATION_S, "format": o.get("format", "9:16"),
                    "platform": o.get("platform", "instagram"), "notes": o.get("notes", ""),
                    "sheet": sheet.model_dump(mode="json"), "interview_id": str(iv.id)}
        if iv.series_id:
            se = s.get(Series, iv.series_id, with_for_update=True)
            if (produced := max(_locked(s, se.id), default=0)) > chapters:
                raise DevelopmentError(f"A série já tem o capítulo {produced}; não dá para reduzir para "
                                       f"{chapters} capítulos.")
            se.briefing = briefing
        else:
            se = Series(client_id=iv.client_id, briefing=briefing,
                        options={"images": o.get("images", "gemini"), "budget_brl": o.get("budget_brl"),
                                 "review": o.get("review", True)})
            s.add(se)
            s.flush()
            iv.series_id = se.id
        iv.status = "done"
        series_id = se.id
    return series_id, write_bible(series_id)


# ------------------------------------------------------------------ bíblia

def _locked(s, series_id) -> list[int]:
    """Capítulos que já viraram história: a bíblia não pode mudá-los."""
    return sorted(s.scalars(select(Story.chapter).where(Story.series_id == series_id)).all())


def write_bible(series_id: uuid.UUID, feedback: str | None = None) -> str:
    """Escreve (ou reescreve) a bíblia. Toda versão nova precisa de aprovação. Retorna o arquivo .md."""
    observability.setup("cli")
    with session() as s:
        se = s.get(Series, series_id)
        client = ClientProfile.model_validate(s.get(Client, se.client_id).profile)
        b = se.briefing
        deps = SeriesDeps(
            client=client, idea=b["idea"], chapters=b["chapters"], chapter_duration_s=b["duration"],
            platform=b["platform"], format=b["format"], notes=b.get("notes", ""),
            sheet=StorySheet.model_validate(b["sheet"]) if b.get("sheet") else None,
            previous=SeriesBible.model_validate(se.bible) if se.bible else None,
            feedback=feedback, locked=_locked(s, series_id))
    result = asyncio.run(series_writer.run(deps))
    bible = result.output
    with session() as s:
        se = s.get(Series, series_id, with_for_update=True)
        se.bible = bible.model_dump(mode="json")
        se.bible_version += 1
        se.title = bible.title
        se.approved = False
        se.cost_usd += _cost(result)
        version = se.bible_version
        status = repo.setup_status(s, series_id)
    path = storage.series_dir(series_id) / f"biblia_v{version}.md"
    path.write_text(bible.to_markdown(status), encoding="utf-8")
    return str(path)


def approve_bible(series_id: uuid.UUID, start: bool = True) -> uuid.UUID | None:
    """Aprova a versão atual da bíblia. Com `start`, começa o capítulo 1 (se ainda não existe)."""
    with session() as s:
        se = s.get(Series, series_id, with_for_update=True)
        if not se.bible:
            raise DevelopmentError("A série ainda não tem bíblia.")
        se.approved = True
        has_first = s.scalar(select(Story.id).where(Story.series_id == series_id, Story.chapter == 1))
    if start and not has_first:
        return start_chapter(series_id, 1)
    return None


def start_chapter(series_id: uuid.UUID, number: int) -> uuid.UUID:
    """Começa a produção de um capítulo (vira uma história normal, com a bíblia como contexto)."""
    with session() as s:
        se = s.get(Series, series_id, with_for_update=True)
        if not se.bible:
            raise DevelopmentError("A série ainda não tem bíblia.")
        if not se.approved:
            raise DevelopmentError(f"Aprove a bíblia antes: studio bible approve {str(series_id)[:8]}")
        bible = SeriesBible.model_validate(se.bible)
        if not 1 <= number <= len(bible.chapters):
            raise DevelopmentError(f"A série tem capítulos de 1 a {len(bible.chapters)}.")
        if s.scalar(select(Story.id).where(Story.series_id == series_id, Story.chapter == number)):
            raise DevelopmentError(f"O capítulo {number} já existe.")
        outline = bible.chapter(number)
        b = se.briefing
        prefix = (f"Capítulo {number} de {len(bible.chapters)} da série \"{bible.title}\": "
                  if len(bible.chapters) > 1 else f"\"{bible.title}\": ")
        briefing = Briefing(idea=f"{prefix}{outline.title}. {outline.summary}", platform=b["platform"],
                            format=b["format"], target_duration_s=b["duration"], notes=b.get("notes", ""))
        options = {k: v for k, v in se.options.items() if v is not None}
        story = Story(client_id=se.client_id, briefing=briefing.model_dump(mode="json"),
                      options={**options, "review": options.get("review", True)}, stage="concept",
                      status="running", series_id=series_id, chapter=number)
        s.add(story)
        s.flush()
        story_id = story.id
    events.publish("story.created", story_id, series=str(series_id), chapter=number)
    return story_id


def series_cost_usd(s, series_id) -> float:
    """Bíblia + entrevista(s) da série (os capítulos têm custo próprio)."""
    se = s.get(Series, series_id)
    interviews = s.scalar(select(func.coalesce(func.sum(Interview.cost_usd), 0))
                          .where(Interview.series_id == series_id))
    return se.cost_usd + float(interviews)
