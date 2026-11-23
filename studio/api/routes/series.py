"""Séries: leitura da bíblia e dos capítulos, aprovar a bíblia e começar um capítulo."""

from fastapi import APIRouter
from sqlalchemy import select

from studio.api import schemas as S
from studio.api import views
from studio.db import session
from studio.db.models import Series
from studio.pipeline import development

router = APIRouter(prefix="/series", tags=["séries"])


@router.get("", response_model=list[S.SeriesSummary])
def list_series():
    with session() as s:
        return [views.series_summary(s, se)
                for se in s.scalars(select(Series).order_by(Series.created_at.desc()))]


@router.get("/{ref}", response_model=S.SeriesDetail)
def get_series(ref: str):
    with session() as s:
        return views.series_detail(s, views.find_series(s, ref))


def _series_id(ref: str):
    with session() as s:
        return views.find_series(s, ref).id


@router.post("/{ref}/bible/approve", response_model=S.Started)
def approve_bible(ref: str, body: S.ApproveBible):
    story_id = development.approve_bible(_series_id(ref), body.start)
    return S.Started(story_id=story_id, short_id=views.short(story_id) if story_id else None)


@router.post("/{ref}/chapters", response_model=S.Started, status_code=201)
def start_chapter(ref: str, body: S.StartChapter):
    story_id = development.start_chapter(_series_id(ref), body.number)
    return S.Started(story_id=story_id, short_id=views.short(story_id))
