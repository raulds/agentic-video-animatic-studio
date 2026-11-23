"""Agente Revisor (QA): olha a imagem de um shot e as fichas dos personagens e aprova ou reprova.

É multimodal: recebe as imagens como BinaryContent. Quando reprova, escreve uma descrição de cena
corrigida, que o estúdio usa na próxima tentativa.
"""

from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel, Field
from pydantic_ai import Agent, BinaryContent, ModelRetry, RunContext

from studio.llm import creative_model, load_prompt
from studio.schemas import Script, ShotSpec, StyleBible


class ShotReview(BaseModel):
    approved: bool
    issues: list[str] = Field([], description="Problemas concretos encontrados (vazio se aprovado)")
    fixed_prompt: str = Field(
        "", description="Se reprovado: a nova descrição de cena completa (substitui a original), "
        "escrita para evitar os problemas. Vazio se aprovado"
    )


@dataclass
class ReviewDeps:
    script: Script
    style: StyleBible
    shot: ShotSpec


reviewer_agent = Agent(
    deps_type=ReviewDeps,
    output_type=ShotReview,
    instructions=load_prompt("reviewer"),
    retries=2,
    name="reviewer",
)


@reviewer_agent.instructions
def context(ctx: RunContext[ReviewDeps]) -> str:
    shot, style = ctx.deps.shot, ctx.deps.style
    looks = "\n".join(f"- {c.name}: {c.visual_description}" for c in style.characters
                      if c.name in shot.characters)
    lines = {ln.id: ln for ln in ctx.deps.script.all_lines()}
    spoken = "\n".join(f"- {lines[i].speaker}: {lines[i].subtitle}" for i in shot.line_ids if i in lines)
    return "\n".join([
        f"## Shot {shot.number}",
        f"Descrição pedida: {shot.image_prompt}",
        f"Enquadramento: {shot.framing}, ângulo {shot.angle}",
        f"Personagens que devem aparecer: {', '.join(shot.characters) or 'nenhum'}",
        f"Falas durante o shot:\n{spoken}" if spoken else "",
        f"\n## Visual fixo dos personagens\n{looks}" if looks else "",
        f"\n## Estilo\n{style.style_prompt}",
    ])


@reviewer_agent.output_validator
def validate(ctx: RunContext[ReviewDeps], review: ShotReview) -> ShotReview:
    if not review.approved and not review.fixed_prompt.strip():
        raise ModelRetry("Você reprovou: escreva fixed_prompt com a nova descrição de cena.")
    if not review.approved and not review.issues:
        raise ModelRetry("Você reprovou: liste os problemas em issues.")
    return review


def _image(path: Path) -> BinaryContent:
    return BinaryContent(data=path.read_bytes(), media_type="image/png")


async def run(deps: ReviewDeps, image: Path, refs: dict[str, Path]):
    prompt: list = ["Imagem gerada para o shot:", _image(image)]
    for name, path in refs.items():
        prompt += [f"Ficha de referência de {name}:", _image(path)]
    prompt.append("Revise a imagem do shot.")
    return await reviewer_agent.run(prompt, deps=deps, model=creative_model(deps))
