from dataclasses import dataclass

from studio.schemas import Briefing, ClientProfile, Script


@dataclass
class StudioDeps:
    """Contexto que todo agente recebe. Na Fase 2, ganha a sessão do banco e o id da história."""

    client: ClientProfile
    briefing: Briefing
    script: Script | None = None

    def briefing_prompt(self) -> str:
        b = self.briefing
        return "\n".join([
            "## Briefing",
            f"Ideia: {b.idea}",
            f"Plataforma: {b.platform} | Formato: {b.format} | Duração alvo: {b.target_duration_s}s",
            f"Observações: {b.notes}" if b.notes else "",
        ])
