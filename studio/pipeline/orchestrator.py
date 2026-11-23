"""Orquestrador: máquina de estados da história.

`advance(story_id)` é reativo e idempotente: lê o estado no Postgres, descobre o que falta na
etapa atual e enfileira só o que ainda não tem job ativo. Rodar duas vezes não duplica trabalho.
Ele é chamado a cada evento do stream e numa varredura periódica (rede de segurança).
"""

import logging
import uuid

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from studio import costs, events
from studio.config import settings
from studio.db import session
from studio.db.models import Artifact, Job, Story
from studio.pipeline import canon, repo

log = logging.getLogger("studio.orchestrator")

STAGES = ["concept", "script", "art", "storyboard", "production", "editing", "rendering", "done"]
CHECKPOINTS = {"script", "art", "rendering"}     # param e esperam `studio approve`
ACTIVE = ("queued", "running")
PAUSE_PER_LINE = 1.1   # medido: respiros, trocas de shot e shots sem fala (~1,0–1,2 s por fala)

# prefixo da chave do job → actor Dramatiq (ver studio/tasks.py)
ACTORS = {"agent": "agent_task", "review": "agent_task", "sound": "agent_task", "image": "image_task", "audio": "audio_task",
          "edit": "render_task", "render": "render_task"}


def missing_work(s: Session, story: Story) -> list[str]:
    """Chaves dos jobs que faltam para concluir a etapa atual (vazio = etapa concluída)."""
    sid, stage = story.id, story.stage
    has = lambda kind: repo.current_artifact(s, sid, kind) is not None  # noqa: E731
    assets = repo.current_assets(s, sid)

    if stage == "concept":
        return [] if has("concept") else ["agent:concept"]
    if stage == "script":
        # Vozes já na etapa do roteiro: a duração REAL do áudio é conhecida antes da aprovação.
        if not has("script"):
            return ["agent:script"]
        if not has("casting"):
            return ["agent:casting"]
        script = repo.load(s, sid, "script")
        return [f"audio:line:{ln.id}" for ln in script.all_lines() if f"line:{ln.id}" not in assets]
    if stage == "storyboard":
        return [] if has("storyboard") else ["agent:storyboard"]
    if stage == "editing":
        return [] if has("timeline") else ["edit:timeline"]
    if stage == "rendering":
        return [] if "video" in assets else ["render:video"]

    style = repo.load(s, sid, "style_bible")
    if stage == "art":
        if style is None:
            return ["agent:art"]
        return [f"image:ref:{c.name}" for c in style.characters if f"ref:{c.name}" not in assets]

    if stage == "production":
        todo = [f"image:ref:{c.name}" for c in style.characters if f"ref:{c.name}" not in assets]
        board = repo.load(s, sid, "storyboard")
        review = story.options.get("images") != "placeholder" and story.options.get("review", True)
        for shot in board.shots:
            owner = f"shot:{shot.number}"
            refs_ready = all(f"ref:{n}" in assets for n in shot.characters)
            if owner not in assets and refs_ready:
                todo.append(f"image:{owner}")
            elif not refs_ready:
                todo.append(f"wait:{owner}")     # espera a referência ficar pronta
            elif review and "review" not in assets[owner].meta:
                todo.append(f"review:{owner}")   # o Revisor ainda não olhou esta versão
        if not has("sound_fetch"):
            todo.append("sound:fetch")
        elif not has("sound_design"):
            todo.append("sound:design")
        script = repo.load(s, sid, "script")
        if not has("casting"):
            todo.append("agent:casting")
        else:
            todo += [f"audio:line:{ln.id}" for ln in script.all_lines() if f"line:{ln.id}" not in assets]
        return todo
    return []


def speech_duration(s: Session, story_id) -> tuple[float, int] | None:
    """Soma das falas gravadas e o número de falas (None se ainda falta alguma)."""
    script = repo.load(s, story_id, "script")
    assets = repo.current_assets(s, story_id)
    if script is None or any(f"line:{ln.id}" not in assets for ln in script.all_lines()):
        return None
    lines = script.all_lines()
    return sum(assets[f"line:{ln.id}"].meta["duration_s"] for ln in lines), len(lines)


