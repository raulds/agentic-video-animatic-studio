"""Agente Sonoplasta: storyboard + biblioteca de sons → SoundDesign (SFX por shot e trilha).

Duas chamadas:
1. `search_queries` (modelo rápido): traduz os pedidos de som em buscas curtas em inglês, para
   abastecer a biblioteca pelo Freesound (só quando há chave da API);
2. `run` (modelo criativo): escolhe, entre os sons que existem na biblioteca, o que toca em cada shot.
"""

from dataclasses import dataclass

from pydantic_ai import Agent, ModelRetry, RunContext

from studio.db.models import Sound
from studio.llm import creative_model, fast_model, load_prompt
from studio.schemas import Script, Storyboard, StoryConcept
from studio.schemas.sound import SoundDesign, SoundQueries


@dataclass
class SoundDeps:
    storyboard: Storyboard
    script: Script
    concept: StoryConcept | None
    library: list[Sound]


def _requests(board: Storyboard) -> str:
    return "\n".join(f"- shot {s.number}: {', '.join(s.sfx) or '(nenhum)'} | {s.image_prompt[:140]}"
                     for s in board.shots)


query_agent = Agent(
    deps_type=SoundDeps,
    output_type=SoundQueries,
    name="sound_queries",
    instructions=(
        "Você abastece a biblioteca de sons de um estúdio. Para cada efeito sonoro pedido no storyboard, "
        "escreva uma busca curta em inglês (1 a 3 palavras, termos que aparecem em bancos de SFX, ex.: "
        "'phone notification', 'door creak', 'cat purr'). Ignore pedidos repetidos. Escreva também uma "
        "busca para a trilha a partir do clima pedido (ex.: 'lofi chill loop', 'playful piano')."
    ),
)


@query_agent.instructions
def query_context(ctx: RunContext[SoundDeps]) -> str:
    return f"Clima da trilha: {ctx.deps.storyboard.music_mood}\n\nPedidos por shot:\n{_requests(ctx.deps.storyboard)}"


sound_designer = Agent(
    deps_type=SoundDeps,
    output_type=SoundDesign,
    instructions=load_prompt("sound_designer"),
    retries=2,
    name="sound_designer",
)


@sound_designer.instructions
def context(ctx: RunContext[SoundDeps]) -> str:
    lib = ctx.deps.library
    sfx = "\n".join(f"{s.id} | {s.duration_s:.1f}s | {s.name} | {', '.join(s.tags[:8])} | {s.description[:80]}"
                    for s in lib if s.kind == "sfx")
    music = "\n".join(f"{s.id} | {s.duration_s:.0f}s | {s.name} | {', '.join(s.tags[:8])} | {s.description[:80]}"
                      for s in lib if s.kind == "music")
    tone = ctx.deps.concept.tone if ctx.deps.concept else ""
    return "\n\n".join([
        f"## História: {ctx.deps.script.title}\n{ctx.deps.script.logline}\nTom: {tone}",
        f"## Clima pedido para a trilha\n{ctx.deps.storyboard.music_mood}",
        f"## Shots (pedidos de SFX | imagem)\n{_requests(ctx.deps.storyboard)}",
        f"## Biblioteca: efeitos (id | duração | nome | tags | descrição)\n{sfx or '(vazia)'}",
        f"## Biblioteca: trilhas (id | duração | nome | tags | descrição)\n{music or '(vazia)'}",
    ])


@sound_designer.output_validator
def validate(ctx: RunContext[SoundDeps], design: SoundDesign) -> SoundDesign:
    kinds = {s.id: s.kind for s in ctx.deps.library}
    shots = {s.number for s in ctx.deps.storyboard.shots}
    problems = []
    for cue in design.cues:
        if kinds.get(cue.sound_id) != "sfx":
            problems.append(f"Shot {cue.shot_number}: o id {cue.sound_id} não é um efeito da biblioteca.")
        if cue.shot_number not in shots:
            problems.append(f"Shot {cue.shot_number} não existe.")
    if design.music_id is not None and kinds.get(design.music_id) != "music":
        problems.append(f"O id {design.music_id} não é uma trilha da biblioteca.")
    if problems:
        raise ModelRetry("Corrija:\n- " + "\n- ".join(problems))
    return design


async def search_queries(deps: SoundDeps):
    return await query_agent.run("Escreva as buscas.", deps=deps, model=fast_model(deps))


async def run(deps: SoundDeps):
    return await sound_designer.run("Faça a sonoplastia.", deps=deps, model=creative_model(deps))
