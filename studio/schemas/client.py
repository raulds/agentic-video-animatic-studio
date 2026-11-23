import json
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

    def draft_fields(self) -> list[str]:
        """Campos ainda marcados como HIPÓTESE (escritos sem informação real sobre o cliente)."""
        out = []
        for field, value in self.model_dump().items():
            text = " ".join(value) if isinstance(value, list) else str(value)
            if "hipótese" in text.lower() or "hipotese" in text.lower():
                out.append(field)
        return out

    def to_toml(self) -> str:
        """O arquivo clients/<slug>.toml (as strings em JSON são strings TOML válidas)."""
        def q(text: str) -> str:
            return json.dumps(text, ensure_ascii=False)

        lines = [f"# Perfil de marca: {self.name}. Editado pela interface do estúdio.",
                 "# Tudo aqui vai para as instruções dos agentes; quanto mais concreto, melhores as histórias.", ""]
        for field, value in self.model_dump().items():
            if isinstance(value, list):
                items = "".join(f"  {q(v)},\n" for v in value)
                lines.append(f"{field} = [\n{items}]" if value else f"{field} = []")
            else:
                lines.append(f"{field} = {q(value)}")
        return "\n".join(lines) + "\n"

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
