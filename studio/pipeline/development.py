"""Desenvolvimento: tudo o que acontece antes da produção.

    Entrevista (conversa com você) → Ficha → Bíblia ⏸ (você lê e aprova) → Capítulo 1 → produção

Toda história nova começa aqui. Uma história avulsa é uma série de 1 capítulo. Estas funções não
dependem da CLI: a futura UI web usa as mesmas.
"""

import asyncio
import uuid
from datetime import UTC, datetime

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
from studio.schemas import Briefing, ClientProfile, TargetQuestion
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


def _load_turn(interview_id: uuid.UUID) -> tuple[InterviewDeps, list | None]:
    with session() as s:
        iv = s.get(Interview, interview_id)
        client = ClientProfile.model_validate(s.get(Client, iv.client_id).profile)
        sheet = StorySheet.model_validate(iv.sheet)
        history = ModelMessagesTypeAdapter.validate_python(iv.messages) if iv.messages else None
        if history and interviewer.is_legacy(history):
            history = interviewer.history_from_transcript(iv.transcript)
    return InterviewDeps(client=client, sheet=sheet), history


def _save_turn(interview_id: uuid.UUID, text: str, result) -> InterviewTurn:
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


def interview_turn(interview_id: uuid.UUID, text: str) -> InterviewTurn:
    """Uma rodada: a sua mensagem vai para o Estrategista, que atualiza a ficha e responde."""
    observability.setup("cli")
    deps, history = _load_turn(interview_id)
    result = asyncio.run(interviewer.run(deps, text, history))
    return _save_turn(interview_id, text, result)


