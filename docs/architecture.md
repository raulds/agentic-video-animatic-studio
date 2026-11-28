# Revisio Studio — Arquitetura

> Estúdio agêntico para criar histórias em vídeo (formato **animatic**) para Instagram e YouTube.
> Primeiro cliente: **Revisio**. O estúdio é genérico: cada cliente traz o seu perfil de marca.

Status: **Fases 0 a 4 implementadas**, a etapa de **desenvolvimento** (entrevista → bíblia aprovada) antes da produção e a **Fase 5** inteira (API FastAPI e interface web: Painel, Histórias, Séries e Capítulo; entrevista no navegador, ao vivo; bíblia em abas com edição, versões, comparação e replanejamento do arco; sons, clientes, arquivo, notificações): agentes, Postgres versionado, checkpoints na CLI, Dramatiq, Redis Streams, orquestrador, Revisor com loop de correção, custo e orçamento por história, e Logfire. Também já tem biblioteca de sons (Freesound CC0 e importação manual) com o agente Sonoplasta. Ver [README](../README.md).

Notas da implementação (novembro de 2026):
- Texto: `gemini-4-hydrogen` com `FallbackModel` para `gemini-3.8-flash`. O `gemini-2.5-pro` não está disponível para chaves novas.
- Voz: `gemini-3.8-flash-tts` via **Interactions API** (`client.interactions.create`). A emoção vai em `speech_metadata.style`, separada do texto, e o texto aceita tags como `<sigh>` e `<laugh>`. Ritmo medido: ~2,0 palavras/s em PT-BR.
- Imagem: o plano gratuito tem cota **0** para modelos de imagem, então é preciso faturamento ativo. Sem ele, a Fase 1 roda com `--images placeholder`.
- Sons: a chave não tem modelos de música/áudio (nem Lyria). Os efeitos vêm do Freesound (só CC0, prévias HQ em MP3, buscadas em inglês) e as trilhas de importação manual (ex.: Pixabay Music). Tudo fica numa biblioteca local (`library/` + tabela `sound`), normalizada com loudnorm e compartilhada entre histórias. O Sonoplasta só escolhe sons que existem na biblioteca.
- Diferenças em relação ao desenho abaixo (simplificações deliberadas):
  - Shots, falas e personagens vivem dentro dos artefatos JSONB (`script`, `storyboard`, `style_bible`), sem tabelas `scene`/`shot`/`line`/`character`. Os assets se ligam a eles por uma chave (`shot:7`, `line:2.1`, `ref:Bia`).
  - Uma tabela `job` (com índice único parcial para jobs ativos) dá a idempotência do orquestrador.
  - O orquestrador roda como processo próprio (`studio orchestrator`), não numa fila Dramatiq.
  - **Séries:** tabela `series` com a bíblia (`SeriesBible`, JSONB) e `story.series_id`/`story.chapter`. A bíblia é escrita de forma síncrona pela CLI (uma chamada) e cada capítulo é uma história normal, cujos agentes recebem a bíblia mais o resumo do capítulo. O **cânone** (`series.canon`) guarda o que os capítulos aprovados fixaram: vozes (ao aprovar o roteiro), estilo, visual de cada personagem e ficha de referência (ao aprovar a arte). Os capítulos seguintes herdam isso sem chamar agente nem gerar imagem; se aparecer personagem novo, só ele passa pelo agente, e o resto é forçado a seguir o cânone (`studio/pipeline/canon.py`). O primeiro a fixar fica.
  - **Desenvolvimento** (`studio/pipeline/development.py`): toda história nova começa com uma **entrevista**. O agente Estrategista (antes Entrevistador) conversa com o usuário (uma rodada por resposta, com `message_history` salvo na tabela `interview`) e preenche a ficha (`StorySheet`). O código decide quando a ficha está completa (`StorySheet.missing`); o validador recusa `ready` antes disso e junta a ficha nova com a anterior, para nada se perder. Com a ficha, o Roteirista da Série escreve a bíblia, que precisa ser aprovada (`series.approved`) antes de qualquer capítulo começar. Uma história avulsa é uma série de 1 capítulo. A entrevista roda síncrona na CLI, fora das filas.
  - **Bíblia narrativa:** pontos principais, esquema do arco longo (`season_arc` + `season_progress` por capítulo), esquema do arco curto (`episode_structure` + `episode_case` por capítulo), plantações (`Setup`: planta, reforça, colhe, com capítulos) e tropos (seguido ou subvertido). Visual e voz saíram da bíblia (campos antigos só para leitura, com `SkipJsonSchema`): são definidos no primeiro capítulo e fixados pelo cânone.
  - **Plantações e continuidade:** cada capítulo recebe o que precisa plantar, reforçar e colher, e um resumo do que já aconteceu, montado dos roteiros aprovados dos capítulos anteriores (`repo.story_so_far`, sem chamar a API). O roteiro declara as plantações em `Script.setups` (validado contra a bíblia) e o storyboard mostra as visuais em `ShotSpec.setup_ids` (validado por cena). Revisar a bíblia preserva no código os capítulos já produzidos e as plantações que eles fizeram (`series_writer.preserve`).
  - O Editor é uma task determinística (o áudio dita o tempo), não um agente.
  - **Interface web (Fase 5A):** `studio/api` é uma camada fina sobre o núcleo (cada rota chama o orquestrador, o desenvolvimento ou o repositório; `NotFound` → 404, `ValueError` → 409, validação → 422). O tempo real é um SSE (`/api/events/stream`) que lê o mesmo Redis Stream sem consumer group e retoma pelo `Last-Event-ID`. O orquestrador grava um sinal de vida (`studio:heartbeat:orchestrator`) e os workers do Dramatiq já gravam o deles; o `/api/system/health` lê os dois. A interface (`web/`, React + Vite + TypeScript + Tailwind) usa tipos gerados do OpenAPI e invalida as consultas do TanStack Query a cada evento. `STUDIO_FAKE_MODELS=1` troca todos os agentes por modelos falsos (`studio/fakes.py`), as vozes por silêncio e as imagens por placeholders.
  - **Entrevista e bíblia no navegador (Fase 5B):** cada mensagem da entrevista é uma chamada síncrona ao Estrategista, que agora também devolve 2 a 4 **opções clicáveis** (`InterviewTurn.options`). Escrever ou revisar a bíblia vai para a fila `series` do Dramatiq (`tasks.series_task` → `development.run_bible_job`), com o estado em `Series.bible_status` (`idle | writing | failed`) e os eventos `series.bible.requested/started/completed/failed` (com `story_id` vazio e a série em `entity_id`). Toda versão fica na tabela `bible_version` (autor `agent | user`, nota, `approved_at`). A edição manual passa por `development.check_bible`, que aplica as mesmas regras do Roteirista da Série e devolve os capítulos já produzidos ao que eram; com problemas, a API responde 422 com a lista (`BibleInvalid`). Restaurar uma versão cria uma versão nova; `diff_bible` compara campo a campo. `start_chapter` recusa o próximo capítulo enquanto a arte do anterior não foi aprovada (o visual só é herdado na aprovação), a menos que venha `force`.
  - **Refinamentos (Fase 5C):** o Estrategista usa `NativeOutput` (JSON nativo do modelo, com `message` como primeiro campo) e `development.interview_turn_stream` lê a mensagem parcial com `pydantic_core.from_json(allow_partial=...)` a cada delta; a rota `/api/interviews/{id}/stream` responde NDJSON. Históricos antigos (saída por ferramenta `final_result`) são remontados da transcrição. Refazer com instrução guarda a instrução na versão anterior do asset (`next_instruction` / `next_emotion`); `make_shot` e `make_line_audio` a aplicam e gravam na nova (a emoção trocada vale enquanto o roteiro for o mesmo). `orchestrator.edit_line` salva uma versão nova do roteiro com `feedback` `[edição] …` e invalida só aquela fala; o corte automático por duração ignora roteiros editados à mão. O replanejamento é sob demanda: `request_proposal` usa a mesma fila `series` (`bible_job.kind = "proposal"`) e guarda o resultado em `Series.proposal` até Aceitar (versão nova, aprovada) ou Descartar. `archived_at` em Story e Series tira do Painel e das listas. O número de plantações cresce com os capítulos (`series_writer.setup_range`). Perfis de cliente: `pipeline/clients.py` grava o TOML (troca atômica) e o banco juntos.
  - **Página Workers:** o middleware `studio.worker_status.WorkerStatus` (registrado em `tasks.py`) publica em `studio:worker:<host>:<pid>` (TTL 30 s) as threads do processo, as filas, o que cada thread executa agora e os contadores; publica a cada 5 s e sempre que uma thread pega ou solta uma mensagem. `GET /api/workers` junta isso com as chaves do RedisBroker (`dramatiq:<fila>`, `.DQ`, `.XQ`, `__acks__`) e a tabela `job`, que agora guarda `started_at` de cada tentativa (duração média por tipo).
  - **Supervisor (`studio/supervisor.py`):** o `studio up` e o `studio worker` sobem o Dramatiq com `start_new_session` (grupo de processos próprio) e `STUDIO_SUPERVISOR=<host>:<pid>`. Uma thread publica `studio:supervisor:<id>` (TTL 15 s), lê comandos em `studio:supervisor:<id>:commands` (BLPOP) e, se o Dramatiq sair, sobe outro em 2 s. Reiniciar = SIGKILL no grupo (um worker travado não sai com SIGTERM, porque espera a tarefa presa) + `requeue_now`: marca o `broker_id` do worker morto (publicado pelo `WorkerStatus`) com sinal de vida 0 e força a manutenção do próprio Dramatiq em cada fila, que devolve as mensagens pegas e não confirmadas. Na subida, `requeue_dead` força a mesma manutenção para workers sem sinal há mais de 1 min. Rotas: `POST /api/workers/{id}/restart` e `POST /api/workers/restart`. `ffmpeg.run` tem prazo (`ffmpeg_timeout_s`), porque o limite de tempo do Dramatiq não interrompe um subprocesso.
  - **Jobs travados:** `TimeLimitExceeded` herda de `BaseException`; `tasks.run_job` o trata como falha comum (grava o erro e, na última tentativa, marca `failed`), senão o job ficava `running` para sempre. Limites em `orchestrator.TIME_LIMIT_S`. `orchestrator.reap_stale_jobs` (na varredura) pega jobs `running` sem thread de worker com eles (`worker_status.read_all`) e com a tentativa mais velha que o limite + `STALE_GRACE_S`: abandona e deixa o `advance` recriar; na segunda vez da mesma chave, marca `failed` com `[sem resposta]`. TTS: `automatic_continuation=False` e `timeout` por chamada; status diferente de `completed` ou fala acima de `work.max_line_seconds` vira `TTSIncomplete` (nova tentativa). `run_bible_job` também trata o tempo esgotado. `studio jobs` lista o estado.
  - As vozes são gravadas na etapa do roteiro (antes da aprovação), para medir a duração real. Se o vídeo estimado (falas + ~1,1 s por fala) passar 25% do alvo, o orquestrador pede um corte ao Roteirista, até 2 vezes.
  - **Modo pergunta** (`briefing.episode_mode = "pergunta"` na série; `SeriesBible.episode_mode`): o capítulo termina numa decisão A/B/C (`Script.final_question`) e o seguinte abre com a resposta (`Script.resolves_previous`). `repo.previous_question` lê a pergunta do roteiro aprovado do capítulo N-1 e a passa em `StudioDeps.previous_question`. A bíblia traz por capítulo `topic` e `protagonist_right`; `series_writer.question_problems` exige ambos e que ela erre numa faixa de ~1 em 3 (`wrong_range`), fora os capítulos já produzidos; o último capítulo não tem pergunta. `screenwriter.question_problems` confere a abertura, as 3 opções, a escolha coerente com a bíblia e a última fala do Narrador com A, B e C. A questão-alvo do capítulo (`Briefing.question`, `TargetQuestion`) vem de `start_chapter(question=...)`. `development.set_episode_mode` troca o formato e, se há bíblia, pede uma versão nova (`MODE_FEEDBACK`).
  - **Duração exata** (`Briefing.exact_duration`; na série, `briefing.exact_duration`): o validador do Roteirista aceita de 88% a 103% do alvo (`EXACT_SCRIPT_RANGE`); `orchestrator.duration_off` pede mais fala abaixo de `exact_min_ratio` (0,88) e corte acima de `exact_max_ratio` (1,04), contando só as revisões automáticas seguidas (`auto_streak`). `work.build_timeline` chama `fit.fit_timeline`, que distribui a diferença em quadros inteiros nos respiros (teto de +35% ou +1,2 s por shot, +2 s no último; piso de fala + 0,25 s), e grava `fit_s`/`fit_missing_s` na timeline. `orchestrator.reopen_script` volta uma história aprovada para o roteiro (invalida roteiro, escalação, falas, storyboard, shots, som, timeline e vídeo; mantém conceito, arte e fichas, e `_already_approved` pula o checkpoint da arte).
  - O Revisor roda na produção, um job `review:shot:<n>` por imagem. Se reprovar, a versão sai de cena e a próxima usa a `fixed_prompt` dele. Depois de 2 reprovações seguidas, a imagem fica e o `status` avisa o humano.
  - Orçamento por história (padrão R$ 8): antes de enfileirar mais trabalho, o orquestrador soma o custo; ao atingir o teto, pausa a história.
  - Primeiro teste com imagens reais (história de 30 s): 20 revisões e 11 reprovações (texto em capa de livro, enquadramento errado, celular deformado), num total de R$ 6,96, dos quais R$ 1,52 foram do Revisor.
  - SQLAlchemy síncrono (psycopg 3): os actors Dramatiq são síncronos e rodam os agentes com `asyncio.run`.

