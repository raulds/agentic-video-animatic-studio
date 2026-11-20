import os

# o aviso do Pydantic AI sobre observabilidade: o estúdio configura o Logfire em studio/observability.py
os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")
