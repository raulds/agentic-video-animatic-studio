# Revisio Studio

Um estúdio de agentes de IA que transforma uma ideia em uma série de vídeos curtos no formato **animatic** (imagens ilustradas com movimento de câmera, vozes, sonoplastia e legendas) para Reels, Shorts e YouTube.

Você conversa com um agente sobre a ideia, aprova a "bíblia" da série e, a cada capítulo, aprova o roteiro, a arte e o vídeo. O resto (escrever, desenhar, gravar as vozes, escolher os sons, montar e renderizar) é feito por agentes e por código, numa fila de trabalho que aguenta falhas.

<!-- TODO: um GIF ou um MP4 curto de um capítulo pronto aqui. Ex.: ![Capítulo de exemplo](docs/exemplo.gif) -->

## Como funciona

```mermaid
flowchart LR
    U([Você]) <--> E[Estrategista<br/>entrevista]
    E --> B[Roteirista da Série<br/>bíblia]
    B -->|⏸ aprovar| C[Showrunner<br/>conceito]
    C --> R[Roteirista<br/>+ vozes TTS]
    R -->|⏸ aprovar| A[Diretor de Arte<br/>estilo e fichas]
    A -->|⏸ aprovar| S[Storyboarder<br/>shots]
    S --> P[Imagens + Revisor<br/>multimodal]
    P --> SD[Sonoplasta]
    SD --> ED[Edição<br/>timeline]
    ED --> F[ffmpeg<br/>render]
    F -->|⏸ aprovar| V([MP4])
```

