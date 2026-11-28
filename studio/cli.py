"""CLI do estúdio: `uv run studio --help`."""

import logging
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path
from typing import Annotated

import typer
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from studio import costs, events, storage
from studio.config import settings
from studio.db import session
from studio.db.models import AgentRun, Asset, EventLog, Interview, Job, Series, Story
from studio.pipeline import development, orchestrator, repo
from studio.schemas import Briefing, TargetQuestion
from studio.schemas.interview import StorySheet
from studio.schemas.series import EPISODE_MODES

app = typer.Typer(help="Revisio Studio: histórias em vídeo (animatic) feitas por agentes.",
                  no_args_is_help=True, add_completion=False)

STAGE_NAMES = {"concept": "Conceito", "script": "Roteiro ⏸", "art": "Arte ⏸",
               "storyboard": "Storyboard", "production": "Produção", "editing": "Edição",
               "rendering": "Render ⏸", "done": "Pronto"}
HINTS = {
    "script": "Leia (e ouça: studio show {id} audio): studio show {id} script  →  studio approve {id}  ou  studio revise {id} \"feedback\"",
    "art": "Veja as fichas: studio show {id} art  →  studio approve {id}  ou  studio revise {id} \"feedback\"",
    "rendering": "Assista: studio show {id} video  →  studio approve {id}  ou  studio redo {id} shot:7",
}


def _story_id(ref: str) -> uuid.UUID:
    with session() as s:
        try:
            return repo.find_story(s, ref).id
        except LookupError as e:
            raise typer.BadParameter(str(e)) from e


def _upsert_client(slug: str) -> uuid.UUID:
    try:
        return development.upsert_client(slug)
    except development.DevelopmentError as e:
        raise typer.BadParameter(str(e)) from e


# ------------------------------------------------------------------ histórias

@app.command()
def new(
    idea: Annotated[str, typer.Option("--idea", "-i", help="A ideia da história (se faltar, a entrevista pergunta)")] = "",
    client: str = typer.Option(settings.default_client, help="Perfil em clients/<cliente>.toml"),
    duration: int = typer.Option(None, help="Duração alvo em segundos (a entrevista pergunta se faltar)"),
    chapters: int = typer.Option(None, help="Número de capítulos (1 = avulsa; a entrevista pergunta se faltar)"),
    format: str = typer.Option("9:16", help="9:16 ou 16:9"),
    platform: str = typer.Option("instagram", help="instagram | youtube_shorts | youtube"),
    notes: str = typer.Option("", help="Observações para os agentes"),
    images: str = typer.Option("gemini", help="gemini (Nano Banana) ou placeholder (sem custo)"),
    review: bool = typer.Option(True, help="--no-review desliga o Revisor (mais barato, sem checagem)"),
    budget: float = typer.Option(settings.story_budget_brl, help="Teto de gasto em reais (por capítulo)"),
    rapido: bool = typer.Option(False, "--rapido", help="Pula a entrevista e a bíblia: história avulsa direto da ideia"),
    exact: bool = typer.Option(False, "--exact", help="O vídeo fecha exatamente na duração (ao quadro)"),
    mode: str = typer.Option(None, "--mode", help="Formato dos capítulos: caso (fecha o caso) ou pergunta (termina em A/B/C)"),
):
    """Começa uma história nova com uma entrevista. Use --rapido para ir direto da ideia à produção."""
    client_id = _upsert_client(client)
    if rapido:
        if not idea:
            raise typer.BadParameter("No modo --rapido, passe a ideia com --idea")
        briefing = Briefing(idea=idea, platform=platform, format=format, target_duration_s=duration or 40,
                            exact_duration=exact, notes=notes)
        with session() as s:
            story = Story(client_id=client_id, briefing=briefing.model_dump(mode="json"),
                          options={"images": images, "review": review, "budget_brl": budget}, stage="concept",
                          status="running")
            s.add(story)
            s.flush()
            sid = story.id
        events.publish("story.created", sid, idea=idea)
        typer.echo(f"História {str(sid)[:8]} criada. Acompanhe: uv run studio watch {str(sid)[:8]}")
        return

    prefill = StorySheet(duration_s=duration, chapters=chapters,
                         kind=None if chapters is None else ("avulsa" if chapters == 1 else "serie"),
                         notes=notes, episode_mode=_mode(mode))
    if not idea:
        idea = typer.prompt("Qual é a ideia da história?")
    iid = development.start_interview(client_id, idea, {
        "format": format, "platform": platform, "notes": notes, "images": images, "review": review,
        "budget_brl": budget, "exact_duration": exact, "episode_mode": _mode(mode)}, prefill)
    typer.echo(f"Entrevista {str(iid)[:8]}. Comandos: /ficha  /decide  /rascunho  /sair  /ajuda\n")
    _converse(iid, development.first_message(idea))


