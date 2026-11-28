"""Monta as respostas da API a partir do banco. Só lê: as ações ficam no orquestrador e no desenvolvimento."""

import uuid
from pathlib import Path

from sqlalchemy import String, cast, func, select
from sqlalchemy.orm import Session

from studio.api import schemas as S
from studio.config import settings
from studio.db.models import (AgentRun, Artifact, Asset, BibleVersion, Client, EventLog, Interview, Job, Series,
                              Story)
from studio.pipeline import orchestrator, repo
from studio.schemas.interview import LABELS, StorySheet
from studio.schemas.series import SeriesBible

STAGE_NAMES = {"concept": "Conceito", "script": "Roteiro", "art": "Arte", "storyboard": "Storyboard",
               "production": "Produção", "editing": "Edição", "rendering": "Render", "done": "Pronto"}
RUNNING_TEXT = {"concept": "Escrevendo o conceito", "script": "Escrevendo o roteiro e gravando as vozes",
                "art": "Criando o estilo e as fichas", "storyboard": "Montando o storyboard",
                "production": "Gerando imagens, vozes e sons", "editing": "Montando a edição",
                "rendering": "Renderizando o vídeo", "done": "Pronto"}
WAITING_LABEL = {"script": "Roteiro", "art": "Arte", "rendering": "Vídeo"}
WAITING_TEXT = {"script": "Roteiro pronto para sua aprovação", "art": "Arte pronta para sua aprovação",
                "rendering": "Vídeo pronto para sua aprovação"}
ARTIFACT_KINDS = ("concept", "script", "casting", "style_bible", "storyboard", "sound_design", "timeline")


def short(value) -> str:
    return str(value)[:8]


def media_url(relpath: str) -> str:
    return f"/media/{relpath}"


# ------------------------------------------------------------------ busca por id curto

class NotFound(LookupError):
    """Id que não existe: a API responde 404."""


def _find(s: Session, model, ref: str, what: str):
    rows = s.scalars(select(model).where(cast(model.id, String).like(f"{ref.lower()}%")).limit(2)).all()
    if len(rows) != 1:
        raise NotFound(f"{'Nenhuma' if not rows else 'Mais de uma'} {what} com id '{ref}'.")
    return rows[0]


def find_story(s: Session, ref: str) -> Story:
    return _find(s, Story, ref, "história")


def find_interview(s: Session, ref: str) -> Interview:
    return _find(s, Interview, ref, "entrevista")


def find_series(s: Session, ref: str) -> Series:
    return _find(s, Series, ref, "série")


# ------------------------------------------------------------------ histórias

def next_step(story: Story) -> str:
    if story.status == "awaiting_approval":
        return WAITING_TEXT.get(story.stage, "Esperando sua aprovação")
    if story.status == "failed":
        return story.status_reason.split("\n")[0][:200] or "Falhou"
    if story.status == "done":
        return "Vídeo aprovado"
    return RUNNING_TEXT.get(story.stage, "Em andamento")


def _series_ref(s: Session, story: Story, cache: dict | None = None) -> S.SeriesRef | None:
    if not story.series_id:
        return None
    se = (cache or {}).get(story.series_id) or s.get(Series, story.series_id)
    return S.SeriesRef(id=se.id, short_id=short(se.id), title=se.title or "(sem título)",
                       chapter=story.chapter or 1, chapters=se.briefing.get("chapters", 1))


_CLIENTS: dict = {}


def _archived(s: Session, story: Story, cache: dict | None = None) -> bool:
    if story.archived_at:
        return True
    if not story.series_id:
        return False
    se = (cache or {}).get(story.series_id) or s.get(Series, story.series_id)
    return se.archived_at is not None


def _client_slug(s: Session, client_id) -> str:
    if client_id not in _CLIENTS:
        _CLIENTS[client_id] = s.get(Client, client_id).slug
    return _CLIENTS[client_id]


def _cost_brl(s: Session, story_id) -> float:
    return round(sum(repo.story_cost(s, story_id).values()) * settings.usd_brl, 2)


def story_summary(s: Session, story: Story, cache: dict | None = None) -> S.StorySummary:
    return S.StorySummary(
        id=story.id, short_id=short(story.id), title=story.title or story.briefing["idea"][:60],
        idea=story.briefing["idea"], stage=story.stage, stage_name=STAGE_NAMES[story.stage],
        status=story.status, status_reason=story.status_reason, next_step=next_step(story),
        series=_series_ref(s, story, cache), client=_client_slug(s, story.client_id),
        archived=_archived(s, story, cache),
        cost_brl=_cost_brl(s, story.id),
        created_at=story.created_at, updated_at=story.updated_at)


