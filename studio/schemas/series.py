"""A bíblia da série: pontos principais, esquema do arco longo, esquema do arco curto, plantações e tropos.

Uma história avulsa é uma série de 1 capítulo: a mesma bíblia, só com o arco curto.

A bíblia é só narrativa. Visual e voz dos personagens são decididos e aprovados no primeiro capítulo
em que cada um aparece (Diretor de Arte e Escalação) e ficam fixos no cânone da série. Os campos
`visual_description`, `voice_description` e `visual_direction` existem só para ler bíblias antigas:
não aparecem no schema que o agente vê (SkipJsonSchema).
"""

from typing import Literal

from pydantic import BaseModel, Field
from pydantic.json_schema import SkipJsonSchema

SetupAction = Literal["planta", "reforça", "colhe"]
# caso: o caso abre e fecha dentro do capítulo. pergunta: o capítulo termina numa decisão em aberto
# (A, B ou C) e o seguinte abre com a resposta; o caso fica dividido em dois capítulos.
EpisodeMode = Literal["caso", "pergunta"]
EPISODE_MODES = {"caso": "caso fechado em cada capítulo", "pergunta": "pergunta no final (A, B ou C)"}


def _sentence(text: str) -> str:
    """Termina a frase com ponto (os campos vêm do modelo com ou sem pontuação)."""
    text = text.strip()
    return text if not text or text[-1] in ".!?" else text + "."


class SeriesCharacter(BaseModel):
    name: str
    role: str = Field(description="Papel na série, ex.: protagonista, melhor amiga, rival, mentor")
    personality: str
    want: str = Field(description="O que a personagem quer ao longo da série")
    obstacle: str = Field("", description="O que a impede de conseguir (de fora ou de dentro dela)")
    arc: str = Field(description="Como ela muda do começo ao fim, em uma frase")
    visual_description: SkipJsonSchema[str] = ""     # bíblias antigas
    voice_description: SkipJsonSchema[str] = ""      # bíblias antigas


class Setup(BaseModel):
    """Plantação e colheita: um detalhe plantado cedo que volta depois com outro peso."""

    id: str = Field(description="Identificador curto, sem espaços, ex.: 'caneta-da-sorte'")
    what: str = Field(description="O detalhe plantado: um objeto, uma fala, um hábito ou uma informação")
    how: Literal["visual", "fala"] = Field(
        description="visual = aparece na imagem (um objeto, um gesto); fala = alguém diz")
    plant_chapter: int = Field(description="Capítulo em que é plantado")
    plant: str = Field(description="Como aparece na plantação, de um jeito natural, quase despercebido")
    reinforce_chapters: list[int] = Field(
        [], description="Capítulos entre a plantação e a colheita em que ele é lembrado de leve")
    payoff_chapter: int = Field(description="Capítulo em que é colhido")
    payoff: str = Field(description="Como é colhido: o que ele resolve, revela ou vira do avesso. "
                        "Precisa funcionar também para quem não viu a plantação")


class Trope(BaseModel):
    name: str = Field(description="O tropo, ex.: 'mentor ranzinza', 'plano perfeito que dá errado'")
    treatment: Literal["seguido", "subvertido"]
    how: str = Field(description="Como ele aparece na série (e, se subvertido, qual é a virada)")


class ChapterOutline(BaseModel):
    number: int
    title: str
    summary: str = Field(description="O que acontece no capítulo, em 2 ou 3 frases")
    episode_case: str = Field(
        "", description="Arco curto: o problema ou caso do capítulo. No modo caso, abre e fecha DENTRO dele; "
        "no modo pergunta, abre aqui e termina na decisão em aberto")
    topic: str = Field("", description="Modo pergunta: o tema da questão do capítulo, ex.: 'anafilaxia'")
    protagonist_right: bool | None = Field(
        None, description="Modo pergunta: se a protagonista acerta a decisão do final (revelado no começo do "
        "capítulo seguinte). Ela erra em cerca de 1 a cada 3. Vazio no último capítulo")
    season_progress: str = Field(
        "", description="Arco longo: o que avança, muda ou é revelado na história maior neste capítulo")
    hook: str = Field(description="O que prende a atenção nos primeiros 3 segundos")
    cliffhanger: str = Field(description="Como o capítulo termina deixando vontade de ver o próximo "
                             "(no último: o desfecho)")
    brand_moment: str = Field("", description="Se e como o cliente/produto aparece neste capítulo")


