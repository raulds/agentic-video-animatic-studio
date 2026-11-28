import re
from typing import Literal

from pydantic import BaseModel, Field

NARRATOR = "Narrador"
WORDS_PER_SECOND = 2.0   # medido no gemini-3.8-flash-tts em PT-BR (com as pausas da atuação)
SLOW_WORDS_PER_SECOND = 0.9   # falas cantadas/sussurradas: medido ~0,8 palavra/s
SLOW_HINTS = ("cant", "sussurr", "ópera", "lent")
# Duração exata: o roteiro mira um pouco abaixo do alvo (a edição completa com pausas; cortar custa
# regravar). Fração do alvo aceita pela estimativa do texto.
EXACT_SCRIPT_RANGE = (0.88, 1.03)
VOICE_TAGS = ["<short pause>", "<long pause>", "<sigh>", "<laugh>", "<gasp>", "<breath>",
              "<whispers>", "<cough>", "<throat-clearing>"]
_TAG_RE = re.compile(r"\s*<[^>]+>\s*")


def strip_voice_tags(text: str) -> str:
    """Remove tags de voz (<sigh>, <laugh>...) para legendas e contagem de palavras."""
    return re.sub(r"\s{2,}", " ", _TAG_RE.sub(" ", text)).strip()


Letter = Literal["A", "B", "C"]


class TargetQuestion(BaseModel):
    """A questão de prova que vira o caso do capítulo (o enunciado, as alternativas e o gabarito)."""

    text: str = Field(min_length=10, description="Enunciado e alternativas, como na prova")
    answer: str = Field(min_length=1, description="Gabarito: a letra ou a alternativa certa")
    explanation: str = Field("", description="Comentário da questão: por que é essa e por que não as outras")

    def as_prompt(self) -> str:
        return "\n".join(filter(None, [
            "## Questão-alvo deste capítulo",
            self.text.strip(),
            f"Gabarito: {self.answer.strip()}",
            f"Comentário: {self.explanation.strip()}" if self.explanation.strip() else "",
            "Use os dados clínicos e as alternativas desta questão. A conduta dita na história precisa "
            "bater com o gabarito; não invente conduta que ele não sustente.",
        ]))


class FinalQuestion(BaseModel):
    """Modo pergunta: a decisão em aberto com que o capítulo termina. A resposta abre o capítulo seguinte."""

    decision: str = Field(description="O que a protagonista precisa decidir, em uma frase")
    options: list[str] = Field(description="Exatamente 3 opções curtas, na ordem A, B e C: o gabarito e os "
                               "2 distratores mais tentadores da questão")
    answer: Letter = Field(description="A letra certa (segundo o gabarito)")
    protagonist_choice: Letter = Field(description="A letra que a protagonista escolhe (revelado só no "
                                       "capítulo seguinte). Igual a `answer` quando ela acerta")
    consequence: str = Field(description="O que acontece por causa da escolha dela, mostrado na abertura do "
                             "capítulo seguinte (se errou: a piora reversível e quem corrige)")
    pearl: str = Field(description="O gabarito em uma frase, para a abertura do capítulo seguinte: o sinal "
                       "ou o raciocínio que decide, sem dose")

    def as_prompt(self, title: str) -> str:
        options = " | ".join(f"{letter}) {o}" for letter, o in zip("ABC", self.options))
        right = self.protagonist_choice == self.answer
        return "\n".join([
            f"## {title}",
            f"Decisão: {self.decision}",
            f"Opções: {options}",
            f"Certa: {self.answer} | A protagonista escolheu: {self.protagonist_choice} "
            f"({'acertou' if right else 'errou'})",
            f"Consequência: {self.consequence}",
            f"Gabarito em uma frase: {self.pearl}",
        ])


class Briefing(BaseModel):
    """O pedido que você faz ao estúdio."""

    idea: str = Field(description="A ideia da história, em poucas frases")
    platform: Literal["instagram", "youtube_shorts", "youtube"] = "instagram"
    format: Literal["9:16", "16:9"] = "9:16"
    target_duration_s: int = Field(45, ge=10, le=600)
    exact_duration: bool = Field(False, description="O vídeo fecha exatamente em target_duration_s (ao quadro)")
    notes: str = ""
    question: TargetQuestion | None = Field(None, description="Questão-alvo do capítulo (opcional)")

    def duration_label(self) -> str:
        return f"{self.target_duration_s}s" + (" (exata)" if self.exact_duration else "")


