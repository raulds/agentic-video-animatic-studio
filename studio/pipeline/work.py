"""O trabalho de cada job. Cada função recebe (story_id, chave) e grava o resultado no banco.

Chaves:
    agent:<concept|script|art|storyboard|casting>   agentes Pydantic AI
    image:ref:<Personagem>  image:shot:<n>           Nano Banana (ou placeholder)
    audio:line:<id>                                  Gemini TTS
    review:shot:<n>                                  Revisor (QA multimodal)
    sound:fetch  sound:design                        biblioteca de sons (Freesound) e Sonoplasta
    edit:timeline                                    timeline (determinístico: o áudio dita o tempo)
    render:video                                     ffmpeg
"""

import asyncio
import json
import time

from studio import costs, sounds, storage
from studio.agents import art_director, casting, screenwriter, showrunner, storyboarder
from studio.agents import reviewer
from studio.agents.deps import StudioDeps
from studio.agents import sound_designer
from studio.agents.reviewer import ReviewDeps
from studio.agents.sound_designer import SoundDeps
from studio.schemas.sound import SoundDesign, SoundFetch
from studio.config import settings
from studio.db import session
from studio.db.models import AgentRun
from studio.pipeline import canon, repo
from studio.pipeline.fit import fit_timeline
from studio.providers import image as image_provider
from studio.providers import tts
from studio.render.ffmpeg import fit_music, make_music, make_whoosh, probe_duration, render
from studio.schemas import Script, Storyboard, StyleBible
from studio.schemas.timeline import AudioItem, Subtitle, Timeline, TimelineClip

SIZES = {"9:16": (1080, 1920), "16:9": (1920, 1080)}
LEAD_IN, GAP, TAIL = 0.3, 0.25, 0.5   # segundos: antes da 1ª fala, entre falas, depois da última

# agente → (módulo, artefato que produz)
AGENTS = {
    "concept": (showrunner, "concept"),
    "script": (screenwriter, "script"),
    "art": (art_director, "style_bible"),
    "storyboard": (storyboarder, "storyboard"),
    "casting": (casting, "casting"),
}


def execute(story_id, key: str) -> dict:
    kind, _, rest = key.partition(":")
    match kind:
        case "agent":
            return run_agent(story_id, rest)
        case "image":
            owner_kind, _, name = rest.partition(":")
            return make_reference(story_id, name) if owner_kind == "ref" else make_shot(story_id, int(name))
        case "audio":
            return make_line_audio(story_id, rest.partition(":")[2])
        case "sound":
            return fetch_sounds(story_id) if rest == "fetch" else design_sound(story_id)
        case "review":
            return review_shot(story_id, int(rest.partition(":")[2]))
        case "edit":
            return build_timeline(story_id)
        case "render":
            return render_video(story_id)
    raise ValueError(f"Job desconhecido: {key}")


# ------------------------------------------------------------------ agentes

def run_agent(story_id, name: str) -> dict:
    module, kind = AGENTS[name]
    with session() as s:
        ctx = repo.context(s, story_id)
        previous = repo.latest_artifact(s, story_id, kind)
        feedback = ctx.story.pending_feedback if previous and not previous.is_current else ""
        deps = StudioDeps(client=ctx.client, briefing=ctx.briefing, concept=ctx.concept,
                          script=ctx.script, style=ctx.style, series=ctx.series, chapter=ctx.chapter,
                          feedback=feedback or None,
                          previous=json_dump(previous.data) if feedback else None,
                          fixed_voices=(ctx.canon or {}).get("voices") or None,
                          previously=ctx.previously, previous_question=ctx.previous_question)

    # Série: o que um capítulo anterior já fixou é herdado sem chamar o agente
    if ctx.canon and not feedback:
        inherited = {"casting": canon.casting, "style_bible": canon.style}.get(kind)
        if inherited and (output := inherited(ctx.canon, ctx.script)):
            with session() as s:
                art = repo.save_artifact(s, story_id, kind, output, feedback="[herdado da série]")
                version = art.version
            return {"artifact": kind, "version": version, "inherited": True}

    started = time.perf_counter()
    try:
        result = asyncio.run(module.run(deps))
    except Exception as e:
        with session() as s:
            s.add(AgentRun(story_id=story_id, agent=name, error=repr(e)[:2000],
                           duration_ms=int((time.perf_counter() - started) * 1000)))
        raise

    record_run(story_id, name, result, started)
    output = result.output
    if kind == "style_bible" and ctx.canon:
        output = canon.enforce(ctx.canon, output)     # personagens novos: o resto continua do cânone
    with session() as s:
        art = repo.save_artifact(s, story_id, kind, output, feedback=feedback)
        story = repo.lock_story(s, story_id)
        if feedback:
            story.pending_feedback = ""
        if kind == "script":
            story.title = output.title
        version = art.version
    return {"artifact": kind, "version": version}


