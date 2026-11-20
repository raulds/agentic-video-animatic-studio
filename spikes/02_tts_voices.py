"""Teste 2 — Vozes em PT-BR com o Gemini TTS.

Perguntas: soa natural em português? As vozes de narrador e personagens se
diferenciam bem? As indicações de emoção funcionam?

Testa duas abordagens:
  A) uma chamada por fala (como o estúdio vai fazer: permite refazer uma fala e medir a duração)
  B) o diálogo inteiro numa chamada multi-speaker (para comparar naturalidade)

Uso:
    uv run spikes/02_tts_voices.py

Saída: data/spikes/02_tts/
    line_XX_<speaker>.wav   falas individuais (abordagem A)
    dialogue_multispeaker.wav  diálogo completo (abordagem B)
    lines.json              manifesto com texto, voz e duração (usado pelo teste 3)

Vozes disponíveis (algumas): Kore, Puck, Charon, Aoede, Fenrir, Leda, Orus, Zephyr.
Ouça e troque em VOICES até achar as que combinam com cada personagem.
"""

import json
import re
import time
import wave

from google.genai import types

from common import gemini_client, out_dir, settings

VOICES = {
    "Narrador": "Charon",
    "Lia": "Leda",
    "Bruno": "Puck",
}

# (personagem, indicação de emoção, texto)
LINES = [
    ("Narrador", "em tom misterioso e calmo, como num trailer", "Faltavam três dias para a prova. E a Lia ainda não tinha aberto o livro."),
    ("Lia", "desesperada, falando rápido", "Três dias?! Não dá tempo de revisar tudo isso!"),
    ("Bruno", "tranquilo e divertido", "Calma, Lia. Você não precisa revisar tudo. Precisa revisar do jeito certo."),
    ("Lia", "desconfiada", "Do jeito certo? Como assim?"),
    ("Narrador", "animado, ritmo crescente", "E foi aí que tudo mudou."),
]


def pcm_to_wav(path, pcm: bytes, rate: int) -> float:
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(pcm)
    return len(pcm) / 2 / rate


def extract_audio(response) -> tuple[bytes, int]:
    part = response.candidates[0].content.parts[0]
    match = re.search(r"rate=(\d+)", part.inline_data.mime_type or "")
    return part.inline_data.data, int(match.group(1)) if match else 24000


def voice(name: str) -> types.VoiceConfig:
    return types.VoiceConfig(prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=name))


def main() -> None:
    client = gemini_client()
    out = out_dir("02_tts")
    print(f"Modelo: {settings.tts_model}")

    # A) Uma chamada por fala
    manifest = []
    for i, (speaker, emotion, text) in enumerate(LINES, start=1):
        print(f"Fala {i}/{len(LINES)} ({speaker} / {VOICES[speaker]})...")
        start = time.perf_counter()
        response = client.models.generate_content(
            model=settings.tts_model,
            contents=f"Fale em português do Brasil, {emotion}: {text}",
            config=types.GenerateContentConfig(
                response_modalities=["AUDIO"],
                speech_config=types.SpeechConfig(voice_config=voice(VOICES[speaker])),
            ),
        )
        pcm, rate = extract_audio(response)
        path = out / f"line_{i:02d}_{speaker.lower()}.wav"
        duration = pcm_to_wav(path, pcm, rate)
        print(f"  ok: {duration:.2f}s de áudio em {time.perf_counter() - start:.1f}s")
        manifest.append({"speaker": speaker, "voice": VOICES[speaker], "text": text,
                         "path": path.name, "duration_s": round(duration, 3)})

    (out / "lines.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2))

    # B) Diálogo multi-speaker numa chamada só (o limite atual é de 2 vozes por chamada)
    print("Diálogo multi-speaker (Lia + Bruno)...")
    dialogue = "\n".join(f"{s}: {t}" for s, _, t in LINES if s in ("Lia", "Bruno"))
    response = client.models.generate_content(
        model=settings.tts_model,
        contents=f"Leia este diálogo em português do Brasil, de forma natural e expressiva:\n{dialogue}",
        config=types.GenerateContentConfig(
            response_modalities=["AUDIO"],
            speech_config=types.SpeechConfig(
                multi_speaker_voice_config=types.MultiSpeakerVoiceConfig(
                    speaker_voice_configs=[
                        types.SpeakerVoiceConfig(speaker="Lia", voice_config=voice(VOICES["Lia"])),
                        types.SpeakerVoiceConfig(speaker="Bruno", voice_config=voice(VOICES["Bruno"])),
                    ]
                )
            ),
        ),
    )
    pcm, rate = extract_audio(response)
    duration = pcm_to_wav(out / "dialogue_multispeaker.wav", pcm, rate)
    print(f"  ok: {duration:.2f}s")

    print(f"\nPronto. Ouça os arquivos em: {out}")
    print("Avalie: sotaque brasileiro, naturalidade, emoção, diferença entre as vozes, A vs B.")


if __name__ == "__main__":
    main()
