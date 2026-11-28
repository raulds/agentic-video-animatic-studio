"""Séries: a bíblia (ler, pedir ajuste, editar, versões, aprovar) e os capítulos.

Escrever ou revisar a bíblia leva ~1 minuto: a rota responde 202 e o worker da fila "series" faz o
trabalho; a interface acompanha pelos eventos series.bible.*. Editar à mão e restaurar são na hora.
"""

from fastapi import APIRouter, Query
from fastapi.responses import PlainTextResponse
from sqlalchemy import select

from studio.api import schemas as S
from studio.api import views
from studio.db import session
from studio.db.models import Series
from studio.pipeline import development, repo
from studio.schemas.series import SeriesBible

router = APIRouter(prefix="/series", tags=["séries"])


@router.get("", response_model=list[S.SeriesSummary])
def list_series(archived: bool = False):
    """Sem `archived`, esconde as arquivadas; com, mostra só elas."""
    stmt = select(Series).order_by(Series.created_at.desc())
    stmt = stmt.where(Series.archived_at.is_not(None) if archived else Series.archived_at.is_(None))
    with session() as s:
        return [views.series_summary(s, se) for se in s.scalars(stmt)]


@router.post("", response_model=S.Finished, status_code=202)
def create_series(body: S.CreateSeries):
    """Série rápida (sem entrevista): a bíblia é escrita a partir da ideia, em segundo plano."""
    client_id = development.upsert_client(body.client)
    series_id = development.create_series(client_id, body.idea, body.chapters, body.duration, body.format,
                                          body.platform, body.notes, body.images, body.budget_brl, body.review,
                                          body.exact_duration, body.episode_mode or "caso")
    development.request_bible(series_id)
    return S.Finished(series_id=series_id, short_id=views.short(series_id))


@router.get("/{ref}", response_model=S.SeriesDetail)
def get_series(ref: str):
    with session() as s:
        return views.series_detail(s, views.find_series(s, ref))


def _series_id(ref: str):
    with session() as s:
        return views.find_series(s, ref).id


def _detail(series_id) -> S.SeriesDetail:
    with session() as s:
        return views.series_detail(s, s.get(Series, series_id))


# ------------------------------------------------------------------ bíblia

