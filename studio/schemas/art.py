from pydantic import BaseModel, Field


class CharacterLook(BaseModel):
    name: str
    visual_description: str = Field(
        description="Aparência fixa e precisa: idade aparente, tom de pele, rosto, cabelo (cor, corte, "
        "penteado), roupa com cores exatas, um acessório marcante. Igual em todas as cenas"
    )
    silhouette: str = Field(description="O que torna o personagem reconhecível de longe, em uma frase")


class StyleBible(BaseModel):
    """Saída do Diretor de Arte: o visual único de toda a história."""

    style: str = Field(description="Técnica e traço, ex.: 'ilustração digital 2D com textura de papel'")
    palette: str = Field(description="Paleta principal com nomes de cores")
    lighting: str = Field(description="Luz e atmosfera, e como evoluem ao longo da história")
    style_prompt: str = Field(
        description="Um parágrafo de estilo, em inglês ou português, que será anexado a TODO prompt de "
        "imagem para manter a consistência"
    )
    avoid: list[str] = Field([], description="O que nunca deve aparecer nas imagens")
    characters: list[CharacterLook]

    def look(self, name: str) -> CharacterLook | None:
        return next((c for c in self.characters if c.name == name), None)

    def as_prompt(self) -> str:
        chars = "\n".join(f"- {c.name}: {c.visual_description}" for c in self.characters)
        return "\n".join([
            "## Bíblia de estilo (Diretor de Arte)",
            f"Estilo: {self.style}",
            f"Paleta: {self.palette}",
            f"Luz: {self.lighting}",
            f"Evitar: {'; '.join(self.avoid)}" if self.avoid else "",
            f"Personagens:\n{chars}",
        ])
