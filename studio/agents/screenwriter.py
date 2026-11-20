"""Agente Roteirista: briefing + perfil do cliente → Script."""

from pydantic_ai import Agent, ModelRetry, RunContext

from studio.agents.deps import StudioDeps
from studio.llm import creative_model, load_prompt
from studio.schemas import Script
from studio.schemas.story import NARRATOR

DURATION_TOLERANCE = 0.35
MAX_WORDS_PER_LINE = 30

screenwriter = Agent(
    deps_type=StudioDeps,
    output_type=Script,
    instructions=load_prompt("screenwriter"),
    retries=3,   # quantas vezes o validador pode devolver o roteiro para correção
    name="screenwriter",
)


@screenwriter.instructions
def client_and_briefing(ctx: RunContext[StudioDeps]) -> str:
    return "\n\n".join(filter(None, [
        ctx.deps.client.as_prompt(),
        ctx.deps.briefing_prompt(),
        ctx.deps.series_prompt(),
        ctx.deps.concept.as_prompt() if ctx.deps.concept else "",
        ctx.deps.revision_prompt(),
    ]))


@screenwriter.output_validator
def validate_script(ctx: RunContext[StudioDeps], script: Script) -> Script:
    """Regras objetivas. Se falhar, o Pydantic AI devolve o erro ao modelo e pede uma correção."""
    problems = []

    names = {c.name for c in script.characters}
    for line in script.all_lines():
        if line.speaker != NARRATOR and line.speaker not in names:
            problems.append(f"A fala '{line.text[:40]}...' tem speaker '{line.speaker}', que não está em characters nem é '{NARRATOR}'.")
        if len(line.subtitle.split()) > MAX_WORDS_PER_LINE:
            problems.append(f"A fala '{line.text[:40]}...' tem mais de {MAX_WORDS_PER_LINE} palavras; divida ou encurte.")

    target = ctx.deps.briefing.target_duration_s
    estimated = script.estimated_duration_s()
    if abs(estimated - target) > target * DURATION_TOLERANCE:
        direction = "Encurte" if estimated > target else "Desenvolva mais"
        problems.append(f"Duração estimada {estimated:.0f}s, mas o alvo é {target}s. {direction} o roteiro.")

    if problems:
        raise ModelRetry("Corrija o roteiro:\n- " + "\n- ".join(problems))

    script.assign_line_ids()
    return script


async def run(deps: StudioDeps):
    return await screenwriter.run(
        "Escreva o roteiro a partir do conceito e do briefing.", deps=deps, model=creative_model()
    )
