# Revisio Studio

Estúdio agêntico que cria histórias em vídeo no formato animatic para Instagram e YouTube.
Arquitetura: [docs/architecture.md](docs/architecture.md).

## Preparação

```bash
cp .env.example .env          # preencha GEMINI_API_KEY (imagens exigem faturamento ativo)
uv sync
podman-compose up -d          # Postgres + Redis (ou: docker compose up -d)
uv run alembic upgrade head   # cria as tabelas
```

Também precisa do `ffmpeg` (com libass) e da fonte Noto Sans.

## Rodando

Num terminal, suba os workers e o orquestrador:

```bash
uv run studio up
```

Em outro, crie uma história e acompanhe:

```bash
uv run studio new --idea "sua ideia" --duration 40
uv run studio watch <id>      # eventos ao vivo
uv run studio status <id>     # etapa, jobs, versões, tokens, caminho do vídeo
```

`<id>` aceita os 8 primeiros caracteres. Use `--images placeholder` para testar sem gastar com imagens.

## Pipeline

```
Conceito → Roteiro ⏸ → Arte ⏸ → Storyboard → Produção → Edição → Render ⏸ → Pronto
```

Nas etapas com ⏸ a história para e espera você:

| Comando | O que faz |
|---|---|
| `studio show <id> script` (ou `concept`, `art`, `storyboard`, `casting`, `video`) | Mostra o artefato |
| `studio approve <id>` | Aprova e segue para a próxima etapa |
| `studio revise <id> "feedback"` | Nova versão do roteiro ou da arte, com o seu feedback |
| `studio redo <id> shot:7` | Refaz uma imagem (ou `line:2.1`, `ref:Bia`) e depois a edição e o render |
| `studio retry <id>` | Retoma depois de uma falha |

Nada é sobrescrito: cada artefato e cada asset ganha uma nova versão no Postgres, e os arquivos ficam em `data/stories/<id>/` com sufixo `_vN`.

## Como funciona

- **Agentes** (Pydantic AI, `studio/agents/`) só tomam decisões criativas e devolvem artefatos validados.
- **Orquestrador** (`studio/pipeline/orchestrator.py`): máquina de estados que lê o estado no Postgres e enfileira só o que falta. É idempotente.
- **Workers Dramatiq** (`studio/tasks.py`): filas `agents`, `media.image`, `media.audio` e `render`, com retry para 429/5xx.
- **Eventos** (`studio/events.py`): Redis Streams com consumer groups `orchestrator` e `event-logger` (grava em `event_log`).

| Agente | Arquivo | Saída |
|---|---|---|
| Showrunner | `studio/agents/showrunner.py` | `StoryConcept` |
| Roteirista | `studio/agents/screenwriter.py` | `Script` |
| Diretor de Arte | `studio/agents/art_director.py` | `StyleBible` |
| Storyboarder | `studio/agents/storyboarder.py` | `Storyboard` |
| Escalação de vozes | `studio/agents/casting.py` | `Casting` |

Os prompts ficam em `studio/prompts/`, os modelos em `.env`/`studio/config.py` e o perfil de cada cliente em `clients/<cliente>.toml`.
Para processos separados (produção): `uv run studio worker` e `uv run studio orchestrator`.
