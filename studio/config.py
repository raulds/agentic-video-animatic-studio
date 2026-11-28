from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    gemini_api_key: str = ""

    # Nomes de modelo mudam com frequência: ficam em configuração, nunca no código.
    # Três grupos de agentes (ver studio/llm.py):
    writer_model: str = "gemini-4-argon"       # Estrategista, Roteirista da Série, Showrunner, Roteirista,
                                               # Diretor de Arte e Storyboarder
    writer_fallbacks: list[str] = ["gemini-4-hydrogen", "gemini-3.8-flash"]
    creative_model: str = "gemini-4-hydrogen"  # Revisor (olha cada imagem gerada)
    creative_fallbacks: list[str] = ["gemini-3.8-flash", "gemini-3.5-flash"]
    fast_model: str = "gemini-3.8-flash"       # rápido: Escalação, Sonoplasta
    fast_fallbacks: list[str] = ["gemini-3.5-flash"]
    image_model: str = "gemini-3-pro-image"    # Nano Banana Pro (o Nano Banana é gemini-2.5-flash-image)
    image_size: str = "2K"   # 1K | 2K | 4K (só modelos 3.x de imagem). No Pro, 1K e 2K custam o mesmo; 4K custa ~80% a mais
    tts_model: str = "gemini-3.8-flash-tts"

    # Infra (ver compose.yaml)
    database_url: str = "postgresql+psycopg://studio:studio@localhost:5432/studio"
    redis_url: str = "redis://localhost:6379/0"
    events_stream: str = "studio.events"

    # Preços (USD por 1M tokens, plano pago, novembro de 2026). Confira em ai.google.dev/gemini-api/docs/pricing
    prices: dict[str, tuple[float, float]] = {
        "gemini-4-argon": (2.00, 10.00),     # promoção até 30/nov/2026 (ver price_changes)
        "gemini-4-hydrogen": (1.50, 7.50),
        "gemini-3.8-flash": (0.75, 3.75),     # dobra em 1º/jan/2027
        "gemini-3.5-flash": (0.75, 3.75),     # não listado; assumido igual ao 3.6/3.8 Flash
        "gemini-3.8-flash-tts": (0.50, 9.00), # saída = áudio, 25 tokens por segundo
        "gemini-2.5-flash-image": (0.30, 30.00),  # saída = imagem, ~1290 tokens (US$ 0,039)
        "gemini-3-pro-image": (2.00, 120.00),     # Nano Banana Pro: 1120 tokens em 1K/2K (US$ 0,134), 2000 em 4K
        "gemini-3.1-flash-image": (0.50, 60.00),  # Nano Banana 2
    }
    # Modelos de imagem que pensam antes de desenhar: preço por 1M tokens de raciocínio (o de imagem fica acima)
    image_thinking_prices: dict[str, float] = {"gemini-3-pro-image": 12.00, "gemini-3.1-flash-image": 3.00}
    # Preço que muda numa data: a partir do dia (inclusive), vale o novo
    price_changes: dict[str, tuple[str, float, float]] = {
        "gemini-4-argon": ("2026-12-01", 4.00, 20.00),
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
    # Duração exata: com as vozes gravadas, o vídeo estimado precisa cair nesta faixa do alvo; fora dela,
    # o roteiro volta para desenvolver ou cortar. Dentro, a edição fecha o tempo exato com pausas.
    ffmpeg_timeout_s: int = 900   # um comando ffmpeg que passar disso é morto (vira erro e o job tenta de novo)
    exact_min_ratio: float = 0.88
    exact_max_ratio: float = 1.04

    data_dir: Path = ROOT / "data"
    library_dir: Path = ROOT / "library"     # biblioteca de sons (fora do git)
    clients_dir: Path = ROOT / "clients"
    default_client: str = "exemplo"          # perfil usado quando o pedido não diz o cliente
    prompts_dir: Path = ROOT / "studio" / "prompts"


settings = Settings()