# ------------------------------------------------------------------ entrevista

INTERVIEW_HELP = """Comandos da entrevista:
  /ficha     mostra o que já foi decidido e o que falta
  /decide    deixa o Estrategista decidir o ponto atual
  /rascunho  encerra agora e escreve a bíblia com o que tem (o que faltar, o Roteirista decide)
  /sair      pausa (continue depois com: studio interview resume <id>)
  /ajuda     mostra esta lista"""


def _agent_says(text: str) -> None:
    typer.echo(typer.style("\nEstrategista: ", bold=True) + text + "\n")


def _converse(iid: uuid.UUID, first: str | None = None) -> None:
    """O laço da conversa no terminal. Termina escrevendo a bíblia, ou pausa com /sair (ou Ctrl+C)."""
    short = str(iid)[:8]
    message = first
    while True:
        if message is None:
            try:
                message = typer.prompt(typer.style("Você", bold=True), prompt_suffix=" › ").strip()
            except (KeyboardInterrupt, EOFError, typer.Abort):
                message = "/sair"
        match message.lower():
            case "/sair":
                typer.echo(f"\nEntrevista pausada. Continue com: uv run studio interview resume {short}")
                return
            case "/ajuda":
                typer.echo(INTERVIEW_HELP)
                message = None
                continue
            case "/ficha":
                with session() as s:
                    typer.echo("\n" + StorySheet.model_validate(s.get(Interview, iid).sheet).to_text() + "\n")
                message = None
                continue
            case "/rascunho":
                break
            case "/decide":
                message = development.DECIDE_TEXT
            case "":
                message = None
                continue
        typer.echo(typer.style("…", dim=True))
        try:
            turn = development.interview_turn(iid, message)
        except KeyboardInterrupt:
            message = "/sair"
            continue
        except Exception as e:     # erro de rede/API: a conversa fica salva até a última rodada
            typer.echo(f"Erro ao falar com o Estrategista: {e}\nTente de novo, ou /sair para pausar.")
            message = None
            continue
        _agent_says(turn.message)
        if turn.ready:
            break
        message = None

    typer.echo("Escrevendo a bíblia (leva ~1 minuto)...")
    try:
        series_id, path = development.finish_interview(iid)
    except development.DevelopmentError as e:
        raise typer.BadParameter(str(e)) from e
    _print_bible(series_id)
    sid = str(series_id)[:8]
    typer.echo(f"\nBíblia salva em {path}\n"
               f"Aprove e comece o capítulo 1: uv run studio bible approve {sid}\n"
               f"Peça ajustes:                 uv run studio bible revise {sid} \"feedback\"\n"
               f"Volte à entrevista:           uv run studio interview resume {short}")


interview_app = typer.Typer(help="Entrevistas: a conversa que abre toda história nova.", no_args_is_help=True)
app.add_typer(interview_app, name="interview")


@interview_app.command("list")
def interview_list():
    """Lista as entrevistas."""
    with session() as s:
        for iv in s.scalars(select(Interview).order_by(Interview.created_at.desc())):
            missing = len(StorySheet.model_validate(iv.sheet).missing())
            state = f"série {str(iv.series_id)[:8]}" if iv.series_id else f"faltam {missing} itens"
            typer.echo(f"{str(iv.id)[:8]}  {iv.status:<5} {state:<16} {iv.idea[:60]}")


@interview_app.command("resume")
def interview_resume(interview: str):
    """Continua uma entrevista pausada (ou reabre uma terminada para mudar a bíblia)."""
    iid = _dev(development.find_interview, interview)
    with session() as s:
        transcript = s.get(Interview, iid).transcript
    for item in transcript[-4:]:
        if item["role"] == "agent":
            _agent_says(item["text"])
        else:
            typer.echo(typer.style("Você", bold=True) + " › " + item["text"])
    typer.echo("\n(Retomando. Comandos: /ficha /decide /rascunho /sair /ajuda)")
    _converse(iid)


@interview_app.command("show")
def interview_show(interview: str):
    """Mostra a ficha e a conversa inteira."""
    iid = _dev(development.find_interview, interview)
    with session() as s:
        iv = s.get(Interview, iid)
        typer.echo(StorySheet.model_validate(iv.sheet).to_text() + "\n")
        for item in iv.transcript:
            who = "Estrategista" if item["role"] == "agent" else "Você"
            typer.echo(f"{who}: {item['text']}\n")
        typer.echo(f"Custo da entrevista: {costs.brl(iv.cost_usd)}")


