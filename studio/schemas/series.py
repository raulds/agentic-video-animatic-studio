from pydantic import BaseModel, Field


class SeriesCharacter(BaseModel):
    name: str
    role: str = Field(description="Papel na série, ex.: protagonista, melhor amiga, rival")
    personality: str
    want: str = Field(description="O que a personagem quer ao longo da série")
    arc: str = Field(description="Como ela muda do capítulo 1 ao último, em uma frase")
    visual_description: str = Field(
        description="Aparência FIXA e detalhada para toda a série: idade aparente, tom de pele, rosto, "
        "cabelo (cor, corte, penteado), roupa com cores exatas, um acessório marcante"
    )
    voice_description: str = Field(description="Como a voz soa: idade, timbre, ritmo, energia")


class ChapterOutline(BaseModel):
    number: int
    title: str
    summary: str = Field(description="O que acontece no capítulo, em 2 ou 3 frases")
    hook: str = Field(description="O que prende a atenção nos primeiros 3 segundos")
    cliffhanger: str = Field(description="Como o capítulo termina deixando vontade de ver o próximo "
                             "(no último: o desfecho)")
    brand_moment: str = Field("", description="Se e como o cliente/produto aparece neste capítulo")


class SeriesBible(BaseModel):
    """A bíblia da série: o que é fixo em todos os capítulos."""

    title: str
    logline: str = Field(description="A série em uma frase")
    premise: str = Field(description="A situação, o conflito central e o que está em jogo")
    tone: str = Field(description="Tom e referências")
    world: str = Field(description="Onde e quando se passa, lugares recorrentes, regras do mundo")
    visual_direction: str = Field(description="Direção visual da série: técnica, paleta, luz")
    characters: list[SeriesCharacter]
    season_arc: str = Field(description="O arco da temporada: começo, virada do meio, desfecho")
    recurring_elements: list[str] = Field([], description="Bordões, objetos ou situações que se repetem")
    chapters: list[ChapterOutline]

    def chapter(self, number: int) -> ChapterOutline:
        return next(c for c in self.chapters if c.number == number)

    def as_prompt(self, chapter: int | None = None) -> str:
        chars = "\n".join(
            f"- {c.name} ({c.role}): {c.personality} Quer: {c.want}. Arco: {c.arc}\n"
            f"  Visual (fixo): {c.visual_description}\n  Voz: {c.voice_description}"
            for c in self.characters)
        outline = "\n".join(f"{c.number}. {c.title}: {c.summary}" for c in self.chapters)
        parts = [
            f"## Bíblia da série: {self.title}",
            f"Logline: {self.logline}",
            f"Premissa: {self.premise}",
            f"Tom: {self.tone}",
            f"Mundo: {self.world}",
            f"Direção visual: {self.visual_direction}",
            f"Personagens:\n{chars}",
            f"Arco da temporada: {self.season_arc}",
            f"Elementos recorrentes: {'; '.join(self.recurring_elements)}" if self.recurring_elements else "",
            f"Capítulos:\n{outline}",
        ]
        if chapter is not None:
            c = self.chapter(chapter)
            parts.append("\n".join([
                f"## ESTE É O CAPÍTULO {c.number} DE {len(self.chapters)}: {c.title}",
                f"Resumo: {c.summary}",
                f"Gancho de abertura: {c.hook}",
                f"Final: {c.cliffhanger}",
                f"Momento da marca: {c.brand_moment or '(nenhum neste capítulo)'}",
                "Conte só este capítulo. Os personagens da série mantêm nome, personalidade, visual e voz "
                "exatamente como na bíblia.",
            ]))
        return "\n\n".join(p for p in parts if p)
