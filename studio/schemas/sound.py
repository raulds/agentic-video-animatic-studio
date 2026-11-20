from typing import Literal

from pydantic import BaseModel, Field


class SoundCue(BaseModel):
    shot_number: int
    request: str = Field(description="O SFX pedido no storyboard (ou um que você acrescentou)")
    sound_id: int = Field(description="id do som escolhido na biblioteca")
    at: Literal["start", "middle", "end"] = Field("start", description="Quando toca dentro do shot")
    volume: float = Field(0.6, ge=0.1, le=1.0)


class SoundDesign(BaseModel):
    """Saída do Sonoplasta: os efeitos de cada shot e a trilha."""

    cues: list[SoundCue] = Field(description="Só sons que existem na biblioteca e combinam de verdade")
    music_id: int | None = Field(None, description="id da trilha escolhida, ou null se nenhuma combina")
    music_volume: float = Field(0.45, ge=0.15, le=0.8)
    notes: str = Field("", description="Pedidos que ficaram sem som e por quê, em uma frase")


class SoundQuery(BaseModel):
    request: str
    query: str = Field(description="Busca curta em INGLÊS para um banco de sons, 1 a 3 palavras")


class SoundQueries(BaseModel):
    sfx: list[SoundQuery]
    music: str = Field(description="Busca curta em INGLÊS para a trilha, ex.: 'lofi chill loop'")


class SoundFetch(BaseModel):
    """Registro do que foi buscado no Freesound para a história."""

    skipped: bool = False
    queries: list[str] = []
    imported: list[int] = []
    errors: list[str] = []