@router.get("/{ref}/bible.md", response_class=PlainTextResponse)
def bible_markdown(ref: str):
    with session() as s:
        se = views.find_series(s, ref)
        if not se.bible:
            raise views.NotFound("A série ainda não tem bíblia")
        text = SeriesBible.model_validate(se.bible).to_markdown(repo.setup_status(s, se.id))
        name = f"biblia_{views.short(se.id)}_v{se.bible_version}.md"
    return PlainTextResponse(text, media_type="text/markdown; charset=utf-8",
                             headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.post("/{ref}/bible/approve", response_model=S.Started)
def approve_bible(ref: str, body: S.ApproveBible):
    story_id = development.approve_bible(_series_id(ref), body.start)
    return S.Started(story_id=story_id, short_id=views.short(story_id) if story_id else None)


@router.post("/{ref}/bible/revise", response_model=S.SeriesDetail, status_code=202)
def revise_bible(ref: str, body: S.Feedback):
    """Pede ao Roteirista da Série uma versão nova com o seu ajuste (capítulos produzidos não mudam)."""
    series_id = _series_id(ref)
    development.request_bible(series_id, body.feedback)
    return _detail(series_id)


@router.post("/{ref}/bible/retry", response_model=S.SeriesDetail, status_code=202)
def retry_bible(ref: str):
    series_id = _series_id(ref)
    development.retry_bible(series_id)
    return _detail(series_id)


@router.post("/{ref}/bible/validate", response_model=S.Problems)
def validate_bible(ref: str, body: S.CheckBible):
    """Confere uma bíblia editada sem salvar (as mesmas regras do agente)."""
    _, problems = development.check_bible(_series_id(ref), body.bible)
    return S.Problems(problems=problems)


@router.put("/{ref}/bible", response_model=S.SeriesDetail)
def save_bible(ref: str, body: S.SaveBible):
    """Edição manual: vira uma versão nova esperando aprovação. Com problemas, 422 com a lista."""
    series_id = _series_id(ref)
    development.save_bible(series_id, body.bible, body.note)
    return _detail(series_id)


@router.post("/{ref}/bible/restore", response_model=S.SeriesDetail)
def restore_bible(ref: str, body: S.RestoreBible):
    """Uma versão antiga volta como versão nova (o histórico não perde nada)."""
    series_id = _series_id(ref)
    development.restore_bible(series_id, body.version)
    return _detail(series_id)


@router.get("/{ref}/bible/versions", response_model=list[S.BibleVersionOut])
def list_versions(ref: str):
    with session() as s:
        se = views.find_series(s, ref)
        return [views.bible_version_out(se, v) for v in development.bible_versions(se.id)]


@router.get("/{ref}/bible/versions/{version}", response_model=S.BibleVersionDetail)
def get_version(ref: str, version: int):
    with session() as s:
        se = views.find_series(s, ref)
        v = views.find_bible_version(s, se, version)
        bible = SeriesBible.model_validate(v.data)
        return S.BibleVersionDetail(**views.bible_version_out(se, v).model_dump(), data=bible,
                                    markdown=bible.to_markdown())


@router.get("/{ref}/bible/diff", response_model=list[S.DiffEntry])
def diff(ref: str, a: int = Query(alias="from", ge=1), b: int | None = Query(None, alias="to", ge=1)):
    """O que mudou da versão `from` para a `to` (sem `to`: para a atual)."""
    with session() as s:
        se = views.find_series(s, ref)
        before = views.find_bible_version(s, se, a).data
        after = views.find_bible_version(s, se, b).data if b else se.bible
    return development.diff_bible(before, after or {})


# ------------------------------------------------------------------ replanejamento e arquivo

@router.post("/{ref}/proposal", response_model=S.SeriesDetail, status_code=202)
def request_proposal(ref: str):
    """"Propor ajustes do arco": o Roteirista da Série lê os roteiros aprovados e propõe mudanças nos
    capítulos seguintes, em segundo plano. Nada muda até você aceitar."""
    series_id = _series_id(ref)
    development.request_proposal(series_id)
    return _detail(series_id)


@router.post("/{ref}/proposal/accept", response_model=S.SeriesDetail)
def accept_proposal(ref: str):
    """A proposta vira uma versão nova da bíblia, já aprovada."""
    series_id = _series_id(ref)
    development.accept_proposal(series_id)
    return _detail(series_id)


@router.post("/{ref}/proposal/discard", response_model=S.SeriesDetail)
def discard_proposal(ref: str):
    series_id = _series_id(ref)
    development.discard_proposal(series_id)
    return _detail(series_id)


@router.put("/{ref}/duration", response_model=S.SeriesDurationOut)
def set_duration(ref: str, body: S.SeriesDuration):
    """Duração dos capítulos (vale para os próximos; com `apply_to_chapters`, também para os já criados)."""
    series_id = _series_id(ref)
    reopen = development.set_series_duration(series_id, body.duration_s, body.exact, body.apply_to_chapters,
                                             body.episode_mode)
    return S.SeriesDurationOut(series=_detail(series_id), reopen_chapters=reopen)


@router.post("/{ref}/archive", response_model=S.SeriesDetail)
def archive(ref: str, body: S.Archive):
    """Arquiva a série e os capítulos dela (somem do Painel; nada é apagado) ou volta."""
    series_id = _series_id(ref)
    development.set_archived(Series, series_id, body.archived)
    return _detail(series_id)


# ------------------------------------------------------------------ capítulos

@router.post("/{ref}/chapters", response_model=S.Started, status_code=201)
def start_chapter(ref: str, body: S.StartChapter):
    story_id = development.start_chapter(_series_id(ref), body.number, body.force, body.question)
    return S.Started(story_id=story_id, short_id=views.short(story_id))
