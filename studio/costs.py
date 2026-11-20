"""Custo estimado das chamadas à API, a partir da tabela de preços em config."""

from studio.config import settings

AUDIO_TOKENS_PER_SECOND = 25
IMAGE_OUTPUT_TOKENS = 1290


def tokens(model: str, input_tokens: int, output_tokens: int) -> float:
    price_in, price_out = settings.prices.get(model, (0.0, 0.0))
    return (input_tokens * price_in + output_tokens * price_out) / 1_000_000


def tts(text: str, seconds: float) -> float:
    # texto de entrada: ~1 token a cada 4 caracteres
    return tokens(settings.tts_model, len(text) // 4, int(seconds * AUDIO_TOKENS_PER_SECOND))


def brl(usd: float) -> str:
    return reais(usd * settings.usd_brl)


def reais(value: float) -> str:
    return f"R$ {value:.2f}".replace(".", ",")
