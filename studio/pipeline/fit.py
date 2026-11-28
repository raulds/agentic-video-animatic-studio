"""Duração exata: a edição estica ou encolhe os respiros para o vídeo fechar no alvo, ao quadro.

As vozes nunca são aceleradas nem cortadas. O tempo sai dos respiros: o fim de cada shot depois da
última fala e os shots sem fala. Esticar acrescenta pausas, proporcionais ao tamanho do shot e com
um teto por shot (o último pode segurar um pouco mais: é o gancho). Encolher tira folga até um piso
em que a fala inteira ainda cabe.

A faixa que o orquestrador aceita antes de pedir um roteiro novo (config: exact_min_ratio e
exact_max_ratio) é bem menor que o que cabe aqui, então na prática sempre fecha.
"""

from dataclasses import dataclass

from studio.schemas.timeline import Timeline, TimelineClip

FPS = 30
MIN_TAIL_S = 0.25          # depois da última fala do shot
MIN_SILENT_S = 1.2         # shot sem fala
MAX_EXTRA_RATIO = 0.35     # um shot cresce no máximo 35% da duração...
MIN_EXTRA_CAP_S = 1.2      # ...ou 1,2 s, o que for maior
LAST_SHOT_EXTRA_S = 2.0    # o último shot pode segurar até 2 s a mais


@dataclass
class FitResult:
    total_s: float
    change_s: float        # + pausas acrescentadas, − folga tirada
    missing_s: float = 0.0  # o que não coube (+ ficou curto, − ficou longo)


def floor_s(clip: TimelineClip, speech_end_s: float | None) -> float:
    """Menor duração possível do clip: a fala inteira mais um respiro curto (ou o mínimo de um shot mudo)."""
    if speech_end_s is None:
        return min(clip.duration_s, MIN_SILENT_S)
    return min(clip.duration_s, speech_end_s + MIN_TAIL_S)


def fit_timeline(clips: list[TimelineClip], speech_ends: list[float | None], target_s: float) -> FitResult:
    """Ajusta `clip.duration_s` (no lugar) para a timeline somar exatamente `target_s`.

    `speech_ends[i]`: onde termina a última fala dentro do clip i (None = shot sem fala).
    """
    frames = [round(c.duration_s * FPS) for c in clips]
    before = frames[:]
    overlaps = sum(round(Timeline.overlap(c) * FPS) for c in clips[1:])
    target = round(target_s * FPS)
    delta = target - (sum(frames) - overlaps)

    if delta > 0:
        caps = [f + round(max(MIN_EXTRA_CAP_S, MAX_EXTRA_RATIO * f / FPS) * FPS) for f in frames]
        caps[-1] += round(LAST_SHOT_EXTRA_S * FPS)
        weights = [float(f) for f in frames]
        weights[-1] *= 2
        added = [0] * len(frames)
        for _ in range(delta):
            open_ = [i for i in range(len(frames)) if frames[i] < caps[i]]
            if not open_:
                break
            i = min(open_, key=lambda j: added[j] / weights[j])     # quem recebeu menos, proporcionalmente
            frames[i] += 1
            added[i] += 1
    elif delta < 0:
        floors = [round(floor_s(c, end) * FPS) for c, end in zip(clips, speech_ends)]
        for _ in range(-delta):
            open_ = [i for i in range(len(frames)) if frames[i] > floors[i]]
            if not open_:
                break
            i = max(open_, key=lambda j: frames[j] - floors[j])     # quem tem mais folga cede primeiro
            frames[i] -= 1

    for clip, f in zip(clips, frames):
        clip.duration_s = f / FPS
    total = (sum(frames) - overlaps) / FPS
    return FitResult(total_s=round(total, 3), change_s=round((sum(frames) - sum(before)) / FPS, 2),
                     missing_s=round(target_s - total, 2))
