"""CLI do estúdio: `uv run studio --help`."""

import logging
import subprocess
import sys
import threading
import time
import uuid
from typing import Annotated

import typer
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from studio import costs, events, storage
from studio.config import settings
from studio.db import session
from studio.db.models import AgentRun, Asset, Client, EventLog, Job, Series, Story
from studio.pipeline import orchestrator, repo
from studio.schemas import Briefing, ClientProfile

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
    path = settings.clients_dir / f"{slug}.toml"
    profile = ClientProfile.load(path).model_dump(mode="json")
    with session() as s:
        stmt = insert(Client).values(id=uuid.uuid4(), slug=slug, profile=profile)
        stmt = stmt.on_conflict_do_update(index_elements=[Client.slug], set_={"profile": profile})
        s.execute(stmt)
        return s.scalar(select(Client.id).where(Client.slug == slug))


# ------------------------------------------------------------------ histórias

@app.command()
def new(
    idea: Annotated[str, typer.Option("--idea", "-i", help="A ideia da história")],
    client: str = typer.Option("revisio", help="Perfil em clients/<cliente>.toml"),
    duration: int = typer.Option(40, help="Duração alvo em segundos"),
    format: str = typer.Option("9:16", help="9:16 ou 16:9"),
    platform: str = typer.Option("instagram", help="instagram | youtube_shorts | youtube"),
    notes: str = typer.Option("", help="Observações para os agentes"),
    images: str = typer.Option("gemini", help="gemini (Nano Banana) ou placeholder (sem custo)"),
    review: bool = typer.Option(True, help="--no-review desliga o Revisor (mais barato, sem checagem)"),
    budget: float = typer.Option(settings.story_budget_brl, help="Teto de gasto em reais"),
):
    """Cria uma história. O orquestrador começa o trabalho sozinho."""
    briefing = Briefing(idea=idea, platform=platform, format=format, target_duration_s=duration, notes=notes)
    client_id = _upsert_client(client)
    with session() as s:
        story = Story(client_id=client_id, briefing=briefing.model_dump(mode="json"),
                      options={"images": images, "review": review, "budget_brl": budget}, stage="concept", status="running")
        s.add(story)
        s.flush()
        sid = story.id
    events.publish("story.created", sid, idea=idea)
    typer.echo(f"História {str(sid)[:8]} criada. Acompanhe: uv run studio watch {str(sid)[:8]}")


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
            warn = "  ⚠ acima do alvo" if est > target * (1 + settings.duration_tolerance) else ""
            typer.echo(f"Duração: falas {measured[0]:.0f}s, vídeo ~{est:.0f}s (alvo {target}s){warn}")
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
                typer.echo(f"{sh.number:>2}. [{sh.framing}, {sh.camera.type}, {sh.transition_in}] "
                           f"falas {sh.line_ids}: {sh.image_prompt[:110]}")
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
def redo(story: str, owner: str = typer.Argument(help="shot:7 | line:2.1 | ref:Bia | sound | timeline")):
    """Refaz uma imagem, fala ou ficha de personagem; depois refaz a edição e o render."""
    try:
        orchestrator.redo(_story_id(story), owner)
    except ValueError as e:
        raise typer.BadParameter(str(e)) from e
    typer.echo(f"Refazendo {owner}.")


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


# ------------------------------------------------------------------ séries

series_app = typer.Typer(help="Séries: uma bíblia e vários capítulos.", no_args_is_help=True)
app.add_typer(series_app, name="series")


def _find_series(ref: str) -> uuid.UUID:
    from sqlalchemy import String, cast
    with session() as s:
        rows = s.scalars(select(Series.id).where(cast(Series.id, String).like(f"{ref}%"))).all()
    if len(rows) != 1:
        raise typer.BadParameter(f"{'Nenhuma' if not rows else 'Mais de uma'} série com id '{ref}'")
    return rows[0]


def _write_bible(series_id: uuid.UUID, feedback: str | None = None) -> None:
    import asyncio
    import json

    from studio.agents import series_writer
    from studio.agents.series_writer import SeriesDeps
    with session() as s:
        series = s.get(Series, series_id)
        client = ClientProfile.model_validate(s.get(Client, series.client_id).profile)
        b = series.briefing
        deps = SeriesDeps(client=client, idea=b["idea"], chapters=b["chapters"],
                          chapter_duration_s=b["duration"], platform=b["platform"], format=b["format"],
                          notes=b.get("notes", ""), feedback=feedback,
                          previous=json.dumps(series.bible, ensure_ascii=False) if feedback else None)
    typer.echo("Escrevendo a bíblia da série (leva ~1 minuto)...")
    result = asyncio.run(series_writer.run(deps))
    usage, model = result.usage, result.response.model_name or ""
    with session() as s:
        series = s.get(Series, series_id)
        series.bible = result.output.model_dump(mode="json")
        series.bible_version += 1
        series.title = result.output.title
        series.cost_usd += costs.tokens(model, usage.input_tokens or 0, usage.output_tokens or 0)


