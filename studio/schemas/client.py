import tomllib
from pathlib import Path

from pydantic import BaseModel


class ClientProfile(BaseModel):
    """Perfil de marca de um cliente do estúdio. Vai para as instruções de todos os agentes."""

    name: str
    description: str
    audience: str
    tone: str
    values: list[str] = []
    never: list[str] = []          # o que a marca nunca diz/faz
    call_to_action: str = ""
    visual_style: str = ""
    notes: str = ""

    @classmethod
    def load(cls, path: Path) -> "ClientProfile":
        return cls.model_validate(tomllib.loads(path.read_text(encoding="utf-8")))

    def as_prompt(self) -> str:
        parts = [
            f"## Cliente: {self.name}",
            f"O que é: {self.description}",
            f"Público: {self.audience}",
            f"Tom de voz: {self.tone}",
        ]
        if self.values:
            parts.append("Valores: " + "; ".join(self.values))
        if self.never:
            parts.append("NUNCA: " + "; ".join(self.never))
        if self.call_to_action:
            parts.append(f"Chamada para ação (CTA): {self.call_to_action}")
        if self.visual_style:
            parts.append(f"Estilo visual: {self.visual_style}")
        if self.notes:
            parts.append(f"Notas: {self.notes}")
        return "\n".join(parts)