- **O LLM planeja, o código executa.** Cada agente ([Pydantic AI](https://ai.pydantic.dev)) devolve um artefato validado (roteiro, storyboard, sonoplastia). Gerar imagem, gravar voz, montar a timeline e renderizar são tarefas determinísticas.
- **Os agentes não conversam entre si.** Cada um lê o estado da história no Postgres e grava o seu artefato; um orquestrador (máquina de estados idempotente) decide o próximo passo e enfileira só o que falta.
- **O áudio dita o tempo.** As vozes são gravadas antes da edição e a duração real de cada fala define quanto tempo cada imagem fica na tela. No modo de duração exata, o vídeo fecha no alvo ao quadro, sem acelerar nem cortar vozes.
- **Continuidade entre capítulos.** O que você aprova vira o *cânone* da série (vozes, estilo, visual de cada personagem), e a bíblia controla arcos, plantações e tropos capítulo a capítulo.
- **Um revisor olha cada imagem.** Um agente multimodal compara a imagem com as fichas dos personagens; se reprovar, a imagem é refeita com o prompt corrigido.

## O que dá trabalho num sistema assim (e foi resolvido)

- **Custo sob controle:** cada chamada é contabilizada em reais, cada história tem um teto de gasto e pausa antes de passar dele. O primeiro teste com imagens reais (história de 30 s) custou R$ 6,96.
- **Falhas são normais:** retry para 429/5xx, modelos de reserva quando o principal falha, jobs travados detectados e refeitos, um supervisor que reinicia workers que caem e devolve o trabalho deles para a fila, timeout no ffmpeg e descarte de áudio quando o TTS desanda.
- **Nada é sobrescrito:** todo artefato e todo asset é versionado. Dá para refazer só o shot 7, só uma fala, com uma instrução ("a Ana sorrindo"), sem refazer o resto.
- **Humano no circuito:** checkpoints de aprovação nos pontos criativos, edição manual de falas e da bíblia (conferida ao vivo com as mesmas regras do agente) e histórico com comparação e restauração.
- **Testável de graça:** `STUDIO_FAKE_MODELS=1` troca todos os modelos por respostas de exemplo, vozes em silêncio e imagens placeholder. Os testes rodam contra Postgres e Redis de verdade.

## Stack

Python 3.12 · Pydantic AI · Gemini (texto, imagem e TTS) · PostgreSQL + SQLAlchemy + Alembic · Redis Streams · Dramatiq · ffmpeg · FastAPI + SSE · React + Vite + TypeScript + Tailwind + TanStack Query · Logfire

A arquitetura completa está em [docs/architecture.md](docs/architecture.md).

## Rodando sem custo

```bash
cp .env.example .env
uv sync
podman-compose up -d          # Postgres + Redis (ou: docker compose up -d)
uv run alembic upgrade head
cd web && npm install && npm run build && cd ..
STUDIO_FAKE_MODELS=1 uv run studio up --web
```

Abra http://localhost:8000 e clique em **+ Nova história**. Para gerar de verdade, preencha `GEMINI_API_KEY` no `.env` e rode sem `STUDIO_FAKE_MODELS`. O perfil de marca usado pelos agentes fica em `clients/<cliente>.toml`; o [clients/exemplo.toml](clients/exemplo.toml) é o modelo.

> O projeto nasceu para criar séries para a Revisio, um app de revisão para provas de residência médica, por isso os agentes e a interface estão em português e o Estrategista é especializado em retenção de vídeos curtos.

---

# Guia completo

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
- **Entrevista ao vivo:** a mensagem do Estrategista aparece enquanto é escrita (a saída do agente é JSON nativo do modelo, que chega aos poucos).
- **Sons** (`/sons`): a biblioteca com tipo, duração, licença, tags, player e filtros; **Importar arquivo** (normaliza para FLAC) e **Buscar no Freesound** (precisa de `FREESOUND_API_KEY`).
- **Clientes** (`/clientes`): o perfil de cada marca (o `clients/<slug>.toml`), com aviso enquanto tiver campos marcados como HIPÓTESE; **Salvar** grava o arquivo e o banco (vale para os próximos passos dos agentes, inclusive de histórias em andamento) e **Novo cliente**.
- **Workers** (`/workers`): os processos vivos e o que cada thread está fazendo agora (qual job, de qual história, há quanto tempo), as filas do Dramatiq (esperando, com workers, para tentar de novo, mortas), os jobs rodando e na fila (com "esperando nova tentativa" e "sem worker" para job perdido), quantos jobs de cada tipo terminaram na última hora e o tempo médio, e as falhas das últimas 24 h. Atualiza sozinha.
  - **Reiniciar** (num processo) e **Reiniciar workers** (no topo): mata o worker na hora, junto com o que ele abriu (um ffmpeg travado, por exemplo), devolve para a fila o que ele estava fazendo e sobe outro. As tarefas interrompidas recomeçam do zero. Uma thread que passa muito do tempo normal da tarefa fica amarela, com "parece travada".
  - **Supervisor:** o `studio up` (e o `studio worker`) vigia o worker. Se ele cair, sobe outro em 2 s; ao subir, devolve para a fila o que workers mortos tinham pegado; no Ctrl+C, não deixa nenhum worker nem ffmpeg para trás. Um comando ffmpeg que passar de 15 min (`FFMPEG_TIMEOUT_S`) é interrompido e o job tenta de novo.
  - **Jobs travados:** o tempo máximo de cada tentativa é 30 min para agentes, 6 min para imagens, 4 min para falas e 20 min para render. A cada 30 s, o orquestrador procura jobs que ninguém está executando e cuja tentativa passou desse tempo (mais 5 min de folga): na primeira vez, cria uma tentativa nova sozinho; se travar de novo, a história para com o motivo e espera **Tentar de novo**. `uv run studio jobs [<história>]` mostra o que está rodando, há quanto tempo, se algum worker está com o job e o último erro. Uma fala em que o TTS desanda (áudio sem fim ou longo demais para o texto) é descartada e gerada de novo.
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

O **Estrategista** (estrategista de conteúdo para Instagram, focado em retenção e crescimento de vídeos curtos e no nicho de residência médica) conversa com você no terminal, uma pergunta por vez, e oferece opções quando você não souber o que responder. Ele aponta o risco quando uma escolha prejudica a retenção (começo lento, final que fecha tudo) e preenche a **ficha da história**: formato (avulsa ou série), duração, público, premissa e gancho, protagonistas, tom, arco longo, arco curto, **como cada capítulo termina** (caso fechado ou pergunta no final), **interação com o público** (o que faz comentar, enviar e salvar), plantações, tropos, marca e o que não pode acontecer. No resumo final, ele dá uma leitura de retenção: o maior risco e as métricas para olhar nos primeiros capítulos. O código só deixa a entrevista terminar quando os campos obrigatórios estão preenchidos.

| Comando na entrevista | O que faz |
|---|---|
| `/ficha` | Mostra o que já foi decidido e o que falta |
| `/decide` | Deixa o Estrategista decidir o ponto atual |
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
uv run studio series chapter <série> 2 -q @questao.txt -a C -e @comentario.txt   # ...com a questão-alvo
uv run studio series format <série> pergunta                              # muda o formato (caso | pergunta)
uv run studio series list
uv run studio series new --idea "sua ideia" --chapters 5 --duration 45   # modo rápido: bíblia sem entrevista
```

**Questão-alvo.** Ao começar um capítulo (no navegador, o botão Começar abre um formulário), dá para colar a questão de prova que o capítulo vai encenar: enunciado com alternativas, gabarito e, se quiser, o comentário. O caso usa os dados clínicos dela, a conduta dita na história segue o gabarito e, no modo pergunta, as 3 opções do final saem do gabarito e dos 2 distratores mais tentadores. Sem questão, o Roteirista monta o caso pelo tema da bíblia.

**Como cada capítulo termina** (`episode_mode`, na série):

- **Caso fechado** (padrão): o caso abre e fecha no capítulo, com um gancho para o próximo.
- **Pergunta no final:** o capítulo para na decisão clínica, e o Narrador dá as 3 opções (A, B ou C) para o público comentar. O capítulo seguinte abre com a resposta: o que ela escolheu, o que aconteceu e o gabarito em uma frase. A bíblia diz, capítulo a capítulo, o tema da questão e se ela acerta ou erra (ela erra cerca de 1 em cada 3, numa piora reversível e corrigida a tempo). O último capítulo responde e fecha a temporada sem pergunta nova. A pergunta de cada roteiro aprovado é passada sozinha para o capítulo seguinte. O validador recusa o roteiro que não abre com a resposta, que não termina no Narrador com A, B e C, ou em que a escolha dela contradiz a bíblia.

Mudar o formato de uma série que já tem bíblia (em **Mudar duração e formato**, na visão geral, ou `studio series format`) pede ao Roteirista da Série uma versão nova da bíblia nesse formato; os capítulos já produzidos não mudam e a versão nova espera sua aprovação.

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
| Estrategista | `studio/agents/interviewer.py` | `InterviewTurn` (ficha + próxima pergunta) |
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
- **Duração exata** (opção em Nova história, ou `--exact`): o vídeo fecha no alvo, ao quadro (ex.: 179 s = 2:59, o máximo do Reels). O Roteirista mira de 88% a 103% do alvo; com as vozes gravadas, se o vídeo estimado ficar abaixo de 88% ou acima de 104%, o roteiro volta pedindo mais fala ou um corte (até 2 vezes seguidas). Na edição, `pipeline/fit.py` completa ou tira a diferença só nos respiros (o fim de cada shot depois da fala e os shots sem fala); as vozes nunca são aceleradas nem cortadas.
  - **Mudar a duração de uma série:** botão **Mudar duração** na visão geral da série, ou `studio series duration <série> 179 --chapters`. Vale para os próximos capítulos; com `--chapters`, também para os já criados.
  - **Reabrir o roteiro** de um capítulo aprovado (até com o vídeo pronto): botão **Reabrir roteiro**, ou `studio reopen <capítulo> "pedido" --duration 179 --exact`. Ficam o conceito, a arte e as fichas; vozes, storyboard, imagens, som e vídeo são refeitos, e a arte não pede aprovação de novo. O gasto anterior continua contando no orçamento.
- **Revisor:** cada imagem de shot é comparada com as fichas dos personagens. Se for reprovada, ele escreve uma descrição corrigida e a imagem é refeita uma vez (no máximo 2 imagens por shot). Se a segunda também for reprovada, o `status` mostra um aviso para você decidir (`studio redo`). `studio show <id> storyboard` mostra o veredito de cada shot. `studio new --no-review` desliga o Revisor.
- **Orçamento:** cada história tem um teto de gasto (padrão R$ 8, ou `studio new --budget 5`). Ao atingir o teto, ela pausa antes de gastar mais; para continuar, use `studio retry <id> --budget 12`.
- **Custo:** `studio status` mostra o custo em reais por categoria, contando todas as versões. Os preços ficam em `studio/config.py` (`prices`) e o câmbio em `USD_BRL` no `.env`.
- **Logfire (opcional):** crie um projeto em [logfire.pydantic.dev](https://logfire.pydantic.dev), gere um token de escrita e coloque `LOGFIRE_TOKEN=...` no `.env`. Você passa a ver cada prompt, resposta, validação, tokens e tempo de cada agente.

Os prompts ficam em `studio/prompts/`, os modelos em `.env`/`studio/config.py` e o perfil de cada cliente em `clients/<cliente>.toml`.

Os agentes usam três grupos de modelo (`studio/llm.py`), cada um com reservas se o principal falhar:

| Grupo | Variável | Padrão | Agentes |
|---|---|---|---|
| Escrita | `WRITER_MODEL` | `gemini-4-argon` | Estrategista, Roteirista da Série, Showrunner, Roteirista, Diretor de Arte, Storyboarder |
| Revisão | `CREATIVE_MODEL` | `gemini-4-hydrogen` | Revisor |
| Rápido | `FAST_MODEL` | `gemini-3.8-flash` | Escalação, Sonoplasta |
| Imagem | `IMAGE_MODEL` | `gemini-3-pro-image` (Nano Banana Pro) | fichas de referência e imagens dos shots |

O custo usa `prices` em `config.py`; `price_changes` troca o preço numa data (o Argon passa de US$ 2/10 para 4/20 por 1M tokens em 1º/dez/2026). Cada imagem do Nano Banana Pro custa cerca de US$ 0,134 em 1K ou 2K (`IMAGE_SIZE`, padrão 2K), mais o raciocínio que ele faz antes de desenhar (`image_thinking_prices`). Um capítulo de ~3 min usa de 40 a 65 imagens, contando as refeitas pelo Revisor: ajuste `STORY_BUDGET_BRL` no `.env` para o teto por capítulo não pausar a produção.
Para processos separados (produção): `uv run studio worker` e `uv run studio orchestrator`.