def stages(story: Story) -> list[S.StageInfo]:
    current = orchestrator.STAGES.index(story.stage)
    out = []
    for i, key in enumerate(orchestrator.STAGES):
        if story.status == "done" or i < current:
            state = "done"
        elif i > current:
            state = "todo"
        else:
            state = {"awaiting_approval": "waiting", "failed": "failed"}.get(story.status, "current")
        out.append(S.StageInfo(key=key, name=STAGE_NAMES[key], checkpoint=key in orchestrator.CHECKPOINTS,
                               state=state))
    return out


def _duration(s: Session, story: Story) -> S.Duration:
    target = story.briefing["target_duration_s"]
    script = repo.load(s, story.id, "script")
    out = S.Duration(target_s=target, exact=bool(story.briefing.get("exact_duration")),
                     script_estimate_s=round(script.estimated_duration_s(), 1) if script else None)
    if measured := orchestrator.speech_duration(s, story.id):
        estimate = orchestrator.estimated_video_s(*measured)
        low, high = orchestrator.duration_window(story.briefing)
        out.speech_s, out.estimated_s = round(measured[0], 1), round(estimate, 1)
        out.over = estimate > high
        out.short = low is not None and estimate < low
    out.auto_revisions = orchestrator.auto_streak(s, story.id)
    return out


def review_warnings(s: Session, story_id) -> list[S.ReviewWarning]:
    out = []
    for owner, asset in repo.current_assets(s, story_id).items():
        review = asset.meta.get("review") or {}
        if owner.startswith("shot:") and review.get("gave_up"):
            out.append(S.ReviewWarning(shot=int(owner[5:]), issues=review.get("issues", [])))
    return sorted(out, key=lambda w: w.shot)


def _video(s: Session, story_id) -> S.Video | None:
    asset = repo.current_asset(s, story_id, "video")
    if not asset:
        return None
    credits = Path(asset.path).with_suffix(".creditos.txt")
    return S.Video(url=media_url(asset.path), version=asset.version, duration_s=asset.meta.get("duration_s"),
                   credits_url=media_url(str(credits)) if (settings.data_dir / credits).exists() else None)


def _chapter_setups(s: Session, story: Story) -> list[S.ChapterSetup]:
    if not story.series_id or not story.chapter:
        return []
    se = s.get(Series, story.series_id)
    if not se.bible:
        return []
    bible = SeriesBible.model_validate(se.bible)
    script = repo.load(s, story.id, "script")
    done = {(u.setup_id, u.action): u.scene for u in (script.setups if script else [])}
    return [S.ChapterSetup(id=st.id, what=st.what, how=st.how, action=action, done_scene=done.get((st.id, action)))
            for action, items in bible.setups_for(story.chapter).items() for st in items]


def story_detail(s: Session, story: Story) -> S.StoryDetail:
    cost = repo.story_cost(s, story.id)
    total = sum(cost.values())
    jobs = dict(s.execute(select(Job.status, func.count()).where(Job.story_id == story.id)
                          .group_by(Job.status)).all())
    failed = s.scalars(select(Job).where(Job.story_id == story.id, Job.status == "failed")
                       .order_by(Job.created_at)).all()
    artifacts = {}
    for kind in ARTIFACT_KINDS:
        if art := repo.current_artifact(s, story.id, kind):
            artifacts[kind] = S.ArtifactMeta(kind=kind, version=art.version, approved_at=art.approved_at,
                                             created_at=art.created_at, feedback=art.feedback)
    return S.StoryDetail(
        **story_summary(s, story).model_dump(),
        briefing=story.briefing, options=story.options, pending_feedback=story.pending_feedback,
        stages=stages(story),
        cost=S.Cost(by_category_usd=cost, total_usd=round(total, 4), total_brl=round(total * settings.usd_brl, 2),
                    budget_brl=orchestrator.budget_brl(story)),
        duration=_duration(s, story),
        jobs=S.JobCounts(**{k: v for k, v in jobs.items() if k in S.JobCounts.model_fields}),
        failed_jobs=[S.FailedJob(key=j.key, error=j.error, attempts=j.attempts, finished_at=j.finished_at)
                     for j in failed],
        review_warnings=review_warnings(s, story.id), video=_video(s, story.id), artifacts=artifacts,
        chapter_setups=_chapter_setups(s, story))


