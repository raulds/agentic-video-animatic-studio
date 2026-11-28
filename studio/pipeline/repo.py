"""Acesso ao estado de uma história (o "blackboard"): artefatos versionados e assets."""

import uuid
from dataclasses import dataclass

from pydantic import BaseModel
from sqlalchemy import String, cast, func, select, update
from sqlalchemy.orm import Session

from studio.db.models import AgentRun, Artifact, Asset, Client, Series, Story
from studio.schemas.series import SeriesBible
from studio.schemas.sound import SoundDesign, SoundFetch
from studio.schemas import (Briefing, Casting, ClientProfile, FinalQuestion, Script, StoryConcept,
                            Storyboard, StyleBible, Timeline)

ARTIFACT_TYPES: dict[str, type[BaseModel]] = {
    "concept": StoryConcept, "script": Script, "style_bible": StyleBible,
    "storyboard": Storyboard, "casting": Casting, "timeline": Timeline,
    "sound_design": SoundDesign, "sound_fetch": SoundFetch,
}


def find_story(s: Session, ref: str) -> Story:
    """Aceita o UUID inteiro ou um prefixo (os 8 primeiros caracteres bastam)."""
    rows = s.scalars(select(Story).where(cast(Story.id, String).like(f"{ref}%"))).all()
    if len(rows) != 1:
        raise LookupError(f"{'Nenhuma' if not rows else 'Mais de uma'} história com id '{ref}'")
    return rows[0]


def lock_story(s: Session, story_id: uuid.UUID) -> Story:
    return s.scalars(select(Story).where(Story.id == story_id).with_for_update()).one()


# ------------------------------------------------------------------ artefatos

def current_artifact(s: Session, story_id, kind: str) -> Artifact | None:
    return s.scalars(select(Artifact).where(Artifact.story_id == story_id, Artifact.kind == kind,
                                            Artifact.is_current)).first()


def latest_artifact(s: Session, story_id, kind: str) -> Artifact | None:
    """A versão mais recente, mesmo que não seja a atual (ex.: a que recebeu feedback)."""
    return s.scalars(select(Artifact).where(Artifact.story_id == story_id, Artifact.kind == kind)
                     .order_by(Artifact.version.desc())).first()


def save_artifact(s: Session, story_id, kind: str, model: BaseModel, feedback: str = "") -> Artifact:
    version = (s.scalar(select(func.max(Artifact.version)).where(
        Artifact.story_id == story_id, Artifact.kind == kind)) or 0) + 1
    invalidate_artifact(s, story_id, kind)
    art = Artifact(story_id=story_id, kind=kind, version=version, feedback=feedback,
                   data=model.model_dump(mode="json"), is_current=True)
    s.add(art)
    return art


def invalidate_artifact(s: Session, story_id, kind: str) -> None:
    s.execute(update(Artifact).where(Artifact.story_id == story_id, Artifact.kind == kind,
                                     Artifact.is_current).values(is_current=False))


def load_raw(story_id, kind: str) -> dict | None:
    """O JSON do artefato atual, numa sessão própria."""
    from studio.db import session
    with session() as s:
        art = current_artifact(s, story_id, kind)
        return dict(art.data) if art else None


def load(s: Session, story_id, kind: str):
    art = current_artifact(s, story_id, kind)
    return ARTIFACT_TYPES[kind].model_validate(art.data) if art else None


# ------------------------------------------------------------------ assets

def current_asset(s: Session, story_id, owner: str) -> Asset | None:
    return s.scalars(select(Asset).where(Asset.story_id == story_id, Asset.owner == owner,
                                         Asset.is_current)).first()


def current_assets(s: Session, story_id) -> dict[str, Asset]:
    rows = s.scalars(select(Asset).where(Asset.story_id == story_id, Asset.is_current)).all()
    return {a.owner: a for a in rows}


def latest_asset(s: Session, story_id, owner: str) -> Asset | None:
    return s.scalars(select(Asset).where(Asset.story_id == story_id, Asset.owner == owner)
                     .order_by(Asset.version.desc())).first()


def rejected_streak(s: Session, story_id, owner: str) -> int:
    """Quantas versões seguidas (da mais nova para trás) o Revisor reprovou."""
    n = 0
    for i, a in enumerate(s.scalars(select(Asset).where(Asset.story_id == story_id, Asset.owner == owner)
                                    .order_by(Asset.version.desc()))):
        review = a.meta.get("review")
        if review is None and i == 0:
            continue     # a versão mais nova ainda não foi revisada
        if not review or review.get("approved") or review.get("gave_up"):
            break
        n += 1
    return n


def next_asset_version(s: Session, story_id, owner: str) -> int:
    return (s.scalar(select(func.max(Asset.version)).where(
        Asset.story_id == story_id, Asset.owner == owner)) or 0) + 1


def save_asset(s: Session, story_id, kind: str, owner: str, version: int, path: str, meta: dict,
               cost_usd: float = 0.0) -> Asset:
    invalidate_asset(s, story_id, owner)
    asset = Asset(story_id=story_id, kind=kind, owner=owner, version=version, path=path, meta=meta,
                  cost_usd=cost_usd)
    s.add(asset)
    return asset