@app.command("list")
def list_stories():
    """Lista as histórias."""
    with session() as s:
        rows = s.scalars(select(Story).order_by(Story.created_at.desc())).all()
        for st in rows:
            typer.echo(f"{str(st.id)[:8]}  {STAGE_NAMES[st.stage]:<12} {st.status:<18} "
                       f"{st.title or st.briefing['idea'][:50]}")


@app.command()
def status(story: str):
    """Etapa, jobs, versões, tokens e o caminho do vídeo."""
    sid = _story_id(story)
    with session() as s:
        st = s.get(Story, sid)
        typer.echo(f"{st.title or '(sem título)'}  [{str(sid)[:8]}]")
        if st.series_id:
            se = s.get(Series, st.series_id)
            typer.echo(f"Série: {se.title} [{str(se.id)[:8]}] · capítulo {st.chapter}/{se.briefing['chapters']}")
        typer.echo(f"Ideia: {st.briefing['idea']}")
        line = []
        for stage in orchestrator.STAGES:
            name = STAGE_NAMES[stage]
            line.append(f"[{name}]" if stage == st.stage else name)
        typer.echo(" → ".join(line))
        typer.echo(f"Status: {st.status}" + (f" — {st.status_reason}" if st.status_reason else ""))
        if st.status == "awaiting_approval" and st.stage in HINTS:
            typer.echo("  " + HINTS[st.stage].format(id=str(sid)[:8]))

        jobs = s.execute(select(Job.status, func.count()).where(Job.story_id == sid)
                         .group_by(Job.status)).all()
        typer.echo("Jobs: " + ", ".join(f"{n} {k}" for k, n in jobs))
        for job in s.scalars(select(Job).where(Job.story_id == sid, Job.status.in_(("running", "failed")))):
            typer.echo(f"  {job.status:<8} {job.key}" + (f"  ({job.error[:120]})" if job.error else ""))

        arts = s.execute(select(repo.Artifact.kind, func.max(repo.Artifact.version))
                         .where(repo.Artifact.story_id == sid).group_by(repo.Artifact.kind)).all()
        typer.echo("Artefatos: " + ", ".join(f"{k} v{v}" for k, v in arts))
        assets = repo.current_assets(s, sid)
        kinds = {}
        for owner in assets:
            kinds[owner.split(":")[0]] = kinds.get(owner.split(":")[0], 0) + 1
        typer.echo("Assets: " + ", ".join(f"{n} {k}" for k, n in sorted(kinds.items())))
        tokens = s.execute(select(func.sum(AgentRun.input_tokens), func.sum(AgentRun.output_tokens),
                                  func.count()).where(AgentRun.story_id == sid)).one()
        typer.echo(f"Agentes: {tokens[2]} execuções, {tokens[0] or 0} tokens in / {tokens[1] or 0} out")
        if measured := orchestrator.speech_duration(s, sid):
            est = orchestrator.estimated_video_s(*measured)
            target = st.briefing["target_duration_s"]
            low, high = orchestrator.duration_window(st.briefing)
            warn = ("  ⚠ acima do alvo" if est > high else
                    "  ⚠ curto para a duração exata" if low is not None and est < low else "")
            exact = ", exata" if st.briefing.get("exact_duration") else ""
            typer.echo(f"Duração: falas {measured[0]:.0f}s, vídeo ~{est:.0f}s (alvo {target}s{exact}){warn}")
        for owner, a in sorted(assets.items()):
            review = a.meta.get("review") or {}
            if review.get("gave_up"):
                typer.echo(f"  ⚠ {owner}: reprovado {settings.max_shot_reviews}x pelo Revisor — "
                           f"{'; '.join(review['issues'])[:150]}")
        reviews = [a.meta["review"] for a in s.scalars(select(Asset).where(
            Asset.story_id == sid, Asset.owner.like("shot:%"))) if a.meta.get("review")]
        if reviews:
            rejected = sum(not r["approved"] for r in reviews)
            typer.echo(f"Revisor: {len(reviews)} imagens revisadas, {rejected} reprovadas")
        cost = repo.story_cost(s, sid)
        if cost:
            parts = ", ".join(f"{k} {costs.brl(v)}" for k, v in cost.items())
            typer.echo(f"Custo: {costs.brl(sum(cost.values()))} de {costs.reais(orchestrator.budget_brl(st))} "
                       f"(US$ {sum(cost.values()):.2f}) — {parts}")
        if video := assets.get("video"):
            typer.echo(f"Vídeo: {storage.absolute(video.path)}")


