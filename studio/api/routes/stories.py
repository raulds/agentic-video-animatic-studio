"""Histórias e capítulos: leitura e as ações de aprovação (as mesmas da CLI)."""

from fastapi import APIRouter, Query
from sqlalchemy import select

from studio import events
from studio.api import schemas as S
from studio.api import views
from studio.db import session
from studio.db.models import AgentRun, Artifact, Asset, EventLog, Story
from studio.pipeline import development, orchestrator, repo
from studio.schemas import Briefing, Casting, Script, Storyboard, StoryConcept, StyleBible
from studio.schemas.sound import SoundDesign
from studio.schemas.timeline import Timeline

router = APIRouter(prefix="/stories", tags=["histórias"])

ARTIFACT_MODELS = {"concept": StoryConcept, "script": Script, "casting": Casting, "style_bible": StyleBible,
                   "storyboard": Storyboard, "sound_design": SoundDesign, "timeline": Timeline}


@router.get("", response_model=list[S.StorySummary])
def list_stories(status: str | None = None, stage: str | None = None, series: str | None = None,
                 q: str | None = None, limit: int = Query(200, le=1000), archived: bool = False):
    """Sem `archived`, esconde as arquivadas (e os capítulos de séries arquivadas); com, mostra só elas."""
    with session() as s:
        return views.list_stories(s, status, stage, series, q, limit, archived)


@router.post("", response_model=S.StoryDetail, status_code=201)
def create_story(body: S.CreateStory):
    """Modo rápido: história avulsa direto da ideia, sem entrevista nem bíblia."""
    client_id = development.upsert_client(body.client)
    briefing = Briefing(idea=body.idea, platform=body.platform, format=body.format,
                        target_duration_s=body.duration, exact_duration=body.exact_duration, notes=body.notes)
    with session() as s:
        story = Story(client_id=client_id, briefing=briefing.model_dump(mode="json"),
                      options={"images": body.images, "review": body.review, "budget_brl": body.budget_brl},
                      stage="concept", status="running")
        s.add(story)
        s.flush()
        sid = story.id
    events.publish("story.created", sid, idea=body.idea)
    with session() as s:
        return views.story_detail(s, s.get(Story, sid))


@router.get("/{ref}", response_model=S.StoryDetail)
def get_story(ref: str):
    with session() as s:
        return views.story_detail(s, views.find_story(s, ref))


def _artifact_route(kind: str, model):
    def handler(ref: str, version: int | None = None):
        with session() as s:
            story = views.find_story(s, ref)
            if version is None:
                art = repo.current_artifact(s, story.id, kind)
            else:
                art = s.scalar(select(Artifact).where(Artifact.story_id == story.id, Artifact.kind == kind,
                                                      Artifact.version == version))
            if art is None:
                raise views.NotFound(f"A história ainda não tem '{kind}'" + (f" v{version}" if version else "") + ".")
            return views.artifact_out(art)

    handler.__name__ = f"get_{kind}"
    router.add_api_route(f"/{{ref}}/artifacts/{kind}", handler, methods=["GET"],
                         response_model=S.ArtifactOut[model], name=f"get_{kind}")


for _kind, _model in ARTIFACT_MODELS.items():
    _artifact_route(_kind, _model)


@router.get("/{ref}/artifacts/{kind}/versions", response_model=list[S.ArtifactVersion])
def artifact_versions(ref: str, kind: str):
    with session() as s:
        story = views.find_story(s, ref)
        arts = s.scalars(select(Artifact).where(Artifact.story_id == story.id, Artifact.kind == kind)
                         .order_by(Artifact.version.desc())).all()
        return [S.ArtifactVersion(version=a.version, is_current=a.is_current, approved_at=a.approved_at,
                                  created_at=a.created_at, feedback=a.feedback) for a in arts]


@router.get("/{ref}/assets", response_model=list[S.AssetOut])
def assets(ref: str):
    with session() as s:
        story = views.find_story(s, ref)
        return [views.asset_out(a) for a in repo.current_assets(s, story.id).values()]