def record_run(story_id, name: str, result, started: float) -> None:
    usage, model = result.usage, result.response.model_name or ""
    with session() as s:
        s.add(AgentRun(story_id=story_id, agent=name, model=model,
                       input_tokens=usage.input_tokens or 0, output_tokens=usage.output_tokens or 0,
                       requests=usage.requests or 0,
                       cost_usd=costs.tokens(model, usage.input_tokens or 0, usage.output_tokens or 0),
                       duration_ms=int((time.perf_counter() - started) * 1000)))


def json_dump(data: dict) -> str:
    return json.dumps(data, ensure_ascii=False, indent=1)


# ------------------------------------------------------------------ imagens

def character_block(style: StyleBible, script: Script, names: list[str]) -> str:
    looks = []
    for name in names:
        look = style.look(name)
        desc = look.visual_description if look else next(
            (c.visual_description for c in script.characters if c.name == name), "")
        looks.append(f"- {name}: {desc}")
    if not looks:
        return ""
    return ("Personagens nesta imagem. Use as imagens de referência anexadas como modelo EXATO de "
            "rosto, cabelo, roupas, cores e acessórios:\n" + "\n".join(looks))


def _placeholder_mode(story) -> bool:
    return story.options.get("images") == "placeholder" or settings.studio_fake_models


def make_reference(story_id, name: str) -> dict:
    owner = f"ref:{name}"
    with session() as s:
        ctx = repo.context(s, story_id)
        version = repo.next_asset_version(s, story_id, owner)
    if inherited := (ctx.canon or {}).get("refs", {}).get(name):
        with session() as s:     # mesma imagem do capítulo que fixou o personagem: custo zero
            repo.save_asset(s, story_id, "image", owner, version, inherited, {"inherited": True})
        return {"owner": owner, "version": version, "inherited": True}
    look = ctx.style.look(name)
    prompt = (f"Ficha de personagem (character sheet) de {name}: {look.visual_description} "
              "Corpo inteiro em três vistas (frente, perfil, costas) e um close do rosto, sobre fundo "
              "branco liso. Uma única folha. O acessório marcante aparece em TODAS as vistas. "
              "Sem nenhum texto: nada de títulos, nomes, rótulos, legendas, códigos de cor ou molduras."
              f"\n\nEstilo: {ctx.style.style_prompt}")
    if _placeholder_mode(ctx.story):
        im, model, cost = image_provider.placeholder(name.upper(), look.visual_description, (1920, 1080)), "placeholder", 0.0
    else:
        im, model, cost = _generate(prompt, [], "16:9")
    rel = storage.asset_relpath(story_id, owner, version, "png")
    im.save(storage.absolute(rel))
    with session() as s:
        repo.save_asset(s, story_id, "image", owner, version, rel,
                        {"prompt": prompt, "model": model, "size": im.size}, cost)
    return {"owner": owner, "version": version, "path": rel}


def _generate(prompt: str, refs: list, fmt: str):
    model = image_provider.settings.image_model
    gen = image_provider.generate(prompt, refs, fmt)
    return gen.image, model, costs.image(model, gen.input_tokens, gen.output_tokens, gen.thought_tokens)


def shot_prompt(shot, style: StyleBible, script: Script, fmt: str) -> str:
    return "\n\n".join(filter(None, [
        shot.image_prompt,
        character_block(style, script, shot.characters),
        f"Enquadramento: {shot.framing}, ângulo {shot.angle}. Formato {fmt}.",
        f"Estilo (obrigatório, igual em todas as imagens): {style.style_prompt}",
        f"Evite: {'; '.join(style.avoid)}" if style.avoid else "",
        "Uma única imagem, sem painéis, quadrinhos ou colagem. Não escreva textos, letras, números "
        "ou legendas na imagem.",
    ]))