---

## 1. Objetivo

A partir de um briefing curto, produzir um vídeo animatic pronto para publicar:

- imagens estáticas que se sucedem, com **efeitos de câmera** (zoom, pan, Ken Burns, shake);
- **voz do narrador** e **vozes dos personagens**;
- **trilha sonora** e **efeitos sonoros**;
- **legendas** queimadas no vídeo (importante para Reels/Shorts);
- formatos: **9:16** (Reels, Shorts, TikTok) e **16:9** (YouTube).

Tudo isso com **checkpoints humanos** nos pontos criativos importantes.

---

## 2. Princípios de design

1. **Nem tudo é agente.** Agente = LLM + instruções + ferramentas + saída estruturada. Ele só entra onde há decisão criativa ou julgamento. Gerar imagem a partir de um prompt pronto, sintetizar uma voz ou renderizar o vídeo são **tasks determinísticas**.
2. **O LLM planeja e o código executa.** Os agentes produzem **artefatos estruturados** (modelos Pydantic validados): roteiro, storyboard, timeline. A execução (render ffmpeg) é código comum e reprodutível.
3. **Os agentes se comunicam pelos artefatos (padrão blackboard).** Nenhum agente chama outro diretamente. Cada um lê o estado da história no Postgres, produz o seu artefato e salva. Um **orquestrador** decide o próximo passo.
4. **O Postgres é a fonte da verdade; o Redis Streams transporta os eventos.** Os eventos ficam guardados e são confirmados (`XACK`), mas qualquer componente também consegue reconstruir o estado lendo o banco.
5. **O áudio dita o tempo.** As vozes são geradas antes de fechar a timeline; a duração real de cada fala define quanto tempo cada imagem fica na tela.
6. **Tudo é versionado e refazível em partes.** "Refazer o shot 7" não pode exigir refazer a história inteira.
7. **Provedores atrás de interfaces.** Gemini hoje; trocar o modelo de imagem ou de TTS amanhã não deve afetar os agentes.

