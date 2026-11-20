"""Teste 1 — Consistência de personagem com o Nano Banana.

Pergunta: se eu gerar um personagem e depois pedir cenas diferentes passando a
imagem dele como referência, ele continua reconhecível?

Uso:
    uv run spikes/01_character_consistency.py
    uv run spikes/01_character_consistency.py --model gemini-3-pro-image-preview   # Nano Banana Pro

Saída: data/spikes/01_character/<modelo>/
    reference.png      ficha do personagem
    scene_XX.png       cenas geradas com a referência
    contact_sheet.png  tudo lado a lado, para comparar de uma vez
"""

import argparse
import time
from io import BytesIO

from google.genai import types
from PIL import Image

from common import gemini_client, out_dir, settings

# Edite à vontade: o objetivo é testar o tipo de personagem e estilo que você quer usar.
STYLE = (
    "Estilo: ilustração digital 2D de storyboard/animatic, traço limpo, cores chapadas "
    "com sombreamento suave, iluminação cinematográfica. Sem texto na imagem."
)

CHARACTER = (
    "Lia, estudante brasileira de 22 anos, cabelo cacheado castanho escuro preso num coque "
    "alto, óculos redondos de armação amarela, moletom verde-água com capuz, mochila laranja."
)

REFERENCE_PROMPT = (
    f"Ficha de personagem (character sheet) de {CHARACTER} "
    "Mostre o personagem de corpo inteiro em três vistas: frente, perfil e costas, "
    f"sobre fundo branco liso. {STYLE}"
)

SCENES = [
    "Lia sentada à escrivaninha à noite, iluminada pela luz do notebook, cara de cansada, "
    "pilhas de livros ao redor. Plano médio.",
    "Close-up do rosto de Lia sorrindo surpresa ao olhar para o celular.",
    "Lia correndo pela rua chuvosa segurando a mochila sobre a cabeça. Plano geral.",
    "Lia em uma sala de aula, de costas para a câmera, olhando para o quadro com fórmulas.",
    "Lia comemorando de braços para cima no pátio da faculdade, dia ensolarado, contra-plongée.",
]


def generate(client, contents, aspect_ratio: str) -> tuple[Image.Image, float]:
    start = time.perf_counter()
    response = client.models.generate_content(
        model=settings.image_model,
        contents=contents,
        config=types.GenerateContentConfig(
            response_modalities=["IMAGE"],
            image_config=types.ImageConfig(aspect_ratio=aspect_ratio),
        ),
    )
    elapsed = time.perf_counter() - start
    for part in response.candidates[0].content.parts:
        if part.inline_data and part.inline_data.data:
            return Image.open(BytesIO(part.inline_data.data)), elapsed
    raise RuntimeError(f"Nenhuma imagem na resposta: {response.text!r}")


def contact_sheet(images: list[Image.Image], height: int = 640) -> Image.Image:
    resized = [im.resize((int(im.width * height / im.height), height)) for im in images]
    sheet = Image.new("RGB", (sum(im.width for im in resized) + 10 * (len(resized) - 1), height), "white")
    x = 0
    for im in resized:
        sheet.paste(im, (x, 0))
        x += im.width + 10
    return sheet


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default=settings.image_model)
    args = parser.parse_args()
    settings.image_model = args.model

    client = gemini_client()
    out = out_dir(f"01_character/{args.model}")

    print(f"Modelo: {args.model}")
    print("Gerando ficha de referência...")
    reference, t = generate(client, [REFERENCE_PROMPT], aspect_ratio="16:9")
    reference.save(out / "reference.png")
    print(f"  ok ({t:.1f}s)")

    scenes = []
    for i, scene in enumerate(SCENES, start=1):
        prompt = (
            "Use a imagem anexada como referência EXATA da personagem Lia: mesmo rosto, cabelo, "
            f"óculos, roupas e cores. Cena: {scene} {STYLE} Formato vertical."
        )
        print(f"Cena {i}/{len(SCENES)}...")
        image, t = generate(client, [reference, prompt], aspect_ratio="9:16")
        image.save(out / f"scene_{i:02d}.png")
        scenes.append(image)
        print(f"  ok ({t:.1f}s)")

    contact_sheet([reference, *scenes]).save(out / "contact_sheet.png")
    print(f"\nPronto. Compare em: {out / 'contact_sheet.png'}")
    print("Avalie: rosto, cabelo, óculos, roupa e cores se mantêm? O estilo é o mesmo em todas?")


if __name__ == "__main__":
    main()
