# Revisio Studio

Estúdio agêntico que cria histórias em vídeo no formato animatic para Instagram e YouTube.
Arquitetura: [docs/architecture.md](docs/architecture.md).

## Preparação

```bash
cp .env.example .env    # preencha GEMINI_API_KEY
uv sync
```

Também precisa do `ffmpeg` (com libass) e da fonte Noto Sans.

## Fase 0: ideia → roteiro → storyboard

```bash
uv run python -m studio.phase0 --idea "sua ideia" --duration 40
```

Cria `data/stories/<data>-<slug>/` com `script.md` (para ler), `script.json` e `storyboard.json`.
Para refazer só o storyboard: `--resume data/stories/<pasta>`.

## Fase 1: storyboard → vozes, imagens e vídeo

```bash
uv run python -m studio.phase1 data/stories/<pasta>                        # imagens Nano Banana
uv run python -m studio.phase1 data/stories/<pasta> --images placeholder   # sem cota de imagem
```

A Fase 1 é idempotente e reaproveita tudo que já existe na pasta da história. Para refazer só uma parte:

| Para refazer | Apague e rode de novo |
|---|---|
| uma fala | `audio/line_<id>.wav` |
| uma imagem | `shots/shot_XX.png` |
| todas as imagens (ex.: placeholder → Nano Banana) | a pasta `shots/` |
| as vozes escolhidas | `casting.json` (ou edite as vozes nele e apague `audio/`) |

O perfil de marca do cliente fica em `clients/<cliente>.toml`.

## Agentes

| Agente | Arquivo | Saída |
|---|---|---|
| Roteirista | `studio/agents/screenwriter.py` | `Script` |
| Storyboarder | `studio/agents/storyboarder.py` | `Storyboard` |
| Escalação de vozes | `studio/agents/casting.py` | `Casting` |

Os prompts ficam em `studio/prompts/` e os modelos em `.env`/`studio/config.py`.
