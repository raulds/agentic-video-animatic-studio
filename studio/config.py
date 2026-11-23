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

    # Preços (USD por 1M tokens, plano pago, novembro de 2026). Confira em ai.google.dev/gemini-api/docs/pricing
    prices: dict[str, tuple[float, float]] = {
        "gemini-4-hydrogen": (1.50, 7.50),
        "gemini-3.8-flash": (0.75, 3.75),     # dobra em 1º/jan/2027
        "gemini-3.5-flash": (0.75, 3.75),     # não listado; assumido igual ao 3.6/3.8 Flash
        "gemini-3.8-flash-tts": (0.50, 9.00), # saída = áudio, 25 tokens por segundo
        "gemini-2.5-flash-image": (0.30, 30.00),  # saída = imagem, ~1290 tokens (US$ 0,039)
    }
    usd_brl: float = 5.40   # câmbio usado para mostrar o custo em reais (ajuste no .env)

    # Sons: chave gratuita em https://freesound.org/apiv2/apply (opcional; sem ela, só a biblioteca local)
    freesound_api_key: str = ""
    freesound_licenses: list[str] = ["Creative Commons 0"]   # só CC0: sem exigência de crédito

    # Observabilidade: crie um projeto em logfire.pydantic.dev e coloque o token no .env
    logfire_token: str = ""

    # Modo sem custo: agentes com respostas de exemplo, vozes em silêncio e imagens placeholder
    # (STUDIO_FAKE_MODELS=1). Para testar a interface e o fluxo sem chamar o Gemini.
    studio_fake_models: bool = False

    # Interface web (studio web)
    web_host: str = "127.0.0.1"
    web_port: int = 8000
    web_dist: Path = ROOT / "web" / "dist"

    # Limites
    max_job_attempts: int = 3     # tentativas por job (Dramatiq) antes de marcar a história como FAILED
    max_shot_reviews: int = 2     # imagens reprovadas pelo Revisor antes de desistir e avisar o humano
    story_budget_brl: float = 8.0 # teto de gasto por história; ao atingir, a história pausa (studio retry --budget)
    duration_tolerance: float = 0.25   # quanto a fala real pode passar do alvo antes da revisão automática
    max_auto_revisions: int = 2   # revisões automáticas do roteiro por duração

    data_dir: Path = ROOT / "data"
    library_dir: Path = ROOT / "library"     # biblioteca de sons (fora do git)
    clients_dir: Path = ROOT / "clients"
    prompts_dir: Path = ROOT / "studio" / "prompts"


settings = Settings()