class SeriesBible(BaseModel):
    """A bíblia da série: o que é fixo em todos os capítulos."""

    title: str
    episode_mode: EpisodeMode = Field("caso", description="Formato dos capítulos (o estúdio define; mantenha)")
    logline: str = Field(description="A série em uma frase")
    premise: str = Field(description="A situação, o conflito central e o que está em jogo")
    tone: str = Field(description="Tom e referências")
    world: str = Field(description="Onde e quando se passa, lugares recorrentes, regras do mundo "
                       "(2 ou 3 frases)")
    characters: list[SeriesCharacter]
    season_arc: str = Field(description="Esquema do arco longo: começo (situação e desejo), virada do "
                            "meio, crise e desfecho, dizendo em que capítulo cai cada um")
    episode_structure: list[str] = Field(
        [], description="Esquema do arco curto: as 3 a 6 batidas que TODO capítulo segue, em ordem, "
        "ex.: 'gancho: o caso aparece', 'tentativa errada', 'virada', 'resolução', 'gancho do próximo'")
    setups: list[Setup] = Field([], description="Plantações e colheitas")
    tropes: list[Trope] = Field([], description="Tropos que a série usa")
    recurring_elements: list[str] = Field([], description="Bordões, objetos ou situações que se repetem")
    chapters: list[ChapterOutline]
    visual_direction: SkipJsonSchema[str] = ""       # bíblias antigas

    def chapter(self, number: int) -> ChapterOutline:
        return next(c for c in self.chapters if c.number == number)

    def setups_for(self, chapter: int) -> dict[SetupAction, list[Setup]]:
        """O que este capítulo precisa plantar, reforçar e colher."""
        return {
            "planta": [s for s in self.setups if s.plant_chapter == chapter],
            "reforça": [s for s in self.setups if chapter in s.reinforce_chapters],
            "colhe": [s for s in self.setups if s.payoff_chapter == chapter],
        }

    def setup(self, setup_id: str) -> Setup | None:
        return next((s for s in self.setups if s.id == setup_id), None)

    # ---------------------------------------------------------------- para os agentes

    def as_prompt(self, chapter: int | None = None) -> str:
        chars = "\n".join(
            f"- {c.name} ({c.role}): {_sentence(c.personality)} Quer: {_sentence(c.want)}"
            + (f" Obstáculo: {_sentence(c.obstacle)}" if c.obstacle else "") + f" Arco: {_sentence(c.arc)}"
            + (f"\n  Visual (fixo): {c.visual_description}" if c.visual_description else "")
            + (f"\n  Voz: {c.voice_description}" if c.voice_description else "")
            for c in self.characters)
        outline = "\n".join(
            f"{c.number}. {c.title}: {c.summary}"
            + (f" | Caso: {c.episode_case}" if c.episode_case else "")
            + (f" | Tema: {c.topic}" if c.topic else "")
            + ("" if c.protagonist_right is None else
               f" | No final ela {'acerta' if c.protagonist_right else 'erra'}")
            + (f" | Arco longo: {c.season_progress}" if c.season_progress else "")
            for c in self.chapters)
        structure = "\n".join(f"{i}. {b}" for i, b in enumerate(self.episode_structure, 1))
        setups = "\n".join(
            f"- [{s.id}] ({s.how}) {s.what}: planta no cap. {s.plant_chapter}"
            + (f", reforça no {', '.join(map(str, s.reinforce_chapters))}" if s.reinforce_chapters else "")
            + f", colhe no cap. {s.payoff_chapter}" for s in self.setups)
        tropes = "\n".join(f"- {t.name} ({t.treatment}): {t.how}" for t in self.tropes)
        parts = [
            f"## Bíblia da série: {self.title}",
            f"Formato dos capítulos: {EPISODE_MODES[self.episode_mode]}",
            f"Logline: {self.logline}",
            f"Premissa: {self.premise}",
            f"Tom: {self.tone}",
            f"Mundo: {self.world}",
            f"Direção visual: {self.visual_direction}" if self.visual_direction else "",
            f"Personagens:\n{chars}",
            f"Arco longo (temporada): {self.season_arc}",
            f"Arco curto (estrutura de todo capítulo):\n{structure}" if structure else "",
            f"Tropos:\n{tropes}" if tropes else "",
            f"Plantações e colheitas:\n{setups}" if setups else "",
            f"Elementos recorrentes: {'; '.join(self.recurring_elements)}" if self.recurring_elements else "",
            f"Capítulos:\n{outline}",
        ]
        if chapter is not None:
            parts.append(self._chapter_prompt(chapter))
        return "\n\n".join(p for p in parts if p)

    def _chapter_prompt(self, number: int) -> str:
        c = self.chapter(number)
        todo = self.setups_for(number)
        last = c.number == len(self.chapters)
        question = self.episode_mode == "pergunta"
        lines = [
            f"## ESTE É O CAPÍTULO {c.number} DE {len(self.chapters)}: {c.title}",
            f"Resumo: {c.summary}",
            (f"Arco curto (o caso que abre e fecha neste capítulo): {c.episode_case}" if not question else
             f"Arco curto (o caso abre aqui e termina na decisão em aberto): {c.episode_case}")
            if c.episode_case else "",
            f"Tema da questão: {c.topic}" if question and c.topic else "",
            ("MODO PERGUNTA: " + ("abra com a resposta da pergunta do capítulo anterior; " if c.number > 1 else "")
             + ("este é o ÚLTIMO capítulo: responda e feche a temporada, sem pergunta nova." if last else
                "termine na decisão em aberto (o Narrador pergunta A, B ou C). No próximo capítulo, ela "
                + ("ACERTA" if c.protagonist_right else "ERRA" if c.protagonist_right is False else "acerta ou erra")
                + " (registre em final_question.protagonist_choice).")) if question else "",
            f"Arco longo (o que avança neste capítulo): {c.season_progress}" if c.season_progress else "",
            f"Gancho de abertura: {c.hook}",
            f"Final: {c.cliffhanger}",
            f"Momento da marca: {c.brand_moment or '(nenhum neste capítulo)'}",
        ]
        if any(todo.values()):
            lines.append("### Plantações deste capítulo (obrigatórias)")
            lines += [f"- PLANTE [{s.id}] ({s.how}) {s.what}: {s.plant} "
                      "(com naturalidade: o público não deve perceber que é importante)" for s in todo["planta"]]
            lines += [f"- REFORCE [{s.id}] ({s.how}) {s.what}: lembre de leve, sem explicar "
                      f"(a colheita vem no capítulo {s.payoff_chapter})" for s in todo["reforça"]]
            lines += [f"- COLHA [{s.id}] ({s.how}) {s.what}: {s.payoff} "
                      "(precisa fazer sentido também para quem chegou agora)" for s in todo["colhe"]]
        lines.append("Conte só este capítulo. Os personagens da série mantêm nome e personalidade "
                     "exatamente como na bíblia.")
        return "\n".join(ln for ln in lines if ln)

    # ---------------------------------------------------------------- para você ler

    def to_markdown(self, setup_status: dict[str, dict[str, list[int]]] | None = None) -> str:
        """A bíblia para leitura humana. `setup_status`: {id: {"planta": [cap, ...], ...}}, o que os
        roteiros aprovados já fizeram (marcado com ✓)."""
        out = [f"# {self.title}", "", f"*{self.logline}*", "",
               f"Formato dos capítulos: **{EPISODE_MODES[self.episode_mode]}**", "", "## Pontos principais", "",
               f"**Premissa:** {self.premise}", "", f"**Tom:** {self.tone}", "", f"**Mundo:** {self.world}", ""]
        for c in self.characters:
            out.append(f"- **{c.name}** ({c.role}): {_sentence(c.personality)} Quer {_sentence(c.want)}"
                       + (f" Obstáculo: {_sentence(c.obstacle)}" if c.obstacle else "") + f" Arco: {_sentence(c.arc)}")
        if self.tropes:
            out += ["", "**Tropos:**"]
            out += [f"- {t.name} ({t.treatment}): {t.how}" for t in self.tropes]
        out += ["", "## Esquema do arco longo", "", self.season_arc, ""]
        many = len(self.chapters) > 1
        if many:
            out += [f"- Cap. {c.number}: {c.season_progress}" for c in self.chapters if c.season_progress]
            out.append("")
        out += ["## Esquema do arco curto", ""]
        out += [f"{i}. {b}" for i, b in enumerate(self.episode_structure, 1)]
        out.append("")
        for c in self.chapters:
            out += [f"### Capítulo {c.number}: {c.title}" if many else f"### {c.title}", "",
                    c.summary, ""]
            if c.episode_case:
                out.append(f"- Caso: {c.episode_case}")
            if c.topic:
                out.append(f"- Tema da questão: {c.topic}")
            if c.protagonist_right is not None:
                out.append(f"- Na pergunta do final, ela {'acerta' if c.protagonist_right else 'erra'}")
            out += [f"- Gancho: {c.hook}", f"- Final: {c.cliffhanger}"]
            if c.brand_moment:
                out.append(f"- Marca: {c.brand_moment}")
            out.append("")
        if self.setups:
            out += ["## Plantações e colheitas", ""]
            status = setup_status or {}
            for s in self.setups:
                done = status.get(s.id, {})
                mark = lambda action, chap: " ✓" if chap in done.get(action, []) else ""  # noqa: E731
                reinforce = "".join(f" → reforça no cap. {n}{mark('reforça', n)}" for n in s.reinforce_chapters)
                where = (f"planta no cap. {s.plant_chapter}{mark('planta', s.plant_chapter)}{reinforce} → "
                         f"colhe no cap. {s.payoff_chapter}{mark('colhe', s.payoff_chapter)}" if many
                         else f"planta no começo{mark('planta', 1)} → colhe no desfecho{mark('colhe', 1)}")
                out += [f"- **{s.what}** [{s.id}, {s.how}]: {where}",
                        f"  - Plantação: {s.plant}", f"  - Colheita: {s.payoff}"]
            out.append("")
        if self.recurring_elements:
            out += ["**Elementos recorrentes:** " + "; ".join(self.recurring_elements), ""]
        return "\n".join(out).rstrip() + "\n"
