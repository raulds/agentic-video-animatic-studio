from dataclasses import dataclass

from studio.schemas import Briefing, ClientProfile, FinalQuestion, Script, StoryConcept, StyleBible
from studio.schemas.series import SeriesBible


@dataclass
class StudioDeps:
    """Contexto que todo agente recebe.

    Os agentes não falam com o banco: a task carrega da história os artefatos aprovados
    (blackboard) e entrega aqui. Assim o agente é testável sem infra.
    """

    client: ClientProfile
    briefing: Briefing
    concept: StoryConcept | None = None
    script: Script | None = None
    style: StyleBible | None = None
    # Série: a bíblia e o número do capítulo (None para histórias avulsas)
    series: SeriesBible | None = None
    chapter: int | None = None
    fixed_voices: dict[str, str] | None = None     # vozes já fixadas pela série (falante → voz)
    previously: str = ""     # série: resumo dos capítulos anteriores já aprovados
    previous_question: FinalQuestion | None = None   # modo pergunta: a pergunta do capítulo anterior
    # Revisão: a versão anterior do artefato (JSON) e o feedback humano sobre ela.
    previous: str | None = None
    feedback: str | None = None

    def briefing_prompt(self) -> str:
        b = self.briefing
        return "\n".join(filter(None, [
            "## Briefing",
            f"Ideia: {b.idea}",
            f"Plataforma: {b.platform} | Formato: {b.format} | Duração alvo: {b.duration_label()}",
            (f"Duração exata: o vídeo final fecha em exatamente {b.target_duration_s}s. Escreva fala para "
             f"cerca de 90% a 100% disso, nunca mais: a edição completa com pausas, e cortar depois "
             "obriga a regravar as vozes." if b.exact_duration else ""),
            f"Observações: {b.notes}" if b.notes else "",
            "\n" + b.question.as_prompt() if b.question else "",
        ]))

    def series_prompt(self) -> str:
        if not self.series:
            return ""
        parts = [self.series.as_prompt(self.chapter)]
        if self.question_mode():
            parts.append(self.question_prompt())
        if self.previously:
            parts.append("## O que já aconteceu (roteiros aprovados dos capítulos anteriores)\n"
                         + self.previously + "\n\nNão contradiga nada disso. Pode (e deve) fazer "
                         "referência ao que o público já viu, mas sem depender disso para entender.")
        return "\n\n".join(parts)

    def question_mode(self) -> bool:
        return bool(self.series and self.chapter and self.series.episode_mode == "pergunta"
                    and len(self.series.chapters) > 1)

    def last_chapter(self) -> bool:
        return bool(self.series and self.chapter == len(self.series.chapters))

    def question_prompt(self) -> str:
        """Modo pergunta: a resposta que abre o capítulo e a pergunta com que ele termina."""
        parts = []
        if q := self.previous_question:
            parts.append(q.as_prompt("A pergunta do capítulo anterior: abra com a resposta")
                         + "\nMostre na ação o que ela escolheu e o que aconteceu (registre em "
                         "resolves_previous); o gabarito em uma fala. Quem chegou agora precisa entender.")
        elif self.chapter and self.chapter > 1:
            parts.append("O capítulo anterior não terminou em pergunta: abra direto no novo caso.")
        if self.last_chapter():
            parts.append("Este é o último capítulo: não termine em pergunta nova (final_question vazio).")
        else:
            outline = self.series.chapter(self.chapter)
            right = outline.protagonist_right
            parts.append("\n".join(filter(None, [
                "## A pergunta deste capítulo",
                "Termine na decisão em aberto: a última fala é o Narrador dizendo as 3 opções como A, B e C e "
                "perguntando o que ela faz. Registre em final_question (opções na ordem A, B, C; a letra certa; "
                "a letra que ela escolhe, revelada só no próximo capítulo; a consequência; o gabarito em uma "
                "frase). Nunca revele a resposta neste capítulo.",
                f"Na abertura do próximo capítulo ela {'ACERTA (protagonist_choice = answer)' if right else 'ERRA (protagonist_choice = um distrator)'}."
                if right is not None else "",
                "As opções saem da questão-alvo (o gabarito e os 2 distratores mais tentadores)."
                if self.briefing.question else
                "Sem questão-alvo: monte as opções pelo tema, só com conduta consagrada e sem dose.",
            ])))
        return "\n\n".join(parts)

    def revision_prompt(self) -> str:
        if not self.feedback:
            return ""
        return "\n".join([
            "## Revisão",
            "Você já entregou uma versão. O responsável pela história pediu mudanças. Aplique o feedback "
            "com cuidado e mantenha tudo o que não foi criticado.",
            f"Feedback: {self.feedback}",
            "Versão anterior (JSON):",
            self.previous or "(indisponível)",
        ])