@app.command()
def jobs(story: Annotated[str | None, typer.Argument(help="História (id ou começo dele); vazio = todas")] = None):
    """Jobs em andamento e com falha: há quanto tempo a tentativa atual roda, se algum worker está com
    ela agora e o último erro. Serve para entender uma história parada."""
    from datetime import UTC, datetime

    from sqlalchemy import select

    from studio import worker_status
    from studio.db.models import Job, Story
    from studio.pipeline.orchestrator import STALE_GRACE_S, TIME_LIMIT_S

    busy = {arg for w in worker_status.read_all() for t in w.get("current", []) for arg in t.get("args", [])}
    now = datetime.now(UTC)
    with session() as s:
        q = select(Job, Story.title).join(Story, Story.id == Job.story_id).where(
            Job.status.in_(("queued", "running", "failed"))).order_by(Job.created_at)
        if story:
            q = q.where(Job.story_id == _story_id(story))
        rows = s.execute(q).all()
    if not rows:
        typer.echo("Nenhum job na fila, rodando ou com falha.")
        return
    for job, title in rows:
        since = job.started_at or job.created_at
        minutes = (now - since).total_seconds() / 60
        if job.status == "running":
            limit = (TIME_LIMIT_S.get(job.actor, 1800) + STALE_GRACE_S) / 60
            where = "um worker está com ele" if str(job.id) in busy else (
                f"NENHUM worker está com ele (vira nova tentativa depois de {limit:.0f} min)")
        else:
            where = "esperando na fila" if job.status == "queued" else "falhou"
        typer.echo(f"{str(job.story_id)[:8]} {title[:28]:28} {job.key:24} {job.status:8} "
                   f"tentativa {job.attempts} · {minutes:5.1f} min · {where}")
        if job.error:
            typer.echo(f"{'':38}último erro: {job.error[:300]}")


@app.command()
def show(story: str, what: str = typer.Argument(help="concept | script | audio | art | storyboard | casting | sound | video")):
    """Mostra um artefato da história."""
    sid = _story_id(story)
    with session() as s:
        ctx = repo.context(s, sid)
        assets = repo.current_assets(s, sid)
    match what:
        case "concept" if ctx.concept:
            typer.echo(ctx.concept.as_prompt())
        case "script" if ctx.script:
            typer.echo(ctx.script.to_markdown())
        case "art" if ctx.style:
            typer.echo(ctx.style.as_prompt() + f"\n\nPrompt de estilo: {ctx.style.style_prompt}\n")
            for c in ctx.style.characters:
                if ref := assets.get(f"ref:{c.name}"):
                    typer.echo(f"Ficha de {c.name}: {storage.absolute(ref.path)}")
        case "storyboard" if ctx.storyboard:
            for sh in ctx.storyboard.shots:
                img = assets.get(f"shot:{sh.number}")
                setups = f" plantações {sh.setup_ids}" if sh.setup_ids else ""
                typer.echo(f"{sh.number:>2}. [{sh.framing}, {sh.camera.type}, {sh.transition_in}] "
                           f"falas {sh.line_ids}{setups}: {sh.image_prompt[:110]}")
                if img:
                    review = img.meta.get("review") or {}
                    verdict = ("" if not review else " ✓ aprovado" if review["approved"]
                               else f" ⚠ {'; '.join(review['issues'])[:100]}")
                    typer.echo(f"    v{img.version}{verdict}  {storage.absolute(img.path)}")
        case "casting" if ctx.casting:
            for a in ctx.casting.assignments:
                typer.echo(f"{a.speaker}: {a.voice} ({a.reason})")
        case "audio":
            for ln in ctx.script.all_lines() if ctx.script else []:
                if a := assets.get(f"line:{ln.id}"):
                    typer.echo(f"{ln.id} {ln.speaker} ({a.meta['duration_s']:.1f}s): {storage.absolute(a.path)}")
        case "sound":
            from studio import sounds
            raw = repo.load_raw(sid, "sound_design")
            if not raw:
                raise typer.BadParameter("A sonoplastia ainda não foi feita")
            used = sounds.by_ids([c["sound_id"] for c in raw["cues"]] + [raw.get("music_id")])
            track = used.get(raw.get("music_id"))
            typer.echo(f"Trilha: {track.name + ' (' + track.license + ')' if track else 'placeholder'}")
            for c in raw["cues"]:
                snd = used.get(c["sound_id"])
                typer.echo(f"  shot {c['shot_number']:>2} [{c['at']}, vol {c['volume']}] "
                           f"{c['request']} → {snd.name if snd else '?'}")
            if raw.get("notes"):
                typer.echo(f"Notas: {raw['notes']}")
        case "video" if "video" in assets:
            typer.echo(storage.absolute(assets["video"].path))
        case _:
            raise typer.BadParameter(f"'{what}' ainda não existe para esta história")


# ------------------------------------------------------------------ decisões humanas