def artifact_out(art: Artifact) -> dict:
    return {"kind": art.kind, "version": art.version, "is_current": art.is_current,
            "approved_at": art.approved_at, "created_at": art.created_at, "feedback": art.feedback,
            "data": art.data}


def asset_out(asset: Asset) -> S.AssetOut:
    return S.AssetOut(owner=asset.owner, kind=asset.kind, version=asset.version, url=media_url(asset.path),
                      meta=asset.meta, cost_usd=asset.cost_usd, is_current=asset.is_current,
                      created_at=asset.created_at)


def list_stories(s: Session, status: str | None = None, stage: str | None = None, series: str | None = None,
                 q: str | None = None, limit: int = 200, archived: bool = False) -> list[S.StorySummary]:
    stmt = select(Story).order_by(Story.updated_at.desc()).limit(limit)
    archived_series = select(Series.id).where(Series.archived_at.is_not(None))
    hidden = Story.archived_at.is_not(None) | Story.series_id.in_(archived_series)
    stmt = stmt.where(hidden if archived else ~hidden)
    if status:
        stmt = stmt.where(Story.status == status)
    if stage:
        stmt = stmt.where(Story.stage == stage)
    if series:
        stmt = stmt.where(Story.series_id == find_series(s, series).id)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(Story.title.ilike(like) | cast(Story.briefing["idea"], String).ilike(like))
    stories = s.scalars(stmt).all()
    cache = {se.id: se for se in s.scalars(select(Series).where(
        Series.id.in_({st.series_id for st in stories if st.series_id})))}
    return [story_summary(s, st, cache) for st in stories]


# ------------------------------------------------------------------ séries

def series_cost_brl(s: Session, series_id) -> float:
    interviews = s.scalar(select(func.coalesce(func.sum(Interview.cost_usd), 0))
                          .where(Interview.series_id == series_id))
    stories = s.scalars(select(Story.id).where(Story.series_id == series_id)).all()
    chapters = sum(sum(repo.story_cost(s, sid).values()) for sid in stories)
    return round((s.get(Series, series_id).cost_usd + float(interviews) + chapters) * settings.usd_brl, 2)


def _series_next_step(se: Series, chapters: dict[int, Story]) -> str:
    total = se.briefing.get("chapters", 1)
    if se.bible_status == "writing":
        return "Revisando a bíblia" if se.bible else "Escrevendo a bíblia"
    if se.bible_status == "failed":
        return "A bíblia falhou: tente de novo"
    if not se.bible:
        return "Bíblia ainda não escrita"
    if not se.approved:
        return f"Bíblia v{se.bible_version} esperando aprovação"
    if not chapters:
        return "Começar o capítulo 1"
    waiting = [n for n, st in sorted(chapters.items()) if st.status == "awaiting_approval"]
    if waiting:
        return f"Capítulo {waiting[0]} esperando você"
    if len(chapters) >= total and all(st.status == "done" for st in chapters.values()):
        return "Série completa"
    nxt = max(chapters) + 1
    if nxt <= total and chapters[max(chapters)].stage not in ("concept", "script", "art"):
        return f"Começar o capítulo {nxt}"
    return f"Produzindo o capítulo {max(chapters)}"


def series_summary(s: Session, se: Series) -> S.SeriesSummary:
    chapters = {st.chapter: st for st in s.scalars(select(Story).where(Story.series_id == se.id))}
    return S.SeriesSummary(
        id=se.id, short_id=short(se.id), title=se.title or se.briefing.get("idea", "")[:60] or "(sem título)",
        chapters_done=sum(1 for st in chapters.values() if st.status == "done"),
        chapters_total=se.briefing.get("chapters", 1), bible_version=se.bible_version,
        bible_status=se.bible_status, approved=se.approved, archived=se.archived_at is not None,
        cost_brl=series_cost_brl(s, se.id), next_step=_series_next_step(se, chapters), created_at=se.created_at)


