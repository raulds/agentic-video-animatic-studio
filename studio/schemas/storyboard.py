from typing import Literal

from pydantic import BaseModel, Field

CameraType = Literal["static", "zoom_in", "zoom_out", "pan_left", "pan_right", "ken_burns", "shake"]
Transition = Literal["cut", "fade", "dissolve", "fadeblack"]


class CameraMove(BaseModel):
    type: CameraType
    intensity: float = Field(0.2, ge=0, le=1, description="0 = sutil, 1 = muito forte")


class ShotSpec(BaseModel):
    number: int
    scene_number: int
    framing: Literal["wide", "medium", "close_up", "extreme_close_up", "over_shoulder", "pov"]
    angle: Literal["eye_level", "high_angle", "low_angle", "dutch"] = "eye_level"
    characters: list[str] = Field(description="Nomes dos personagens visíveis no shot")
    image_prompt: str = Field(
        description="Descrição completa da imagem para o gerador: composição, ação, expressão, "
        "cenário, luz. Não repita a descrição física dos personagens nem o estilo; o estúdio "
        "adiciona isso automaticamente"
    )
    camera: CameraMove
    transition_in: Transition = "cut"
    line_ids: list[str] = Field(description="IDs das falas que tocam durante este shot, em ordem")
    sfx: list[str] = Field([], description="Efeitos sonoros, ex.: 'porta rangendo'")
    setup_ids: list[str] = Field(
        [], description="IDs das plantações VISUAIS do roteiro que aparecem em quadro neste shot")
    min_duration_s: float = Field(1.5, ge=0.8, le=10,
                                  description="Duração mínima; a real vem do áudio das falas")


class Storyboard(BaseModel):
    style_guide: str = Field(
        "", description="Deixe vazio: o estilo vem da bíblia de estilo do Diretor de Arte"
    )
    music_mood: str = Field(description="Clima da trilha sonora, ex.: 'lo-fi leve que cresce no final'")
    shots: list[ShotSpec]
