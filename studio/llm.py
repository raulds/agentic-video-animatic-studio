from pydantic_ai.models.fallback import FallbackModel
from pydantic_ai.models.google import GoogleModel
from pydantic_ai.providers.google import GoogleProvider

from studio.config import settings


def _provider() -> GoogleProvider:
    # Sem cache: cada task roda o agente no seu próprio event loop (asyncio.run), e um cliente
    # HTTP assíncrono não pode ser reaproveitado entre loops.
    if not settings.gemini_api_key:
        raise RuntimeError("GEMINI_API_KEY não definida no .env")
    return GoogleProvider(api_key=settings.gemini_api_key)


def _with_fallbacks(names: list[str], deps):
    """Modelo principal com reserva: se o principal der erro (ex.: 503 de alta demanda), tenta o próximo.

    `deps` só é usado no modo sem custo, para o modelo falso montar uma saída coerente com o contexto.
    """
    if settings.studio_fake_models:
        from studio import fakes
        return fakes.model(deps)
    unique = list(dict.fromkeys(names))     # sem repetir um modelo que já é o principal
    return FallbackModel(*[GoogleModel(name, provider=_provider()) for name in unique])


def writer_model(deps=None):
    """Escrita (o que decide se a história prende): Estrategista, Roteirista da Série, Showrunner, Roteirista."""
    return _with_fallbacks([settings.writer_model, *settings.writer_fallbacks], deps)


def creative_model(deps=None):
    """Visual (descrições de imagem e conferência): Storyboarder, Diretor de Arte, Revisor."""
    return _with_fallbacks([settings.creative_model, *settings.creative_fallbacks], deps)


def fast_model(deps=None):
    """Rápido e barato (tarefas simples): Escalação, Sonoplasta."""
    return _with_fallbacks([settings.fast_model, *settings.fast_fallbacks], deps)


def load_prompt(name: str) -> str:
    return (settings.prompts_dir / f"{name}.md").read_text(encoding="utf-8")
