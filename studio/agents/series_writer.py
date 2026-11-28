"""Agente Roteirista da Série: ficha da entrevista (ou ideia) + perfil do cliente → SeriesBible.

A bíblia traz os pontos principais, o esquema do arco longo, o esquema do arco curto, as plantações
e os tropos. Uma história avulsa é uma série de 1 capítulo.
"""

import math
from dataclasses import dataclass, field

from pydantic_ai import Agent, ModelRetry, RunContext

from studio.llm import load_prompt, writer_model
from studio.schemas import ClientProfile
from studio.schemas.interview import StorySheet
from studio.schemas.series import SeriesBible, Setup

MAX_CHARACTERS = 4


@dataclass
class SeriesDeps:
    client: ClientProfile
    idea: str
    chapters: int
    chapter_duration_s: int
    platform: str
    format: str
    notes: str = ""
    sheet: StorySheet | None = None          # ficha da entrevista (vazia no modo rápido)
    previous: SeriesBible | None = None      # bíblia anterior, numa revisão
    feedback: str | None = None
    locked: list[int] = field(default_factory=list)   # capítulos já produzidos: não mudam
    episode_mode: str = "caso"               # "caso" ou "pergunta" (ver schemas/series.py)


series_writer = Agent(
    deps_type=SeriesDeps,
    output_type=SeriesBible,
    instructions=load_prompt("series_writer"),
    retries=3,
    name="series_writer",
)


@series_writer.instructions
def context(ctx: RunContext[SeriesDeps]) -> str:
    d = ctx.deps
    parts = [
        d.client.as_prompt(),
        "\n".join(filter(None, [
            "## Pedido",
            f"Ideia inicial: {d.idea}",
            f"Capítulos: {d.chapters} | Duração de cada capítulo: ~{d.chapter_duration_s}s | "
            f"Plataforma: {d.platform} | Formato: {d.format}",
            "Plantações: de {} a {}.".format(*setup_range(d.chapters)),
            ("Formato dos capítulos: PERGUNTA NO FINAL. Siga a seção \"Modo pergunta\" das instruções: "
             "cada capítulo termina numa decisão em aberto e o seguinte abre com a resposta."
             if d.episode_mode == "pergunta" and d.chapters > 1 else
             "Formato dos capítulos: caso fechado (o caso abre e fecha em cada capítulo)."),
            "É uma HISTÓRIA AVULSA (1 capítulo): o arco longo é a transformação do protagonista dentro "
            "dela, e plantação e colheita acontecem no mesmo vídeo." if d.chapters == 1 else "",
            f"Observações: {d.notes}" if d.notes else "",
        ])),
    ]
    if d.sheet:
        parts.append(d.sheet.as_prompt() + "\nSiga tudo o que o usuário decidiu na ficha. O que estiver "
                     "vazio, decida você no mesmo espírito.")
    if d.previous:
        parts.append("## Revisão\n"
                     + (f"Aplique este feedback e mantenha o resto.\nFeedback: {d.feedback}\n" if d.feedback
                        else "A ficha mudou: reescreva a bíblia seguindo a ficha atual e mantenha o que "
                             "não conflita com ela.\n")
                     + f"Bíblia anterior (JSON):\n{d.previous.model_dump_json(indent=1)}")
    if d.locked:
        parts.append(f"## Capítulos já produzidos: {', '.join(map(str, d.locked))}\n"
                     "Não mude o título, o resumo, o caso nem o avanço do arco desses capítulos, nem as "
                     "plantações que eles já fizeram: isso já foi ao ar. Construa o resto a partir deles.")
    return "\n\n".join(parts)