def make_shot(story_id, number: int) -> dict:
    owner = f"shot:{number}"
    with session() as s:
        ctx = repo.context(s, story_id)
        version = repo.next_asset_version(s, story_id, owner)
        refs = {}
        for c in ctx.script.characters:
            if ref := repo.current_asset(s, story_id, f"ref:{c.name}"):
                refs[c.name] = storage.absolute(ref.path)
        # Se o Revisor reprovou a versão anterior, usa a descrição corrigida que ele escreveu.
        attempt = repo.rejected_streak(s, story_id, owner) + 1
        last = repo.latest_asset(s, story_id, owner)
        fixed = (last.meta.get("review") or {}).get("fixed_prompt") if attempt > 1 else None
    # Instrução sua ("o que mudar nesta imagem"): a nova vale; a anterior continua nas versões seguintes.
    instruction = (last.meta.get("next_instruction") or last.meta.get("instruction")) if last else None
    shot = next(sh for sh in ctx.storyboard.shots if sh.number == number)
    if fixed:
        shot = shot.model_copy(update={"image_prompt": fixed})
    if instruction and instruction not in shot.image_prompt:
        shot = shot.model_copy(update={"image_prompt": f"{shot.image_prompt}\n\nMudança pedida (prioridade "
                                                       f"máxima, mantendo o resto): {instruction}"})
    fmt = ctx.briefing.format
    prompt = shot_prompt(shot, ctx.style, ctx.script, fmt)
    if _placeholder_mode(ctx.story):
        im, model, cost = image_provider.placeholder(f"SHOT {number}", shot.image_prompt, SIZES[fmt], number), "placeholder", 0.0
    else:
        im, model, cost = _generate(prompt, [refs[n] for n in shot.characters if n in refs], fmt)
    rel = storage.asset_relpath(story_id, owner, version, "png")
    im.save(storage.absolute(rel))
    with session() as s:
        repo.save_asset(s, story_id, "image", owner, version, rel,
                        {"prompt": prompt, "image_prompt": shot.image_prompt, "model": model,
                         "size": im.size, "attempt": attempt, **({"instruction": instruction} if instruction else {})},
                        cost)
    return {"owner": owner, "version": version, "attempt": attempt}


# ------------------------------------------------------------------ revisão (QA)

def review_shot(story_id, number: int) -> dict:
    """O Revisor olha a imagem. Reprovou → a versão sai de cena e o orquestrador gera outra."""
    owner = f"shot:{number}"
    with session() as s:
        ctx = repo.context(s, story_id)
        asset = repo.current_asset(s, story_id, owner)
        refs = {}
        for c in ctx.script.characters:
            if ref := repo.current_asset(s, story_id, f"ref:{c.name}"):
                refs[c.name] = storage.absolute(ref.path)
        streak = repo.rejected_streak(s, story_id, owner)
    shot = next(sh for sh in ctx.storyboard.shots if sh.number == number)
    shot = shot.model_copy(update={"image_prompt": asset.meta.get("image_prompt", shot.image_prompt)})

    started = time.perf_counter()
    result = asyncio.run(reviewer.run(ReviewDeps(script=ctx.script, style=ctx.style, shot=shot),
                                      storage.absolute(asset.path),
                                      {n: refs[n] for n in shot.characters if n in refs}))
    record_run(story_id, "reviewer", result, started)
    review = result.output.model_dump()
    gave_up = not review["approved"] and streak + 1 >= settings.max_shot_reviews
    review["gave_up"] = gave_up

    with session() as s:
        asset = repo.current_asset(s, story_id, owner)
        asset.meta = {**asset.meta, "review": review}   # JSONB: reatribuir para o SQLAlchemy salvar
        if not review["approved"] and not gave_up:
            asset.is_current = False                     # o orquestrador vai pedir uma nova imagem
    return {"owner": owner, "approved": review["approved"], "gave_up": gave_up,
            "issues": "; ".join(review["issues"])[:300]}


# ------------------------------------------------------------------ vozes

def max_line_seconds(text: str) -> float:
    """Teto de duração de uma fala: 3x o tempo normal de leitura (~2,5 palavras/s) + 5 s de folga
    para pausas e respiros, e nunca menos de 15 s. Passou disso, o TTS desandou."""
    return max(15.0, len(text.split()) / 2.5 * 3 + 5)


