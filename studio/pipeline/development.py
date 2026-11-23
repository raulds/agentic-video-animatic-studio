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
from studio.agents.series_writer import SeriesDeps, preserve, problems
from studio.db import session
from studio.db.models import BibleVersion, Client, Interview, Series, Story
from studio.pipeline import repo
from studio.schemas import Briefing, ClientProfile
from pydantic import ValidationError

from studio.schemas.interview import LABELS, InterviewTurn, StorySheet
from studio.schemas.series import SeriesBible

DEFAULT_DURATION_S = 45
DEFAULT_CHAPTERS = 5


class DevelopmentError(ValueError):
    pass


class BibleInvalid(DevelopmentError):
    """Bíblia que quebra as regras (edição manual ou restauração). A API responde 422 com a lista."""

    def __init__(self, found: list[str]):
        super().__init__("A bíblia tem problemas: " + "; ".join(found))
        self.problems = found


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
        iv.transcript = [*iv.transcript, {"role": "user", "text": text},
                         {"role": "agent", "text": turn.message, "options": turn.options}]
        iv.cost_usd += _cost(result)
        iv.status = "open"
    return turn


DECIDE_TEXT = "Decida você este ponto: escolha a melhor opção, diga qual e siga para o próximo."


def first_message(idea: str) -> str:
    return f"A ideia: {idea}"


def reopen_interview(interview_id: uuid.UUID) -> None:
    """Volta a uma entrevista terminada para mudar a ficha; ao terminar de novo, a bíblia é revisada."""
    with session() as s:
        iv = s.get(Interview, interview_id, with_for_update=True)
        iv.status = "open"


def update_sheet(interview_id: uuid.UUID, fields: dict) -> StorySheet:
    """Edita campos da ficha à mão (sem conversar). Campo vazio apaga o valor."""
    unknown = set(fields) - set(LABELS)
    if unknown:
        raise DevelopmentError(f"Campos que não existem na ficha: {sorted(unknown)}")
    with session() as s:
        iv = s.get(Interview, interview_id, with_for_update=True)
        data = {**iv.sheet, **{k: (None if v in ("", None) and k in ("kind", "chapters", "duration_s") else v)
                               for k, v in fields.items()}}
        try:
            sheet = StorySheet.model_validate(data)
        except ValidationError as e:
            raise DevelopmentError("; ".join(err["msg"] for err in e.errors())) from e
        if sheet.kind == "avulsa":
            sheet.chapters = 1
        iv.sheet = sheet.model_dump(mode="json")
        return sheet


