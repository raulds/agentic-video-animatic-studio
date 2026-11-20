"""Agente Roteirista da Série: ideia + perfil do cliente → SeriesBible (personagens, mundo, arco, capítulos)."""

from dataclasses import dataclass

from pydantic_ai import Agent, ModelRetry, RunContext

from studio.llm import creative_model, load_prompt
from studio.schemas import ClientProfile
from studio.schemas.series import SeriesBible


@dataclass
class SeriesDeps:
    client: ClientProfile
    idea: str
    chapters: int
    chapter_duration_s: int
    platform: str
    format: str
    notes: str = ""
    previous: str | None = None     # bíblia anterior (JSON), numa revisão
    feedback: str | None = None


series_writer = Agent(
    deps_type=SeriesDeps,
    output_type=SeriesBible,
    instructions=load_prompt("series_writer"),
    retries=2,
    name="series_writer",
)


@series_writer.instructions
def context(ctx: RunContext[SeriesDeps]) -> str:
    d = ctx.deps
    parts = [
        d.client.as_prompt(),
        "\n".join(filter(None, [
            "## Pedido",
            f"Ideia: {d.idea}",
            f"Capítulos: {d.chapters} | Duração de cada capítulo: ~{d.chapter_duration_s}s | "
            f"Plataforma: {d.platform} | Formato: {d.format}",
            f"Observações: {d.notes}" if d.notes else "",
        ])),
    ]
    if d.feedback:
        parts.append(f"## Revisão\nAplique este feedback à bíblia anterior e mantenha o resto.\n"
                     f"Feedback: {d.feedback}\nBíblia anterior (JSON):\n{d.previous}")
    return "\n\n".join(parts)


@series_writer.output_validator
def validate(ctx: RunContext[SeriesDeps], bible: SeriesBible) -> SeriesBible:
    problems = []
    numbers = [c.number for c in bible.chapters]
    if numbers != list(range(1, ctx.deps.chapters + 1)):
        problems.append(f"A série precisa de exatamente {ctx.deps.chapters} capítulos numerados de 1 a "
                        f"{ctx.deps.chapters} (veio {numbers}).")
    if not 1 <= len(bible.characters) <= 4:
        problems.append("Use de 1 a 4 personagens fixos (o Narrador não conta).")
    if any(c.name.lower() == "narrador" for c in bible.characters):
        problems.append("O Narrador não é personagem da bíblia.")
    if problems:
        raise ModelRetry("Corrija a bíblia:\n- " + "\n- ".join(problems))
    return bible


async def run(deps: SeriesDeps):
    return await series_writer.run("Crie a bíblia da série.", deps=deps, model=creative_model())
