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

### Interface web (Fase 5)

```bash
uv sync                                         # instala FastAPI e uvicorn
uv run alembic upgrade head                     # aplica as migrações novas
cd web && npm install && npm run build && cd ..  # compila a interface (uma vez por atualização)
uv run studio up --web                          # workers + orquestrador + interface
```

Abra **http://localhost:8000**. Só esta máquina acessa (127.0.0.1, sem login). A documentação da API fica em `/docs`.

- **Painel:** o que espera você (roteiro, arte, vídeo, bíblia), o que está em produção, o que deu problema (com Tentar de novo e Aumentar orçamento), entrevistas pausadas e séries.
- **Capítulo:** a barra de etapas, os botões da etapa atual (Aprovar, Pedir ajuste, Tentar de novo, Continuar com R$) e 7 abas: Conceito, Roteiro (falas com player e "Ouvir tudo", duração, plantações, vozes, versões), Arte (estilo e fichas, Refazer ficha), Storyboard e produção (shots com o veredito do Revisor, prompt, versões, Refazer imagem), Som, Vídeo (player, Refazer shot/fala/sonoplastia/edição, Baixar MP4) e Atividade (eventos, jobs, custos, execuções dos agentes).
  - **Editar fala** (aba Roteiro, antes de aprovar): texto e emoção à mão; vira uma versão nova do roteiro e só aquela fala é gravada de novo, sem chamar agente. O corte automático por duração não desfaz uma edição sua.
  - **Refazer com instrução:** num shot, "O que mudar nesta imagem?" vai junto do prompt (e continua nas versões seguintes); numa fala, "Como deve soar?" troca a emoção. Na CLI: `studio redo <id> shot:3 -i "a Ana sorrindo"`.
  - **Arquivar** (no cabeçalho): some do Painel e da lista, sem apagar nada. Só depois que a etapa parar de rodar.
- **+ Nova história** (`/nova`): a ideia, o formato (deixar a entrevista perguntar, avulsa ou série com N capítulos), a duração e as opções de produção. **Começar entrevista** é o caminho normal; **Avulsa rápida** e **Série rápida** pulam a entrevista.
- **Entrevista** (`/entrevistas/<id>`): a conversa à esquerda, com **opções clicáveis** em cada pergunta (Enter envia, Shift+Enter quebra a linha), **Decide você**, **Gerar a bíblia agora** e **Pausar**; a **ficha** à direita mostra o que já foi decidido, o que falta (`x de y obrigatórios`) e deixa editar qualquer campo à mão. Quando a ficha fecha, a série é criada e a bíblia é escrita em segundo plano (fila `series`, ~1 minuto); a página da série avisa quando ela chega.
- **Série:** a bíblia em abas (Visão geral, Arco longo com a linha do tempo, Arco curto com o molde e o caso de cada capítulo, **Plantações** em matriz capítulo a capítulo com ✓ do que os roteiros aprovados já fizeram, Tropos, Capítulos, Versões e o Texto completo). Botões: **Aprovar bíblia** (e começar o capítulo 1), **Pedir ajuste ao agente**, **Editar** (formulário completo; capítulos já produzidos ficam travados; cada mudança é conferida ao vivo com as mesmas regras do agente), **Reabrir entrevista**, **Baixar .md**. Toda versão fica no histórico (agente ou você, com nota e data da aprovação), com **Ver**, **Comparar com a atual** e **Restaurar**.
- **Capítulos:** o próximo só começa depois que a **arte do anterior for aprovada** (assim os personagens herdam o visual); **Começar mesmo assim** força, avisando. Ao lado de **Começar capítulo N**, a **previsão de custo** (média dos capítulos prontos, com refações) ou o teto por capítulo. Na CLI: `studio series chapter <id> N --force`.
- **Ajuste do arco (sob demanda):** depois que o roteiro de um capítulo é aprovado, a série oferece **Propor ajustes do arco**. O Roteirista da Série lê os roteiros aprovados e propõe mudanças nos capítulos seguintes; você vê a diferença campo a campo e escolhe **Aceitar** (vira uma versão nova, já aprovada) ou **Descartar**. Só custa quando você pede.
- **Entrevista ao vivo:** a mensagem do Entrevistador aparece enquanto é escrita (a saída do agente é JSON nativo do modelo, que chega aos poucos).
- **Sons** (`/sons`): a biblioteca com tipo, duração, licença, tags, player e filtros; **Importar arquivo** (normaliza para FLAC) e **Buscar no Freesound** (precisa de `FREESOUND_API_KEY`).
- **Clientes** (`/clientes`): o perfil de cada marca (o `clients/<slug>.toml`), com aviso enquanto tiver campos marcados como HIPÓTESE; **Salvar** grava o arquivo e o banco (vale para os próximos passos dos agentes, inclusive de histórias em andamento) e **Novo cliente**.
- **Workers** (`/workers`): os processos vivos e o que cada thread está fazendo agora (qual job, de qual história, há quanto tempo), as filas do Dramatiq (esperando, com workers, para tentar de novo, mortas), os jobs rodando e na fila (com "esperando nova tentativa" e "sem worker" para job perdido), quantos jobs de cada tipo terminaram na última hora e o tempo médio, e as falhas das últimas 24 h. Atualiza sozinha.
- **Histórias** e **Séries:** listas com filtros e **Mostrar arquivadas**. Arquivar uma série tira ela e os capítulos do Painel.
- **Ao vivo:** a tela se atualiza sozinha pelos eventos (SSE) e avisa quando algo passa a esperar você (inclusive "Bíblia pronta"). O sino no topo liga as **notificações do sistema**, que avisam mesmo com a aba em segundo plano.