async def interview_turn_stream(interview_id: uuid.UUID, text: str, on_message) -> InterviewTurn:
    """A mesma rodada, avisando `on_message(texto_até_agora, nova_tentativa)` enquanto a mensagem é escrita.

    `nova_tentativa` é True quando o validador recusou a saída e o modelo começou de novo.
    """
    from pydantic_ai.messages import PartDeltaEvent, PartStartEvent, TextPart, TextPartDelta
    from pydantic_core import from_json
    from starlette.concurrency import run_in_threadpool

    deps, history = await run_in_threadpool(_load_turn, interview_id)
    attempts = 0

    async def handler(ctx, stream):
        nonlocal attempts
        buffer, sent = "", ""
        async for event in stream:
            if isinstance(event, PartStartEvent) and isinstance(event.part, TextPart):
                buffer += event.part.content
            elif isinstance(event, PartDeltaEvent) and isinstance(event.delta, TextPartDelta):
                buffer += event.delta.content_delta
            else:
                continue
            try:
                message = from_json(buffer, allow_partial="trailing-strings").get("message")
            except ValueError:
                continue
            if isinstance(message, str) and message != sent:
                if not sent:
                    attempts += 1
                await on_message(message, attempts > 1 and not sent)
                sent = message

    result = await interviewer.run(deps, text, history, handler)
    return await run_in_threadpool(_save_turn, interview_id, text, result)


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
        data = {**iv.sheet, **{k: (None if v in ("", None) and k in ("kind", "chapters", "duration_s", "episode_mode") else v)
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
                    "duration": sheet.duration_s or DEFAULT_DURATION_S,
                    "exact_duration": bool(o.get("exact_duration")), "format": o.get("format", "9:16"),
                    "episode_mode": sheet.episode_mode or o.get("episode_mode") or "caso",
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
                  budget_brl: float | None = None, review: bool = True,
                  exact_duration: bool = False, episode_mode: str = "caso") -> uuid.UUID:
    """Série no modo rápido (sem entrevista): só a briefing; a bíblia vem de `write_bible`/`request_bible`."""
    with session() as s:
        se = Series(client_id=client_id, briefing={"idea": idea, "chapters": chapters, "duration": duration,
                                                   "exact_duration": exact_duration,
                                                   "episode_mode": episode_mode, "format": format,
                                                   "platform": platform, "notes": notes},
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
            feedback=feedback, locked=_locked(s, series_id), episode_mode=b.get("episode_mode", "caso"))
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
    _request_job(series_id, "bible", feedback=feedback)


def _request_job(series_id: uuid.UUID, kind: str, **job) -> None:
    with session() as s:
        se = s.get(Series, series_id, with_for_update=True)
        if se.bible_status == "writing":
            raise DevelopmentError("O Roteirista da Série já está trabalhando nesta série; espere terminar.")
        se.bible_status, se.bible_error = "writing", ""
        se.bible_job = {"kind": kind, **job}
    events.publish(f"series.{kind}.requested", "", entity_id=str(series_id), **{k: v or "" for k, v in job.items()})
    from studio import tasks     # import tardio: o broker só é configurado quando necessário
    tasks.series_task.send(str(series_id), job.get("feedback"), kind)


def retry_bible(series_id: uuid.UUID) -> None:
    """Depois de uma falha (bíblia ou proposta de ajuste): repete o último pedido."""
    with session() as s:
        se = s.get(Series, series_id)
        if se.bible_status != "failed":
            raise DevelopmentError("O último trabalho do Roteirista da Série não falhou.")
        job = dict(se.bible_job or {})
        se.bible_status = "idle"
    if job.get("kind") == "proposal":
        request_proposal(series_id)
    else:
        request_bible(series_id, job.get("feedback"))


def run_bible_job(series_id: uuid.UUID, feedback: str | None, kind: str = "bible") -> None:
    """O que o worker faz: escreve a bíblia (ou a proposta de ajuste) e marca o resultado.

    Sem retentativa automática: uma falha vira o botão Tentar de novo.
    """
    from dramatiq.middleware.time_limit import TimeLimitExceeded

    events.publish(f"series.{kind}.started", "", entity_id=str(series_id))
    try:
        if kind == "proposal":
            write_proposal(series_id)
        else:
            write_bible(series_id, feedback)
    except (Exception, TimeLimitExceeded) as e:    # sem pegar o tempo esgotado, ficava "escrevendo" para sempre
        with session() as s:
            se = s.get(Series, series_id)
            se.bible_status, se.bible_error = "failed", f"{type(e).__name__}: {e}"[:2000]
        events.publish(f"series.{kind}.failed", "", entity_id=str(series_id), error=str(e)[:500])
        return
    with session() as s:
        s.get(Series, series_id).bible_status = "idle"
    events.publish(f"series.{kind}.completed", "", entity_id=str(series_id))


# ------------------------------------------------------------------ replanejamento do arco (sob demanda)

REPLAN = ("Replanejamento: o roteiro do capítulo {n} foi aprovado. Abaixo, o que os roteiros aprovados "
          "contam de fato. Ajuste os capítulos {first} a {total} (resumo, caso, avanço do arco longo, gancho, "
          "final) e as plantações ainda não colhidas para acompanhar o que aconteceu: personagens, viradas, "
          "o que foi plantado e como. Mude só o necessário e mantenha o resto da bíblia.\n\n{so_far}")


def replan_chapter(s, series_id) -> int | None:
    """O último capítulo com roteiro aprovado que ainda tem capítulos depois dele na bíblia."""
    se = s.get(Series, series_id)
    approved = [n for n, _ in repo.approved_scripts(s, series_id)]
    total = len((se.bible or {}).get("chapters", []))
    return max(approved) if approved and max(approved) < total else None


def request_proposal(series_id: uuid.UUID) -> None:
    """"Propor ajustes do arco": o Roteirista da Série lê os roteiros aprovados e propõe mudanças nos
    capítulos seguintes. A proposta não muda a bíblia até você aceitar."""
    with session() as s:
        se = s.get(Series, series_id)
        if not se.bible or not se.approved:
            raise DevelopmentError("Aprove a bíblia antes de pedir ajustes do arco.")
        if (n := replan_chapter(s, series_id)) is None:
            raise DevelopmentError("Ainda não há roteiro aprovado com capítulos depois dele para ajustar.")
    _request_job(series_id, "proposal", chapter=n)


def write_proposal(series_id: uuid.UUID) -> None:
    observability.setup("cli")
    with session() as s:
        se = s.get(Series, series_id)
        n = replan_chapter(s, series_id)
        if n is None:
            raise DevelopmentError("Não há mais capítulos para ajustar.")
        bible = SeriesBible.model_validate(se.bible)
        feedback = REPLAN.format(n=n, first=n + 1, total=len(bible.chapters), so_far=repo.series_so_far(s, series_id))
        client = ClientProfile.model_validate(s.get(Client, se.client_id).profile)
        b = se.briefing
        deps = SeriesDeps(
            client=client, idea=b["idea"], chapters=len(bible.chapters), chapter_duration_s=b["duration"],
            platform=b["platform"], format=b["format"], notes=b.get("notes", ""),
            sheet=StorySheet.model_validate(b["sheet"]) if b.get("sheet") else None,
            previous=bible, feedback=feedback, locked=_locked(s, series_id), episode_mode=b.get("episode_mode", "caso"))
        base_version = se.bible_version
    result = asyncio.run(series_writer.run(deps))
    with session() as s:
        se = s.get(Series, series_id, with_for_update=True)
        se.cost_usd += _cost(result)
        se.proposal = {"status": "pending", "chapter": n, "base_version": base_version,
                       "bible": result.output.model_dump(mode="json"),
                       "created_at": datetime.now(UTC).isoformat()}


def accept_proposal(series_id: uuid.UUID) -> str:
    """A proposta vira uma versão nova, já aprovada (você aprovou ao aceitar a diferença)."""
    with session() as s:
        se = s.get(Series, series_id)
        proposal = dict(se.proposal or {})
        if proposal.get("status") != "pending":
            raise DevelopmentError("Não há proposta de ajuste esperando.")
        if proposal["base_version"] != se.bible_version:
            raise DevelopmentError(f"A bíblia mudou desde a proposta (v{proposal['base_version']} → "
                                   f"v{se.bible_version}). Descarte e peça outra.")
        if se.bible_status == "writing":
            raise DevelopmentError("O Roteirista da Série está trabalhando nesta série; espere terminar.")
    bible, found = check_bible(series_id, proposal["bible"])
    if found:
        raise BibleInvalid(found)
    path = _save_version(series_id, bible, "agent", f"Replanejamento depois do capítulo {proposal['chapter']}")
    approve_bible(series_id, start=False)
    with session() as s:
        se = s.get(Series, series_id, with_for_update=True)
        se.proposal = {**proposal, "status": "accepted", "bible": None}
    events.publish("series.proposal.accepted", "", entity_id=str(series_id))
    return path


def discard_proposal(series_id: uuid.UUID) -> None:
    with session() as s:
        se = s.get(Series, series_id, with_for_update=True)
        if (se.proposal or {}).get("status") != "pending":
            raise DevelopmentError("Não há proposta de ajuste esperando.")
        se.proposal = {**se.proposal, "status": "discarded", "bible": None}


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


def start_chapter(series_id: uuid.UUID, number: int, force: bool = False,
                  question: TargetQuestion | None = None) -> uuid.UUID:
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
                            format=b["format"], target_duration_s=b["duration"],
                            exact_duration=bool(b.get("exact_duration")), notes=b.get("notes", ""),
                            question=question)
        options = {k: v for k, v in se.options.items() if v is not None}
        story = Story(client_id=se.client_id, briefing=briefing.model_dump(mode="json"),
                      options={**options, "review": options.get("review", True)}, stage="concept",
                      status="running", series_id=series_id, chapter=number)
        s.add(story)
        s.flush()
        story_id = story.id
    events.publish("story.created", story_id, series=str(series_id), chapter=number)
    return story_id