---

## 3. Visão geral dos componentes

```
                ┌─────────────────────────────────────────────┐
                │            CLI  /  (futuro) UI web           │
                │   briefing · aprovações · acompanhar status  │
                └───────────────┬───────────────▲──────────────┘
                                │ comandos       │ eventos (SSE/WebSocket)
                                ▼                │
┌──────────────┐        ┌───────────────┐   ┌────┴──────────┐
│  PostgreSQL  │◄──────►│ Orquestrador  │◄──│ Redis Streams │◄──┐
│ (estado,     │        │ (máquina de   │   │  (eventos)    │   │
│  artefatos,  │        │  estados)     │   └───────────────┘   │ publica
│  runs, custo)│        └──────┬────────┘                       │
└──────▲───────┘               │ enfileira                      │
       │                       ▼                                │
       │               ┌───────────────┐                        │
       │               │ Redis (broker)│                        │
       │               └──────┬────────┘                        │
       │                      ▼                                 │
       │        ┌──────────────────────────────┐                │
       └────────│   Workers Dramatiq           │────────────────┘
                │  · agentes Pydantic AI       │
                │  · geração de imagem / TTS   │──────► Gemini API
                │  · render ffmpeg             │        (texto, Nano Banana, TTS, Lyria)
                └──────────────┬───────────────┘
                               ▼
                   ┌──────────────────────┐
                   │ Storage de arquivos  │  local (./data) → MinIO/S3 depois
                   │ imagens, áudios, mp4 │
                   └──────────────────────┘
```

