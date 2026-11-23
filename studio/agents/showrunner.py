"""Agente Showrunner: briefing + perfil do cliente → StoryConcept (a ideia antes do roteiro)."""

from pydantic_ai import Agent, ModelRetry, RunContext

from studio.agents.deps import StudioDeps
from studio.llm import creative_model, load_prompt
from studio.schemas import StoryConcept

showrunner = Agent(
    deps_type=StudioDeps,
    output_type=StoryConcept,
    instructions=load_prompt("showrunner"),
    retries=2,
    name="showrunner",
)


@showrunner.instructions
def context(ctx: RunContext[StudioDeps]) -> str:
    return "\n\n".join(filter(None, [
        ctx.deps.client.as_prompt(), ctx.deps.briefing_prompt(),
        ctx.deps.series_prompt(), ctx.deps.revision_prompt(),
    ]))


@showrunner.output_validator
def validate(ctx: RunContext[StudioDeps], concept: StoryConcept) -> StoryConcept:
    problems = []
    if not 1 <= len(concept.characters) <= 3:
        problems.append("Use 1 ou 2 personagens (no máximo 3) além do Narrador.")
    if concept.use_narrator and any(c.name.lower() == "narrador" for c in concept.characters):
        problems.append("O Narrador não entra em characters; use use_narrator.")
    if not 3 <= len(concept.beats) <= 6:
        problems.append("Escreva de 3 a 6 batidas.")
    if problems:
        raise ModelRetry("Corrija o conceito:\n- " + "\n- ".join(problems))
    return concept


async def run(deps: StudioDeps):
    return await showrunner.run("Crie o conceito da história.", deps=deps, model=creative_model(deps))