def preserve(previous: SeriesBible, bible: SeriesBible, locked: list[int]) -> SeriesBible:
    """Devolve à bíblia nova o que os capítulos já produzidos fixaram (garantia no código, não no modelo)."""
    if not locked:
        return bible
    locked_set = set(locked)
    old_chapters = {c.number: c for c in previous.chapters}
    chapters = []
    for c in bible.chapters:
        old = old_chapters.get(c.number) if c.number in locked_set else None
        if old:     # o que o capítulo produzido já tinha fica; campos novos (vazios na bíblia antiga) vêm da revisão
            c = c.model_copy(update={k: v for k, v in old.model_dump().items() if v not in ("", None)})
        chapters.append(c)
    setups = {s.id: s for s in bible.setups}
    for old in previous.setups:
        if old.plant_chapter not in locked_set:
            continue      # ainda não foi plantado: a revisão pode mudar à vontade
        new = setups.get(old.id)
        if new is None or old.payoff_chapter in locked_set:
            setups[old.id] = old
            continue
        reinforce = sorted({n for n in old.reinforce_chapters if n in locked_set}
                           | {n for n in new.reinforce_chapters if n not in locked_set})
        setups[old.id] = new.model_copy(update={
            "what": old.what, "how": old.how, "plant_chapter": old.plant_chapter, "plant": old.plant,
            "reinforce_chapters": reinforce})
    return bible.model_copy(update={"chapters": chapters, "setups": list(setups.values())})


def setup_range(n: int) -> tuple[int, int]:
    """Quantas plantações a série deve ter: cresce com o número de capítulos (temporada longa bem amarrada).

    1 capítulo: 1 a 2 · até 6: 2 a 4 · depois, de ~1 a cada 3 capítulos até ~2 a cada 3.
    """
    if n == 1:
        return 1, 2
    return max(2, math.ceil(n / 3)), max(4, math.ceil(n * 2 / 3))


def problems(bible: SeriesBible, n: int, previous: SeriesBible | None = None,
             locked: list[int] | None = None) -> list[str]:
    """Regras objetivas da bíblia (vale para a saída do agente e para a bíblia depois de `preserve`)."""
    out = []
    locked = locked or []
    numbers = [c.number for c in bible.chapters]
    if numbers != list(range(1, n + 1)):
        out.append(f"A série precisa de exatamente {n} capítulo(s) numerados de 1 a {n} (veio {numbers}).")
    if not 1 <= len(bible.characters) <= MAX_CHARACTERS:
        out.append(f"Use de 1 a {MAX_CHARACTERS} personagens fixos (o Narrador não conta).")
    if any(c.name.lower() == "narrador" for c in bible.characters):
        out.append("O Narrador não é personagem da bíblia.")
    if not 3 <= len(bible.episode_structure) <= 6:
        out.append("episode_structure (esquema do arco curto) precisa de 3 a 6 batidas.")
    for c in bible.chapters:
        if not c.episode_case.strip():
            out.append(f"Capítulo {c.number}: escreva episode_case (o caso do capítulo).")
        if n > 1 and not c.season_progress.strip():
            out.append(f"Capítulo {c.number}: escreva season_progress (o que avança no arco longo).")
    if bible.episode_mode == "pergunta" and n > 1:
        out += question_problems(bible, n, locked)
    if not 1 <= len(bible.tropes) <= 3:
        out.append("Escolha de 1 a 3 tropos e diga se cada um é seguido ou subvertido.")

    low, high = setup_range(n)
    if locked and n - max(locked) < 2:
        low = 0      # quase tudo já foi produzido: não sobra espaço para plantar e colher algo novo
    if not low <= len(bible.setups) <= high:
        out.append(f"Use de {low} a {high} plantações (veio {len(bible.setups)}).")
    ids = [s.id for s in bible.setups]
    if dupes := sorted({i for i in ids if ids.count(i) > 1}):
        out.append(f"IDs de plantação repetidos: {dupes}.")
    for s in bible.setups:
        out += _setup_problems(s, n)
    old_ids = {s.id for s in previous.setups} if previous else set()
    for s in bible.setups:
        if s.id not in old_ids and s.plant_chapter in locked:
            out.append(f"[{s.id}]: o capítulo {s.plant_chapter} já foi produzido e não plantou isso. Plante "
                       f"num capítulo ainda não produzido (depois do {max(locked)}).")
        if s.id not in old_ids and (bad := [r for r in s.reinforce_chapters if r in locked]):
            out.append(f"[{s.id}]: os capítulos {bad} já foram produzidos; tire-os dos reforços.")
    return out


