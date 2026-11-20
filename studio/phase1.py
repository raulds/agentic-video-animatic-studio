"""Fase 1: roteiro + storyboard → vozes, imagens, timeline e vídeo.

Uso:
    uv run python -m studio.phase1 data/stories/<pasta> [--images gemini|placeholder]

Tudo é idempotente: o que já existe na pasta é reaproveitado. Para refazer uma parte,
apague o arquivo (ex.: shots/shot_07.png ou audio/line_2.1.wav) e rode de novo.

Pasta da história:
    casting.json         voz de cada personagem (edite à vontade e rode de novo)
    audio/line_<id>.wav  uma fala por arquivo
    refs/<personagem>.png  ficha visual de referência
    shots/shot_XX.png    uma imagem por shot
    timeline.json        o contrato com o render
    <titulo>_9x16.mp4    o vídeo
"""

import argparse
import asyncio
import random
import time
from pathlib import Path

from google.genai import errors

from studio.agents.casting import Casting, cast_voices
from studio.agents.deps import StudioDeps
from studio.config import settings
from studio.providers import image as image_provider
from studio.providers import tts
from studio.render.ffmpeg import make_music, make_whoosh, probe_duration, render
from studio.schemas import Briefing, ClientProfile, Script, Storyboard
from studio.schemas.timeline import AudioItem, Subtitle, Timeline, TimelineClip
from studio.utils import slugify

SIZES = {"9:16": (1080, 1920), "16:9": (1920, 1080)}
CONCURRENCY = 3
LEAD_IN, GAP, TAIL = 0.3, 0.25, 0.5   # segundos: antes da 1ª fala, entre falas, depois da última


async def with_retry(fn, *args, attempts: int = 4, timeout_s: float = 90):
    """Roda uma chamada bloqueante numa thread, com timeout e backoff para erros temporários."""
    for attempt in range(attempts):
        try:
            return await asyncio.wait_for(asyncio.to_thread(fn, *args), timeout_s)
        except image_provider.ImageQuotaError:
            raise
        except (errors.ServerError, errors.ClientError, TimeoutError) as e:
            code = getattr(e, "code", "timeout")
            temporary = not isinstance(e, errors.ClientError) or e.code == 429
            if not temporary or attempt == attempts - 1:
                raise
            wait = 2 ** attempt * 3 + random.random()
            print(f"    {code}, tentando de novo em {wait:.0f}s...")
            await asyncio.sleep(wait)


# ---------------------------------------------------------------- vozes

async def ensure_casting(story: Path, deps: StudioDeps) -> Casting:
    path = story / "casting.json"
    if path.exists():
        return Casting.model_validate_json(path.read_text())
    print("Escalando vozes...")
    casting = (await cast_voices(deps)).output
    path.write_text(casting.model_dump_json(indent=2))
    for a in casting.assignments:
        print(f"  {a.speaker}: {a.voice} ({a.reason})")
    return casting


async def produce_audio(story: Path, script: Script, casting: Casting) -> dict[str, Path]:
    out = story / "audio"
    out.mkdir(exist_ok=True)
    sem = asyncio.Semaphore(CONCURRENCY)
    paths = {line.id: out / f"line_{line.id}.wav" for line in script.all_lines()}

    async def one(line):
        path = paths[line.id]
        if path.exists():
            return
        async with sem:
            style = f"{line.emotion}; português do Brasil, sotaque brasileiro natural"
            wav = await with_retry(tts.synthesize, line.text, casting.voice_for(line.speaker), style)
            path.write_bytes(wav)
            print(f"  fala {line.id} ({line.speaker}): {probe_duration(path):.1f}s")

    print(f"Vozes ({settings.tts_model})...")
    await asyncio.gather(*(one(line) for line in script.all_lines()))
    return paths


# ---------------------------------------------------------------- imagens

def character_block(script: Script, names: list[str]) -> str:
    chars = [c for c in script.characters if c.name in names]
    if not chars:
        return ""
    return ("Personagens nesta imagem. Use as imagens de referência anexadas como modelo EXATO de "
            "rosto, cabelo, roupas, cores e acessórios:\n"
            + "\n".join(f"- {c.name}: {c.visual_description}" for c in chars))


