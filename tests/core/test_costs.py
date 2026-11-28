"""Preços: nome com sufixo de versão e troca de preço numa data."""

from datetime import date

from studio import costs


def test_price_by_prefix_and_date():
    assert costs.price("gemini-4-argon", date(2026, 11, 30)) == (2.00, 10.00)
    assert costs.price("gemini-4-argon", date(2026, 12, 1)) == (4.00, 20.00)
    assert costs.price("gemini-4-argon-001", date(2026, 11, 30)) == (2.00, 10.00)
    assert costs.price("gemini-3.8-flash-tts") == (0.50, 9.00)          # o mais específico ganha
    assert costs.price("modelo-desconhecido") == (0.0, 0.0)


def test_image_cost_counts_thinking():
    one = costs.image("gemini-3-pro-image", 0, 1120)
    assert round(one, 3) == 0.134
    assert round(costs.image("gemini-3-pro-image", 0, 1120, 1000) - one, 3) == 0.012     # US$ 12/1M
    assert costs.image("gemini-2.5-flash-image", 0, 1290, 500) == costs.tokens("gemini-2.5-flash-image", 0, 1290)


def test_image_size_only_for_3x_models():
    from studio.providers.image import image_config
    assert image_config("gemini-3-pro-image", "9:16").image_size == "2K"
    assert image_config("gemini-2.5-flash-image", "9:16").image_size is None


def test_final_image_skips_thought_drafts():
    from google.genai import types

    from studio.providers.image import final_image

    def part(data: bytes, thought: bool = False):
        return types.Part(inline_data=types.Blob(data=data, mime_type="image/png"), thought=thought)

    response = types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(
        role="model", parts=[part(b"rascunho", thought=True), types.Part(text="ok"), part(b"final")]))])
    assert final_image(response) == b"final"
    assert final_image(types.GenerateContentResponse(candidates=[])) is None