| Componente | Responsabilidade |
|---|---|
| **PostgreSQL** | Estado das histórias, artefatos (JSONB), assets (só metadados e caminho), execuções de agentes, custos, log de eventos |
| **Redis — broker do Dramatiq** | Fila de trabalho confiável: retry, timeout, prioridade, rate-limit por provedor |
| **Redis — Streams** | Log de eventos persistente (`studio.events`). Cada consumidor (orquestrador, logger, UI) tem o seu **consumer group**, lê do ponto onde parou e confirma com `XACK` |
| **Workers Dramatiq** | Executam agentes e tasks. Escalam horizontalmente; filas separadas por tipo de trabalho |
| **Orquestrador** | Máquina de estados: dado o estado de uma história, decide e enfileira o próximo passo |
| **Storage** | Binários. Começa numa pasta local, com caminho relativo salvo no banco; migra para MinIO/S3 sem mudar o resto |
| **Gemini API** | Texto/raciocínio (Gemini Pro/Flash), imagem (Nano Banana Pro, `gemini-3-pro-image`, em 2K; rascunhos do raciocínio são descartados), voz (Gemini TTS, multi-speaker), música (Lyria) |

---

## 4. Agentes e tasks

### 4.1 Agentes (Pydantic AI, com julgamento criativo)

