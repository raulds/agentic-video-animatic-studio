"""Configuração compartilhada pelos testes de risco (spikes).

Código descartável: serve para responder perguntas, não para ir para produção.
"""

import sys
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "data" / "spikes"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    gemini_api_key: str = ""
    image_model: str = "gemini-2.5-flash-image"
    tts_model: str = "gemini-2.5-flash-preview-tts"


settings = Settings()


def out_dir(name: str) -> Path:
    path = OUT_DIR / name
    path.mkdir(parents=True, exist_ok=True)
    return path


def gemini_client():
    if not settings.gemini_api_key:
        sys.exit("GEMINI_API_KEY não definida. Copie .env.example para .env e preencha a chave.")
    from google import genai

    return genai.Client(api_key=settings.gemini_api_key)