@router.get("/{ref}/assets/{owner}/versions", response_model=list[S.AssetOut])
def asset_versions(ref: str, owner: str):
    with session() as s:
        story = views.find_story(s, ref)
        rows = s.scalars(select(Asset).where(Asset.story_id == story.id, Asset.owner == owner)
                         .order_by(Asset.version.desc())).all()
        return [views.asset_out(a) for a in rows]


@router.get("/{ref}/events", response_model=list[S.EventOut])
def story_events(ref: str, limit: int = Query(200, le=2000)):
    with session() as s:
        story = views.find_story(s, ref)
        rows = s.scalars(select(EventLog).where(EventLog.story_id == story.id)
                         .order_by(EventLog.ts.desc()).limit(limit)).all()
        return [S.EventOut(id=e.id, type=e.type, story_id=str(e.story_id), entity_id=e.entity_id,
                           payload=e.payload, ts=e.ts) for e in rows]


@router.get("/{ref}/runs", response_model=list[S.AgentRunOut])
def agent_runs(ref: str):
    with session() as s:
        story = views.find_story(s, ref)
        rows = s.scalars(select(AgentRun).where(AgentRun.story_id == story.id)
                         .order_by(AgentRun.created_at.desc())).all()
        return [S.AgentRunOut(agent=r.agent, model=r.model, input_tokens=r.input_tokens,
                              output_tokens=r.output_tokens, cost_usd=r.cost_usd, duration_ms=r.duration_ms,
                              error=r.error, created_at=r.created_at) for r in rows]


# ------------------------------------------------------------------ ações

def _detail(story_id) -> S.StoryDetail:
    with session() as s:
        return views.story_detail(s, s.get(Story, story_id))


def _story_id(ref: str):
    with session() as s:
        return views.find_story(s, ref).id


@router.post("/{ref}/approve", response_model=S.StoryDetail)
def approve(ref: str):
    sid = _story_id(ref)
    orchestrator.approve(sid)
    return _detail(sid)


@router.post("/{ref}/revise", response_model=S.StoryDetail)
def revise(ref: str, body: S.Feedback):
    sid = _story_id(ref)
    orchestrator.revise(sid, body.feedback)
    return _detail(sid)


@router.post("/{ref}/redo", response_model=S.StoryDetail)
def redo(ref: str, body: S.Redo):
    sid = _story_id(ref)
    orchestrator.redo(sid, body.owner, body.instruction)
    return _detail(sid)


@router.post("/{ref}/reopen", response_model=S.StoryDetail)
def reopen(ref: str, body: S.Reopen):
    """Volta para o roteiro (depois de aprovado, até com o vídeo pronto), com o seu pedido e, se quiser,
    uma duração nova. Ficam o conceito e a arte; vozes, imagens, som e vídeo são refeitos."""
    sid = _story_id(ref)
    orchestrator.reopen_script(sid, body.feedback, body.duration_s, body.exact)
    return _detail(sid)


@router.post("/{ref}/archive", response_model=S.StoryDetail)
def archive(ref: str, body: S.Archive):
    """Arquiva (some do Painel e da lista; nada é apagado) ou volta."""
    sid = _story_id(ref)
    development.set_archived(Story, sid, body.archived)
    return _detail(sid)


@router.post("/{ref}/lines/{line_id}", response_model=S.StoryDetail)
def edit_line(ref: str, line_id: str, body: S.EditLine):
    """Edita o texto e/ou a emoção de uma fala antes de aprovar o roteiro: versão nova do roteiro,
    só aquela fala é gravada de novo."""
    sid = _story_id(ref)
    orchestrator.edit_line(sid, line_id, body.text, body.emotion)
    return _detail(sid)


@router.post("/{ref}/retry", response_model=S.StoryDetail)
def retry(ref: str, body: S.Retry):
    sid = _story_id(ref)
    orchestrator.retry(sid, body.budget_brl)
    return _detail(sid)
