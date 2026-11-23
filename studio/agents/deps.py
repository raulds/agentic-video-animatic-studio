from dataclasses import dataclass

from studio.schemas import Briefing, ClientProfile, Script, StoryConcept, StyleBible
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
    # Revisão: a versão anterior do artefato (JSON) e o feedback humano sobre ela.
    previous: str | None = None
    feedback: str | None = None

    def briefing_prompt(self) -> str:
        b = self.briefing
        return "\n".join(filter(None, [
            "## Briefing",
            f"Ideia: {b.idea}",
            f"Plataforma: {b.platform} | Formato: {b.format} | Duração alvo: {b.target_duration_s}s",
            f"Observações: {b.notes}" if b.notes else "",
        ]))

    def series_prompt(self) -> str:
        if not self.series:
            return ""
        parts = [self.series.as_prompt(self.chapter)]
        if self.previously:
            parts.append("## O que já aconteceu (roteiros aprovados dos capítulos anteriores)\n"
                         + self.previously + "\n\nNão contradiga nada disso. Pode (e deve) fazer "
                         "referência ao que o público já viu, mas sem depender disso para entender.")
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