class CharacterSpec(BaseModel):
    name: str
    role: str = Field(description="Papel na história, ex.: protagonista, mentor, alívio cômico")
    personality: str
    visual_description: str = Field(
        description="Aparência fixa e detalhada (rosto, cabelo, roupa, cores, acessórios), "
        "usada para manter o personagem igual em todas as imagens"
    )
    voice_description: str = Field(description="Como a voz soa: idade, timbre, ritmo, energia")


class Line(BaseModel):
    id: str = Field("", description="Deixe vazio; o estúdio preenche")
    speaker: str = Field(description=f"Nome de um personagem ou '{NARRATOR}'")
    text: str = Field(
        description="O que é falado, exatamente como será dito em voz alta. Pode conter tags de "
        f"voz: {', '.join(VOICE_TAGS)}"
    )
    emotion: str = Field(description="Como a fala deve soar, ex.: 'sussurrando, com medo'")

    @property
    def subtitle(self) -> str:
        return strip_voice_tags(self.text)


class Scene(BaseModel):
    number: int
    location: str
    time_of_day: str
    summary: str = Field(description="O que acontece na cena, visualmente")
    lines: list[Line]


class SetupUse(BaseModel):
    """O que o roteiro faz com uma plantação (da bíblia da série ou do conceito)."""

    setup_id: str = Field(description="O id da plantação na bíblia (numa história sem bíblia: 'principal')")
    action: Literal["planta", "reforça", "colhe"]
    scene: int = Field(description="Número da cena em que acontece")
    how: str = Field(description="Como acontece nesta cena, em uma frase")


class Script(BaseModel):
    title: str
    logline: str = Field(description="A história em uma frase")
    hook: str = Field(description="O que prende a atenção nos primeiros 3 segundos")
    characters: list[CharacterSpec]
    scenes: list[Scene]
    call_to_action: str = Field("", description="Fala ou texto final com a CTA, se houver")
    setups: list[SetupUse] = Field(
        [], description="As plantações que este roteiro planta, reforça ou colhe, e em que cena")
    resolves_previous: str = Field("", description="Só no modo pergunta, a partir do capítulo 2: como a "
                                   "abertura mostra a resposta do capítulo anterior (o que ela fez e o que aconteceu)")
    final_question: FinalQuestion | None = Field(
        None, description="Só no modo pergunta: a decisão em aberto com que o capítulo termina "
        "(a última fala é o Narrador perguntando A, B ou C). Vazio no último capítulo da série")

    def assign_line_ids(self) -> None:
        for scene in self.scenes:
            for i, line in enumerate(scene.lines, start=1):
                line.id = f"{scene.number}.{i}"

    def all_lines(self) -> list[Line]:
        return [line for scene in self.scenes for line in scene.lines]

    def estimated_duration_s(self) -> float:
        total = 0.0
        for line in self.all_lines():
            slow = any(h in line.emotion.lower() for h in SLOW_HINTS)
            total += len(line.subtitle.split()) / (SLOW_WORDS_PER_SECOND if slow else WORDS_PER_SECOND)
        return total + 1.1 * len(self.all_lines())   # respiros e trocas de shot (medido)

    def to_markdown(self) -> str:
        out = [f"# {self.title}", "", f"*{self.logline}*", "", f"**Gancho:** {self.hook}", "",
               "## Personagens", ""]
        for c in self.characters:
            out += [f"- **{c.name}** ({c.role}): {c.personality}",
                    f"  - Visual: {c.visual_description}",
                    f"  - Voz: {c.voice_description}"]
        for s in self.scenes:
            out += ["", f"## Cena {s.number}: {s.location} ({s.time_of_day})", "", f"_{s.summary}_", ""]
            for line in s.lines:
                out.append(f"`{line.id}` **{line.speaker}** _({line.emotion})_: {line.text}  ")
        if self.call_to_action:
            out += ["", f"**CTA:** {self.call_to_action}"]
        if self.setups:
            out += ["", "## Plantações", ""]
            out += [f"- {u.action} **[{u.setup_id}]** na cena {u.scene}: {u.how}" for u in self.setups]
        if self.resolves_previous:
            out += ["", f"**Resposta do capítulo anterior:** {self.resolves_previous}"]
        if q := self.final_question:
            out += ["", "## Pergunta do final", "", f"{q.decision}", ""]
            out += [f"- **{letter})** {o}" + (" ✓" if letter == q.answer else "")
                    for letter, o in zip("ABC", q.options)]
            out += ["", f"A protagonista escolhe **{q.protagonist_choice}** "
                    f"({'acerta' if q.protagonist_choice == q.answer else 'erra'}): {q.consequence}",
                    f"Gabarito em uma frase: {q.pearl}"]
        out += ["", f"_Duração estimada: {self.estimated_duration_s():.0f}s_"]
        return "\n".join(out)