@app.command()
def approve(story: str):
    """Aprova a etapa que está esperando (roteiro, arte ou vídeo final)."""
    try:
        stage = orchestrator.approve(_story_id(story))
    except ValueError as e:
        raise typer.BadParameter(str(e)) from e
    typer.echo(f"{STAGE_NAMES[stage]} aprovado.")


@app.command()
def revise(story: str, feedback: str):
    """Pede uma nova versão do roteiro ou da arte, com o seu feedback."""
    try:
        stage = orchestrator.revise(_story_id(story), feedback)
    except ValueError as e:
        raise typer.BadParameter(str(e)) from e
    typer.echo(f"Pedido de revisão enviado ({STAGE_NAMES[stage]}).")


@app.command()
def redo(story: str, owner: str = typer.Argument(help="shot:7 | line:2.1 | ref:Bia | sound | timeline"),
         instruction: str = typer.Option(None, "--instruction", "-i",
                                         help="Shot: o que mudar na imagem. Fala: como deve soar")):
    """Refaz uma imagem, fala ou ficha de personagem; depois refaz a edição e o render."""
    try:
        orchestrator.redo(_story_id(story), owner, instruction)
    except ValueError as e:
        raise typer.BadParameter(str(e)) from e
    typer.echo(f"Refazendo {owner}" + (f" ({instruction})." if instruction else "."))


@app.command()
def reopen(story: str, feedback: str,
           duration: int = typer.Option(None, help="Nova duração em segundos"),
           exact: bool = typer.Option(None, "--exact/--not-exact", help="Duração exata (vazio = mantém)")):
    """Volta um capítulo pronto para o roteiro, com o seu pedido (e uma duração nova, se quiser).
    Ficam o conceito e a arte; vozes, imagens, som e vídeo são refeitos."""
    try:
        orchestrator.reopen_script(_story_id(story), feedback, duration, exact)
    except ValueError as e:
        raise typer.BadParameter(str(e)) from e
    typer.echo("Roteiro reaberto. O Roteirista está fazendo a versão nova.")


@app.command()
def retry(story: str, budget: float = typer.Option(None, help="Novo teto de gasto em reais")):
    """Tenta de novo depois de uma falha (ou de atingir o orçamento, com --budget)."""
    orchestrator.retry(_story_id(story), budget)
    typer.echo("Retomando.")


@app.command()
def watch(story: str = typer.Argument(None, help="Id da história (vazio = todas)")):
    """Acompanha os eventos ao vivo (Ctrl+C para sair)."""
    sid = str(_story_id(story)) if story else None
    try:
        for e in events.tail(sid):
            extra = ", ".join(f"{k}={v}" for k, v in e.payload.items() if k not in ("path",))
            typer.echo(f"{e.ts:%H:%M:%S}  {e.story_id[:8]}  {e.type:<32} {e.entity_id:<14} {extra[:100]}")
    except KeyboardInterrupt:
        pass


# ------------------------------------------------------------------ séries e bíblia

def _dev(fn, *args):
    """Chama uma função do desenvolvimento e mostra o erro como erro de parâmetro da CLI."""
    try:
        return fn(*args)
    except development.DevelopmentError as e:
        raise typer.BadParameter(str(e)) from e


def _print_bible(series_id: uuid.UUID) -> None:
    from studio.schemas.series import SeriesBible
    with session() as s:
        series = s.get(Series, series_id)
        bible = SeriesBible.model_validate(series.bible)
        chapters = {st.chapter: st for st in s.scalars(select(Story).where(Story.series_id == series_id))}
        typer.echo("\n" + bible.to_markdown(repo.setup_status(s, series_id)))
        state = "aprovada" if series.approved else "esperando aprovação ⏸"
        typer.echo(f"Série {str(series_id)[:8]} · bíblia v{series.bible_version} ({state}) · "
                   f"custo {costs.brl(development.series_cost_usd(s, series_id))}")
        canon = series.canon or {}
        if canon:
            typer.echo(f"Cânone (herdado pelos próximos capítulos): vozes {canon.get('voices', {})}; "
                       f"visual fixo de {sorted(canon.get('looks', {}))}"
                       + ("; estilo fixo" if "style" in canon else ""))
        for c in bible.chapters:
            st = chapters.get(c.number)
            state = f"história {str(st.id)[:8]} ({STAGE_NAMES[st.stage]}, {st.status})" if st else "não iniciado"
            typer.echo(f"  Capítulo {c.number}: {c.title} — {state}")


bible_app = typer.Typer(help="A bíblia da história: ler, pedir ajustes e aprovar.", no_args_is_help=True)
app.add_typer(bible_app, name="bible")


@bible_app.command("show")
def bible_show(series: str):
    """Mostra a bíblia (pontos principais, arcos, plantações, tropos) e o andamento dos capítulos."""
    _print_bible(_dev(development.find_series, series))