def estimated_video_s(speech: float, n_lines: int) -> float:
    return speech + PAUSE_PER_LINE * n_lines     # respiros entre falas e trocas de shot


def duration_exceeded(s: Session, story: Story, published: list) -> bool:
    """Se o áudio real passou muito do alvo, pede ao Roteirista um corte (até N vezes)."""
    measured = speech_duration(s, story.id)
    if measured is None:
        return False
    current = repo.current_artifact(s, story.id, "script")
    if current and current.feedback.startswith(EDIT_PREFIX):
        return False     # edição sua: o corte automático desfaria o que você escreveu
    target = story.briefing["target_duration_s"]
    estimate = estimated_video_s(*measured)
    if estimate <= target * (1 + settings.duration_tolerance):
        return False
    auto = s.scalar(select(func.count()).select_from(Artifact).where(
        Artifact.story_id == story.id, Artifact.kind == "script", Artifact.feedback.like("[auto]%")))
    if auto >= settings.max_auto_revisions:
        return False     # desiste e deixa o humano decidir no checkpoint (o status mostra o aviso)
    cut = round((1 - target / estimate) * 100)
    story.pending_feedback = (
        f"[auto] As falas gravadas somam {measured[0]:.0f}s e o vídeo ficaria com ~{estimate:.0f}s, mas o "
        f"alvo é {target}s. Corte cerca de {cut}% do tempo de fala: menos falas e frases mais curtas. "
        "Falas cantadas, sussurradas ou muito dramáticas são lentas (~0,8 palavra/s): use poucas.")
    _invalidate_script(s, story.id)
    published.append(("script.duration.exceeded",
                      {"estimate_s": round(estimate), "target_s": target, "auto_revision": auto + 1}))
    return True


def _invalidate_script(s: Session, story_id) -> None:
    """Roteiro novo → nova escalação e novas vozes."""
    repo.invalidate_artifact(s, story_id, "script")
    repo.invalidate_artifact(s, story_id, "casting")
    for owner in [o for o in repo.current_assets(s, story_id) if o.startswith("line:")]:
        repo.invalidate_asset(s, story_id, owner)


def budget_brl(story: Story) -> float:
    return story.options.get("budget_brl", settings.story_budget_brl)


def over_budget(s: Session, story: Story, published: list) -> bool:
    """Antes de gastar mais: se a história já atingiu o teto, pausa e espera o humano."""
    spent = sum(repo.story_cost(s, story.id).values()) * settings.usd_brl
    if spent < budget_brl(story):
        return False
    story.status = "failed"
    story.status_reason = (f"Orçamento atingido: {costs.reais(spent)} de {costs.reais(budget_brl(story))}. "
                           "Para continuar: studio retry <id> --budget <novo teto em reais>")
    published.append(("story.budget.exceeded", {"spent_brl": round(spent, 2), "budget_brl": budget_brl(story)}))
    return True


def advance(story_id: uuid.UUID) -> list[tuple[str, str]]:
    """Avança a história o quanto der. Retorna os jobs criados (para enfileirar depois do commit)."""
    to_enqueue: list[tuple[str, str]] = []
    published: list[tuple[str, dict]] = []
    with session() as s:
        story = s.scalars(select(Story).where(Story.id == story_id).with_for_update()).first()
        if story is None:      # história apagada: eventos antigos dela são ignorados
            return []
        while story.status == "running":   # FOR UPDATE acima: um advance por vez
            todo = missing_work(s, story)
            if todo and over_budget(s, story, published):
                break
            if not todo:
                if story.stage == "script" and duration_exceeded(s, story, published):
                    continue     # pediu nova versão do roteiro; o próximo loop enfileira o agente
                if story.stage in CHECKPOINTS:
                    story.status = "awaiting_approval"
                    published.append(("story.awaiting_approval", {"stage": story.stage}))
                    break
                story.stage = STAGES[STAGES.index(story.stage) + 1]
                published.append(("story.stage.changed", {"stage": story.stage}))
                if story.stage == "done":
                    story.status = "done"
                continue
            for key in todo:
                if key.startswith("wait:"):
                    continue
                if s.scalar(select(Job.id).where(Job.story_id == story_id, Job.key == key,
                                                 Job.status.in_(ACTIVE))):
                    continue
                error = s.scalar(select(Job.error).where(Job.story_id == story_id, Job.key == key,
                                                         Job.status == "failed"))
                if error is not None:    # já esgotou as tentativas: para e espera `studio retry`
                    story.status, story.status_reason = "failed", f"{key}: {error}"[:2000]
                    published.append(("story.failed", {"stage": story.stage, "job": key}))
                    break
                job = Job(story_id=story_id, key=key, actor=ACTORS[key.split(":")[0]])
                s.add(job)
                s.flush()
                to_enqueue.append((job.actor, str(job.id)))
            break
        stage = story.stage

    for type_, payload in published:
        events.publish(type_, story_id, entity_id=stage, **payload)
    if to_enqueue:
        from studio import tasks   # import tardio: o broker só é configurado quando necessário
        for actor, job_id in to_enqueue:
            getattr(tasks, actor).send(job_id)
    return to_enqueue


