"""Render determinístico: Timeline → mp4 (ffmpeg).

1. cada clip vira um mp4 curto com o movimento de câmera (zoompan);
2. os clips são unidos com transições (xfade);
3. o áudio é mixado: vozes, SFX e trilha com ducking (sidechaincompress);
4. as legendas (ASS) são queimadas no vídeo.
"""

import math
import subprocess
from functools import cache
from pathlib import Path

from studio.config import settings
from studio.schemas.story import NARRATOR
from studio.schemas.storyboard import CameraMove
from studio.schemas.timeline import Timeline


def run(cmd: list[str], cwd: Path | None = None) -> None:
    """Roda o ffmpeg com prazo: um ffmpeg travado é morto e vira erro (o job tenta de novo), em vez de
    prender a thread do worker para sempre (o limite de tempo do Dramatiq não interrompe um subprocesso)."""
    try:
        result = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=settings.ffmpeg_timeout_s)
    except subprocess.TimeoutExpired as e:
        raise RuntimeError(f"ffmpeg passou de {settings.ffmpeg_timeout_s}s e foi interrompido: {' '.join(cmd)[:300]}") from e
    if result.returncode != 0:
        raise RuntimeError(f"Falhou: {' '.join(cmd)}\n{result.stderr[-3000:]}")


def probe_duration(path: Path) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
        capture_output=True, text=True, check=True,
    )
    return float(out.stdout.strip())


@cache
def _encoders() -> str:
    return subprocess.run(["ffmpeg", "-hide_banner", "-encoders"], capture_output=True, text=True).stdout


def h264_args(final: bool) -> list[str]:
    """libx264 se existir; senão libopenh264 (ffmpeg do Fedora sem RPM Fusion)."""
    if " libx264 " in _encoders():
        return ["-c:v", "libx264", "-crf", "20" if final else "16",
                "-preset", "medium" if final else "veryfast"]
    return ["-c:v", "libopenh264", "-b:v", "8M" if final else "20M", "-allow_skip_frames", "0"]


# ---------------------------------------------------------------- áudio sintético (placeholders)

def make_music(path: Path, duration: float) -> Path:
    """Trilha placeholder: acorde suave com leve pulsação (até termos Lyria ou uma biblioteca)."""
    expr = ("0.12*sin(2*PI*220*t)+0.09*sin(2*PI*277.18*t)+0.09*sin(2*PI*329.63*t)"
            "+0.05*sin(2*PI*110*t)")
    run(["ffmpeg", "-y", "-f", "lavfi", "-i", f"aevalsrc='{expr}':s=48000:d={duration:.2f}",
         "-af", f"tremolo=f=2:d=0.3,afade=t=in:d=1.5,afade=t=out:st={max(duration - 2, 0):.2f}:d=2",
         "-ac", "2", str(path)])
    return path


def fit_music(src: Path, dest: Path, duration: float) -> Path:
    """Trilha da biblioteca no tamanho do vídeo: repete se for curta, corta se for longa, com fades."""
    run(["ffmpeg", "-y", "-stream_loop", "-1", "-i", str(src), "-t", f"{duration:.2f}",
         "-af", f"afade=t=in:d=1,afade=t=out:st={max(duration - 2.5, 0):.2f}:d=2.5",
         "-ar", "48000", "-ac", "2", str(dest)])
    return dest


def make_whoosh(path: Path) -> Path:
    """SFX placeholder de transição: ruído filtrado com fade."""
    run(["ffmpeg", "-y", "-f", "lavfi", "-i", "anoisesrc=d=0.7:c=pink:a=0.6:r=48000",
         "-af", "highpass=f=400,lowpass=f=3000,afade=t=in:d=0.35,afade=t=out:st=0.35:d=0.35",
         "-ac", "2", str(path)])
    return path


# ---------------------------------------------------------------- vídeo

def camera_filter(move: CameraMove, frames: int, width: int, height: int, fps: int) -> str:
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
            f"zoompan=z='{z}':x='{x}':y='{y}':d={frames}:s={width}x{height}:fps={fps},"
            f"setsar=1,format=yuv420p")


# ---------------------------------------------------------------- legendas

def _ass_time(t: float) -> str:
    h, rem = divmod(t, 3600)
    m, s = divmod(rem, 60)
    return f"{int(h)}:{int(m):02d}:{s:05.2f}"