@bible_app.command("revise")
def bible_revise(series: str, feedback: str):
    """Nova versão da bíblia com o seu feedback. Capítulos já produzidos não mudam."""
    sid = _dev(development.find_series, series)
    typer.echo("Reescrevendo a bíblia (leva ~1 minuto)...")
    path = _dev(development.write_bible, sid, feedback)
    _print_bible(sid)
    typer.echo(f"\nBíblia salva em {path}\nAprove: uv run studio bible approve {str(sid)[:8]}")


@bible_app.command("approve")
def bible_approve(series: str, start: bool = typer.Option(True, help="--no-start aprova sem começar o capítulo 1")):
    """Aprova a bíblia e começa o capítulo 1 (se ainda não começou)."""
    sid = _dev(development.find_series, series)
    story_id = _dev(development.approve_bible, sid, start)
    typer.echo("Bíblia aprovada.")
    if story_id:
        typer.echo(f"Capítulo 1 começou: história {str(story_id)[:8]}. Acompanhe: uv run studio watch {str(story_id)[:8]}")
    else:
        typer.echo(f"Próximo capítulo: uv run studio series chapter {str(sid)[:8]} <número>")


series_app = typer.Typer(help="Séries: uma bíblia e vários capítulos.", no_args_is_help=True)
app.add_typer(series_app, name="series")


@series_app.command("new")
def series_new(
    idea: Annotated[str, typer.Option("--idea", "-i", help="A ideia da série")],
    chapters: int = typer.Option(5, help="Número de capítulos"),
    duration: int = typer.Option(45, help="Duração alvo de cada capítulo, em segundos"),
    client: str = typer.Option(settings.default_client),
    format: str = typer.Option("9:16"),
    platform: str = typer.Option("instagram"),
    notes: str = typer.Option(""),
    images: str = typer.Option("gemini", help="gemini ou placeholder"),
    budget: float = typer.Option(settings.story_budget_brl, help="Teto de gasto por capítulo, em reais"),
    exact: bool = typer.Option(False, "--exact", help="Cada capítulo fecha exatamente na duração (ao quadro)"),
    mode: str = typer.Option(None, "--mode", help="Formato dos capítulos: caso (fecha o caso) ou pergunta (termina em A/B/C)"),
):
    """Modo rápido: escreve a bíblia direto da ideia, sem entrevista (o normal é `studio new`)."""
    client_id = _upsert_client(client)
    sid = development.create_series(client_id, idea, chapters, duration, format, platform, notes, images, budget,
                                    exact_duration=exact, episode_mode=_mode(mode) or "caso")
    typer.echo("Escrevendo a bíblia da série (leva ~1 minuto)...")
    path = _dev(development.write_bible, sid)
    _print_bible(sid)
    typer.echo(f"\nBíblia salva em {path}\n"
               f"Revise:  uv run studio bible revise {str(sid)[:8]} \"feedback\"   |   "
               f"Aprove e comece: uv run studio bible approve {str(sid)[:8]}")


@series_app.command("show")
def series_show(series: str):
    """Mostra a bíblia e o andamento dos capítulos (o mesmo que `studio bible show`)."""
    bible_show(series)


@series_app.command("revise")
def series_revise(series: str, feedback: str):
    """Reescreve a bíblia com o seu feedback (o mesmo que `studio bible revise`)."""
    bible_revise(series, feedback)


@series_app.command("list")
def series_list():
    """Lista as séries."""
    with session() as s:
        for se in s.scalars(select(Series).order_by(Series.created_at.desc())):
            n = s.scalar(select(func.count()).select_from(Story).where(Story.series_id == se.id))
            state = "aprovada" if se.approved else "bíblia ⏸"
            typer.echo(f"{str(se.id)[:8]}  {se.title or '(sem bíblia)'}  ·  {n}/{se.briefing['chapters']} "
                       f"capítulos  ·  {state}")


@series_app.command("chapter")
def series_chapter(series: str, number: int,
                   force: bool = typer.Option(False, "--force", help="Começa mesmo sem a arte do capítulo anterior aprovada"),
                   question: str = typer.Option("", "--question", "-q",
                                                help="Questão-alvo: enunciado e alternativas (ou @arquivo.txt)"),
                   answer: str = typer.Option("", "--answer", "-a", help="Gabarito da questão-alvo (ex.: C)"),
                   explanation: str = typer.Option("", "--explanation", "-e",
                                                   help="Comentário da questão (ou @arquivo.txt)")):
    """Começa a produção de um capítulo (precisa da bíblia aprovada e da arte do anterior aprovada).
    Com --question e --answer, a questão-alvo vira o caso do capítulo (e, no modo pergunta, a decisão do final)."""
    sid = _dev(development.find_series, series)
    target = None
    if question or answer:
        if not (question and answer):
            raise typer.BadParameter("Passe a questão-alvo com --question e o gabarito com --answer")
        target = TargetQuestion(text=_text_or_file(question), answer=answer,
                                explanation=_text_or_file(explanation))
    story_id = _dev(development.start_chapter, sid, number, force, target)
    typer.echo(f"Capítulo {number} começou: história {str(story_id)[:8]}. "
               f"Acompanhe: uv run studio watch {str(story_id)[:8]}")