def invalidate_asset(s: Session, story_id, owner: str) -> int:
    return s.execute(update(Asset).where(Asset.story_id == story_id, Asset.owner == owner,
                                         Asset.is_current).values(is_current=False)).rowcount


def story_cost(s: Session, story_id) -> dict[str, float]:
    """Custo em USD por categoria, contando TODAS as versões (refazer também custa)."""
    agents = s.scalar(select(func.coalesce(func.sum(AgentRun.cost_usd), 0)).where(AgentRun.story_id == story_id))
    rows = s.execute(select(Asset.kind, func.coalesce(func.sum(Asset.cost_usd), 0))
                     .where(Asset.story_id == story_id).group_by(Asset.kind)).all()
    out = {"agentes": float(agents)} | {{"image": "imagens", "audio": "vozes"}.get(k, k): float(v) for k, v in rows}
    return {k: v for k, v in out.items() if v}


# ------------------------------------------------------------------ contexto

@dataclass
class StoryContext:
    story: Story
    client: ClientProfile
    briefing: Briefing
    concept: StoryConcept | None
    script: Script | None
    style: StyleBible | None
    storyboard: Storyboard | None
    casting: Casting | None
    timeline: Timeline | None
    series: SeriesBible | None = None
    chapter: int | None = None
    canon: dict | None = None
    previously: str = ""      # série: o que os capítulos anteriores aprovados contaram
    previous_question: FinalQuestion | None = None   # modo pergunta: a pergunta do capítulo anterior


def context(s: Session, story_id) -> StoryContext:
    story = s.get(Story, story_id)
    client = s.get(Client, story.client_id)
    return StoryContext(
        story=story,
        client=ClientProfile.model_validate(client.profile),
        briefing=Briefing.model_validate(story.briefing),
        concept=load(s, story_id, "concept"),
        script=load(s, story_id, "script"),
        style=load(s, story_id, "style_bible"),
        storyboard=load(s, story_id, "storyboard"),
        casting=load(s, story_id, "casting"),
        timeline=load(s, story_id, "timeline"),
        series=_series_bible(s, story),
        chapter=story.chapter,
        canon=(s.get(Series, story.series_id).canon or None) if story.series_id else None,
        previously=story_so_far(s, story),
        previous_question=previous_question(s, story),
    )


def previous_question(s: Session, story: Story) -> FinalQuestion | None:
    """A pergunta com que o capítulo anterior terminou (do roteiro aprovado dele), para a abertura."""
    if not story.series_id or not story.chapter or story.chapter < 2:
        return None
    scripts = approved_scripts(s, story.series_id, before=story.chapter)
    previous = next((sc for ch, sc in scripts if ch == story.chapter - 1), None)
    return previous.final_question if previous else None


def _series_bible(s: Session, story: Story) -> SeriesBible | None:
    if not story.series_id:
        return None
    series = s.get(Series, story.series_id)
    return SeriesBible.model_validate(series.bible) if series and series.bible else None


# ------------------------------------------------------------------ séries: o que já aconteceu

def approved_scripts(s: Session, series_id, before: int | None = None) -> list[tuple[int, Script]]:
    """Roteiros aprovados dos capítulos da série (em ordem), opcionalmente só os anteriores a `before`."""
    query = (select(Story.chapter, Artifact.data).join(Artifact, Artifact.story_id == Story.id)
             .where(Story.series_id == series_id, Artifact.kind == "script", Artifact.is_current,
                    Artifact.approved_at.is_not(None))
             .order_by(Story.chapter))
    if before is not None:
        query = query.where(Story.chapter < before)
    return [(chapter, Script.model_validate(data)) for chapter, data in s.execute(query).all()]


def story_so_far(s: Session, story: Story) -> str:
    """Resumo dos capítulos anteriores já aprovados, montado dos próprios roteiros (sem custo de API)."""
    if not story.series_id or not story.chapter:
        return ""
    return series_so_far(s, story.series_id, before=story.chapter)


def series_so_far(s: Session, series_id, before: int | None = None) -> str:
    """O que os roteiros aprovados da série contam (todos, ou só os anteriores a `before`)."""
    parts = []
    for chapter, script in approved_scripts(s, series_id, before=before):
        scenes = " ".join(f"({sc.number}) {sc.summary}" for sc in script.scenes)
        uses = "; ".join(f"{u.action} [{u.setup_id}] na cena {u.scene}: {u.how}" for u in script.setups)
        parts.append("\n".join(filter(None, [
            f"### Capítulo {chapter}: {script.title}", script.logline, f"Cenas: {scenes}",
            f"Plantações: {uses}" if uses else ""])))
    return "\n\n".join(parts)


def setup_status(s: Session, series_id) -> dict[str, dict[str, list[int]]]:
    """O que os roteiros aprovados já fizeram com cada plantação: {id: {"planta": [1], ...}}."""
    out: dict[str, dict[str, list[int]]] = {}
    for chapter, script in approved_scripts(s, series_id):
        for u in script.setups:
            out.setdefault(u.setup_id, {}).setdefault(u.action, []).append(chapter)
    return out