def series_detail(s: Session, se: Series) -> S.SeriesDetail:
    bible = SeriesBible.model_validate(se.bible) if se.bible else None
    stories = {st.chapter: st for st in s.scalars(select(Story).where(Story.series_id == se.id))}
    cache = {se.id: se}
    chapters = [S.ChapterOut(number=c.number, title=c.title, summary=c.summary, topic=c.topic,
                             protagonist_right=c.protagonist_right,
                             story=story_summary(s, stories[c.number], cache) if c.number in stories else None)
                for c in (bible.chapters if bible else [])]
    interview = s.scalars(select(Interview.id).where(Interview.series_id == se.id)
                          .order_by(Interview.created_at.desc()).limit(1)).first()
    uses = [S.SetupUseOut(setup_id=u.setup_id, action=u.action, chapter=chapter, scene=u.scene, how=u.how)
            for chapter, script in repo.approved_scripts(s, se.id) for u in script.setups]
    return S.SeriesDetail(
        **series_summary(s, se).model_dump(), logline=bible.logline if bible else "",
        bible=bible, bible_markdown=bible.to_markdown(repo.setup_status(s, se.id)) if bible else "",
        bible_error=se.bible_error, briefing=se.briefing, job_kind=(se.bible_job or {}).get("kind", "bible"),
        proposal=_proposal(se), replan_chapter=_replan_offer(s, se),
        cost_estimate=chapter_cost_estimate(s, se, stories),
        interview_short_id=short(interview) if interview else None, locked_chapters=sorted(stories),
        setup_uses=uses, chapters=chapters, canon=se.canon or {},
        episode_mode=se.briefing.get("episode_mode", "caso"))


def _proposal(se: Series) -> S.ProposalOut | None:
    p = se.proposal or {}
    if p.get("status") != "pending" or not se.bible:
        return None
    from studio.pipeline import development
    return S.ProposalOut(chapter=p["chapter"], base_version=p["base_version"], created_at=p["created_at"],
                         stale=p["base_version"] != se.bible_version,
                         diff=development.diff_bible(se.bible, p["bible"]))


def _replan_offer(s: Session, se: Series) -> int | None:
    """O capítulo cujo roteiro aprovado ainda não gerou proposta (mostra o botão "Propor ajustes")."""
    if not se.bible or not se.approved:
        return None
    from studio.pipeline import development
    n = development.replan_chapter(s, se.id)
    last = (se.proposal or {}).get("chapter", 0)
    pending = (se.proposal or {}).get("status") == "pending"
    return n if n and not pending and n > last else None


def chapter_cost_estimate(s: Session, se: Series, stories: dict[int, Story]) -> S.CostEstimate:
    """Previsão do próximo capítulo: a média dos capítulos já prontos (o custo real, com refações)."""
    done = [st for st in stories.values() if st.status == "done"]
    costs_brl = [_cost_brl(s, st.id) for st in done]
    budget = (se.options or {}).get("budget_brl") or settings.story_budget_brl
    if not costs_brl:
        return S.CostEstimate(per_chapter_brl=None, based_on=0, low_brl=None, high_brl=None, budget_brl=budget)
    return S.CostEstimate(per_chapter_brl=round(sum(costs_brl) / len(costs_brl), 2), based_on=len(costs_brl),
                          low_brl=min(costs_brl), high_brl=max(costs_brl), budget_brl=budget)


def bible_version_out(se: Series, v: BibleVersion) -> S.BibleVersionOut:
    return S.BibleVersionOut(version=v.version, author=v.author, note=v.note, created_at=v.created_at,
                             approved_at=v.approved_at, is_current=v.version == se.bible_version)


def find_bible_version(s: Session, se: Series, version: int) -> BibleVersion:
    v = s.scalar(select(BibleVersion).where(BibleVersion.series_id == se.id, BibleVersion.version == version))
    if v is None:
        raise NotFound(f"A série não tem a versão {version} da bíblia")
    return v


# ------------------------------------------------------------------ entrevistas

def interview_detail(s: Session, iv: Interview) -> S.InterviewDetail:
    sheet = StorySheet.model_validate(iv.sheet)
    transcript = [S.TranscriptItem(role=t["role"], text=t["text"], options=t.get("options") or [])
                  for t in iv.transcript]
    last = transcript[-1] if transcript else None
    return S.InterviewDetail(
        id=iv.id, short_id=short(iv.id), idea=iv.idea, status=iv.status, sheet=sheet, labels=LABELS,
        required=sheet.required(), missing=sheet.missing(), transcript=transcript,
        options=last.options if last and last.role == "agent" and iv.status == "open" else [],
        series_short_id=short(iv.series_id) if iv.series_id else None, settings=iv.options,
        cost_brl=round(iv.cost_usd * settings.usd_brl, 2), created_at=iv.created_at, updated_at=iv.updated_at)