Desenvolvendo a interface: `uv run studio up --web --reload` num terminal e `cd web && npm run dev` noutro (http://localhost:5173). Mudou a API? `cd web && npm run gen:api` regenera os tipos.

**Modo sem custo:** `STUDIO_FAKE_MODELS=1 uv run studio up --web` roda tudo sem chamar o Gemini (agentes com respostas de exemplo, vozes em silêncio, imagens placeholder). Serve para testar a interface e o fluxo por R$ 0; a barra superior mostra "Modo de teste".

**Testes:** `uv run pytest` (precisa do Postgres e do Redis do compose; usa o banco `studio_test`, que é criado e zerado a cada rodada).

### Pelo terminal

Em outro, comece uma história. Toda história nova começa com uma **entrevista**:

```bash
uv run studio new                      # ou: uv run studio new --idea "sua ideia"
```

O **Entrevistador** conversa com você no terminal, uma pergunta por vez, e oferece opções quando você não souber o que responder. Ele preenche a **ficha da história**: formato (avulsa ou série), duração, público, premissa, protagonistas, tom, arco longo, arco curto, plantações, tropos, marca e o que não pode acontecer. O código só deixa a entrevista terminar quando os campos obrigatórios estão preenchidos.

| Comando na entrevista | O que faz |
|---|---|
| `/ficha` | Mostra o que já foi decidido e o que falta |
| `/decide` | Deixa o Entrevistador decidir o ponto atual |
| `/rascunho` | Encerra agora; o que faltar, o Roteirista decide |
| `/sair` (ou Ctrl+C) | Pausa; continue com `studio interview resume <id>` |

No fim, o **Roteirista da Série** escreve a **bíblia** a partir da ficha, e o estúdio a mostra e salva em `data/series/<id>/biblia_vN.md`. A bíblia é só narrativa:

- **pontos principais:** logline, premissa, personagens (desejo, obstáculo, arco), tom e mundo;
- **esquema do arco longo:** começo, virada, crise e desfecho, mais o que avança em cada capítulo;
- **esquema do arco curto:** as batidas que todo capítulo segue, mais o caso de cada capítulo;
- **plantações e colheitas:** o que é plantado, onde é reforçado e onde é colhido;
- **tropos:** cada um seguido ou subvertido.

Visual e voz dos personagens não entram na bíblia: são aprovados no primeiro capítulo em que cada um aparece e ficam fixos no cânone. Uma **história avulsa** é uma série de 1 capítulo, com o mesmo fluxo.

```bash
uv run studio bible show <série>                # lê a bíblia (✓ marca as plantações já feitas)
uv run studio bible revise <série> "feedback"   # nova versão (capítulos já produzidos não mudam)
uv run studio bible approve <série>             # aprova e começa o capítulo 1
uv run studio interview resume <entrevista>     # volta à entrevista e reescreve a bíblia
uv run studio interview list | show <id>        # entrevistas, ficha e conversa
```

Acompanhe a produção:

```bash
uv run studio watch <id>      # eventos ao vivo
uv run studio status <id>     # etapa, jobs, versões, tokens, caminho do vídeo
```

`<id>` aceita os 8 primeiros caracteres. Use `--images placeholder` para testar sem gastar com imagens. Para pular a entrevista e a bíblia: `studio new --rapido --idea "sua ideia" --duration 40`.

## Séries (vários capítulos)

```bash
uv run studio series chapter <série> 2                                    # começa o capítulo 2 (bíblia aprovada)
uv run studio series list
uv run studio series new --idea "sua ideia" --chapters 5 --duration 45   # modo rápido: bíblia sem entrevista
```

Cada capítulo vira uma história normal, com aprovações, revisor, custo e orçamento próprios. Todos os agentes recebem a bíblia, o que este capítulo precisa **plantar, reforçar e colher**, e um resumo do **que já aconteceu** (montado dos roteiros aprovados dos capítulos anteriores, sem custo de API).

- O **Roteirista** registra no roteiro (`setups`) cada plantação que faz e em que cena; se faltar alguma que a bíblia pede, o validador devolve o roteiro.
- O **Storyboarder** precisa mostrar cada plantação **visual** em quadro, num shot da cena certa (`setup_ids`).
- **Revisar a bíblia** no meio da temporada mantém os capítulos já produzidos como estavam; plantação nova só entra em capítulo ainda não produzido. Toda versão nova volta a esperar aprovação.

O que você **aprova** num capítulo vira o **cânone** da série. Ao aprovar o roteiro, as vozes ficam fixas; ao aprovar a arte, ficam fixos o estilo, o visual e a ficha de referência de cada personagem. Os capítulos seguintes herdam tudo isso sem custo, e só personagens novos passam pelos agentes. O cânone aparece em `studio bible show`.

## Pipeline

```
Entrevista → Bíblia ⏸ → [por capítulo] Conceito → Roteiro (+ vozes) ⏸ → Arte ⏸ → Storyboard → Produção (+ Revisor) → Edição → Render ⏸ → Pronto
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
- **Desenvolvimento** (`studio/pipeline/development.py`): entrevista, bíblia, aprovação e início dos capítulos. Roda direto na CLI (é conversa), não nas filas; a futura UI usa as mesmas funções.
- **Orquestrador** (`studio/pipeline/orchestrator.py`): máquina de estados que lê o estado no Postgres e enfileira só o que falta. É idempotente.
- **Workers Dramatiq** (`studio/tasks.py`): filas `agents`, `media.image`, `media.audio` e `render`, com retry para 429/5xx.
- **Eventos** (`studio/events.py`): Redis Streams com consumer groups `orchestrator` e `event-logger` (grava em `event_log`).

| Agente | Arquivo | Saída |
|---|---|---|
| Entrevistador | `studio/agents/interviewer.py` | `InterviewTurn` (ficha + próxima pergunta) |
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
