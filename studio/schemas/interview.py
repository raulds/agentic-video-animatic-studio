"""A ficha da história: o template que a entrevista preenche antes de escrever a bíblia."""

from typing import Literal

from pydantic import BaseModel, Field

# campo → como aparece para você e para o agente
LABELS = {
    "kind": "Formato (avulsa ou série)",
    "chapters": "Número de capítulos",
    "duration_s": "Duração de cada vídeo (s)",
    "audience": "Público e a dor ou o desejo real dele",
    "premise": "Premissa: situação, conflito e o que está em jogo",
    "protagonists": "Protagonistas: quem são, o que querem, o que os impede, como mudam",
    "tone": "Tom e referências",
    "world": "Mundo: onde e quando se passa",
    "long_arc": "Esquema do arco longo",
    "short_arc": "Esquema do arco curto",
    "episode_mode": "Formato dos capítulos (caso fechado ou pergunta no final)",
    "engagement": "Interação com o público",
    "setups": "Plantações e colheitas",
    "tropes": "Tropos (seguir ou subverter)",
    "brand_role": "Papel da marca na história",
    "never": "O que não pode acontecer",
    "notes": "Outras observações",
}


class StorySheet(BaseModel):
    """O que a entrevista precisa descobrir. Campos vazios ainda não foram decididos."""

    kind: Literal["avulsa", "serie"] | None = Field(None, description="avulsa = um vídeo só; serie = vários capítulos")
    chapters: int | None = Field(None, ge=1, le=20, description="Capítulos (1 se for avulsa)")
    duration_s: int | None = Field(None, ge=10, le=600, description="Duração de cada vídeo em segundos")
    audience: str = Field("", description="Quem vai assistir e a dor ou o desejo real que a história toca")
    premise: str = Field("", description="A situação, o conflito central e o que está em jogo")
    protagonists: str = Field("", description="Quem são, o que querem, o que os impede e como mudam")
    tone: str = Field("", description="Tom e referências (séries, canais, filmes)")
    world: str = Field("", description="Onde e quando se passa, lugares recorrentes, regras do mundo")
    long_arc: str = Field("", description="Arco longo: começo, virada do meio, crise e desfecho da "
                          "temporada; numa avulsa, como o protagonista muda do início ao fim")
    short_arc: str = Field("", description="Arco curto: a estrutura que todo capítulo segue "
                           "(ex.: caso da semana: problema → tentativa errada → virada → resolução)")
    episode_mode: Literal["caso", "pergunta"] | None = Field(
        None, description="Formato dos capítulos de uma série: caso = cada capítulo abre e fecha o seu caso; "
        "pergunta = o capítulo termina numa decisão em aberto (A/B/C) que o seguinte responde")
    engagement: str = Field("", description="Interação com o público: o que faz o espectador comentar, enviar "
                            "e salvar (ex.: pergunta no final com A/B/C, enquete, desafio recorrente) e qual "
                            "momento de cada capítulo é feito para isso")
    setups: str = Field("", description="Ideias de plantações e colheitas (o que é plantado e onde volta)")
    tropes: str = Field("", description="Tropos que a história usa e se segue ou subverte cada um")
    brand_role: str = Field("", description="Como a marca aparece (ou se não aparece)")
    never: str = Field("", description="O que não pode acontecer na história")
    notes: str = Field("", description="Qualquer outra decisão do usuário")

    def required(self) -> list[str]:
        """Campos obrigatórios para este formato (série também precisa de capítulos e arco longo)."""
        required = ["kind", "duration_s", "audience", "premise", "protagonists", "tone", "short_arc"]
        if self.kind == "serie":
            required[1:1] = ["chapters"]
            required += ["long_arc", "engagement"]
        return required

    def missing(self) -> list[str]:
        """Campos obrigatórios ainda vazios (o código decide, não o modelo)."""
        return [f for f in self.required() if getattr(self, f) in (None, "")]

    def merge(self, update: "StorySheet") -> "StorySheet":
        """Junta a ficha nova com a atual: o que veio vazio não apaga o que já estava preenchido."""
        data = self.model_dump()
        for field, value in update.model_dump().items():
            if value not in (None, ""):
                data[field] = value
        if data["kind"] == "avulsa":
            data["chapters"] = 1
        return StorySheet.model_validate(data)

    def as_prompt(self) -> str:
        rows = [f"- {LABELS[f]}: {v}" for f, v in self.model_dump().items() if v not in (None, "")]
        missing = [LABELS[f] for f in self.missing()]
        return "\n".join(["## Ficha da história (decisões do usuário)", *(rows or ["(vazia)"]),
                          f"Obrigatórios que ainda faltam: {'; '.join(missing) if missing else 'nenhum'}"])

    def to_text(self) -> str:
        out = []
        for f, label in LABELS.items():
            v = getattr(self, f)
            out.append(f"{label}: {v if v not in (None, '') else '—'}")
        if missing := self.missing():
            out.append("Faltam: " + "; ".join(LABELS[f] for f in missing))
        return "\n".join(out)


class InterviewTurn(BaseModel):
    """Saída do Estrategista a cada rodada. A mensagem vem primeiro: é ela que aparece na tela
    enquanto o modelo escreve (a ficha chega logo depois)."""

    message: str = Field(description="O que você diz ao usuário: um comentário curto sobre a resposta "
                         "e a próxima pergunta (com opções quando ajudar), ou o resumo final")
    options: list[str] = Field([], description="De 2 a 4 respostas curtas (até ~8 palavras cada) que o usuário "
                               "pode clicar para responder à pergunta atual. Vazio se a pergunta é aberta ou "
                               "na mensagem final")
    sheet: StorySheet = Field(description="A ficha atualizada com o que o usuário decidiu até agora. "
                              "Pode deixar vazio o que não mudou")
    ready: bool = Field(description="True só quando a ficha está completa E o usuário confirmou que "
                        "pode escrever a bíblia")