def wrong_range(k: int) -> tuple[int, int]:
    """Em quantas das k perguntas a protagonista erra: cerca de 1 a cada 3 (sem erro, a pergunta perde a graça)."""
    if k < 3:
        return 0, k
    return max(1, round(k * 0.2)), math.ceil(k * 0.45)


def question_problems(bible: SeriesBible, n: int, locked: list[int]) -> list[str]:
    out = []
    asked = [c for c in bible.chapters if c.number < n and c.number not in locked]
    for c in asked:
        if not c.topic.strip():
            out.append(f"Capítulo {c.number}: escreva topic (o tema da questão do capítulo).")
        if c.protagonist_right is None:
            out.append(f"Capítulo {c.number}: diga em protagonist_right se ela acerta a decisão do final.")
    low, high = wrong_range(len(asked))
    wrong = sum(1 for c in asked if c.protagonist_right is False)
    if not low <= wrong <= high and all(c.protagonist_right is not None for c in asked):
        out.append(f"Nas {len(asked)} perguntas, a protagonista precisa errar de {low} a {high} (veio {wrong}): "
                   "se ela sempre acerta, a pergunta perde a graça; se erra demais, perde a credibilidade.")
    return out


def _setup_problems(s: Setup, n: int) -> list[str]:
    out = []
    if not (1 <= s.plant_chapter <= n and 1 <= s.payoff_chapter <= n):
        return [f"[{s.id}]: plant_chapter e payoff_chapter precisam estar entre 1 e {n}."]
    if n > 1 and s.plant_chapter >= s.payoff_chapter:
        out.append(f"[{s.id}]: a colheita precisa vir num capítulo DEPOIS da plantação.")
    if n == 1 and s.plant_chapter > s.payoff_chapter:
        out.append(f"[{s.id}]: a colheita não pode vir antes da plantação.")
    if bad := [r for r in s.reinforce_chapters if not s.plant_chapter < r < s.payoff_chapter]:
        out.append(f"[{s.id}]: os reforços {bad} precisam ficar entre a plantação e a colheita.")
    if s.payoff_chapter - s.plant_chapter >= 3 and not s.reinforce_chapters:
        out.append(f"[{s.id}]: entre a plantação e a colheita há 3 capítulos ou mais; adicione um reforço "
                   "no meio para o público não esquecer.")
    return out


def _slug(text: str) -> str:
    return "-".join(text.strip().lower().replace("_", " ").split())


@series_writer.output_validator
def validate(ctx: RunContext[SeriesDeps], bible: SeriesBible) -> SeriesBible:
    d = ctx.deps
    mode = d.episode_mode if d.chapters > 1 else "caso"
    chapters = bible.chapters
    if mode == "pergunta":      # o último capítulo responde e fecha: não tem pergunta
        chapters = [c.model_copy(update={"protagonist_right": None}) if c.number == d.chapters else c
                    for c in chapters]
    bible = bible.model_copy(update={
        "episode_mode": mode, "chapters": chapters,
        "setups": [s.model_copy(update={"id": _slug(s.id)}) for s in bible.setups]})
    if d.previous and d.locked:
        bible = preserve(d.previous, bible, d.locked)
    if found := problems(bible, d.chapters, d.previous, d.locked):
        raise ModelRetry("Corrija a bíblia:\n- " + "\n- ".join(found))
    return bible


async def run(deps: SeriesDeps):
    prompt = "Revise a bíblia." if deps.previous else "Crie a bíblia."
    return await series_writer.run(prompt, deps=deps, model=writer_model(deps))
