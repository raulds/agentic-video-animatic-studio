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


def creative_model(deps=None):
    """Modelo principal com reserva: se o principal der erro (ex.: 503 de alta demanda), tenta o próximo.

    `deps` só é usado no modo sem custo, para o modelo falso montar uma saída coerente com o contexto.
    """
    if settings.studio_fake_models:
        from studio import fakes
        return fakes.model(deps)
    models = [GoogleModel(name, provider=_provider())
              for name in [settings.creative_model, *settings.creative_fallbacks]]
    return FallbackModel(*models)


def fast_model(deps=None):
    if settings.studio_fake_models:
        from studio import fakes
        return fakes.model(deps)
    return GoogleModel(settings.fast_model, provider=_provider())


def load_prompt(name: str) -> str:
    return (settings.prompts_dir / f"{name}.md").read_text(encoding="utf-8")
