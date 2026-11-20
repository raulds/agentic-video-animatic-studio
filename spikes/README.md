# Testes de risco (spikes)

Scripts descartáveis para validar as três partes mais arriscadas do estúdio **antes** de construir a arquitetura. Ver [docs/architecture.md](../docs/architecture.md), seção 15.

## Preparação

```bash
cp .env.example .env    # preencha GEMINI_API_KEY
uv sync
```

As saídas vão para `data/spikes/` (fora do git).

## 1. Consistência de personagem (Nano Banana)

```bash
uv run spikes/01_character_consistency.py
uv run spikes/01_character_consistency.py --model gemini-3-pro-image-preview   # comparar com o Pro
```

Abra `contact_sheet.png`. **Passa se:** rosto, cabelo, óculos, roupa e cores da Lia se mantêm nas 5 cenas, e o estilo é o mesmo em todas.

## 2. Vozes PT-BR (Gemini TTS)

> **Desatualizado:** este script usa a API antiga (`generate_content` + `SpeechConfig`), que o Gemini não aceita mais. O jeito atual está em `studio/providers/tts.py` (Interactions API), e a Fase 1 já cobre este teste.

```bash
uv run spikes/02_tts_voices.py
```

Ouça os `.wav`. **Passa se:** o sotaque é brasileiro, a fala soa natural, as emoções aparecem e as três vozes se distinguem. Compare uma chamada por fala (A) com o diálogo multi-speaker (B).

## 3. Render animatic (ffmpeg)

```bash
uv run spikes/03_render_animatic.py
uv run spikes/03_render_animatic.py --format 16:9
```

Funciona sem chave, com placeholders. Se os testes 1 e 2 já rodaram, ele usa as imagens e vozes reais automaticamente. **Passa se:** a câmera é suave, as transições ficam boas, a voz está sincronizada com a imagem, a trilha abaixa quando alguém fala e as legendas são legíveis.

> O ffmpeg padrão do Fedora não tem `libx264`; o script cai para `libopenh264` (qualidade um pouco menor). Para o libx264, instale o ffmpeg do RPM Fusion.

## Registre o resultado

Anote aqui o que passou e o que não passou. Essas respostas fecham decisões da seção 16 do documento de arquitetura.

| Teste | Resultado | Observações |
|---|---|---|
| 1. Personagem | | |
| 2. Vozes | | |
| 3. Render | | |
