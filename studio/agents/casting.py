"""Agente de Escalação: escolhe uma voz do catálogo do Gemini TTS para cada personagem e o narrador."""

from pydantic_ai import Agent, ModelRetry, RunContext

from studio.agents.deps import StudioDeps
from studio.llm import creative_model
from studio.providers.tts import VOICES
from studio.schemas import Casting
from studio.schemas.story import NARRATOR


_catalog = "\n".join(f"- {name}: {gender}, {trait}" for name, (gender, trait) in VOICES.items())

casting_agent = Agent(
    deps_type=StudioDeps,
    output_type=Casting,
    retries=2,
    name="casting",
    instructions=(
        "Você é o diretor de elenco de vozes de um estúdio de animatics. Escolha uma voz do catálogo "
        "para cada personagem e para o Narrador. Combine gênero, idade e energia com a descrição de voz "
        "do personagem. Vozes devem ser bem distintas entre si.\n\n"
        f"## Catálogo (nome: gênero, característica)\n{_catalog}"
    ),
)


@casting_agent.instructions
def characters(ctx: RunContext[StudioDeps]) -> str:
    script = ctx.deps.script
    lines = [f"- {c.name} ({c.role}): voz {c.voice_description}" for c in script.characters]
    if any(line.speaker == NARRATOR for line in script.all_lines()):
        lines.append(f"- {NARRATOR}: narrador da história; tom: {ctx.deps.client.tone}")
    if fixed := ctx.deps.fixed_voices:
        lines.append("\n## Vozes já fixadas pela série (use exatamente estas e não as repita para outros)\n"
                     + "\n".join(f"- {sp}: {v}" for sp, v in fixed.items()))
    return ("## Personagens\n" + "\n".join(lines) + "\n\n" + ctx.deps.series_prompt() + "\n\n"
            + ctx.deps.revision_prompt())


@casting_agent.output_validator
def validate(ctx: RunContext[StudioDeps], casting: Casting) -> Casting:
    speakers = {line.speaker for line in ctx.deps.script.all_lines()}
    cast = {a.speaker for a in casting.assignments}
    problems = []
    if missing := speakers - cast:
        problems.append(f"Sem voz para: {sorted(missing)}.")
    if unknown := [a.voice for a in casting.assignments if a.voice not in VOICES]:
        problems.append(f"Vozes fora do catálogo: {unknown}.")
    voices = [a.voice for a in casting.assignments]
    if len(set(voices)) != len(voices):
        problems.append("Cada personagem precisa de uma voz diferente.")
    for a in casting.assignments:
        fixed = (ctx.deps.fixed_voices or {}).get(a.speaker)
        if fixed and a.voice != fixed:
            problems.append(f"{a.speaker} já tem a voz {fixed} na série.")
    if problems:
        raise ModelRetry("Corrija a escalação:\n- " + "\n- ".join(problems))
    return casting


async def run(deps: StudioDeps):
    return await casting_agent.run("Escale as vozes.", deps=deps, model=creative_model(deps))
