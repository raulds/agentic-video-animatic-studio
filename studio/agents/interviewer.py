"""Agente Estrategista (o antigo Entrevistador): conversa com o usuário para preencher a ficha da história (StorySheet).

Roda uma vez por resposta do usuário, com o histórico da conversa (`message_history`). A ficha atual
vai nas instruções a cada rodada, e o validador junta a ficha nova com a anterior: o que o agente
devolver vazio não apaga o que já estava decidido. Quem decide se a ficha está completa é o código
(`StorySheet.missing`), não o modelo.

A saída é JSON nativo do modelo (NativeOutput), e não uma chamada de ferramenta: assim o texto chega
aos poucos e a interface mostra a mensagem enquanto ela é escrita (`event_stream_handler`).
"""

from dataclasses import dataclass

from pydantic_ai import Agent, ModelRetry, NativeOutput, RunContext
from pydantic_ai.messages import ModelMessage, ModelRequest, ModelResponse, TextPart, UserPromptPart

from studio.llm import load_prompt, writer_model
from studio.schemas import ClientProfile
from studio.schemas.interview import LABELS, InterviewTurn, StorySheet


@dataclass
class InterviewDeps:
    client: ClientProfile
    sheet: StorySheet


interviewer = Agent(
    deps_type=InterviewDeps,
    output_type=NativeOutput(InterviewTurn),
    instructions=load_prompt("interviewer"),
    retries=2,
    name="interviewer",
)


@interviewer.instructions
def context(ctx: RunContext[InterviewDeps]) -> str:
    return "\n\n".join([ctx.deps.client.as_prompt(), ctx.deps.sheet.as_prompt()])


@interviewer.output_validator
def validate(ctx: RunContext[InterviewDeps], turn: InterviewTurn) -> InterviewTurn:
    if ctx.partial_output:
        return turn
    if not turn.message.strip():
        raise ModelRetry("Escreva a mensagem para o usuário em `message`.")
    sheet = ctx.deps.sheet.merge(turn.sheet)
    ctx.deps.sheet = sheet     # se esta saída for recusada, o que ela já registrou não se perde na nova tentativa
    if turn.ready and (missing := sheet.missing()):
        raise ModelRetry("A ficha ainda não está completa. Faltam: " + "; ".join(LABELS[f] for f in missing)
                         + ". Use ready=false e pergunte sobre o próximo item que falta.")
    options = [o.strip() for o in turn.options if o.strip()][:4]
    return turn.model_copy(update={"sheet": sheet, "options": [] if turn.ready else options})


def is_legacy(history: list[ModelMessage]) -> bool:
    """Histórico do tempo em que a saída era uma ferramenta (final_result): não serve para NativeOutput."""
    return any(getattr(p, "tool_name", None) == "final_result" for m in history for p in m.parts)


def history_from_transcript(transcript: list[dict]) -> list[ModelMessage]:
    """Remonta o histórico só com a conversa (a ficha atual vai nas instruções de qualquer jeito)."""
    out: list[ModelMessage] = []
    for item in transcript:
        if item["role"] == "user":
            out.append(ModelRequest(parts=[UserPromptPart(item["text"])]))
        else:
            out.append(ModelResponse(parts=[TextPart(InterviewTurn(
                message=item["text"], options=item.get("options") or [], sheet=StorySheet(),
                ready=False).model_dump_json())]))
    return out


async def run(deps: InterviewDeps, user_message: str, history: list[ModelMessage] | None, event_stream_handler=None):
    return await interviewer.run(user_message, deps=deps, message_history=history or None,
                                 model=writer_model(deps), event_stream_handler=event_stream_handler)