def _print_bible(series_id: uuid.UUID) -> None:
    from studio.schemas.series import SeriesBible
    with session() as s:
        series = s.get(Series, series_id)
        bible = SeriesBible.model_validate(series.bible)
        chapters = {st.chapter: st for st in s.scalars(select(Story).where(Story.series_id == series_id))}
        typer.echo(f"{bible.as_prompt()}\n")
        typer.echo(f"Série {str(series_id)[:8]} · bíblia v{series.bible_version} · custo {costs.brl(series.cost_usd)}")
        canon = series.canon or {}
        if canon:
            typer.echo(f"Cânone (herdado pelos próximos capítulos): vozes {canon.get('voices', {})}; "
                       f"visual fixo de {sorted(canon.get('looks', {}))}"
                       + ("; estilo fixo" if "style" in canon else ""))
        for c in bible.chapters:
            st = chapters.get(c.number)
            state = f"história {str(st.id)[:8]} ({STAGE_NAMES[st.stage]}, {st.status})" if st else "não iniciado"
            typer.echo(f"  Capítulo {c.number}: {c.title} — {state}")


@series_app.command("new")
def series_new(
    idea: Annotated[str, typer.Option("--idea", "-i", help="A ideia da série")],
    chapters: int = typer.Option(5, help="Número de capítulos"),
    duration: int = typer.Option(45, help="Duração alvo de cada capítulo, em segundos"),
    client: str = typer.Option("revisio"),
    format: str = typer.Option("9:16"),
    platform: str = typer.Option("instagram"),
    notes: str = typer.Option(""),
    images: str = typer.Option("gemini", help="gemini ou placeholder"),
    budget: float = typer.Option(settings.story_budget_brl, help="Teto de gasto por capítulo, em reais"),
):
    """Cria uma série e escreve a bíblia (personagens, mundo, arco e resumo dos capítulos)."""
    client_id = _upsert_client(client)
    with session() as s:
        series = Series(client_id=client_id, briefing={"idea": idea, "chapters": chapters, "duration": duration,
                                                       "format": format, "platform": platform, "notes": notes},
                        options={"images": images, "budget_brl": budget})
        s.add(series)
        s.flush()
        sid = series.id
    _write_bible(sid)
    _print_bible(sid)
    typer.echo(f"\nRevise: studio series revise {str(sid)[:8]} \"feedback\"   |   "
               f"Comece: studio series chapter {str(sid)[:8]} 1")


@series_app.command("show")
def series_show(series: str):
    """Mostra a bíblia e o andamento dos capítulos."""
    _print_bible(_find_series(series))


@series_app.command("revise")
def series_revise(series: str, feedback: str):
    """Reescreve a bíblia com o seu feedback (antes de começar os capítulos)."""
    sid = _find_series(series)
    _write_bible(sid, feedback)
    _print_bible(sid)


@series_app.command("list")
def series_list():
    """Lista as séries."""
    with session() as s:
        for se in s.scalars(select(Series).order_by(Series.created_at.desc())):
            n = s.scalar(select(func.count()).select_from(Story).where(Story.series_id == se.id))
            typer.echo(f"{str(se.id)[:8]}  {se.title or '(sem bíblia)'}  ·  {n}/{se.briefing['chapters']} capítulos")


@series_app.command("chapter")
def series_chapter(series: str, number: int):
    """Começa a produção de um capítulo (vira uma história normal, com a bíblia como contexto)."""
    from studio.schemas.series import SeriesBible
    sid = _find_series(series)
    with session() as s:
        se = s.get(Series, sid)
        if not se.bible:
            raise typer.BadParameter("A série ainda não tem bíblia")
        if s.scalar(select(Story.id).where(Story.series_id == sid, Story.chapter == number)):
            raise typer.BadParameter(f"O capítulo {number} já existe")
        bible = SeriesBible.model_validate(se.bible)
        outline = bible.chapter(number)
        b = se.briefing
        briefing = Briefing(idea=f"Capítulo {number} de {len(bible.chapters)} da série \"{bible.title}\": "
                                 f"{outline.title}. {outline.summary}",
                            platform=b["platform"], format=b["format"], target_duration_s=b["duration"],
                            notes=b.get("notes", ""))
        story = Story(client_id=se.client_id, briefing=briefing.model_dump(mode="json"),
                      options={**se.options, "review": True}, stage="concept", status="running",
                      series_id=sid, chapter=number)
        se.approved = True
        s.add(story)
        s.flush()
        story_id = story.id
    events.publish("story.created", story_id, series=str(sid), chapter=number)
    typer.echo(f"Capítulo {number} ({outline.title}) começou: história {str(story_id)[:8]}. "
               f"Acompanhe: uv run studio watch {str(story_id)[:8]}")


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
        if time.monotonic() - last_sweep[0] > 30:
            last_sweep[0] = time.monotonic()
            orchestrator.sweep()

    def handle(e: events.Event):
        log.info("%-32s %s %s", e.type, e.story_id[:8], e.entity_id)
        _orchestrate(e)

    threading.Thread(target=events.consume, args=("event-logger", _log_event), daemon=True).start()
    orchestrator.sweep()
    log.info("Orquestrador ouvindo %s", settings.events_stream)
    events.consume("orchestrator", handle, on_idle=periodic_sweep)


@app.command()
def worker(threads: int = typer.Option(4, help="Threads por processo")):
    """Roda os workers Dramatiq (todas as filas)."""
    sys.exit(subprocess.call([sys.executable, "-m", "dramatiq", "studio.tasks",
                              "--processes", "1", "--threads", str(threads)]))


@app.command()
def up(threads: int = typer.Option(4, help="Threads do worker")):
    """Desenvolvimento: worker + orquestrador num terminal só."""
    proc = subprocess.Popen([sys.executable, "-m", "dramatiq", "studio.tasks",
                             "--processes", "1", "--threads", str(threads)])
    try:
        run_orchestrator()
    except KeyboardInterrupt:
        pass
    finally:
        proc.terminate()
        proc.wait(timeout=30)


if __name__ == "__main__":
    app()