# ------------------------------------------------------------------ duração

MODE_FEEDBACK = {
    "pergunta": ("Mude o formato dos capítulos para PERGUNTA NO FINAL (seção \"Modo pergunta\"): o arco curto "
                 "passa a ter as 5 batidas (a resposta, a noite anterior com lacuna, o caso, o beco, a pergunta); "
                 "cada capítulo, menos o último, ganha topic e protagonist_right (ela erra em cerca de 1 a cada 3) "
                 "e termina na decisão em aberto; o seguinte abre com a resposta. Mantenha personagens, mundo, "
                 "arco longo, plantações e tropos."),
    "caso": ("Mude o formato dos capítulos para CASO FECHADO: cada caso abre e fecha dentro do capítulo, com "
             "desfecho e gancho para o próximo; sem pergunta em aberto. Mantenha o resto."),
}


def set_episode_mode(series_id: uuid.UUID, mode: str) -> bool:
    """Muda o formato dos capítulos da série (vale para os próximos). Se a série já tem bíblia, pede ao
    Roteirista da Série uma versão nova nesse formato, que você aprova; retorna se pediu."""
    if mode not in MODE_FEEDBACK:
        raise DevelopmentError(f"Formato desconhecido: {mode} (use caso ou pergunta)")
    with session() as s:
        se = s.get(Series, series_id, with_for_update=True)
        if mode == se.briefing.get("episode_mode", "caso"):
            return False
        if se.bible and se.bible_status == "writing":
            raise DevelopmentError("O Roteirista da Série está trabalhando nesta série; espere terminar "
                                   "para mudar o formato.")
        se.briefing = {**se.briefing, "episode_mode": mode}                         # JSONB: reatribuir
        rewrite = bool(se.bible)
    if rewrite:
        request_bible(series_id, feedback=MODE_FEEDBACK[mode])
    events.publish("series.format", "", entity_id=str(series_id), mode=mode)
    return rewrite


