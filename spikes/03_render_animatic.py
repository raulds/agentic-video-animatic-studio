"""Teste 3 — Render de animatic com ffmpeg.

Pergunta: consigo o "look" de animatic que eu quero (movimentos de câmera, transições,
voz, trilha com ducking, SFX e legendas) a partir de uma timeline em JSON?

Também testa o princípio "o áudio dita o tempo": a duração de cada shot vem da duração
real da fala.

Não precisa de chave de API:
  - imagens: usa as do teste 1 se existirem; senão, gera placeholders.
  - vozes:   usa as do teste 2 se existirem; senão, gera vozes robóticas com espeak-ng.
  - trilha e SFX: placeholders sintetizados pelo próprio ffmpeg.

Uso:
    uv run spikes/03_render_animatic.py
    uv run spikes/03_render_animatic.py --format 16:9

Saída: data/spikes/03_render/
    timeline.json   a timeline usada (o contrato LLM → render)
    animatic.mp4    o vídeo final
"""

import argparse
import json
import shutil
import subprocess
import time
from pathlib import Path
from typing import Literal

from PIL import Image, ImageDraw, ImageFont
from pydantic import BaseModel, Field

from common import OUT_DIR, out_dir

FPS = 30
FORMATS = {"9:16": (1080, 1920), "16:9": (1920, 1080)}

FALLBACK_LINES = [
    ("Narrador", "Faltavam três dias para a prova. E a Lia ainda não tinha aberto o livro."),
    ("Lia", "Três dias?! Não dá tempo de revisar tudo isso!"),
    ("Bruno", "Calma, Lia. Você não precisa revisar tudo. Precisa revisar do jeito certo."),
    ("Lia", "Do jeito certo? Como assim?"),
    ("Narrador", "E foi aí que tudo mudou."),
]
CAMERA_SEQUENCE = ["zoom_in", "pan_right", "shake", "zoom_out", "ken_burns"]
TRANSITION_SEQUENCE = ["cut", "fade", "dissolve", "fade", "fadeblack"]


# ---------------------------------------------------------------- timeline (prévia dos schemas)

class CameraMove(BaseModel):
    type: Literal["static", "zoom_in", "zoom_out", "pan_left", "pan_right", "ken_burns", "shake"]
    intensity: float = Field(0.2, ge=0, le=1)


class TimelineClip(BaseModel):
    image_path: str
    duration_s: float
    camera: CameraMove
    transition_in: Literal["cut", "fade", "dissolve", "fadeblack"] = "cut"
    transition_s: float = 0.4


class AudioItem(BaseModel):
    path: str
    start_s: float
    kind: Literal["voice", "music", "sfx"]
    volume: float = 1.0


class Subtitle(BaseModel):
    start_s: float
    end_s: float
    speaker: str
    text: str


class Timeline(BaseModel):
    width: int
    height: int
    fps: int = FPS
    clips: list[TimelineClip]
    audio: list[AudioItem]
    subtitles: list[Subtitle]

    def clip_starts(self) -> list[float]:
        """Início de cada clip, descontando a sobreposição das transições."""
        starts, t = [], 0.0
        for i, clip in enumerate(self.clips):
            if i > 0:
                t -= self.overlap(clip)
            starts.append(t)
            t += clip.duration_s
        return starts

    def total_duration(self) -> float:
        return self.clip_starts()[-1] + self.clips[-1].duration_s

    @staticmethod
    def overlap(clip: TimelineClip) -> float:
        return 0.0 if clip.transition_in == "cut" else clip.transition_s


# ---------------------------------------------------------------- utilidades

def run(cmd: list[str], cwd: Path | None = None) -> None:
    result = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"Falhou: {' '.join(cmd)}\n{result.stderr[-3000:]}")


def _available_encoders() -> str:
    return subprocess.run(["ffmpeg", "-hide_banner", "-encoders"], capture_output=True, text=True).stdout


def h264_args(final: bool) -> list[str]:
    """libx264 se existir; senão libopenh264 (ffmpeg do Fedora sem RPM Fusion)."""
    if " libx264 " in _ENCODERS:
        return ["-c:v", "libx264", "-crf", "20" if final else "16",
                "-preset", "medium" if final else "veryfast"]
    return ["-c:v", "libopenh264", "-b:v", "8M" if final else "20M", "-allow_skip_frames", "0"]


_ENCODERS = _available_encoders()


