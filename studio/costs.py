"""Custo estimado das chamadas à API, a partir da tabela de preços em config."""

from datetime import date

from studio.config import settings

AUDIO_TOKENS_PER_SECOND = 25
IMAGE_OUTPUT_TOKENS = 1290


def price(model: str, day: date | None = None) -> tuple[float, float]:
    """Preço por 1M tokens (entrada, saída). Aceita nomes com sufixo de versão (ex.: gemini-4-argon-001)
    e troca o preço na data de `price_changes`."""
    known = settings.prices
    name = model if model in known else max((k for k in known if model.startswith(k)), key=len, default="")
    if not name:
        return 0.0, 0.0
    if change := settings.price_changes.get(name):
        since, price_in, price_out = change
        if (day or date.today()) >= date.fromisoformat(since):
            return price_in, price_out
    return known[name]


def tokens(model: str, input_tokens: int, output_tokens: int) -> float:
    price_in, price_out = price(model)
    return (input_tokens * price_in + output_tokens * price_out) / 1_000_000


def image(model: str, input_tokens: int, output_tokens: int, thought_tokens: int = 0) -> float:
    """Imagem: entrada + imagem gerada + o raciocínio dos modelos que pensam antes (Nano Banana Pro)."""
    known = settings.image_thinking_prices
    name = max((k for k in known if model.startswith(k)), key=len, default="")
    return tokens(model, input_tokens, output_tokens) + thought_tokens * known.get(name, 0.0) / 1_000_000


def tts(text: str, seconds: float) -> float:
    # texto de entrada: ~1 token a cada 4 caracteres
    return tokens(settings.tts_model, len(text) // 4, int(seconds * AUDIO_TOKENS_PER_SECOND))


def brl(usd: float) -> str:
    return reais(usd * settings.usd_brl)


def reais(value: float) -> str:
    return f"R$ {value:.2f}".replace(".", ",")