def make_line_audio(story_id, line_id: str) -> dict:
    owner = f"line:{line_id}"
    with session() as s:
        ctx = repo.context(s, story_id)
        version = repo.next_asset_version(s, story_id, owner)
        script_version = repo.current_artifact(s, story_id, "script").version
        last = repo.latest_asset(s, story_id, owner)
    line = next(ln for ln in ctx.script.all_lines() if ln.id == line_id)
    voice = ctx.casting.voice_for(line.speaker)
    # "Como deve soar?" troca a emoção; vale enquanto o roteiro for o mesmo.
    meta = last.meta if last else {}
    override = meta.get("next_emotion") or (
        meta.get("emotion") if meta.get("emotion_override") and meta.get("script_version") == script_version else None)
    emotion = override or line.emotion
    style = f"{emotion}; português do Brasil, sotaque brasileiro natural"
    wav = tts.synthesize(line.text, voice, style)
    rel = storage.asset_relpath(story_id, owner, version, "wav")
    path = storage.absolute(rel)
    path.write_bytes(wav)
    duration = probe_duration(path)
    if not settings.studio_fake_models and duration > max_line_seconds(line.subtitle):
        path.unlink(missing_ok=True)
        raise tts.TTSIncomplete(f"a fala {line_id} saiu com {duration:.0f} s, longa demais para o texto "
                                "(o TTS desandou); tentando de novo")
    with session() as s:
        repo.save_asset(s, story_id, "audio", owner, version, rel,
                        {"voice": voice, "style": style, "duration_s": duration, "emotion": emotion,
                         "emotion_override": bool(override), "script_version": script_version,
                         "model": "fake" if settings.studio_fake_models else tts.settings.tts_model},
                        0.0 if settings.studio_fake_models else costs.tts(line.text, duration))
    return {"owner": owner, "version": version, "duration_s": round(duration, 2)}


# ------------------------------------------------------------------ edição e render

def build_timeline(story_id) -> dict:
    """O áudio dita o tempo: cada shot dura o necessário para as suas falas."""
    with session() as s:
        ctx = repo.context(s, story_id)
        assets = repo.current_assets(s, story_id)
    script: Script = ctx.script
    board: Storyboard = ctx.storyboard
    width, height = SIZES[ctx.briefing.format]
    lines = {line.id: line for line in script.all_lines()}
    audio = {lid: storage.absolute(assets[f"line:{lid}"].path) for lid in lines}
    durations = {lid: assets[f"line:{lid}"].meta["duration_s"] for lid in lines}

    clips, speech_ends = [], []
    for i, shot in enumerate(board.shots):
        clip = TimelineClip(shot_number=shot.number,
                            image_path=str(storage.absolute(assets[f"shot:{shot.number}"].path)),
                            duration_s=shot.min_duration_s, camera=shot.camera,
                            transition_in="cut" if i == 0 else shot.transition_in)
        end = None
        if shot.line_ids:
            speech = sum(durations[lid] for lid in shot.line_ids) + GAP * (len(shot.line_ids) - 1)
            end = max(Timeline.overlap(clip), LEAD_IN) + speech
            clip.duration_s = max(shot.min_duration_s, end + TAIL)
        clip.duration_s = round(clip.duration_s * 30) / 30   # quadros inteiros: offsets exatos no xfade
        clips.append(clip)
        speech_ends.append(end)

    tl = Timeline(width=width, height=height, clips=clips)
    if ctx.briefing.exact_duration:     # o vídeo fecha no alvo: só os respiros mudam, as vozes não
        result = fit_timeline(tl.clips, speech_ends, ctx.briefing.target_duration_s)
        tl.fit_s, tl.fit_missing_s = result.change_s, result.missing_s
    work_dir = storage.story_dir(story_id) / "render"
    work_dir.mkdir(exist_ok=True)
    whoosh = make_whoosh(work_dir / "whoosh.wav")
    for clip, shot, start in zip(tl.clips, board.shots, tl.clip_starts()):
        t = start + max(Timeline.overlap(clip), LEAD_IN)
        for lid in shot.line_ids:
            tl.audio.append(AudioItem(path=str(audio[lid]), start_s=round(t, 3), kind="voice"))
            tl.subtitles.append(Subtitle(start_s=round(t, 3), end_s=round(t + durations[lid], 3),
                                         speaker=lines[lid].speaker, text=lines[lid].subtitle))
            t += durations[lid] + GAP
        if clip.transition_in != "cut":
            tl.audio.append(AudioItem(path=str(whoosh), start_s=round(max(start - 0.2, 0), 3),
                                      kind="sfx", volume=0.3))

    # Sonoplastia: efeitos e trilha da biblioteca (ou trilha placeholder se não houver)
    design = repo.load_raw(story_id, "sound_design")
    used = sounds.by_ids([c["sound_id"] for c in design["cues"]] + [design.get("music_id")]) if design else {}
    clip_at = {c.shot_number: (c, st) for c, st in zip(tl.clips, tl.clip_starts())}
    for cue in design["cues"] if design else []:
        sound, (clip, start) = used.get(cue["sound_id"]), clip_at.get(cue["shot_number"], (None, 0))
        if not sound or not clip:
            continue
        begin = start + max(Timeline.overlap(clip), 0.1)
        offset = {"start": 0, "middle": (clip.duration_s - sound.duration_s) / 2,
                  "end": clip.duration_s - sound.duration_s - 0.15}[cue["at"]]
        at = round(max(begin + offset, start, 0), 3)
        shot_end = start + clip.duration_s + 0.3     # pode vazar 0,3 s no shot seguinte
        tl.audio.append(AudioItem(path=str(sounds.absolute(sound)), kind="sfx", volume=cue["volume"],
                                  start_s=at, max_s=round(max(shot_end - at, 0.4), 3)
                                  if sound.duration_s > shot_end - at else None))
    total = tl.total_duration()
    if design and (track := used.get(design.get("music_id"))):
        music = fit_music(sounds.absolute(track), work_dir / "music.wav", total)
        tl.audio.append(AudioItem(path=str(music), start_s=0, kind="music", volume=design["music_volume"]))
    else:
        music = make_music(work_dir / "music.wav", total)
        tl.audio.append(AudioItem(path=str(music), start_s=0, kind="music", volume=0.5))
    tl.credits = [f"\"{snd.name}\" de {snd.author} ({snd.license}) {snd.url}"
                  for snd in used.values() if snd.needs_credit]

    with session() as s:
        art = repo.save_artifact(s, story_id, "timeline", tl)
        version = art.version
    out = {"artifact": "timeline", "version": version, "duration_s": round(tl.total_duration(), 3)}
    if ctx.briefing.exact_duration:
        out |= {"fit_s": tl.fit_s, "missing_s": tl.fit_missing_s}
    return out