async def produce_images(story: Path, script: Script, board: Storyboard, fmt: str, mode: str) -> dict[int, Path]:
    refs_dir, shots_dir = story / "refs", story / "shots"
    refs_dir.mkdir(exist_ok=True)
    shots_dir.mkdir(exist_ok=True)
    sem = asyncio.Semaphore(CONCURRENCY)
    ref_paths = {c.name: refs_dir / f"{slugify(c.name)}.png" for c in script.characters}
    shot_paths = {s.number: shots_dir / f"shot_{s.number:02d}.png" for s in board.shots}

    async def ref(c):
        path = ref_paths[c.name]
        if path.exists() or mode == "placeholder":
            return
        prompt = (f"Ficha de personagem (character sheet) de {c.name}: {c.visual_description} "
                  "Corpo inteiro em três vistas (frente, perfil, costas) e um close do rosto, sobre "
                  f"fundo branco liso. Estilo: {board.style_guide} Sem texto na imagem.")
        async with sem:
            im = await with_retry(image_provider.generate, prompt, [], "16:9")
            im.save(path)
            print(f"  referência: {c.name}")

    async def shot(s):
        path = shot_paths[s.number]
        if path.exists():
            return
        if mode == "placeholder":
            image_provider.placeholder(f"SHOT {s.number}", s.image_prompt, SIZES[fmt], s.number).save(path)
            return
        prompt = "\n\n".join(filter(None, [
            s.image_prompt,
            character_block(script, s.characters),
            f"Enquadramento: {s.framing}, ângulo {s.angle}. Formato {fmt}.",
            f"Estilo (obrigatório, igual em todas as imagens): {board.style_guide}",
            "Não escreva textos, letras, números ou legendas na imagem.",
        ]))
        refs = [ref_paths[n] for n in s.characters if n in ref_paths]
        async with sem:
            im = await with_retry(image_provider.generate, prompt, refs, fmt)
            im.save(path)
            print(f"  shot {s.number}")

    print(f"Imagens ({'placeholder' if mode == 'placeholder' else settings.image_model})...")
    await asyncio.gather(*(ref(c) for c in script.characters))   # referências antes dos shots
    await asyncio.gather(*(shot(s) for s in board.shots))
    return shot_paths


# ---------------------------------------------------------------- timeline

def build_timeline(story: Path, script: Script, board: Storyboard, fmt: str,
                   audio: dict[str, Path], images: dict[int, Path]) -> Timeline:
    """O áudio dita o tempo: cada shot dura o necessário para as suas falas."""
    width, height = SIZES[fmt]
    lines = {line.id: line for line in script.all_lines()}
    durations = {lid: probe_duration(p) for lid, p in audio.items()}

    clips = []
    for i, s in enumerate(board.shots):
        transition = "cut" if i == 0 else s.transition_in
        clip = TimelineClip(shot_number=s.number, image_path=str(images[s.number].resolve()),
                            duration_s=s.min_duration_s, camera=s.camera, transition_in=transition)
        if s.line_ids:
            speech = sum(durations[lid] for lid in s.line_ids) + GAP * (len(s.line_ids) - 1)
            clip.duration_s = max(s.min_duration_s, max(Timeline.overlap(clip), LEAD_IN) + speech + TAIL)
        clip.duration_s = round(clip.duration_s * 30) / 30   # quadros inteiros: offsets exatos no xfade
        clips.append(clip)

    tl = Timeline(width=width, height=height, clips=clips)
    work = story / "render"
    work.mkdir(exist_ok=True)
    whoosh = make_whoosh(work / "whoosh.wav")

    for clip, s, start in zip(tl.clips, board.shots, tl.clip_starts()):
        t = start + max(Timeline.overlap(clip), LEAD_IN)
        for lid in s.line_ids:
            line = lines[lid]
            tl.audio.append(AudioItem(path=str(audio[lid].resolve()), start_s=round(t, 3), kind="voice"))
            tl.subtitles.append(Subtitle(start_s=round(t, 3), end_s=round(t + durations[lid], 3),
                                         speaker=line.speaker, text=line.subtitle))
            t += durations[lid] + GAP
        if clip.transition_in != "cut":
            tl.audio.append(AudioItem(path=str(whoosh.resolve()), start_s=round(max(start - 0.2, 0), 3),
                                      kind="sfx", volume=0.4))

    music = make_music(work / "music.wav", tl.total_duration())
    tl.audio.append(AudioItem(path=str(music.resolve()), start_s=0, kind="music", volume=0.5))
    return tl


# ---------------------------------------------------------------- main

async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("story", type=Path, help="Pasta da história (saída da Fase 0)")
    parser.add_argument("--client", default="revisio")
    parser.add_argument("--images", choices=["gemini", "placeholder"], default="gemini")
    args = parser.parse_args()
    story: Path = args.story

    client = ClientProfile.load(settings.clients_dir / f"{args.client}.toml")
    briefing = Briefing.model_validate_json((story / "briefing.json").read_text())
    script = Script.model_validate_json((story / "script.json").read_text())
    board = Storyboard.model_validate_json((story / "storyboard.json").read_text())
    deps = StudioDeps(client=client, briefing=briefing, script=script)
    started = time.perf_counter()

    casting = await ensure_casting(story, deps)
    audio = await produce_audio(story, script, casting)
    try:
        images = await produce_images(story, script, board, briefing.format, args.images)
    except image_provider.ImageQuotaError as e:
        raise SystemExit(f"\n{e}")

    tl = build_timeline(story, script, board, briefing.format, audio, images)
    (story / "timeline.json").write_text(tl.model_dump_json(indent=2))
    print(f"Timeline: {len(tl.clips)} clips, {tl.total_duration():.1f}s")

    print("Render...")
    output = story / f"{slugify(script.title)}_{briefing.format.replace(':', 'x')}.mp4"
    render(tl, story / "render", output)
    print(f"\nPronto em {time.perf_counter() - started:.0f}s: {output}")


if __name__ == "__main__":
    asyncio.run(main())
