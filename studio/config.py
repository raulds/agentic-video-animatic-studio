from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    gemini_api_key: str = ""

    # Nomes de modelo mudam com frequência: ficam em configuração, nunca no código.
    creative_model: str = "gemini-4-hydrogen"   # roteiro, storyboard (qualidade)
    creative_fallbacks: list[str] = ["gemini-3.8-flash", "gemini-3.5-flash"]
    fast_model: str = "gemini-3.8-flash"     # tarefas simples (velocidade/custo)
    image_model: str = "gemini-2.5-flash-image"
    tts_model: str = "gemini-3.8-flash-tts"

    # Infra (ver compose.yaml)
    database_url: str = "postgresql+psycopg://studio:studio@localhost:5432/studio"
    redis_url: str = "redis://localhost:6379/0"
    events_stream: str = "studio.events"

    # Limites
    max_job_attempts: int = 3     # tentativas por job (Dramatiq) antes de marcar a história como FAILED

    data_dir: Path = ROOT / "data"
    clients_dir: Path = ROOT / "clients"
    prompts_dir: Path = ROOT / "studio" / "prompts"


settings = Settings()
