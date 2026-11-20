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

## Séries (vários capítulos)

```bash
uv run studio series new --idea "sua ideia" --chapters 5 --duration 45   # escreve a bíblia da série
uv run studio series show <série>                                         # bíblia e andamento
uv run studio series revise <série> "feedback"                            # nova versão da bíblia
uv run studio series chapter <série> 1                                    # começa o capítulo 1
```

A **bíblia da série** (agente Roteirista da Série) fixa personagens (visual e voz), mundo, tom, direção visual, arco da temporada e o resumo de cada capítulo. Cada capítulo vira uma história normal, com aprovações, revisor, custo e orçamento próprios, e todos os agentes recebem a bíblia mais o resumo do capítulo como contexto.

O que você **aprova** num capítulo vira o **cânone** da série. Ao aprovar o roteiro, as vozes ficam fixas; ao aprovar a arte, ficam fixos o estilo, o visual e a ficha de referência de cada personagem. Os capítulos seguintes herdam tudo isso sem custo, e só personagens novos passam pelos agentes. O cânone aparece em `studio series show`.

## Pipeline

```
Conceito → Roteiro (+ vozes) ⏸ → Arte ⏸ → Storyboard → Produção (+ Revisor) → Edição → Render ⏸ → Pronto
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
| Revisor (QA, multimodal) | `studio/agents/reviewer.py` | `ShotReview` |
| Sonoplasta | `studio/agents/sound_designer.py` | `SoundDesign` |
| Roteirista da Série | `studio/agents/series_writer.py` | `SeriesBible` |

## Sons (efeitos e trilha)

A biblioteca de sons fica em `library/` (fora do git) e no Postgres, e é reaproveitada por todas as histórias. Na produção, o **Sonoplasta** escolhe, só entre os sons da biblioteca, os efeitos de cada shot e a trilha. A trilha repete ou é cortada no tamanho do vídeo e abaixa sozinha quando alguém fala. Sem nenhuma trilha na biblioteca, o vídeo usa a trilha placeholder.

| Comando | O que faz |
|---|---|
| `studio sounds list [--kind sfx\|music] [-q busca]` | Lista a biblioteca |
| `studio sounds add arquivo.mp3 --kind music --description "lo-fi calmo" --license Pixabay` | Importa um som que você baixou |
| `studio sounds fetch "door creak"` | Busca no Freesound (só CC0) e importa |
| `studio show <id> sound` | Mostra o que o Sonoplasta escolheu |
| `studio redo <id> sound` | Refaz a sonoplastia, a edição e o render |

- **Freesound (efeitos, automático):** crie uma conta grátis em freesound.org, gere uma chave em https://freesound.org/apiv2/apply e coloque `FREESOUND_API_KEY=...` no `.env`. A cada história, o estúdio busca em inglês os sons que o storyboard pede e importa só os de licença **CC0** (domínio público, sem exigência de crédito).
- **Trilhas (manual):** baixe faixas da [Pixabay Music](https://pixabay.com/music/), cuja licença permite uso comercial sem crédito, e importe com `studio sounds add`. Uma boa descrição do clima ("lo-fi calmo", "piano divertido") ajuda o Sonoplasta a escolher.
- Todo som importado é normalizado (volume e formato) para soar igual na mixagem. Se algum som exigir crédito (CC BY), o render grava `<vídeo>.creditos.txt` para você colar na legenda do post.

## Qualidade e custo

- **Vozes gravadas na etapa do roteiro:** você aprova o roteiro já sabendo a duração real (`studio show <id> audio` lista os áudios). Se o vídeo estimado passar mais de 25% do alvo, o Roteirista recebe um pedido automático de corte, no máximo 2 vezes.
- **Revisor:** cada imagem de shot é comparada com as fichas dos personagens. Se for reprovada, ele escreve uma descrição corrigida e a imagem é refeita uma vez (no máximo 2 imagens por shot). Se a segunda também for reprovada, o `status` mostra um aviso para você decidir (`studio redo`). `studio show <id> storyboard` mostra o veredito de cada shot. `studio new --no-review` desliga o Revisor.
- **Orçamento:** cada história tem um teto de gasto (padrão R$ 8, ou `studio new --budget 5`). Ao atingir o teto, ela pausa antes de gastar mais; para continuar, use `studio retry <id> --budget 12`.
- **Custo:** `studio status` mostra o custo em reais por categoria, contando todas as versões. Os preços ficam em `studio/config.py` (`prices`) e o câmbio em `USD_BRL` no `.env`.
- **Logfire (opcional):** crie um projeto em [logfire.pydantic.dev](https://logfire.pydantic.dev), gere um token de escrita e coloque `LOGFIRE_TOKEN=...` no `.env`. Você passa a ver cada prompt, resposta, validação, tokens e tempo de cada agente.

Os prompts ficam em `studio/prompts/`, os modelos em `.env`/`studio/config.py` e o perfil de cada cliente em `clients/<cliente>.toml`.
Para processos separados (produção): `uv run studio worker` e `uv run studio orchestrator`.
