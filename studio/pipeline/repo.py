"""Acesso ao estado de uma história (o "blackboard"): artefatos versionados e assets."""

import uuid
from dataclasses import dataclass

from pydantic import BaseModel
from sqlalchemy import String, cast, func, select, update
from sqlalchemy.orm import Session

from studio.db.models import Artifact, Asset, Client, Story
from studio.schemas import (Briefing, Casting, ClientProfile, Script, StoryConcept, Storyboard,
                            StyleBible, Timeline)

ARTIFACT_TYPES: dict[str, type[BaseModel]] = {
    "concept": StoryConcept, "script": Script, "style_bible": StyleBible,
    "storyboard": Storyboard, "casting": Casting, "timeline": Timeline,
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


def next_asset_version(s: Session, story_id, owner: str) -> int:
    return (s.scalar(select(func.max(Asset.version)).where(
        Asset.story_id == story_id, Asset.owner == owner)) or 0) + 1


def save_asset(s: Session, story_id, kind: str, owner: str, version: int, path: str, meta: dict) -> Asset:
    invalidate_asset(s, story_id, owner)
    asset = Asset(story_id=story_id, kind=kind, owner=owner, version=version, path=path, meta=meta)
    s.add(asset)
    return asset


def invalidate_asset(s: Session, story_id, owner: str) -> int:
    return s.execute(update(Asset).where(Asset.story_id == story_id, Asset.owner == owner,
                                         Asset.is_current).values(is_current=False)).rowcount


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
    )