@series_app.command("format")
def series_format(series: str, mode: str = typer.Argument(help="caso (fecha o caso no capítulo) ou pergunta "
                                                                 "(termina numa decisão A/B/C)")):
    """Muda o formato dos capítulos. Se a série já tem bíblia, o Roteirista da Série escreve uma versão nova
    nesse formato (os capítulos já produzidos não mudam) e você aprova."""
    sid = _dev(development.find_series, series)
    rewrite = _dev(development.set_episode_mode, sid, _mode(mode))
    typer.echo(f"Formato: {EPISODE_MODES[mode]}.")
    if rewrite:
        typer.echo(f"O Roteirista da Série está adaptando a bíblia (precisa do worker rodando). Depois: "
                   f"uv run studio bible show {series}  e  uv run studio bible approve {series}")


def _mode(mode: str | None) -> str | None:
    if mode not in (None, *EPISODE_MODES):
        raise typer.BadParameter(f"Formato desconhecido: {mode} (use caso ou pergunta)")
    return mode


def _text_or_file(value: str) -> str:
    """`@caminho` lê o texto de um arquivo (para enunciados longos)."""
    if value.startswith("@"):
        return Path(value[1:]).expanduser().read_text(encoding="utf-8").strip()
    return value


@series_app.command("duration")
def series_duration(series: str, seconds: int = typer.Argument(help="Duração de cada capítulo, em segundos"),
                    exact: bool = typer.Option(True, "--exact/--not-exact", help="Fecha exatamente na duração"),
                    chapters: bool = typer.Option(False, "--chapters", help="Muda também os capítulos já criados")):
    """Muda a duração dos capítulos (ex.: 179 para fechar em 2:59)."""
    sid = _dev(development.find_series, series)
    reopen = development.set_series_duration(sid, seconds, exact, chapters)
    typer.echo(f"Capítulos com {seconds}s" + (" (exata)." if exact else "."))
    if reopen:
        typer.echo("Já têm roteiro e só mudam reabrindo: " + ", ".join(f"cap. {n}" for n in reopen) +
                   ". Use: uv run studio reopen <capítulo> \"pedido\"")


# ------------------------------------------------------------------ biblioteca de sons

sounds_app = typer.Typer(help="Biblioteca de sons (efeitos e trilhas).", no_args_is_help=True)
app.add_typer(sounds_app, name="sounds")


@sounds_app.command("list")
def sounds_list(kind: str = typer.Option(None, help="sfx ou music"), query: str = typer.Option("", "--query", "-q")):
    """Lista a biblioteca."""
    from studio import sounds
    items = sounds.catalog(kind, query)
    for snd in items:
        typer.echo(f"{snd.id:>4}  {snd.kind:<5} {snd.duration_s:>6.1f}s  {snd.license:<8} {snd.name[:50]:<50} "
                   f"{', '.join(snd.tags[:5])}")
    typer.echo(f"{len(items)} sons")


@sounds_app.command("add")
def sounds_add(
    file: Annotated[str, typer.Argument(help="Arquivo de áudio (mp3, wav, ...)")],
    kind: str = typer.Option(..., help="sfx ou music"),
    name: str = typer.Option(None, help="Nome (padrão: nome do arquivo)"),
    description: str = typer.Option("", help="O que é o som / clima da trilha"),
    tags: str = typer.Option("", help="Tags separadas por vírgula"),
    license: str = typer.Option("", help="Ex.: CC0, Pixabay, CC BY"),
    author: str = typer.Option(""),
    url: str = typer.Option(""),
):
    """Importa um som que você baixou (ex.: uma trilha da Pixabay Music)."""
    from pathlib import Path

    from studio import sounds
    path = Path(file)
    snd = sounds.import_file(path, kind, name or path.stem, description,
                             [t.strip() for t in tags.split(",") if t.strip()], license, author, url)
    typer.echo(f"Importado #{snd.id}: {snd.name} ({snd.duration_s:.1f}s)")


