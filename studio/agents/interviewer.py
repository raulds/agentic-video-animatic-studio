"""Agente Entrevistador: conversa com o usuário para preencher a ficha da história (StorySheet).

Roda uma vez por resposta do usuário, com o histórico da conversa (`message_history`). A ficha atual
vai nas instruções a cada rodada, e o validador junta a ficha nova com a anterior: o que o agente
devolver vazio não apaga o que já estava decidido. Quem decide se a ficha está completa é o código
(`StorySheet.missing`), não o modelo.
"""

from dataclasses import dataclass

from pydantic_ai import Agent, ModelRetry, RunContext
from pydantic_ai.messages import ModelMessage

from studio.llm import creative_model, load_prompt
from studio.schemas import ClientProfile
from studio.schemas.interview import LABELS, InterviewTurn, StorySheet


@dataclass
class InterviewDeps:
    client: ClientProfile
    sheet: StorySheet


interviewer = Agent(
    deps_type=InterviewDeps,
    output_type=InterviewTurn,
    instructions=load_prompt("interviewer"),
    retries=2,
    name="interviewer",
)


@interviewer.instructions
def context(ctx: RunContext[InterviewDeps]) -> str:
    return "\n\n".join([ctx.deps.client.as_prompt(), ctx.deps.sheet.as_prompt()])


@interviewer.output_validator
def validate(ctx: RunContext[InterviewDeps], turn: InterviewTurn) -> InterviewTurn:
    if not turn.message.strip():
        raise ModelRetry("Escreva a mensagem para o usuário em `message`.")
    sheet = ctx.deps.sheet.merge(turn.sheet)
    ctx.deps.sheet = sheet     # se esta saída for recusada, o que ela já registrou não se perde na nova tentativa
    if turn.ready and (missing := sheet.missing()):
        raise ModelRetry("A ficha ainda não está completa. Faltam: " + "; ".join(LABELS[f] for f in missing)
                         + ". Use ready=false e pergunte sobre o próximo item que falta.")
    options = [o.strip() for o in turn.options if o.strip()][:4]
    return turn.model_copy(update={"sheet": sheet, "options": [] if turn.ready else options})


async def run(deps: InterviewDeps, user_message: str, history: list[ModelMessage] | None):
    return await interviewer.run(user_message, deps=deps, message_history=history or None,
                                 model=creative_model(deps))
