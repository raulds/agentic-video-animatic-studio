"""Agente Diretor de Arte: roteiro + perfil do cliente → StyleBible (estilo e visual fixo dos personagens)."""

from pydantic_ai import Agent, ModelRetry, RunContext

from studio.agents.deps import StudioDeps
from studio.llm import creative_model, load_prompt
from studio.schemas import StyleBible

art_director = Agent(
    deps_type=StudioDeps,
    output_type=StyleBible,
    instructions=load_prompt("art_director"),
    retries=2,
    name="art_director",
)


@art_director.instructions
def context(ctx: RunContext[StudioDeps]) -> str:
    script = ctx.deps.script
    assert script is not None, "Diretor de Arte precisa do roteiro aprovado"
    chars = "\n".join(f"- {c.name} ({c.role}): {c.personality}. Visual sugerido pelo roteirista: "
                      f"{c.visual_description}" for c in script.characters)
    scenes = "\n".join(f"- Cena {s.number}: {s.location}, {s.time_of_day}. {s.summary}"
                       for s in script.scenes)
    return "\n\n".join(filter(None, [
        ctx.deps.client.as_prompt(),
        ctx.deps.briefing_prompt(),
        ctx.deps.series_prompt(),
        ctx.deps.concept.as_prompt() if ctx.deps.concept else "",
        f"## Roteiro aprovado: {script.title}\n{script.logline}\n\nPersonagens:\n{chars}\n\nCenas:\n{scenes}",
        ctx.deps.revision_prompt(),
    ]))


@art_director.output_validator
def validate(ctx: RunContext[StudioDeps], bible: StyleBible) -> StyleBible:
    expected = {c.name for c in ctx.deps.script.characters}
    got = [c.name for c in bible.characters]
    problems = []
    if missing := expected - set(got):
        problems.append(f"Faltou o visual de: {sorted(missing)}.")
    if extra := set(got) - expected:
        problems.append(f"Personagens que não estão no roteiro: {sorted(extra)}.")
    if len(got) != len(set(got)):
        problems.append("Cada personagem deve aparecer uma vez só.")
    if problems:
        raise ModelRetry("Corrija a bíblia de estilo:\n- " + "\n- ".join(problems))
    return bible


async def run(deps: StudioDeps):
    return await art_director.run("Defina a bíblia de estilo.", deps=deps, model=creative_model(deps))