| Agente | Entrada | Saída (`output_type`) | Modelo sugerido |
|---|---|---|---|
| **Estrategista** (antes Entrevistador) | conversa com o usuário + perfil do cliente | `InterviewTurn` (ficha atualizada + próxima pergunta) | escrita (`WRITER_MODEL`) |
| **Roteirista da Série** | ficha da entrevista + perfil do cliente | `SeriesBible` (pontos principais, arcos longo e curto, formato do final, plantações, tropos) | escrita |
| **Showrunner** | briefing + perfil do cliente | `StoryConcept` (premissa, tom, público, formato, duração-alvo, gancho) | escrita |
| **Roteirista** | `StoryConcept` + personagens | `Script` (cenas, falas, narração, indicações de emoção; no modo pergunta, `resolves_previous` e `final_question`) | escrita |
| **Diretor de Arte** | `Script` + perfil do cliente | `StyleBible` + `CharacterSheet[]` (descrição visual, prompts de referência, voz) | escrita |
| **Storyboarder** | `Script` + `StyleBible` | `Storyboard` (shots: enquadramento, prompt de imagem, câmera, SFX, falas do shot) | escrita |
| **Escalação** | personagens + catálogo de vozes do TTS | `Casting` (uma voz distinta por personagem e narrador) | rápido (`FAST_MODEL`) |
| **Revisor (QA)** | shot + imagem gerada + fichas dos personagens | `ShotReview` (aprovado? problemas, prompt corrigido) | revisão (`CREATIVE_MODEL`, multimodal) |
| **Editor** | `Storyboard` + durações reais dos áudios | `Timeline` (clips, transições, trilhas de áudio, legendas) | Flash/Pro |

Os modelos ficam em **configuração**, nunca hardcoded: os nomes mudam com frequência.

### 4.2 Tasks determinísticas (sem LLM "pensante")

| Task | O que faz |
|---|---|
| `generate_character_reference` | Gera as imagens de referência de um personagem (Nano Banana) |
| `generate_shot_image` | Gera a imagem de um shot passando as **imagens de referência** dos personagens presentes |
| `synthesize_line` | Gera o áudio de uma fala/narração (Gemini TTS) e mede a duração |
| `generate_music` | Trilha de fundo (Lyria) |
| `fetch_sfx` | Busca o SFX numa biblioteca local/licenciada (o Gemini não é forte em SFX) |
| `render_video` | `Timeline` → ffmpeg → `.mp4` + `.srt` |

### 4.3 Esqueleto de um agente

```python
from dataclasses import dataclass
from pydantic_ai import Agent, RunContext

@dataclass
class StudioDeps:
    db: AsyncSession
    story_id: UUID
    client_profile: ClientProfile

storyboarder = Agent(
    model=settings.models.creative,          # ex.: "google-gla:gemini-<pro>"
    deps_type=StudioDeps,
    output_type=Storyboard,                  # saída validada pelo Pydantic
    instructions=load_prompt("storyboarder.md"),
)

@storyboarder.instructions
def brand_rules(ctx: RunContext[StudioDeps]) -> str:
    return ctx.deps.client_profile.as_prompt()

@storyboarder.tool
async def get_character(ctx: RunContext[StudioDeps], name: str) -> CharacterSheet:
    """Retorna a ficha visual de um personagem da história."""
    return await repo.get_character(ctx.deps.db, ctx.deps.story_id, name)
```

Os prompts ficam em arquivos `.md` versionados em `studio/prompts/`, não em strings no código.

---

## 5. Pipeline e máquina de estados

