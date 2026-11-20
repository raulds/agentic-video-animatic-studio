"""Logfire: traces de cada agente (prompts, respostas, validações, tokens, tempo).

Sem LOGFIRE_TOKEN no .env, não envia nada. Crie um projeto em https://logfire.pydantic.dev,
gere um "write token" e coloque LOGFIRE_TOKEN=... no .env.
"""

import logfire

from studio.config import settings

_done = False


def setup(service: str) -> None:
    global _done
    if _done:
        return
    _done = True
    logfire.configure(token=settings.logfire_token or None, service_name=f"revisio-studio-{service}",
                      send_to_logfire="if-token-present", console=False)
    logfire.instrument_pydantic_ai()
