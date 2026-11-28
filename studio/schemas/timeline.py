"""Timeline: o contrato entre o mundo dos agentes e o render. O render nunca chama LLM."""

from typing import Literal

from pydantic import BaseModel

from studio.schemas.storyboard import CameraMove, Transition


class TimelineClip(BaseModel):
    shot_number: int
    image_path: str
    duration_s: float
    camera: CameraMove
    transition_in: Transition = "cut"
    transition_s: float = 0.4


class AudioItem(BaseModel):
    path: str
    start_s: float
    kind: Literal["voice", "music", "sfx"]
    volume: float = 1.0
    max_s: float | None = None    # corta o som (com fade) para não invadir o shot seguinte


class Subtitle(BaseModel):
    start_s: float
    end_s: float
    speaker: str
    text: str


class Timeline(BaseModel):
    width: int
    height: int
    fps: int = 30
    clips: list[TimelineClip]
    audio: list[AudioItem] = []
    subtitles: list[Subtitle] = []
    credits: list[str] = []     # sons que exigem crédito (licença CC BY)
    # Duração exata: respiros acrescentados (+) ou tirados (−) para fechar no alvo, e o que não coube
    fit_s: float = 0.0
    fit_missing_s: float = 0.0

    @staticmethod
    def overlap(clip: TimelineClip) -> float:
        """Quanto o clip se sobrepõe ao anterior (só transições; o "cut" não sobrepõe)."""
        return 0.0 if clip.transition_in == "cut" else clip.transition_s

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
