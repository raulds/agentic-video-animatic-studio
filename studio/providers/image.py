"""Imagem: Nano Banana (Gemini) com imagens de referência, ou placeholder de storyboard."""

import subprocess
import textwrap
import threading
from io import BytesIO
from pathlib import Path

from google import genai
from google.genai import errors, types
from PIL import Image, ImageDraw, ImageFont

from studio.config import settings


class ImageQuotaError(RuntimeError):
    """Sem cota para gerar imagens (ex.: plano gratuito tem limite 0 para modelos de imagem)."""


_lock = threading.Lock()
_instance: genai.Client | None = None


def _client() -> genai.Client:
    global _instance
    with _lock:   # ver providers/tts.py: evita clientes duplicados entre threads
        if _instance is None:
            _instance = genai.Client(api_key=settings.gemini_api_key, http_options={"timeout": 180_000})
        return _instance


class Generated:
    """Imagem gerada + tokens usados (para o custo)."""

    def __init__(self, image: Image.Image, input_tokens: int, output_tokens: int):
        self.image, self.input_tokens, self.output_tokens = image, input_tokens, output_tokens


def generate(prompt: str, references: list[Path], aspect_ratio: str) -> Generated:
    contents: list = [Image.open(p) for p in references]
    contents.append(prompt)
    try:
        response = _client().models.generate_content(
            model=settings.image_model,
            contents=contents,
            config=types.GenerateContentConfig(
                response_modalities=["IMAGE"],
                image_config=types.ImageConfig(aspect_ratio=aspect_ratio),
            ),
        )
    except errors.ClientError as e:
        if e.code == 429:
            raise ImageQuotaError(
                f"Sem cota de imagem para {settings.image_model}. O plano gratuito não gera imagens: "
                "ative o faturamento no Google AI Studio ou use --images placeholder."
            ) from e
        raise
    usage = response.usage_metadata
    for part in response.candidates[0].content.parts:
        if part.inline_data and part.inline_data.data:
            return Generated(Image.open(BytesIO(part.inline_data.data)).convert("RGB"),
                             (usage and usage.prompt_token_count) or 0,
                             (usage and usage.candidates_token_count) or 1290)
    raise RuntimeError(f"Nenhuma imagem na resposta: {response.text!r}")


def _font(size: int) -> ImageFont.FreeTypeFont:
    """Noto Sans do sistema (tem acentos); a fonte padrão do Pillow não tem."""
    try:
        path = subprocess.run(["fc-match", "-f", "%{file}", "Noto Sans"],
                              capture_output=True, text=True).stdout.strip()
        return ImageFont.truetype(path, size)
    except (OSError, FileNotFoundError):
        return ImageFont.load_default(size=size)


def placeholder(title: str, prompt: str, size: tuple[int, int], seed: int = 0) -> Image.Image:
    """Cartão de storyboard: número do shot e o prompt, sobre um fundo com grade."""
    palettes = [("#16324f", "#2a6f97"), ("#5a189a", "#9d4edd"), ("#1b4332", "#40916c"),
                ("#7f4f24", "#b08968"), ("#6a040f", "#d00000"), ("#003049", "#669bbc")]
    top, bottom = (Image.new("RGB", (1, 1), c).getpixel((0, 0)) for c in palettes[seed % len(palettes)])
    w, h = size
    im = Image.new("RGB", size)
    draw = ImageDraw.Draw(im)
    for y in range(h):
        f = y / h
        draw.line([(0, y), (w, y)], fill=tuple(int(top[c] + (bottom[c] - top[c]) * f) for c in range(3)))
    for gx in range(0, w, 120):
        draw.line([(gx, 0), (gx, h)], fill=(255, 255, 255), width=1)
    for gy in range(0, h, 120):
        draw.line([(0, gy), (w, gy)], fill=(255, 255, 255), width=1)

    title_font = _font(w // 9)
    body_font = _font(w // 30)
    draw.text((w / 2, h * 0.2), title, font=title_font, fill="white", anchor="mm",
              stroke_width=5, stroke_fill="black")
    wrapped = textwrap.fill(prompt, width=34 if h > w else 60)
    draw.multiline_text((w / 2, h * 0.47), wrapped, font=body_font, fill="white", anchor="mm",
                        align="center", spacing=10, stroke_width=3, stroke_fill="black")
    return im