```
DRAFT
  └─► CONCEPT_GENERATING ─► CONCEPT_READY
        └─► SCRIPT_GENERATING ─► SCRIPT_REVIEW ⏸ (humano aprova / pede ajuste)
              └─► ART_GENERATING ─► ART_REVIEW ⏸ (aprovar visual dos personagens)
                    └─► STORYBOARD_GENERATING ─► STORYBOARD_READY
                          └─► PRODUCING  (paralelo: imagens + vozes + música + SFX)
                                └─► QA  (Revisor; shots reprovados voltam para PRODUCING)
                                      └─► EDITING ─► RENDERING ─► FINAL_REVIEW ⏸
                                                                    └─► DONE
Qualquer estado ─► FAILED (com motivo; pode ser retomado)
```

Regras do orquestrador:

- Ele é **reativo e idempotente**: recebe um evento (ou roda numa varredura periódica), lê o estado no Postgres e enfileira o que falta. Rodar duas vezes não duplica trabalho.
- Em `PRODUCING`, enfileira um **grupo** Dramatiq com uma task por shot e por fala; a etapa termina quando todos os assets obrigatórios estão `ready`.
- O loop do QA tem **limite de tentativas** por shot (ex.: 3). Depois disso, vai para revisão humana.
- Os checkpoints (⏸) só avançam com um comando explícito do usuário (`studio approve <story> script`).
- Um feedback humano ("deixa o final mais engraçado") vira input do agente da etapa e gera uma **nova versão** do artefato.

---

## 6. Eventos (Redis Streams)

### 6.1 Por que Streams e não pub/sub

O pub/sub é *fire-and-forget*: se o consumidor estiver fora do ar, o evento se perde. Os Streams guardam os eventos num log, permitem que cada consumidor continue de onde parou, exigem confirmação (`XACK`) e reentregam o que não foi confirmado. Como o Redis já está na stack por causa do Dramatiq, isso não acrescenta nenhum serviço novo.

### 6.2 Stream e consumer groups

Um stream principal por ambiente, `studio.events`. Cada grupo recebe **todos** os eventos; dentro de um grupo, os eventos são **divididos** entre os consumidores (escala horizontal).

```
stream: studio.events   (MAXLEN ~100k, aparado aproximadamente)
  ├── grupo "orchestrator"  → avalia o estado e enfileira o próximo passo (precisa de garantia)
  ├── grupo "event-logger"  → grava cada evento em event_log (Postgres)
  └── grupo "ui"            → repassa para a CLI/UI via SSE/WebSocket
```

```python
# publicar (helper em studio/events/)
r.xadd("studio.events", event.to_fields(), maxlen=100_000, approximate=True)

# consumir
msgs = r.xreadgroup("orchestrator", consumer_name, {"studio.events": ">"},
                    count=50, block=5000)
for stream, entries in msgs:
    for msg_id, fields in entries:
        handle(Event.from_fields(fields))   # handlers idempotentes
        r.xack("studio.events", "orchestrator", msg_id)
```

Regras:

- **Handlers idempotentes:** a entrega é *at-least-once*, então o mesmo evento pode chegar duas vezes. O `id` do evento serve para deduplicar.
- **Reivindicar pendentes:** cada consumidor roda `XAUTOCLAIM` periodicamente para assumir mensagens que ficaram sem `XACK` por mais de N segundos (um consumidor que caiu no meio do processamento).
- **Dead letter:** depois de N reentregas (contador da `XPENDING`), o evento vai para `studio.events.dlq` e é registrado como erro.
- **Retenção:** `MAXLEN` aproximado no `XADD`. O histórico completo fica no `event_log` do Postgres.
- **UI por história:** o grupo `ui` filtra por `story_id`; não é preciso um stream por história.

### 6.3 Formato do evento

```json
{
  "id": "evt_01J...",
  "type": "shot.image.completed",
  "story_id": "…",
  "entity_id": "shot_…",
  "payload": { "asset_id": "…", "version": 2 },
  "ts": "2026-11-19T14:03:00Z"
}
```

Convenção: `<entidade>.<ação>.<started|completed|failed>`, além de `story.stage.changed` e `story.awaiting_approval`.

Exemplos: `script.generation.completed`, `shot.image.failed`, `line.audio.completed`, `video.render.completed`.

No stream, os campos são planos (`type`, `story_id`, `entity_id`, `ts`) e `payload` vai serializado como JSON.

### 6.4 Evolução: outbox no Postgres