def set_series_duration(series_id: uuid.UUID, seconds: int, exact: bool,
                        apply_to_chapters: bool = False, episode_mode: str | None = None) -> list[int]:
    """Muda a duração dos capítulos da série (vale para os próximos). Com `apply_to_chapters`, muda
    também os capítulos já criados e retorna os que já têm roteiro: esses só mudam de tamanho
    reabrindo o roteiro (`orchestrator.reopen_script`). Com `episode_mode`, muda também o formato
    (ver `set_episode_mode`)."""
    if episode_mode is not None:
        set_episode_mode(series_id, episode_mode)
    with session() as s:
        se = s.get(Series, series_id, with_for_update=True)
        se.briefing = {**se.briefing, "duration": seconds, "exact_duration": exact}     # JSONB: reatribuir
        if not apply_to_chapters:
            return []
        written = []
        for story in s.scalars(select(Story).where(Story.series_id == series_id).order_by(Story.chapter)):
            set_briefing_duration(story, seconds, exact)
            if repo.current_artifact(s, story.id, "script") is not None:
                written.append(story.chapter)
        return written


def set_briefing_duration(story: Story, seconds: int, exact: bool) -> None:
    story.briefing = {**story.briefing, "target_duration_s": seconds, "exact_duration": exact}


# ------------------------------------------------------------------ arquivo

def set_archived(model, ref_id: uuid.UUID, archived: bool) -> None:
    """Arquiva (some do Painel e das listas, nada é apagado) ou volta. Não arquiva o que está rodando."""
    with session() as s:
        obj = s.get(model, ref_id, with_for_update=True)
        if archived:
            running = ([obj] if model is Story else
                       list(s.scalars(select(Story).where(Story.series_id == ref_id))))
            if any(st.status == "running" for st in running):
                raise DevelopmentError("Há produção em andamento: espere terminar (ou falhar) para arquivar.")
            if model is Series and obj.bible_status == "writing":
                raise DevelopmentError("O Roteirista da Série está trabalhando nesta série; espere terminar.")
        obj.archived_at = func.now() if archived else None


def series_cost_usd(s, series_id) -> float:
    """Bíblia + entrevista(s) da série (os capítulos têm custo próprio)."""
    se = s.get(Series, series_id)
    interviews = s.scalar(select(func.coalesce(func.sum(Interview.cost_usd), 0))
                          .where(Interview.series_id == series_id))
    return se.cost_usd + float(interviews)
