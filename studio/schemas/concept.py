from pydantic import BaseModel, Field


class CharacterSketch(BaseModel):
    name: str
    role: str
    essence: str = Field(description="Quem é, o que quer e o que torna a pessoa interessante, em uma frase")


class StoryConcept(BaseModel):
    """Saída do Showrunner: a decisão criativa antes de escrever qualquer fala."""

    working_title: str
    premise: str = Field(description="A história em 2 ou 3 frases: situação, conflito, virada, desfecho")
    audience_insight: str = Field(description="A verdade do público que a história toca (a dor ou o desejo real)")
    angle: str = Field(description="O que torna esta versão da ideia surpreendente ou memorável")
    tone: str = Field(description="Tom e referências, ex.: 'comédia de situação leve, ritmo de meme'")
    hook: str = Field(description="O que acontece nos primeiros 3 segundos para prender a atenção")
    beats: list[str] = Field(description="3 a 6 batidas da história, em ordem")
    characters: list[CharacterSketch] = Field(description="1 ou 2 personagens (o Narrador não conta)")
    use_narrator: bool = Field(description="Se a história precisa de um Narrador")
    brand_role: str = Field(description="Como o cliente/produto entra na história, de forma natural")
    setup: str = Field("", description="Só em história sem bíblia: um detalhe plantado no começo "
                       "(objeto, fala, hábito) quase sem chamar atenção")
    payoff: str = Field("", description="Só em história sem bíblia: como esse detalhe volta no desfecho "
                        "com outro peso")

    def as_prompt(self) -> str:
        chars = "\n".join(f"- {c.name} ({c.role}): {c.essence}" for c in self.characters)
        beats = "\n".join(f"{i}. {b}" for i, b in enumerate(self.beats, 1))
        return "\n".join(filter(None, [
            "## Conceito aprovado pelo Showrunner",
            f"Título provisório: {self.working_title}",
            f"Premissa: {self.premise}",
            f"Insight do público: {self.audience_insight}",
            f"Ângulo: {self.angle}",
            f"Tom: {self.tone}",
            f"Gancho: {self.hook}",
            f"Batidas:\n{beats}",
            f"Personagens:\n{chars}",
            f"Narrador: {'sim' if self.use_narrator else 'não'}",
            f"Papel da marca: {self.brand_role}",
            f"Plantação (setup_id 'principal'): {self.setup}" if self.setup else "",
            f"Colheita: {self.payoff}" if self.payoff else "",
        ]))