Hoje existe uma pequena janela entre "gravei o estado no banco" e "publiquei o evento" (o processo pode cair entre os dois). Como o orquestrador também faz uma varredura periódica do estado, isso não trava nenhuma história. Se um dia for preciso garantia total, adota-se o **padrão outbox**: o evento é gravado numa tabela `outbox` na mesma transação da mudança de estado, e um *relay* publica no stream e marca como enviado.

---

## 7. Modelo de dados (PostgreSQL)

```
client            id, name, brand_profile JSONB (tom, público, paleta, proibições, CTA)
story             id, client_id, title, briefing, format (9:16|16:9), target_duration_s,
                  stage, status, created_at
artifact          id, story_id, kind (concept|script|style_bible|storyboard|timeline),
                  version, data JSONB, approved_at, feedback
character         id, story_id, name, description, voice_config JSONB
scene             id, story_id, order, summary
shot              id, scene_id, order, spec JSONB (prompt, câmera, duração, sfx), status
line              id, scene_id, shot_id?, speaker (narrator|character_id), text, emotion
asset             id, story_id, owner_type, owner_id, kind (image|audio|music|sfx|video|srt),
                  path, version, status, meta JSONB (duração, dimensões), is_current
agent_run         id, story_id, agent, model, input JSONB, output JSONB,
                  input_tokens, output_tokens, cost_usd, duration_ms, error
event_log         id, type, story_id, entity_id, payload JSONB, ts
```

Notas:

- Os artefatos são **versionados** (`artifact.version`, `asset.version` + `is_current`). Nada é sobrescrito.
- O `JSONB` guarda os modelos Pydantic serializados; colunas "de verdade" só para o que se consulta ou filtra.
- O `agent_run` registra **custo por chamada**, o que permite calcular quanto custa cada vídeo.
- Migrations com **Alembic**; acesso via **SQLAlchemy 2 (async)** ou SQLModel.

---

## 8. Schemas principais (Pydantic)

```python
class CameraMove(BaseModel):
    type: Literal["static", "zoom_in", "zoom_out", "pan_left", "pan_right",
                  "ken_burns", "shake"]
    intensity: float = Field(0.1, ge=0, le=1)

class ShotSpec(BaseModel):
    order: int
    framing: Literal["wide", "medium", "close_up", "extreme_close_up", "over_shoulder"]
    characters: list[str]               # nomes → busca as imagens de referência
    image_prompt: str
    camera: CameraMove
    line_ids: list[str] = []            # falas que tocam durante o shot
    sfx: list[str] = []                 # ex.: "porta rangendo", "notificação de celular"
    min_duration_s: float = 1.5

class Storyboard(BaseModel):
    format: Literal["9:16", "16:9"]
    shots: list[ShotSpec]

class TimelineClip(BaseModel):
    shot_id: str
    image_path: str
    start_s: float
    duration_s: float
    camera: CameraMove
    transition_in: Literal["cut", "fade", "dissolve"] = "cut"

class AudioTrackItem(BaseModel):
    path: str
    start_s: float
    volume: float = 1.0
    kind: Literal["voice", "music", "sfx"]

class Timeline(BaseModel):
    width: int
    height: int
    fps: int = 30
    clips: list[TimelineClip]
    audio: list[AudioTrackItem]
    subtitles: list[tuple[float, float, str]]   # (início, fim, texto)
```

A `Timeline` é o contrato entre o mundo do LLM e o render. O render **nunca** chama um LLM.

---

## 9. Consistência visual

É o maior desafio do animatic com IA. Estratégia:

1. O **Diretor de Arte** define uma `StyleBible`: estilo, paleta, iluminação e um "sufixo de estilo" fixo, adicionado a todo prompt.
2. Cada personagem ganha uma **ficha visual** e 1–3 **imagens de referência** aprovadas pelo humano.
3. Toda geração de shot envia ao Nano Banana as imagens de referência dos personagens presentes, mais o sufixo de estilo.
4. O **Revisor** compara a imagem do shot com as referências e reprova as divergências.

---

## 10. Áudio

- **Vozes:** Gemini TTS. Cada personagem tem um `voice_config` (voz, estilo, ritmo); o narrador também. As falas são geradas uma a uma, para permitir refazer só uma e medir a duração exata.
- **Música:** Lyria, ou uma biblioteca licenciada. Com *ducking* (volume baixa quando há fala), aplicado no render.
- **SFX:** biblioteca local/licenciada indexada por tags; o Storyboarder pede o SFX por descrição e a task escolhe o melhor match.
- **Legendas:** geradas a partir do texto das falas + tempos da timeline (não precisa de transcrição).