def sweep() -> None:
    """Varredura periódica: avança toda história em andamento (cobre eventos perdidos)."""
    with session() as s:
        ids = s.scalars(select(Story.id).where(Story.status == "running")).all()
    for sid in ids:
        try:
            advance(sid)
        except Exception:
            log.exception("falha ao avançar a história %s", sid)


# ------------------------------------------------------------------ comandos humanos

def approve(story_id) -> str:
    with session() as s:
        story = repo.lock_story(s, story_id)
        if story.status != "awaiting_approval":
            raise ValueError(f"A história não está esperando aprovação (etapa {story.stage}, {story.status}).")
        kind = {"script": "script", "art": "style_bible"}.get(story.stage)
        if kind and (art := repo.current_artifact(s, story_id, kind)):
            art.approved_at = _now()
        canon.record(s, story)     # capítulo de série: o aprovado vira referência para os próximos
        stage = story.stage
        story.stage, story.status = STAGES[STAGES.index(stage) + 1], "running"
        if story.stage == "done":
            story.status = "done"
    events.publish("story.approved", story_id, entity_id=stage, stage=stage)
    return stage


def revise(story_id, feedback: str) -> str:
    """Pede uma nova versão do artefato da etapa atual (roteiro ou arte), com o feedback."""
    with session() as s:
        story = repo.lock_story(s, story_id)
        if story.status != "awaiting_approval" or story.stage not in ("script", "art"):
            raise ValueError("Só dá para revisar com feedback quando o roteiro ou a arte esperam aprovação. "
                             "No vídeo final, use `studio redo`.")
        kind = "script" if story.stage == "script" else "style_bible"
        if kind == "script":
            _invalidate_script(s, story_id)
        repo.invalidate_artifact(s, story_id, kind)
        if kind == "style_bible":     # novo visual → novas fichas de referência
            for owner in [o for o in repo.current_assets(s, story_id) if o.startswith("ref:")]:
                repo.invalidate_asset(s, story_id, owner)
        story.pending_feedback, story.status = feedback, "running"
        stage = story.stage
    events.publish("story.revision.requested", story_id, entity_id=stage, feedback=feedback)
    return stage


