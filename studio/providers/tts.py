"""Voz: Gemini TTS via Interactions API (gemini-3.8-flash-tts).

A emoção vai em `speech_metadata.style`, não no texto: o texto é lido literalmente.
Tags como <sigh>, <laugh>, <short pause> dentro do texto viram sons/pausas.
"""

import base64
import threading

from google import genai

from studio.config import settings

# Vozes prontas do Gemini TTS: (gênero aproximado, característica oficial).
VOICES: dict[str, tuple[str, str]] = {
    "Zephyr": ("F", "Bright"), "Puck": ("M", "Upbeat"), "Charon": ("M", "Informative"),
    "Kore": ("F", "Firm"), "Fenrir": ("M", "Excitable"), "Leda": ("F", "Youthful"),
    "Orus": ("M", "Firm"), "Aoede": ("F", "Breezy"), "Callirrhoe": ("F", "Easy-going"),
    "Autonoe": ("F", "Bright"), "Enceladus": ("M", "Breathy"), "Iapetus": ("M", "Clear"),
    "Umbriel": ("M", "Easy-going"), "Algieba": ("M", "Smooth"), "Despina": ("F", "Smooth"),
    "Erinome": ("F", "Clear"), "Algenib": ("M", "Gravelly"), "Rasalgethi": ("M", "Informative"),
    "Laomedeia": ("F", "Upbeat"), "Achernar": ("F", "Soft"), "Alnilam": ("M", "Firm"),
    "Schedar": ("M", "Even"), "Gacrux": ("F", "Mature"), "Pulcherrima": ("F", "Forward"),
    "Achird": ("M", "Friendly"), "Zubenelgenubi": ("M", "Casual"), "Vindemiatrix": ("F", "Gentle"),
    "Sadachbia": ("M", "Lively"), "Sadaltager": ("M", "Knowledgeable"), "Sulafat": ("F", "Warm"),
}


_lock = threading.Lock()
_instance: genai.Client | None = None


def _client() -> genai.Client:
    # Lock: chamadas em paralelo (threads) não podem criar clientes duplicados; o duplicado
    # descartado é coletado pelo GC e fecha a conexão no meio da requisição.
    global _instance
    with _lock:
        if _instance is None:
            if not settings.gemini_api_key:
                raise RuntimeError("GEMINI_API_KEY não definida no .env")
            _instance = genai.Client(api_key=settings.gemini_api_key,
                                     http_options={"api_version": "v1beta", "timeout": 120_000})
        return _instance


def synthesize(text: str, voice: str, style: str = "") -> bytes:
    """Retorna um WAV (24 kHz, mono, 16 bits)."""
    if settings.studio_fake_models:
        from studio import fakes
        return fakes.silence_wav(text)
    block = {"type": "text", "text": text}
    if style:
        block["annotations"] = [{"type": "speech_metadata", "style": style}]
    interaction = _client().interactions.create(
        model=settings.tts_model,
        input=[{"type": "user_input", "content": [block]}],
        response_format={"type": "audio"},
        generation_config={"speech_config": [{"voice": voice}]},
    )
    return base64.b64decode(interaction.output_audio.data)