def close_interview(interview_id: uuid.UUID) -> uuid.UUID:
    """Fecha a entrevista e cria a série (ou atualiza a briefing, se a entrevista foi retomada).

    Não escreve a bíblia: a CLI chama `write_bible` em seguida; a API usa `request_bible` (fila).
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
        return se.id


def finish_interview(interview_id: uuid.UUID) -> tuple[uuid.UUID, str]:
    """CLI: fecha a entrevista e escreve a bíblia na hora. Retorna a série e o arquivo da bíblia."""
    series_id = close_interview(interview_id)
    return series_id, write_bible(series_id)


def create_series(client_id: uuid.UUID, idea: str, chapters: int, duration: int, format: str = "9:16",
                  platform: str = "instagram", notes: str = "", images: str = "gemini",
                  budget_brl: float | None = None, review: bool = True) -> uuid.UUID:
    """Série no modo rápido (sem entrevista): só a briefing; a bíblia vem de `write_bible`/`request_bible`."""
    with session() as s:
        se = Series(client_id=client_id, briefing={"idea": idea, "chapters": chapters, "duration": duration,
                                                   "format": format, "platform": platform, "notes": notes},
                    options={"images": images, "budget_brl": budget_brl, "review": review})
        s.add(se)
        s.flush()
        return se.id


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
    with session() as s:
        s.get(Series, series_id, with_for_update=True).cost_usd += _cost(result)
    return _save_version(series_id, result.output, "agent", feedback or "")


def _save_version(series_id, bible: SeriesBible, author: str, note: str) -> str:
    """Grava uma versão nova (atual na série e no histórico). Toda versão nova espera aprovação."""
    with session() as s:
        se = s.get(Series, series_id, with_for_update=True)
        se.bible = bible.model_dump(mode="json")
        se.bible_version += 1
        se.title = bible.title
        se.approved = False
        if len(bible.chapters) != se.briefing.get("chapters"):
            se.briefing = {**se.briefing, "chapters": len(bible.chapters)}
        s.add(BibleVersion(series_id=series_id, version=se.bible_version, data=se.bible, author=author,
                           note=note))
        version = se.bible_version
        status = repo.setup_status(s, series_id)
    path = storage.series_dir(series_id) / f"biblia_v{version}.md"
    path.write_text(bible.to_markdown(status), encoding="utf-8")
    return str(path)


def request_bible(series_id: uuid.UUID, feedback: str | None = None) -> None:
    """API: escreve (ou revisa) a bíblia em segundo plano, na fila "series"."""
    with session() as s:
        se = s.get(Series, series_id, with_for_update=True)
        if se.bible_status == "writing":
            raise DevelopmentError("A bíblia já está sendo escrita; espere terminar.")
        se.bible_status, se.bible_error = "writing", ""
        se.bible_job = {"feedback": feedback}
    events.publish("series.bible.requested", "", entity_id=str(series_id), feedback=feedback or "")
    from studio import tasks     # import tardio: o broker só é configurado quando necessário
    tasks.series_task.send(str(series_id), feedback)


def retry_bible(series_id: uuid.UUID) -> None:
    """Depois de uma falha ao escrever a bíblia: repete o último pedido."""
    with session() as s:
        se = s.get(Series, series_id)
        if se.bible_status != "failed":
            raise DevelopmentError("A última escrita da bíblia não falhou.")
        feedback = (se.bible_job or {}).get("feedback")
        se.bible_status = "idle"
    request_bible(series_id, feedback)


def run_bible_job(series_id: uuid.UUID, feedback: str | None) -> None:
    """O que o worker faz: escreve a bíblia e marca o resultado (sem retentativa automática)."""
    events.publish("series.bible.started", "", entity_id=str(series_id))
    try:
        write_bible(series_id, feedback)
    except Exception as e:
        with session() as s:
            se = s.get(Series, series_id)
            se.bible_status, se.bible_error = "failed", f"{type(e).__name__}: {e}"[:2000]
        events.publish("series.bible.failed", "", entity_id=str(series_id), error=str(e)[:500])
        return
    with session() as s:
        s.get(Series, series_id).bible_status = "idle"
    events.publish("series.bible.completed", "", entity_id=str(series_id))


# ------------------------------------------------------------------ edição manual, versões

def check_bible(series_id: uuid.UUID, data: dict) -> tuple[SeriesBible | None, list[str]]:
    """Valida uma bíblia editada à mão com as mesmas regras do Roteirista da Série.

    Capítulos já produzidos voltam ao que eram (o editor os mostra travados; aqui é a garantia).
    """
    try:
        bible = SeriesBible.model_validate(data)
    except ValidationError as e:
        return None, [f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}" for err in e.errors()]
    from studio.agents.series_writer import _slug
    bible = bible.model_copy(update={"setups": [st.model_copy(update={"id": _slug(st.id)}) for st in bible.setups]})
    with session() as s:
        se = s.get(Series, series_id)
        previous = SeriesBible.model_validate(se.bible) if se.bible else None
        locked = _locked(s, series_id)
    found = []
    if locked and len(bible.chapters) < max(locked):
        found.append(f"O capítulo {max(locked)} já foi produzido: a série não pode ter menos capítulos.")
    if previous and locked:
        bible = preserve(previous, bible, locked)
    found += problems(bible, len(bible.chapters), previous, locked)
    return bible, found


def save_bible(series_id: uuid.UUID, data: dict, note: str = "") -> str:
    """Edição manual: vira uma versão nova (autor: você), ou BibleInvalid com a lista de problemas."""
    bible, found = check_bible(series_id, data)
    if found:
        raise BibleInvalid(found)
    return _save_version(series_id, bible, "user", note or "Edição manual")


def restore_bible(series_id: uuid.UUID, version: int) -> str:
    """Uma versão antiga volta como versão nova (esperando aprovação); o histórico não perde nada."""
    with session() as s:
        old = s.scalar(select(BibleVersion).where(BibleVersion.series_id == series_id,
                                                  BibleVersion.version == version))
        if old is None:
            raise DevelopmentError(f"A série não tem a versão {version} no histórico.")
        data = old.data
    bible, found = check_bible(series_id, data)
    if found:
        raise BibleInvalid(found)
    return _save_version(series_id, bible, "user", f"Restaurada da v{version}")


FIELD_LABELS = {"title": "Título", "logline": "Logline", "premise": "Premissa", "tone": "Tom", "world": "Mundo",
                "characters": "Personagem", "season_arc": "Arco longo", "episode_structure": "Molde do arco curto",
                "setups": "Plantação", "tropes": "Tropo", "recurring_elements": "Elemento recorrente",
                "chapters": "Capítulo", "visual_direction": "Direção visual"}


def _flatten(value, path=()):
    """{"chapters": [{"title": "x"}]} → {("chapters", 1, "title"): "x"} (listas numeradas a partir de 1)."""
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            out |= _flatten(v, (*path, k))
        return out
    if isinstance(value, list) and value and all(isinstance(v, dict) for v in value):
        out = {}
        for i, v in enumerate(value, 1):
            out |= _flatten(v, (*path, i))
        return out
    return {path: value}


def _label(path: tuple) -> str:
    head, *rest = path
    label = FIELD_LABELS.get(head, head)
    if rest and isinstance(rest[0], int):
        label += f" {rest[0]}"
        rest = rest[1:]
    return label + (f" · {'.'.join(str(r) for r in rest)}" if rest else "")


def diff_bible(before: dict, after: dict) -> list[dict]:
    """Diferença campo a campo entre duas versões, na ordem dos campos."""
    a, b = _flatten(before), _flatten(after)
    out = []
    for path in list(dict.fromkeys([*a, *b])):
        old, new = a.get(path), b.get(path)
        if old == new or (old in (None, "", []) and new in (None, "", [])):
            continue
        change = "added" if old in (None, "", []) else "removed" if new in (None, "", []) else "changed"
        out.append({"path": ".".join(str(p) for p in path), "label": _label(path), "change": change,
                    "before": old, "after": new})
    return out


def bible_versions(series_id: uuid.UUID) -> list[BibleVersion]:
    with session() as s:
        return list(s.scalars(select(BibleVersion).where(BibleVersion.series_id == series_id)
                              .order_by(BibleVersion.version.desc())))


def approve_bible(series_id: uuid.UUID, start: bool = True) -> uuid.UUID | None:
    """Aprova a versão atual da bíblia. Com `start`, começa o capítulo 1 (se ainda não existe)."""
    with session() as s:
        se = s.get(Series, series_id, with_for_update=True)
        if not se.bible:
            raise DevelopmentError("A série ainda não tem bíblia.")
        if se.bible_status == "writing":
            raise DevelopmentError("A bíblia está sendo reescrita; espere terminar para aprovar.")
        se.approved = True
        current = s.scalar(select(BibleVersion).where(BibleVersion.series_id == series_id,
                                                      BibleVersion.version == se.bible_version))
        if current and current.approved_at is None:
            current.approved_at = func.now()
        has_first = s.scalar(select(Story.id).where(Story.series_id == series_id, Story.chapter == 1))
    if start and not has_first:
        return start_chapter(series_id, 1)
    return None


ART_PENDING = ("concept", "script", "art")


def previous_art_pending(s, series_id, number: int) -> int | None:
    """O capítulo anterior que ainda não teve a arte aprovada (o visual só é herdado depois disso)."""
    prev = s.scalars(select(Story).where(Story.series_id == series_id, Story.chapter < number)
                     .order_by(Story.chapter.desc()).limit(1)).first()
    if prev and prev.status != "done" and prev.stage in ART_PENDING:
        return prev.chapter
    return None


def start_chapter(series_id: uuid.UUID, number: int, force: bool = False) -> uuid.UUID:
    """Começa a produção de um capítulo (vira uma história normal, com a bíblia como contexto).

    Sem `force`, recusa se a arte do capítulo anterior ainda não foi aprovada: o cânone só fixa o
    visual dos personagens na aprovação, e o capítulo novo criaria um visual próprio.
    """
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
        if not force and (pending := previous_art_pending(s, series_id, number)):
            raise DevelopmentError(f"A arte do capítulo {pending} ainda não foi aprovada: o visual dos personagens "
                                   "não seria herdado. Aprove a arte antes, ou comece mesmo assim.")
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