def redo(story_id, owner: str, instruction: str | None = None) -> None:
    """Refaz um asset (ex.: 'shot:7', 'line:2.1', 'ref:Bia') ou a 'sound' (sonoplastia), e depois a
    edição e o render.

    `instruction` (só shots e falas): num shot, o que mudar na imagem (vai junto do prompt); numa
    fala, como ela deve soar (troca a emoção). Fica guardada na versão anterior e passa para a nova.
    """
    instruction = (instruction or "").strip() or None
    if instruction and not owner.startswith(("shot:", "line:")):
        raise ValueError("Instrução só vale para refazer um shot ou uma fala.")
    with session() as s:
        story = repo.lock_story(s, story_id)
        if story.stage == "art" and owner.startswith("ref:"):     # refazer uma ficha antes de aprovar a arte
            if not repo.invalidate_asset(s, story_id, owner):
                raise ValueError(f"Não existe asset atual '{owner}'.")
            story.status, story.status_reason = "running", ""
            stage_only = True
        elif story.stage not in ("production", "editing", "rendering", "done"):
            raise ValueError("Só dá para refazer fichas na arte, ou assets depois do storyboard.")
        else:
            stage_only = False
    if stage_only:
        events.publish("story.redo.requested", story_id, entity_id=owner)
        return
    with session() as s:
        story = repo.lock_story(s, story_id)
        if owner == "sound":
            repo.invalidate_artifact(s, story_id, "sound_fetch")
            repo.invalidate_artifact(s, story_id, "sound_design")
        elif owner == "timeline":
            pass     # só refaz a edição e o render (ex.: depois de mudar o código da mixagem)
        elif owner.startswith("ref:"):      # personagem novo → refaz os shots em que ele aparece
            board = repo.load(s, story_id, "storyboard")
            for shot in board.shots:
                if owner[4:] in shot.characters:
                    repo.invalidate_asset(s, story_id, f"shot:{shot.number}")
        if instruction and (current := repo.current_asset(s, story_id, owner)):
            key = "next_instruction" if owner.startswith("shot:") else "next_emotion"
            current.meta = {**current.meta, key: instruction}     # JSONB: reatribuir para salvar
        if owner not in ("sound", "timeline") and not repo.invalidate_asset(s, story_id, owner):
            raise ValueError(f"Não existe asset atual '{owner}'.")
        repo.invalidate_artifact(s, story_id, "timeline")
        repo.invalidate_asset(s, story_id, "video")
        story.stage, story.status, story.status_reason = "production", "running", ""
    events.publish("story.redo.requested", story_id, entity_id=owner, instruction=instruction or "")


EDIT_PREFIX = "[edição]"


def edit_line(story_id, line_id: str, text: str | None = None, emotion: str | None = None) -> int:
    """Edita uma fala à mão antes de aprovar o roteiro: vira uma versão nova do roteiro e só aquela
    fala é gravada de novo (sem chamar o Roteirista nem a Escalação). Retorna a versão nova."""
    text, emotion = (text or "").strip() or None, (emotion or "").strip() or None
    with session() as s:
        story = repo.lock_story(s, story_id)
        if story.stage != "script" or story.status != "awaiting_approval":
            raise ValueError("Só dá para editar uma fala quando o roteiro espera a sua aprovação.")
        script = repo.load(s, story_id, "script")
        line = next((ln for ln in script.all_lines() if ln.id == line_id), None)
        if line is None:
            raise ValueError(f"O roteiro não tem a fala {line_id}.")
        changes = {k: v for k, v in (("text", text), ("emotion", emotion)) if v and v != getattr(line, k)}
        if not changes:
            raise ValueError("Nada mudou na fala.")
        for scene in script.scenes:
            scene.lines = [ln.model_copy(update=changes) if ln.id == line_id else ln for ln in scene.lines]
        what = " e ".join({"text": "texto", "emotion": "emoção"}[k] for k in changes)
        art = repo.save_artifact(s, story_id, "script", script, feedback=f"{EDIT_PREFIX} fala {line_id}: {what}")
        s.flush()
        repo.invalidate_asset(s, story_id, f"line:{line_id}")
        story.status, story.status_reason = "running", ""
        version = art.version
    events.publish("story.line.edited", story_id, entity_id=line_id, version=version)
    return version


def retry(story_id, budget_brl: float | None = None) -> None:
    """Depois de uma falha: libera os jobs que falharam para tentar de novo (e, se pedir, sobe o teto)."""
    with session() as s:
        story = repo.lock_story(s, story_id)
        if budget_brl is not None:
            story.options = {**story.options, "budget_brl": budget_brl}
        s.execute(update(Job).where(Job.story_id == story_id, Job.status == "failed")
                  .values(status="abandoned"))
        story.status, story.status_reason = "running", ""
    events.publish("story.retry.requested", story_id)


def _now():
    from datetime import UTC, datetime
    return datetime.now(UTC)