def render_video(story_id) -> dict:
    with session() as s:
        ctx = repo.context(s, story_id)
        version = repo.next_asset_version(s, story_id, "video")
    name = f"video:{ctx.script.title}_{ctx.briefing.format.replace(':', 'x')}"
    rel = storage.asset_relpath(story_id, name, version, "mp4")
    output = storage.absolute(rel)
    render(ctx.timeline, storage.story_dir(story_id) / "render", output, log=lambda *a: None)
    if ctx.timeline.credits:     # sons CC BY exigem crédito: copie para a legenda do post
        output.with_suffix(".creditos.txt").write_text("Sons:\n" + "\n".join(ctx.timeline.credits) + "\n")
    duration = probe_duration(output)
    with session() as s:
        repo.save_asset(s, story_id, "video", "video", version, rel,
                        {"duration_s": duration, "format": ctx.briefing.format})
    return {"owner": "video", "version": version, "path": rel, "duration_s": round(duration, 1)}



# ------------------------------------------------------------------ sonoplastia

def _sound_deps(story_id) -> SoundDeps:
    with session() as s:
        ctx = repo.context(s, story_id)
    return SoundDeps(storyboard=ctx.storyboard, script=ctx.script, concept=ctx.concept,
                     library=sounds.catalog(limit=400))


def fetch_sounds(story_id) -> dict:
    """Abastece a biblioteca pelo Freesound (CC0) com os sons que o storyboard pede."""
    if not sounds.freesound_enabled() or settings.studio_fake_models:
        with session() as s:
            repo.save_artifact(s, story_id, "sound_fetch", SoundFetch(skipped=True))
        return {"skipped": True}
    deps = _sound_deps(story_id)
    started = time.perf_counter()
    result = asyncio.run(sound_designer.search_queries(deps))
    record_run(story_id, "sound_queries", result, started)
    queries = list(dict.fromkeys(q.query.lower() for q in result.output.sfx))
    imported, errors = [], []
    for query, kind, limit in [*((q, "sfx", 2) for q in queries), (result.output.music, "music", 3)]:
        try:
            imported += [snd.id for snd in sounds.freesound_fetch(query, kind, limit)]
        except Exception as e:     # um som que falha não pode travar a história
            errors.append(f"{query}: {e}"[:200])
    with session() as s:
        repo.save_artifact(s, story_id, "sound_fetch", SoundFetch(
            queries=queries + [result.output.music], imported=imported, errors=errors))
    return {"queries": len(queries) + 1, "imported": len(imported), "errors": len(errors)}


def design_sound(story_id) -> dict:
    deps = _sound_deps(story_id)
    if not deps.library:
        design = SoundDesign(cues=[], notes="Biblioteca de sons vazia: só a trilha placeholder.")
    else:
        started = time.perf_counter()
        result = asyncio.run(sound_designer.run(deps))
        record_run(story_id, "sound_designer", result, started)
        design = result.output
    with session() as s:
        art = repo.save_artifact(s, story_id, "sound_design", design)
        version = art.version
    return {"artifact": "sound_design", "version": version, "cues": len(design.cues),
            "music": design.music_id}
