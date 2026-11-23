"""Agente Storyboarder: Script aprovado → Storyboard (lista de shots)."""

from pydantic_ai import Agent, ModelRetry, RunContext

from studio.agents.deps import StudioDeps
from studio.llm import creative_model, load_prompt
from studio.schemas import Storyboard

storyboarder = Agent(
    deps_type=StudioDeps,
    output_type=Storyboard,
    instructions=load_prompt("storyboarder"),
    retries=3,
    name="storyboarder",
)


@storyboarder.instructions
def context(ctx: RunContext[StudioDeps]) -> str:
    assert ctx.deps.script is not None, "Storyboarder precisa de um roteiro"
    return "\n\n".join(filter(None, [
        ctx.deps.client.as_prompt(),
        ctx.deps.briefing_prompt(),
        ctx.deps.series_prompt(),
        ctx.deps.style.as_prompt() if ctx.deps.style else "",
        "## Roteiro aprovado (JSON)",
        ctx.deps.script.model_dump_json(indent=1),
        ctx.deps.revision_prompt(),
    ]))


@storyboarder.output_validator
def validate_storyboard(ctx: RunContext[StudioDeps], board: Storyboard) -> Storyboard:
    script = ctx.deps.script
    problems = []

    expected = [line.id for line in script.all_lines()]
    used = [lid for shot in board.shots for lid in shot.line_ids]
    missing = [lid for lid in expected if lid not in used]
    unknown = [lid for lid in used if lid not in expected]
    duplicated = sorted({lid for lid in used if used.count(lid) > 1})
    if missing:
        problems.append(f"Falas sem shot: {missing}. Toda fala precisa estar em exatamente um shot.")
    if unknown:
        problems.append(f"IDs de fala inexistentes: {unknown}.")
    if duplicated:
        problems.append(f"Falas repetidas em mais de um shot: {duplicated}.")
    if not missing and not unknown and not duplicated and used != expected:
        problems.append("As falas estão fora de ordem; os shots devem seguir a ordem do roteiro.")

    names = {c.name for c in script.characters}
    for shot in board.shots:
        extra = [n for n in shot.characters if n not in names]
        if extra:
            problems.append(f"Shot {shot.number}: personagens desconhecidos {extra}.")

    if board.shots and board.shots[0].transition_in != "cut":
        problems.append("O primeiro shot deve ter transition_in = 'cut'.")

    problems += visual_setup_problems(ctx.deps, board)

    if problems:
        raise ModelRetry("Corrija o storyboard:\n- " + "\n- ".join(problems))

    for i, shot in enumerate(board.shots, start=1):
        shot.number = i
    return board


def visual_setup_problems(deps: StudioDeps, board: Storyboard) -> list[str]:
    """Plantação visual que não aparece na imagem não foi plantada: cada uso visual do roteiro
    precisa de um shot da mesma cena com o id em `setup_ids`."""
    script = deps.script
    used = {u.setup_id for u in script.setups}
    problems = []
    for shot in board.shots:
        if extra := [i for i in shot.setup_ids if i not in used]:
            problems.append(f"Shot {shot.number}: setup_ids {extra} não estão nos setups do roteiro.")
    if not deps.series:
        return problems      # sem bíblia não se sabe se a plantação é visual ou falada
    for u in script.setups:
        setup = deps.series.setup(u.setup_id)
        if not setup or setup.how != "visual":
            continue
        if not any(u.setup_id in sh.setup_ids and sh.scene_number == u.scene for sh in board.shots):
            problems.append(f"A plantação visual [{u.setup_id}] ({setup.what}) precisa aparecer em quadro "
                            f"num shot da cena {u.scene} ({u.action}: {u.how}). Mostre no image_prompt, de "
                            "preferência em close ou detalhe, e coloque o id em setup_ids.")
    return problems


async def run(deps: StudioDeps):
    return await storyboarder.run(
        "Crie o storyboard do roteiro aprovado.", deps=deps, model=creative_model(deps)
    )