@sounds_app.command("fetch")
def sounds_fetch(query: str, kind: str = typer.Option("sfx", help="sfx ou music"), limit: int = 3):
    """Busca no Freesound (só CC0) e importa (precisa de FREESOUND_API_KEY)."""
    from studio import sounds
    try:
        for snd in sounds.freesound_fetch(query, kind, limit):
            typer.echo(f"#{snd.id} {snd.name} ({snd.duration_s:.1f}s, {snd.license}, por {snd.author})")
    except sounds.SoundLibraryError as e:
        raise typer.BadParameter(str(e)) from e


# ------------------------------------------------------------------ processos

def _log_event(e: events.Event) -> None:
    with session() as s:
        s.execute(insert(EventLog).values(
            id=e.id, type=e.type, story_id=uuid.UUID(e.story_id) if e.story_id else None,
            entity_id=e.entity_id, payload=e.payload, ts=e.ts).on_conflict_do_nothing())


def _orchestrate(e: events.Event) -> None:
    if e.story_id:
        orchestrator.advance(uuid.UUID(e.story_id))


@app.command("orchestrator")
def run_orchestrator():
    """Roda o orquestrador (consumer group 'orchestrator') e o logger de eventos ('event-logger')."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s", datefmt="%H:%M:%S")
    log = logging.getLogger("studio.orchestrator")
    last_sweep = [0.0]

    def periodic_sweep():
        events.heartbeat("orchestrator")
        if time.monotonic() - last_sweep[0] > 30:
            last_sweep[0] = time.monotonic()
            orchestrator.sweep()

    def handle(e: events.Event):
        events.heartbeat("orchestrator")
        log.info("%-32s %s %s", e.type, e.story_id[:8], e.entity_id)
        _orchestrate(e)

    threading.Thread(target=events.consume, args=("event-logger", _log_event), daemon=True).start()
    events.heartbeat("orchestrator")
    orchestrator.sweep()
    log.info("Orquestrador ouvindo %s", settings.events_stream)
    events.consume("orchestrator", handle, on_idle=periodic_sweep)


@app.command()
def worker(threads: int = typer.Option(4, help="Threads por processo")):
    """Roda os workers Dramatiq (todas as filas), com o supervisor: se o worker cair ou você pedir
    Reiniciar na página Workers, ele sobe de novo."""
    from studio.supervisor import Supervisor, stop_on_sigterm
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s", datefmt="%H:%M:%S")
    stop_on_sigterm()
    sup = Supervisor(threads)
    sup.run_in_background()
    sys.exit(sup.wait())


def _web_cmd(host: str, port: int, reload: bool) -> list[str]:
    cmd = [sys.executable, "-m", "uvicorn", "studio.api.app:create_app", "--factory",
           "--host", host, "--port", str(port)]
    return cmd + (["--reload", "--reload-dir", str(settings.clients_dir.parent / "studio")] if reload else [])


@app.command()
def openapi():
    """Imprime o OpenAPI da API (o frontend gera os tipos a partir dele: cd web && npm run gen:api)."""
    import json

    from studio.api.app import create_app
    typer.echo(json.dumps(create_app().openapi(), ensure_ascii=False, indent=1))


@app.command()
def web(host: str = typer.Option(settings.web_host, help="Endereço (padrão: só esta máquina)"),
        port: int = typer.Option(settings.web_port),
        reload: bool = typer.Option(False, help="Recarrega a API quando o código muda")):
    """Interface web e API (http://localhost:8000). Não roda os workers: use `studio up --web`."""
    typer.echo(f"Revisio Studio em http://{host}:{port}  (API em /docs)")
    sys.exit(subprocess.call(_web_cmd(host, port, reload)))


@app.command()
def up(threads: int = typer.Option(4, help="Threads do worker"),
       with_web: bool = typer.Option(False, "--web", help="Sobe também a interface web e a API"),
       host: str = typer.Option(settings.web_host, help="Endereço da interface (com --web)"),
       port: int = typer.Option(settings.web_port, help="Porta da interface (com --web)"),
       reload: bool = typer.Option(False, help="Recarrega a API quando o código muda (com --web)")):
    """Worker + orquestrador num terminal só (e, com --web, a interface em http://localhost:8000).

    O worker roda sob o supervisor: se cair, ou se você pedir Reiniciar na página Workers, ele sobe de novo."""
    from studio.supervisor import Supervisor, stop_on_sigterm
    stop_on_sigterm()
    sup = Supervisor(threads)
    sup.run_in_background()
    procs = []
    if with_web:
        typer.echo(f"Interface em http://{host}:{port}")
        procs.append(subprocess.Popen(_web_cmd(host, port, reload)))
    try:
        run_orchestrator()
    except KeyboardInterrupt:
        pass
    finally:
        sup.stop()
        for proc in procs:
            proc.terminate()
        for proc in procs:
            try:
                proc.wait(timeout=30)
            except subprocess.TimeoutExpired:
                proc.kill()


if __name__ == "__main__":
    app()