def interview_item(iv: Interview) -> S.InterviewItem:
    return S.InterviewItem(id=iv.id, short_id=short(iv.id), idea=iv.idea, status=iv.status,
                           missing=len(StorySheet.model_validate(iv.sheet).missing()),
                           series_short_id=short(iv.series_id) if iv.series_id else None,
                           updated_at=iv.updated_at)


# ------------------------------------------------------------------ painel

def dashboard(s: Session) -> S.Dashboard:
    cache = {se.id: se for se in s.scalars(select(Series).where(Series.archived_at.is_(None)))}
    stories = [st for st in s.scalars(select(Story).where(Story.archived_at.is_(None))
                                      .order_by(Story.updated_at.desc()))
               if not st.series_id or st.series_id in cache]
    waiting, running, problems = [], [], []
    for st in stories:
        summary = story_summary(s, st, cache)
        if st.status == "awaiting_approval":
            waiting.append(S.WaitingItem(kind="story", title=summary.title, story=summary, since=st.updated_at,
                                         label=WAITING_LABEL.get(st.stage, STAGE_NAMES[st.stage])))
        elif st.status == "running":
            try:
                remaining = len([k for k in orchestrator.missing_work(s, st) if not k.startswith("wait:")])
            except Exception:
                remaining = 0
            active = s.scalar(select(func.count()).select_from(Job).where(
                Job.story_id == st.id, Job.status.in_(orchestrator.ACTIVE)))
            last = s.scalar(select(EventLog.type).where(EventLog.story_id == st.id)
                            .order_by(EventLog.ts.desc()).limit(1))
            running.append(S.RunningItem(story=summary, active_jobs=active, remaining=remaining, last_event=last))
        elif st.status == "failed":
            kind = "budget" if st.status_reason.startswith("Orçamento atingido") else "failed"
            reason = st.status_reason.split(". Para continuar")[0]     # sem a dica da CLI
            problems.append(S.ProblemItem(kind=kind, story=summary, reason=reason,
                                          budget_brl=orchestrator.budget_brl(st)))
        if st.status != "done" and (warnings := review_warnings(s, st.id)):
            shots = ", ".join(str(w.shot) for w in warnings)
            problems.append(S.ProblemItem(kind="reviewer", story=summary,
                                          reason=f"O Revisor desistiu do(s) shot(s) {shots}",
                                          budget_brl=orchestrator.budget_brl(st)))
    for se in cache.values():
        if se.bible_status == "failed":
            waiting.append(S.WaitingItem(kind="bible", title=se.title or se.briefing.get("idea", "")[:60],
                                         label="A bíblia falhou", series_id=se.id,
                                         series_short_id=short(se.id), since=se.created_at))
        elif se.bible and not se.approved and se.bible_status != "writing":
            waiting.append(S.WaitingItem(kind="bible", title=se.title or "(sem título)",
                                         label=f"Bíblia v{se.bible_version}", series_id=se.id,
                                         series_short_id=short(se.id), since=se.created_at))
    waiting.sort(key=lambda w: w.since)
    interviews = [interview_item(iv) for iv in s.scalars(select(Interview).where(Interview.status == "open")
                                                         .order_by(Interview.updated_at.desc()))]
    series = [series_summary(s, se) for se in sorted(cache.values(), key=lambda x: x.created_at, reverse=True)]
    total_usd = (s.scalar(select(func.coalesce(func.sum(AgentRun.cost_usd), 0)))
                 + s.scalar(select(func.coalesce(func.sum(Asset.cost_usd), 0)))
                 + s.scalar(select(func.coalesce(func.sum(Series.cost_usd), 0)))
                 + s.scalar(select(func.coalesce(func.sum(Interview.cost_usd), 0))))
    return S.Dashboard(waiting=waiting, running=running, problems=problems, interviews=interviews,
                       series=series, total_cost_brl=round(float(total_usd) * settings.usd_brl, 2))


def as_uuid(value: str) -> uuid.UUID:
    return uuid.UUID(value)