---

## 11. Render

- **ffmpeg**, chamado a partir de Python (filtros `zoompan`, `xfade`, `amix`, `sidechaincompress` para ducking, `subtitles`).
- Opção mais simples para começar: **MoviePy**; migrar para ffmpeg puro se a performance for um problema.
- Entrada: `Timeline` JSON. Saída: `.mp4` (H.264/AAC) + `.srt`.
- O render é determinístico: a mesma timeline sempre gera o mesmo vídeo.

---

## 12. Filas Dramatiq

| Fila | Conteúdo | Concorrência |
|---|---|---|
| `agents` | Execução dos agentes Pydantic AI | baixa/média |
| `media.image` | Geração de imagem | limitada pelo rate-limit da API |
| `media.audio` | TTS, música | limitada pelo rate-limit da API |
| `render` | ffmpeg | 1–2 por máquina (CPU pesado) |
| `orchestrator` | Avaliar o estado e enfileirar próximos passos | 1 |

Middlewares: `Retries` (com backoff para erros 429/5xx), `TimeLimit`, `Callbacks` (publicar `*.completed`/`*.failed`) e um middleware próprio que grava `agent_run` e o custo.

---

## 13. Observabilidade e custo

- **Logfire** (integração nativa com o Pydantic AI): mostra cada prompt, resposta, chamada de ferramenta, tokens e latência. Essencial para aprender e ajustar os prompts.
- Tabela `agent_run` + uma view `story_cost` que soma o custo por história.
- `event_log` para reconstruir "o que aconteceu" com uma história.

---

## 14. Estrutura de pastas

```
revisio-studio/
├── docs/
│   └── architecture.md
├── studio/
│   ├── agents/          # um arquivo por agente
│   ├── prompts/         # prompts .md versionados
│   ├── schemas/         # modelos Pydantic (StoryConcept, Script, Storyboard, Timeline...)
│   ├── orchestrator/    # máquina de estados
│   ├── tasks/           # actors Dramatiq
│   ├── providers/       # wrappers Gemini: text, image, tts, music (interfaces trocáveis)
│   ├── render/          # Timeline → ffmpeg
│   ├── events/          # Redis Streams: publish, consumer groups, tipos de evento
│   ├── storage/         # local / S3
│   ├── db/              # modelos, repositórios, migrations (Alembic)
│   └── config.py        # pydantic-settings: chaves, nomes de modelos, limites
├── assets/sfx/          # biblioteca de efeitos sonoros
├── data/                # storage local (gitignored)
├── tests/
├── cli.py               # typer: new, status, approve, retry-shot, render
├── docker-compose.yml   # postgres, redis, (minio), worker
└── pyproject.toml       # uv
```

---

## 15. Roadmap de construção

| Fase | Entrega | Aprendizado principal |
|---|---|---|
| **0. Protótipo** | Script único: Showrunner → Roteirista → Storyboarder, salvando JSON | Pydantic AI, saída estruturada, escrita de prompts |
| **1. Primeiro animatic** | + imagens (Nano Banana) + TTS + render MoviePy/ffmpeg, tudo síncrono | Consistência visual, sincronizar áudio e imagem |
| **2. Persistência** | Postgres, versionamento, checkpoints via CLI | Modelagem, refazer partes |
| **3. Distribuído** | Dramatiq + Redis, eventos via Redis Streams, orquestrador | Paralelismo, retry, idempotência |
| **4. Qualidade** | Agente Revisor, loop de correção, custo por vídeo, Logfire | Avaliação de saída de IA |
| **5. Interface** | UI web para aprovar etapas e ver progresso em tempo real | — |

A infra distribuída fica de propósito para a fase 3: o que mais exige iteração no começo é a **qualidade criativa** (prompts, estilo, ritmo), não a fila.

---

## 16. Decisões em aberto

- [x] Fonte de SFX: Freesound (CC0) + trilhas manuais (Pixabay Music), numa biblioteca local.
- [ ] Idioma e sotaque das vozes; o Gemini TTS atende bem o PT-BR para todos os personagens?
- [ ] Usar o Veo para shots pontuais com movimento real, ou manter animatic puro?
- [ ] Publicação automática no Instagram/YouTube, ou só exportar o arquivo?
- [ ] Formato do perfil de marca da Revisio (tom, público, CTA, o que nunca dizer).
- [ ] Orçamento por vídeo, para definir limites de retry e escolha de modelos.