def write_subtitles(tl: Timeline, path: Path) -> None:
    font_size = int(tl.height * 0.034)
    margin_v = int(tl.height * (0.16 if tl.height > tl.width else 0.07))
    margin_h = int(tl.width * 0.08)
    outline = max(font_size // 10, 3)
    style = (f"{font_size},&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,1,{{italic}},0,0,100,100,0,0,1,"
             f"{outline},2,2,{margin_h},{margin_h},{margin_v},1")
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {tl.width}
PlayResY: {tl.height}
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Noto Sans,{style.format(italic=0)}
Style: Narrador,Noto Sans,{style.format(italic=1).replace("&H00FFFFFF", "&H0000E5FF", 1)}

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events = [
        f"Dialogue: 0,{_ass_time(s.start_s)},{_ass_time(s.end_s)},"
        f"{'Narrador' if s.speaker == NARRATOR else 'Default'},{s.speaker},0,0,0,,{s.text}"
        for s in tl.subtitles
    ]
    path.write_text(header + "\n".join(events) + "\n", encoding="utf-8")


# ---------------------------------------------------------------- render

def render(tl: Timeline, work: Path, output: Path, log=print) -> Path:
    work = work.resolve()   # o comando final roda com cwd=work (por causa do filtro ass)
    work.mkdir(parents=True, exist_ok=True)

    clip_files = []
    for i, clip in enumerate(tl.clips):
        frames = round(clip.duration_s * tl.fps)
        path = work / f"clip_{i:02d}.mp4"
        log(f"  clip {i + 1}/{len(tl.clips)}: {clip.camera.type}, {clip.duration_s:.2f}s, entrada={clip.transition_in}")
        run(["ffmpeg", "-y", "-i", clip.image_path,
             "-vf", camera_filter(clip.camera, frames, tl.width, tl.height, tl.fps),
             "-frames:v", str(frames), *h264_args(final=False), str(path)])
        clip_files.append(path)

    write_subtitles(tl, work / "subs.ass")
    inputs: list[str] = []
    for path in clip_files:
        inputs += ["-i", str(path)]
    for item in tl.audio:
        inputs += ["-i", str(Path(item.path).resolve())]

    # concat e xfade exigem a mesma base de tempo e fps em todas as entradas
    graph = [f"[{i}:v]settb=AVTB,setpts=PTS-STARTPTS,fps={tl.fps}[c{i}]" for i in range(len(tl.clips))]
    starts = tl.clip_starts()
    prev = "[c0]"
    for i in range(1, len(tl.clips)):
        clip = tl.clips[i]
        if clip.transition_in == "cut":
            graph.append(f"{prev}[c{i}]concat=n=2:v=1:a=0,settb=AVTB,fps={tl.fps}[v{i}]")
        else:
            # o xfade exige offset + duração <= duração do vídeo acumulado: arredonda para baixo
            offset = math.floor(starts[i] * 1000) / 1000
            graph.append(f"{prev}[c{i}]xfade=transition={clip.transition_in}:"
                         f"duration={clip.transition_s:.3f}:offset={offset:.3f}[v{i}]")
        prev = f"[v{i}]"
    graph.append(f"{prev}ass=subs.ass[vout]")

    n_clips = len(clip_files)
    groups: dict[str, list[str]] = {"voice": [], "sfx": [], "music": []}
    for j, item in enumerate(tl.audio):
        delay = int(item.start_s * 1000)
        trim = (f"atrim=0:{item.max_s:.3f},afade=t=out:st={max(item.max_s - 0.3, 0):.3f}:d=0.3,"
                if item.max_s else "")
        graph.append(f"[{n_clips + j}:a]aformat=sample_rates=48000:channel_layouts=stereo,{trim}"
                     f"volume={item.volume},adelay={delay}:all=1[a{j}]")
        groups[item.kind].append(f"[a{j}]")

    voices, sfx, music = groups["voice"], groups["sfx"], groups["music"]
    graph.append(f"{''.join(voices)}amix=inputs={len(voices)}:normalize=0,asplit=2[vox][vox_sc]")
    mix = ["[vox]", *sfx]
    if music:
        # ducking: a trilha abaixa automaticamente quando alguém fala
        graph.append(f"{music[0]}[vox_sc]sidechaincompress=threshold=0.015:ratio=10:attack=15:release=350[duck]")
        mix.insert(0, "[duck]")
    else:
        graph.append("[vox_sc]anullsink")
    graph.append(f"{''.join(mix)}amix=inputs={len(mix)}:normalize=0,"
                 f"atrim=0:{tl.total_duration():.3f},alimiter=limit=0.95[aout]")

    run(["ffmpeg", "-y", *inputs, "-filter_complex", ";".join(graph),
         "-map", "[vout]", "-map", "[aout]",
         *h264_args(final=True), "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
         "-t", f"{tl.total_duration():.3f}", str(output.resolve())], cwd=work)
    return output