def probe_duration(path: Path) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
        capture_output=True, text=True, check=True,
    )
    return float(out.stdout.strip())


# ---------------------------------------------------------------- insumos (reais ou placeholders)

def find_images(work: Path, n: int, size: tuple[int, int]) -> list[Path]:
    for model_dir in sorted((OUT_DIR / "01_character").glob("*")):
        scenes = sorted(model_dir.glob("scene_*.png"))
        if scenes:
            print(f"Imagens: teste 1 ({model_dir.name})")
            return [scenes[i % len(scenes)] for i in range(n)]

    print("Imagens: placeholders (rode o teste 1 para usar imagens reais)")
    colors = [("#1d3557", "#457b9d"), ("#6a040f", "#e85d04"), ("#2d6a4f", "#95d5b2"),
              ("#3c096c", "#c77dff"), ("#003049", "#fcbf49")]
    w, h = size
    paths = []
    for i in range(n):
        top, bottom = colors[i % len(colors)]
        im = Image.new("RGB", (w, h))
        draw = ImageDraw.Draw(im)
        t, b = Image.new("RGB", (1, 1), top).getpixel((0, 0)), Image.new("RGB", (1, 1), bottom).getpixel((0, 0))
        for y in range(h):
            f = y / h
            draw.line([(0, y), (w, y)], fill=tuple(int(t[c] + (b[c] - t[c]) * f) for c in range(3)))
        for gx in range(0, w, 120):  # grade para o movimento de câmera ficar visível
            draw.line([(gx, 0), (gx, h)], fill=(255, 255, 255, 40), width=2)
        for gy in range(0, h, 120):
            draw.line([(0, gy), (w, gy)], fill=(255, 255, 255, 40), width=2)
        font = ImageFont.load_default(size=min(w, h) // 6)
        draw.text((w / 2, h / 2), f"SHOT {i + 1}", font=font, fill="white", anchor="mm",
                  stroke_width=6, stroke_fill="black")
        path = work / f"placeholder_{i + 1:02d}.png"
        im.save(path)
        paths.append(path)
    return paths


def find_voice_lines(work: Path) -> list[tuple[str, str, Path]]:
    manifest = OUT_DIR / "02_tts" / "lines.json"
    if manifest.exists():
        print("Vozes: teste 2 (Gemini TTS)")
        lines = json.loads(manifest.read_text())
        return [(l["speaker"], l["text"], manifest.parent / l["path"]) for l in lines]

    if not shutil.which("espeak-ng"):
        raise SystemExit("Sem vozes do teste 2 e sem espeak-ng instalado para placeholders.")
    print("Vozes: placeholders espeak-ng (rode o teste 2 para usar o Gemini TTS)")
    pitches = {"Narrador": "30", "Lia": "70", "Bruno": "45"}
    result = []
    for i, (speaker, text) in enumerate(FALLBACK_LINES, start=1):
        path = work / f"voice_{i:02d}.wav"
        run(["espeak-ng", "-v", "pt-br", "-s", "165", "-p", pitches[speaker], "-w", str(path), text])
        result.append((speaker, text, path))
    return result


def make_music(work: Path, duration: float) -> Path:
    """Trilha placeholder: acorde suave com leve pulsação."""
    path = work / "music.wav"
    expr = ("0.12*sin(2*PI*220*t)+0.09*sin(2*PI*277.18*t)+0.09*sin(2*PI*329.63*t)"
            "+0.05*sin(2*PI*110*t)")
    run(["ffmpeg", "-y", "-f", "lavfi", "-i", f"aevalsrc='{expr}':s=48000:d={duration:.2f}",
         "-af", f"tremolo=f=2:d=0.3,afade=t=in:d=1.5,afade=t=out:st={max(duration - 2, 0):.2f}:d=2",
         "-ac", "2", str(path)])
    return path


def make_whoosh(work: Path) -> Path:
    """SFX placeholder: ruído filtrado com fade, soa como um 'whoosh' de transição."""
    path = work / "whoosh.wav"
    run(["ffmpeg", "-y", "-f", "lavfi", "-i", "anoisesrc=d=0.7:c=pink:a=0.6:r=48000",
         "-af", "highpass=f=400,lowpass=f=3000,afade=t=in:d=0.35,afade=t=out:st=0.35:d=0.35",
         "-ac", "2", str(path)])
    return path


# ---------------------------------------------------------------- montagem da timeline

def build_timeline(work: Path, fmt: str) -> Timeline:
    width, height = FORMATS[fmt]
    lines = find_voice_lines(work)
    images = find_images(work, len(lines), (width, height))

    lead_in, tail = 0.35, 0.55
    clips, subtitles, audio = [], [], []
    for i, ((speaker, text, voice_path), image) in enumerate(zip(lines, images)):
        voice_len = probe_duration(voice_path)
        clip = TimelineClip(
            image_path=str(image),
            duration_s=round(max(voice_len + lead_in + tail, 2.0), 3),   # o áudio dita o tempo
            camera=CameraMove(type=CAMERA_SEQUENCE[i % len(CAMERA_SEQUENCE)]),
            transition_in="cut" if i == 0 else TRANSITION_SEQUENCE[i % len(TRANSITION_SEQUENCE)],
        )
        clips.append(clip)

    tl = Timeline(width=width, height=height, clips=clips, audio=[], subtitles=[])
    starts = tl.clip_starts()
    whoosh = make_whoosh(work)
    for i, ((speaker, text, voice_path), start) in enumerate(zip(lines, starts)):
        # a fala começa depois que a transição de entrada terminou
        voice_start = start + max(Timeline.overlap(clips[i]), lead_in)
        voice_len = probe_duration(voice_path)
        audio.append(AudioItem(path=str(voice_path), start_s=round(voice_start, 3), kind="voice"))
        subtitles.append(Subtitle(start_s=round(voice_start, 3), end_s=round(voice_start + voice_len, 3),
                                  speaker=speaker, text=text))
        if i > 0 and clips[i].transition_in != "cut":
            audio.append(AudioItem(path=str(whoosh), start_s=round(max(start - 0.2, 0), 3),
                                   kind="sfx", volume=0.5))

    audio.append(AudioItem(path=str(make_music(work, tl.total_duration())), start_s=0,
                           kind="music", volume=0.6))
    tl.audio, tl.subtitles = audio, subtitles
    return tl


# ---------------------------------------------------------------- render

def camera_filter(move: CameraMove, frames: int, width: int, height: int) -> str:
    p = f"(on/{frames})"
    ease = f"({p}*{p}*(3-2*{p}))"   # smoothstep: começa e termina suave
    k = move.intensity
    cx, cy = "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"
    z, x, y = "1", cx, cy
    match move.type:
        case "zoom_in":
            z = f"1+{k}*{ease}"
        case "zoom_out":
            z = f"1+{k}-{k}*{ease}"
        case "pan_right":
            z, x = f"{1 + k}", f"(iw-iw/zoom)*{ease}"
        case "pan_left":
            z, x = f"{1 + k}", f"(iw-iw/zoom)*(1-{ease})"
        case "ken_burns":
            z = f"1.05+{k}*{ease}"
            x, y = f"(iw-iw/zoom)*(0.2+0.6*{ease})", f"(ih-ih/zoom)*(0.3+0.4*{ease})"
        case "shake":
            amp = 12 + 60 * k
            z = "1.12"
            x = f"{cx}+sin(on*1.9)*{amp:.0f}+sin(on*0.7)*{amp / 2:.0f}"
            y = f"{cy}+cos(on*2.3)*{amp:.0f}"
    # trabalha em 2x a resolução final para o movimento não "tremer"
    return (f"scale={width * 2}:{height * 2}:force_original_aspect_ratio=increase,"
            f"crop={width * 2}:{height * 2},"
            f"zoompan=z='{z}':x='{x}':y='{y}':d={frames}:s={width}x{height}:fps={FPS},"
            f"setsar=1,format=yuv420p")


def ass_time(t: float) -> str:
    h, rem = divmod(t, 3600)
    m, s = divmod(rem, 60)
    return f"{int(h)}:{int(m):02d}:{s:05.2f}"


def write_subtitles(tl: Timeline, path: Path) -> None:
    font_size = int(tl.height * 0.034)
    margin_v = int(tl.height * (0.16 if tl.height > tl.width else 0.07))
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {tl.width}
PlayResY: {tl.height}
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Noto Sans,{font_size},&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,1,0,0,0,100,100,0,0,1,{max(font_size // 10, 3)},2,2,{int(tl.width * 0.08)},{int(tl.width * 0.08)},{margin_v},1
Style: Narrador,Noto Sans,{font_size},&H0000E5FF,&H00FFFFFF,&H00000000,&H80000000,1,1,0,0,100,100,0,0,1,{max(font_size // 10, 3)},2,2,{int(tl.width * 0.08)},{int(tl.width * 0.08)},{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events = []
    for sub in tl.subtitles:
        style = "Narrador" if sub.speaker == "Narrador" else "Default"
        events.append(f"Dialogue: 0,{ass_time(sub.start_s)},{ass_time(sub.end_s)},{style},{sub.speaker},0,0,0,,{sub.text}")
    path.write_text(header + "\n".join(events) + "\n", encoding="utf-8")


def render(tl: Timeline, work: Path, output: Path) -> None:
    # 1) cada clip vira um mp4 curto com o movimento de câmera
    clip_files = []
    for i, clip in enumerate(tl.clips):
        frames = round(clip.duration_s * tl.fps)
        path = work / f"clip_{i:02d}.mp4"
        print(f"  clip {i + 1}/{len(tl.clips)}: {clip.camera.type}, {clip.duration_s:.2f}s, entrada={clip.transition_in}")
        run(["ffmpeg", "-y", "-i", clip.image_path,
             "-vf", camera_filter(clip.camera, frames, tl.width, tl.height),
             "-frames:v", str(frames), *h264_args(final=False), str(path)])
        clip_files.append(path)

    # 2) junta clips com transições + mixa o áudio + queima as legendas
    write_subtitles(tl, work / "subs.ass")
    inputs: list[str] = []
    for path in clip_files:
        inputs += ["-i", str(path)]
    for item in tl.audio:
        inputs += ["-i", item.path]

    graph = []
    starts = tl.clip_starts()
    prev = "[0:v]"
    for i in range(1, len(tl.clips)):
        clip = tl.clips[i]
        transition = "fade" if clip.transition_in == "cut" else clip.transition_in
        duration = max(Timeline.overlap(clip), 1 / tl.fps)
        # num "cut" a transição dura 1 frame e termina exatamente no início do clip
        offset = starts[i] - (duration if clip.transition_in == "cut" else 0)
        graph.append(f"{prev}[{i}:v]xfade=transition={transition}:duration={duration:.3f}:offset={offset:.3f}[v{i}]")
        prev = f"[v{i}]"
    graph.append(f"{prev}ass=subs.ass[vout]")

    n_clips = len(clip_files)
    voices, sfx, music = [], [], []
    for j, item in enumerate(tl.audio):
        idx = n_clips + j
        delay = int(item.start_s * 1000)
        label = f"a{j}"
        graph.append(f"[{idx}:a]aformat=sample_rates=48000:channel_layouts=stereo,"
                     f"volume={item.volume},adelay={delay}:all=1[{label}]")
        {"voice": voices, "sfx": sfx, "music": music}[item.kind].append(f"[{label}]")

    graph.append(f"{''.join(voices)}amix=inputs={len(voices)}:normalize=0,asplit=2[vox][vox_sc]")
    # ducking: a trilha abaixa automaticamente quando alguém fala
    graph.append(f"{music[0]}[vox_sc]sidechaincompress=threshold=0.015:ratio=10:attack=15:release=350[duck]")
    mix = ["[duck]", "[vox]", *sfx]
    graph.append(f"{''.join(mix)}amix=inputs={len(mix)}:normalize=0,"
                 f"atrim=0:{tl.total_duration():.3f},alimiter=limit=0.95[aout]")

    run(["ffmpeg", "-y", *inputs, "-filter_complex", ";".join(graph),
         "-map", "[vout]", "-map", "[aout]",
         *h264_args(final=True), "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
         "-t", f"{tl.total_duration():.3f}", str(output)], cwd=work)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--format", choices=FORMATS, default="9:16")
    args = parser.parse_args()

    out = out_dir("03_render")
    work = out / "work"
    work.mkdir(exist_ok=True)

    tl = build_timeline(work, args.format)
    (out / "timeline.json").write_text(tl.model_dump_json(indent=2))
    print(f"Timeline: {len(tl.clips)} clips, {tl.total_duration():.2f}s, {tl.width}x{tl.height}")

    start = time.perf_counter()
    output = out / f"animatic_{args.format.replace(':', 'x')}.mp4"
    render(tl, work, output)
    print(f"\nPronto em {time.perf_counter() - start:.1f}s: {output}")
    print("Avalie: suavidade da câmera, transições, sincronia voz/imagem, ducking da trilha, legendas.")


if __name__ == "__main__":
    main()
