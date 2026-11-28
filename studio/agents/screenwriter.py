"""Agente Roteirista: briefing + perfil do cliente → Script."""

import re

from pydantic_ai import Agent, ModelRetry, RunContext

from studio.agents.deps import StudioDeps
from studio.llm import load_prompt, writer_model
from studio.schemas import Script
from studio.schemas.story import EXACT_SCRIPT_RANGE, NARRATOR, WORDS_PER_SECOND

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

    if problem := duration_problem(ctx.deps.briefing, script.estimated_duration_s()):
        problems.append(problem)

    problems += setup_problems(ctx.deps, script)
    problems += question_problems(ctx.deps, script)

    if problems:
        raise ModelRetry("Corrija o roteiro:\n- " + "\n- ".join(problems))

    script.assign_line_ids()
    return script


def duration_window(briefing) -> tuple[float, float]:
    """Faixa aceita para a estimativa do roteiro, em segundos."""
    target = briefing.target_duration_s
    if briefing.exact_duration:
        return target * EXACT_SCRIPT_RANGE[0], target * EXACT_SCRIPT_RANGE[1]
    return target * (1 - DURATION_TOLERANCE), target * (1 + DURATION_TOLERANCE)


def duration_problem(briefing, estimated: float) -> str:
    low, high = duration_window(briefing)
    if low <= estimated <= high:
        return ""
    target = briefing.target_duration_s
    aim = (low + high) / 2
    words = round(abs(aim - estimated) * WORDS_PER_SECOND)
    if estimated > high:
        how = f"Encurte o roteiro: tire cerca de {words} palavras de fala (ou falas inteiras)."
    else:
        how = (f"Desenvolva mais: acrescente cerca de {words} palavras de fala, com falas novas ou uma cena a "
               "mais no caso do capítulo, sem mudar o que já está decidido.")
    exact = (f" O vídeo vai fechar em exatamente {target}s: a fala precisa somar entre {low:.0f}s e {high:.0f}s "
             "(a edição completa o resto com pausas)." if briefing.exact_duration else "")
    return f"Duração estimada {estimated:.0f}s, mas o alvo é {target}s.{exact} {how}"


LETTER = re.compile(r"\b([ABC])\b")


def question_problems(deps: StudioDeps, script: Script) -> list[str]:
    """Modo pergunta: abre com a resposta do anterior e termina na decisão em aberto (A, B ou C)."""
    if not deps.question_mode():
        return []
    problems = []
    if deps.previous_question and not script.resolves_previous.strip():
        problems.append("Abra com a resposta da pergunta do capítulo anterior e registre em resolves_previous "
                        "como a abertura mostra o que ela escolheu e o que aconteceu.")
    q = script.final_question
    if deps.last_chapter():
        if q is not None:
            problems.append("Este é o último capítulo: feche a temporada sem pergunta nova (final_question vazio).")
        return problems
    if q is None:
        return problems + ["Termine na decisão em aberto e preencha final_question (3 opções, a certa, a "
                           "escolha dela, a consequência e o gabarito em uma frase)."]
    if len(q.options) != 3:
        problems.append(f"final_question.options precisa de exatamente 3 opções (veio {len(q.options)}).")
    right = deps.series.chapter(deps.chapter).protagonist_right
    if right is True and q.protagonist_choice != q.answer:
        problems.append("A bíblia diz que ela ACERTA esta decisão: protagonist_choice precisa ser igual a answer.")
    if right is False and q.protagonist_choice == q.answer:
        problems.append("A bíblia diz que ela ERRA esta decisão: protagonist_choice precisa ser um distrator.")
    lines = script.all_lines()
    if not lines or lines[-1].speaker != NARRATOR:
        problems.append("A última fala é do Narrador, perguntando o que ela faz: A, B ou C.")
    elif set(LETTER.findall(" ".join(ln.subtitle for ln in lines[-2:]))) != {"A", "B", "C"}:
        problems.append("Na pergunta final, o Narrador diz as opções com as letras A, B e C.")
    return problems


def setup_problems(deps: StudioDeps, script: Script) -> list[str]:
    """As plantações que a bíblia pede para este capítulo (ou o conceito, numa história sem bíblia)
    precisam estar no roteiro e registradas em `setups`."""
    problems = []
    scenes = {s.number for s in script.scenes}
    for u in script.setups:
        if u.scene not in scenes:
            problems.append(f"setups: [{u.setup_id}] aponta para a cena {u.scene}, que não existe.")
    done = {(u.setup_id, u.action) for u in script.setups}

    if deps.series and deps.chapter:
        known = {s.id for s in deps.series.setups}
        if unknown := sorted({u.setup_id for u in script.setups} - known):
            problems.append(f"setups: ids que não estão na bíblia: {unknown}. Use só os ids da bíblia.")
        for action, items in deps.series.setups_for(deps.chapter).items():
            for s in items:
                if (s.id, action) not in done:
                    problems.append(f"A bíblia pede que este capítulo {action.upper()} [{s.id}] ({s.what}). "
                                    f"Faça isso numa cena e registre em setups (action '{action}').")
    elif deps.concept and deps.concept.setup and deps.concept.payoff:
        for action in ("planta", "colhe"):
            if ("principal", action) not in done:
                problems.append(f"O conceito tem uma plantação; registre em setups o '{action}' "
                                "(setup_id 'principal') e a cena onde acontece.")
    return problems


async def run(deps: StudioDeps):
    return await screenwriter.run(
        "Escreva o roteiro a partir do conceito e do briefing.", deps=deps, model=writer_model(deps)
    )
