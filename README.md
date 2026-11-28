# Revisio Studio

A studio of AI agents that turns an idea into a series of short **animatic** videos (illustrated stills with camera moves, voices, sound design and burned-in subtitles) for Instagram Reels, YouTube Shorts and YouTube.

You talk to an agent about the idea, approve the series "bible" and then, for each chapter, approve the script, the art and the final video. Everything else (writing, drawing, recording voices, choosing sounds, editing and rendering) is done by agents and plain code, on a job queue built to survive failures.

<!-- TODO: a GIF or short MP4 of a finished chapter here. E.g.: ![Sample chapter](docs/sample.gif) -->

## Architecture

```mermaid
flowchart TB
    subgraph UI["Interfaces"]
        WEB["Browser<br/>React + Vite + TanStack Query"]
        CLI["CLI<br/>studio (Typer)"]
    end

    WEB -- "REST + SSE" --> API["FastAPI<br/>studio/api"]
    API --> CORE
    CLI --> CORE

    CORE["Core<br/>development · orchestrator · repo"]
    CORE <--> PG[("PostgreSQL<br/>source of truth:<br/>stories, versioned artifacts,<br/>jobs, costs, agent runs")]
    CORE -- enqueue --> Q[["Dramatiq queues on Redis<br/>agents · media.image · media.audio · render · series"]]

    subgraph WK["Workers (watched by a supervisor)"]
        AG["Pydantic AI agents<br/>structured, validated output"]
        MT["Deterministic tasks<br/>image · TTS · timeline · ffmpeg"]
    end

    Q --> AG
    Q --> MT
    AG --> GT["Gemini<br/>text models + fallbacks"]
    MT --> GM["Gemini<br/>image + TTS"]
    MT --> FS[("data/<br/>images, audio, MP4")]
    AG --> PG
    MT --> PG

    AG -- events --> RS[("Redis Streams<br/>studio.events")]
    MT -- events --> RS
    RS --> ORC["Orchestrator<br/>idempotent state machine"]
    ORC -- "next step" --> Q
    ORC <--> PG
    RS -- live updates --> API
```

### Agent pipeline

```mermaid
flowchart LR
    U([You]) <--> E[Strategist<br/>interview]
    E --> B[Series Writer<br/>bible]
    B -->|⏸ approve| C[Showrunner<br/>concept]
    C --> R[Screenwriter<br/>+ TTS voices]
    R -->|⏸ approve| A[Art Director<br/>style and character sheets]
    A -->|⏸ approve| S[Storyboarder<br/>shots]
    S --> P[Images +<br/>multimodal Reviewer]
    P --> SD[Sound Designer]
    SD --> ED[Edit<br/>timeline]
    ED --> F[ffmpeg<br/>render]
    F -->|⏸ approve| V([MP4])
```

- **The LLM plans, the code executes.** Each agent ([Pydantic AI](https://ai.pydantic.dev)) returns a validated artifact (script, storyboard, sound design). Generating images, recording voices, building the timeline and rendering are deterministic tasks.
- **Agents never talk to each other.** Each one reads the story state from Postgres and writes its own artifact (the blackboard pattern). An orchestrator, an idempotent state machine, decides the next step and enqueues only what is missing.
- **Audio sets the timing.** Voices are recorded before editing, and the real length of each line decides how long each image stays on screen. In exact-duration mode the video lands on the target to the frame, without speeding up or cutting any voice.
- **Continuity across chapters.** Whatever you approve becomes the series *canon* (voices, style, each character's look), and the bible tracks arcs, setups and payoffs, and tropes chapter by chapter.
- **A reviewer checks every image.** A multimodal agent compares each image with the character sheets; if it rejects one, the image is regenerated with the corrected prompt.

## The hard parts (and how they are handled)

- **Cost under control:** every call is priced and logged per story, and each story has a spending cap and pauses before going over it. The first real test (a 30-second story) cost R$ 6.96 (about US$ 1.30).
- **Failure is normal:** retries on 429/5xx, fallback models when the main one fails, detection and retry of stuck jobs, a supervisor that restarts crashed workers and requeues their work, a timeout on ffmpeg, and TTS clips that never end are thrown away and recorded again.
- **Nothing is overwritten:** every artifact and every asset is versioned. You can redo only shot 7, or only one line, with an instruction ("Ana smiling"), without redoing the rest.
- **Human in the loop:** approval checkpoints at the creative decisions, manual editing of lines and of the bible (checked live against the same rules the agent follows), and a version history with compare and restore.
- **Testable for free:** `STUDIO_FAKE_MODELS=1` swaps every model for sample responses, silent audio and placeholder images. The tests run against a real Postgres and Redis.

## Stack

Python 3.12 · Pydantic AI · Gemini (text, image and TTS) · PostgreSQL + SQLAlchemy + Alembic · Redis Streams · Dramatiq · ffmpeg · FastAPI + SSE · React + Vite + TypeScript + Tailwind + TanStack Query · Logfire

The full design is in [docs/architecture.md](docs/architecture.md) (in Portuguese).

> The project started as a way to make series for Revisio, a study app for medical residency exams in Brazil. That is why the agents' prompts, the generated stories and the web interface are in Portuguese, and why the Strategist specializes in retention for short-form video. The studio itself is generic: each client brings its own brand profile.

---

## Setup

```bash
cp .env.example .env          # set GEMINI_API_KEY (image models require billing enabled)
uv sync
podman-compose up -d          # Postgres + Redis (or: docker compose up -d)
uv run alembic upgrade head   # creates the tables
cd web && npm install && npm run build && cd ..   # builds the web interface (once per update)
```

You also need `ffmpeg` (with libass) and the Noto Sans font.

The brand profile the agents follow lives in `clients/<client>.toml`. [clients/exemplo.toml](clients/exemplo.toml) is a fictional sample; copy it or create a new one in the browser. `DEFAULT_CLIENT` in `.env` picks the one used when you don't choose.

**No-cost mode:** `STUDIO_FAKE_MODELS=1` runs everything without calling Gemini (agents with sample answers, silent voices, placeholder images). Use it to try the interface and the whole flow for free; the top bar shows "Modo de teste".

## Running

```bash
uv run studio up --web                       # workers + orchestrator + web interface
STUDIO_FAKE_MODELS=1 uv run studio up --web  # the same, without spending anything
uv run studio up                             # workers + orchestrator only (CLI use)
```

For separate processes (production): `uv run studio worker` and `uv run studio orchestrator`.

## Using the studio in the browser

Open **http://localhost:8000**. Only this machine can reach it (it listens on 127.0.0.1, no login). The API docs are at `/docs`. The interface is in Portuguese; button names below are given as they appear, with a translation.

### Your first chapter, step by step

1. **Start a story.** Click **+ Nova história** (New story). Write the idea in one or two sentences. Leave the format and duration on "let the interview ask", or choose a standalone story or a series with N chapters, a duration and, if you want, **Duração exata** (exact duration). Pick the client and whether images are real (`gemini`) or placeholders. Click **Começar entrevista** (Start interview).
2. **Answer the interview.** The Strategist asks one question at a time, and each question comes with clickable options. Type your own answer (Enter sends, Shift+Enter adds a line), click an option, or use **Decide você** (You decide). The sheet on the right shows what has been decided and what is missing (`x de y obrigatórios`, x of y required); you can edit any field by hand. When you've had enough, **Gerar a bíblia agora** (Write the bible now) closes the interview; **Pausar** (Pause) keeps it for later.
3. **Approve the bible.** The series is created and the Series Writer writes the bible in the background (about a minute); the series page tells you when it arrives. Read it in tabs: overview, long arc, episode structure, setups (a chapter-by-chapter matrix), tropes and chapters. Then:
   - **Aprovar bíblia** (Approve bible) approves it and starts chapter 1;
   - **Pedir ajuste ao agente** (Ask the agent for changes) writes a new version from your feedback;
   - **Editar** (Edit) opens the full form, checked live with the agent's rules.
4. **Approve the script.** In the chapter page, the **Roteiro** (Script) tab shows every line with a player, **Ouvir tudo** (Play all) and the real duration, because voices are already recorded. Edit a line's text or emotion by hand if needed, then click **Aprovar** (Approve) or **Pedir ajuste** (Request changes).
5. **Approve the art.** The **Arte** (Art) tab shows the style and the character reference sheets. **Refazer ficha** (Redo sheet) regenerates one sheet. Approving the art locks each character's look for the following chapters.
6. **Watch production.** Storyboard, images (with the Reviewer's verdict per shot), sound design, edit and render run by themselves; the page updates live. If something fails, the banner offers **Tentar de novo** (Try again) or **Continuar com R$** (Continue with a higher budget).
7. **Approve the video.** The **Vídeo** tab has the player and **Baixar MP4** (Download MP4). To fix a detail, redo one shot, line, the sound design or the edit, with an instruction such as "O que mudar nesta imagem?" (What should change in this image?) for a shot or "Como deve soar?" (How should it sound?) for a line.
8. **Next chapter.** Back on the series page, **Começar capítulo N** (Start chapter N) shows a cost forecast next to it. The next chapter only starts once the previous chapter's art is approved, so characters inherit their look; **Começar mesmo assim** (Start anyway) forces it, with a warning.

Turn on the bell in the top bar to get **system notifications** whenever something is waiting for you, even with the tab in the background.

### Pages

- **Painel** (Dashboard, `/`): what is waiting for you (script, art, video, bible), what is in production, what went wrong (with Try again and Raise budget), paused interviews and series.
- **Nova história** (`/nova`): the idea, the format, the duration and production options. **Começar entrevista** is the normal path; **Avulsa rápida** (Quick standalone) and **Série rápida** (Quick series) skip the interview.
- **Entrevista** (`/entrevistas/<id>`): the conversation on the left, streamed as the agent writes it (native JSON output read while it arrives), and the story sheet on the right.
- **Chapter** (`/historias/<id>`): the stage bar, the buttons for the current stage and 7 tabs:
  - **Conceito** (Concept);
  - **Roteiro** (Script): lines with player, duration, setups, voices and versions;
  - **Arte** (Art): style and character sheets;
  - **Storyboard e produção**: shots with the Reviewer's verdict, prompt, versions and Redo image;
  - **Som** (Sound);
  - **Vídeo**: player, redo shot/line/sound/edit, download;
  - **Atividade** (Activity): events, jobs, costs and agent runs.

  Other actions on this page:
  - **Editar fala** (Edit line, before approving the script): change text and emotion by hand. It becomes a new script version and only that line is recorded again, with no agent call. The automatic trim for duration never undoes your edit.
  - **Reabrir roteiro** (Reopen script): send an approved chapter back to the script, even with the video done. Concept, art and sheets stay; everything after the script is redone, and the art doesn't need approval again.
  - **Arquivar** (Archive, in the header): hides the story from the dashboard and lists without deleting anything.
- **Série** (`/series/<id>`): the bible in tabs, with these actions:
  - **Aprovar bíblia** (Approve bible), **Pedir ajuste ao agente** (Ask the agent for changes) and **Editar** (Edit). In the edit form, chapters already produced are locked.
  - **Reabrir entrevista** (Reopen interview) and **Baixar .md** (Download .md).
  - **Mudar duração e formato** (Change duration and format).
  - Every version is kept (from the agent or from you, with note and approval date), with **Ver** (View), **Comparar com a atual** (Compare with current) and **Restaurar** (Restore).
  - After a chapter's script is approved, **Propor ajustes do arco** (Propose arc changes) asks the Series Writer to adjust the following chapters based on the approved scripts. You see a field-by-field diff and choose **Aceitar** (Accept) or **Descartar** (Discard). It only costs when you ask.
- **Histórias** and **Séries** (`/historias`, `/series`): lists with filters and **Mostrar arquivadas** (Show archived).
- **Sons** (Sounds, `/sons`): the sound library with type, duration, license, tags, player and filters. **Importar arquivo** (Import file) normalizes to FLAC; **Buscar no Freesound** (Search Freesound) needs `FREESOUND_API_KEY`.
- **Clientes** (Clients, `/clientes`): each brand profile (`clients/<slug>.toml`), with a warning while any field is still marked HIPÓTESE (hypothesis). **Salvar** (Save) writes both the file and the database; it applies to the agents' next steps, including stories in progress. **Novo cliente** creates one.
- **Workers** (`/workers`): refreshes by itself and shows:
  - the live processes and what each thread is doing right now (which job, for which story, for how long);
  - the Dramatiq queues (waiting, delayed, dead);
  - running and queued jobs, with "waiting for retry" and "no worker" for lost jobs;
  - jobs finished per type in the last hour and their average time;
  - failures in the last 24 h.

  A thread running far beyond its usual time turns yellow ("parece travada", looks stuck). **Reiniciar** (Restart, on a process) and **Reiniciar workers** (Restart workers, at the top) kill the worker at once, along with anything it started (a stuck ffmpeg, for example), requeue its work and start a new one. The interrupted tasks start over.

Developing the interface: `uv run studio up --web --reload` in one terminal and `cd web && npm run dev` in another (http://localhost:5173). Changed the API? `cd web && npm run gen:api` regenerates the TypeScript types.

## Using the studio from the terminal

With `uv run studio up` running in one terminal, start a story in another. Every new story starts with an **interview**:

```bash
uv run studio new                      # or: uv run studio new --idea "your idea"
```

The **Strategist** (an Instagram content strategist focused on retention and growth for short videos) talks to you in the terminal, one question at a time, and offers options when you don't know what to answer. It flags the risk when a choice hurts retention (a slow opening, an ending that closes everything) and fills in the **story sheet**:
- format (standalone or series), duration and audience;
- premise and hook, protagonists and tone;
- long arc and episode arc;
- **how each chapter ends** (closed case or a question at the end);
- **audience interaction** (what makes people comment, share and save);
- setups, tropes, brand, and what must never happen.

In the final summary it gives a retention read: the biggest risk and the metrics to watch in the first chapters. The code only lets the interview finish once the required fields are filled.

| Interview command | What it does |
|---|---|
| `/ficha` | Shows what has been decided and what is missing |
| `/decide` | Lets the Strategist decide the current point |
| `/rascunho` | Ends now; the Screenwriter decides whatever is missing |
| `/sair` (or Ctrl+C) | Pauses; continue with `studio interview resume <id>` |

At the end, the **Series Writer** writes the **bible** from the sheet, and the studio shows it and saves it to `data/series/<id>/biblia_vN.md`. The bible is narrative only:

- **main points:** logline, premise, characters (want, obstacle, arc), tone and world;
- **long arc:** beginning, turn, crisis and resolution, plus what moves forward in each chapter;
- **episode arc:** the beats every chapter follows, plus each chapter's case;
- **setups and payoffs:** what is planted, where it is reinforced and where it pays off;
- **tropes:** each one followed or subverted.

Characters' looks and voices are not in the bible: they are approved in the first chapter where each character appears and then locked in the canon. A **standalone story** is a series with 1 chapter and the same flow.

```bash
uv run studio bible show <series>                # read the bible (✓ marks setups already done)
uv run studio bible revise <series> "feedback"   # new version (chapters already produced don't change)
uv run studio bible approve <series>             # approve and start chapter 1
uv run studio interview resume <interview>       # go back to the interview and rewrite the bible
uv run studio interview list | show <id>         # interviews, sheet and conversation
```

Follow production:

```bash
uv run studio watch <id>      # live events
uv run studio status <id>     # stage, jobs, versions, tokens, video path
uv run studio jobs [<id>]     # what is running, for how long, which worker has it, last error
```

`<id>` accepts the first 8 characters. Use `--images placeholder` to test without paying for images. To skip the interview and the bible: `studio new --rapido --idea "your idea" --duration 40`.

### Pipeline and checkpoints

```
Interview → Bible ⏸ → [per chapter] Concept → Script (+ voices) ⏸ → Art ⏸ → Storyboard → Production (+ Reviewer) → Edit → Render ⏸ → Done
```

At the ⏸ stages the story stops and waits for you:

| Command | What it does |
|---|---|
| `studio show <id> script` (or `concept`, `art`, `storyboard`, `casting`, `video`) | Shows the artifact |
| `studio approve <id>` | Approves and moves to the next stage |
| `studio revise <id> "feedback"` | New version of the script or the art, with your feedback |
| `studio redo <id> shot:7` | Redoes one image (or `line:2.1`, `ref:Bia`), then the edit and the render |
| `studio redo <id> shot:3 -i "Ana smiling"` | Redo with an instruction |
| `studio reopen <id> "request" --duration 179 --exact` | Sends an approved chapter back to the script |
| `studio retry <id>` | Resumes after a failure |

Nothing is overwritten: every artifact and every asset gets a new version in Postgres, and files are kept in `data/stories/<id>/` with a `_vN` suffix.

## Series (multiple chapters)

```bash
uv run studio series chapter <series> 2                                     # start chapter 2 (bible approved)
uv run studio series chapter <series> 2 --force                             # ...even if chapter 1's art isn't approved
uv run studio series chapter <series> 2 -q @question.txt -a C -e @comment.txt   # ...with a target question
uv run studio series format <series> pergunta                               # change the format (caso | pergunta)
uv run studio series duration <series> 179 --chapters                       # change the duration
uv run studio series list
uv run studio series new --idea "your idea" --chapters 5 --duration 45     # quick mode: bible without interview
```

Each chapter becomes a normal story, with its own approvals, reviewer, cost and budget. Every agent receives the bible, what this chapter must **plant, reinforce and pay off**, and a summary of **what has happened so far** (built from the approved scripts of previous chapters, at no API cost).

- The **Screenwriter** records in the script (`setups`) each setup it makes and in which scene; if one the bible asks for is missing, the validator sends the script back.
- The **Storyboarder** must show each **visual** setup on screen, in a shot of the right scene (`setup_ids`).
- **Revising the bible** mid-season keeps chapters already produced as they were; a new setup only goes into chapters not yet produced. Every new version waits for approval again.

Whatever you **approve** in a chapter becomes the series **canon**. Approving the script locks the voices; approving the art locks the style, the look and the reference sheet of each character. Later chapters inherit all of it at no cost, and only new characters go through the agents. The canon shows up in `studio bible show`.

**Target question.** When starting a chapter (in the browser, the Start button opens a form), you can paste the exam question the chapter will dramatize: the stem with its options, the answer key and, optionally, the explanation. The case uses its clinical data, the decision in the story follows the answer key, and in question mode the 3 options at the end come from the answer key and the 2 most tempting distractors. Without a question, the Screenwriter builds the case from the bible's topic.

**How each chapter ends** (`episode_mode`, per series):

- **Closed case** (`caso`, default): the case opens and closes within the chapter, with a hook for the next one.
- **Question at the end** (`pergunta`): the chapter stops at the clinical decision, and the Narrator gives 3 options (A, B or C) for the audience to comment on. The next chapter opens with the answer: what the protagonist chose, what happened, and the answer key in one sentence.
  - The bible says, chapter by chapter, the question's topic and whether she gets it right. She gets about 1 in 3 wrong, with a reversible setback that is fixed in time.
  - The last chapter answers and closes the season without a new question.
  - The question from each approved script is passed to the next chapter automatically.
  - The validator rejects a script that doesn't open with the answer, doesn't end with the Narrator giving A, B and C, or where her choice contradicts the bible.

Changing the format of a series that already has a bible asks the Series Writer for a new version of the bible in that format; chapters already produced don't change, and the new version waits for your approval.

## How it works

- **Agents** (Pydantic AI, `studio/agents/`) only make creative decisions and return validated artifacts.
- **Development** (`studio/pipeline/development.py`): interview, bible, approval and starting chapters. The CLI and the web API call the same functions.
- **Orchestrator** (`studio/pipeline/orchestrator.py`): a state machine that reads the state in Postgres and enqueues only what is missing. It is idempotent.
- **Dramatiq workers** (`studio/tasks.py`): queues `agents`, `media.image`, `media.audio`, `render` and `series`, with retries on 429/5xx.
- **Events** (`studio/events.py`): Redis Streams with consumer groups `orchestrator` and `event-logger` (which writes to `event_log`). The web interface follows the same stream over SSE.
- **API** (`studio/api`): a thin FastAPI layer over the core; the frontend (`web/`) uses TypeScript types generated from the OpenAPI schema.

| Agent | File | Output |
|---|---|---|
| Strategist (interview) | `studio/agents/interviewer.py` | `InterviewTurn` (sheet + next question) |
| Series Writer | `studio/agents/series_writer.py` | `SeriesBible` |
| Showrunner | `studio/agents/showrunner.py` | `StoryConcept` |
| Screenwriter | `studio/agents/screenwriter.py` | `Script` |
| Art Director | `studio/agents/art_director.py` | `StyleBible` |
| Storyboarder | `studio/agents/storyboarder.py` | `Storyboard` |
| Voice casting | `studio/agents/casting.py` | `Casting` |
| Reviewer (QA, multimodal) | `studio/agents/reviewer.py` | `ShotReview` |
| Sound Designer | `studio/agents/sound_designer.py` | `SoundDesign` |

The editor is not an agent: the timeline is built by code from the storyboard and the real audio durations.

### Reliability

- **Supervisor:** `studio up` (and `studio worker`) watches the worker. If it dies, a new one starts within 2 s. On startup, work picked up by dead workers goes back to the queue. On Ctrl+C, no worker or ffmpeg is left behind. An ffmpeg command running longer than 15 min (`FFMPEG_TIMEOUT_S`) is interrupted and the job retries.
- **Stuck jobs:** each attempt has a time limit: 30 min for agents, 6 min for images, 4 min for lines and 20 min for render. Every 30 s the orchestrator looks for jobs that no worker is running and whose attempt went past that limit (plus 5 min of grace). The first time, it creates a new attempt by itself. If the job gets stuck again, the story stops with the reason and waits for **Try again**.
- **TTS that goes off the rails** (audio that never ends, or far too long for the text) is discarded and generated again.

## Sounds (effects and music)

The sound library lives in `library/` (outside git) and in Postgres, and is shared by all stories. During production, the **Sound Designer** picks the effects for each shot and the music track, only from sounds in the library. The music loops or is trimmed to the video length and ducks automatically when someone speaks. With no music in the library, the video uses a placeholder track.

| Command | What it does |
|---|---|
| `studio sounds list [--kind sfx\|music] [-q search]` | Lists the library |
| `studio sounds add file.mp3 --kind music --description "calm lo-fi" --license Pixabay` | Imports a sound you downloaded |
| `studio sounds fetch "door creak"` | Searches Freesound (CC0 only) and imports |
| `studio show <id> sound` | Shows what the Sound Designer picked |
| `studio redo <id> sound` | Redoes the sound design, the edit and the render |

- **Freesound (effects, automatic):** create a free account at freesound.org, get a key at https://freesound.org/apiv2/apply and set `FREESOUND_API_KEY=...` in `.env`. For each story, the studio searches (in English) for the sounds the storyboard asks for and imports only **CC0** ones (public domain, no attribution required).
- **Music (manual):** download tracks from [Pixabay Music](https://pixabay.com/music/), whose license allows commercial use without attribution, and import them with `studio sounds add`. A good description of the mood ("calm lo-fi", "playful piano") helps the Sound Designer choose.
- Every imported sound is normalized (loudness and format) so it sounds even in the mix. If a sound requires attribution (CC BY), the render writes `<video>.creditos.txt` for you to paste into the post caption.

## Quality and cost

- **Voices recorded at the script stage:** you approve the script already knowing the real duration (`studio show <id> audio` lists the audio files). If the estimated video runs more than 25% over the target, the Screenwriter gets an automatic request to cut, at most 2 times.
- **Exact duration** (an option in New story, or `--exact`): the video lands on the target to the frame (e.g. 179 s = 2:59, the Reels maximum).
  - The Screenwriter aims for 88% to 103% of the target.
  - Once voices are recorded, if the estimated video is below 88% or above 104%, the script goes back asking for more dialogue or a cut (up to 2 times in a row).
  - In the edit, `studio/pipeline/fit.py` adds or removes the difference only in the pauses (the end of each shot after its line, and shots without lines). Voices are never sped up or cut.
- **Reviewer:** each shot image is compared with the character sheets.
  - If it is rejected, the Reviewer writes a corrected description and the image is regenerated once (at most 2 images per shot).
  - If the second one is also rejected, `status` shows a warning for you to decide (`studio redo`).
  - `studio show <id> storyboard` shows the verdict for each shot, and `studio new --no-review` turns the Reviewer off.
- **Budget:** each story has a spending cap (default R$ 8, or `studio new --budget 5`). When it reaches the cap, it pauses before spending more; to continue, use `studio retry <id> --budget 12`.
- **Cost:** `studio status` shows the cost in BRL per category, counting every version. Prices are in `studio/config.py` (`prices`) and the exchange rate is `USD_BRL` in `.env`.
- **Logfire (optional):** create a project at [logfire.pydantic.dev](https://logfire.pydantic.dev), create a write token and set `LOGFIRE_TOKEN=...` in `.env`. You then see every prompt, response, validation, token count and timing for each agent.

Prompts live in `studio/prompts/`, models in `.env`/`studio/config.py`, and each client's profile in `clients/<client>.toml`.

The agents use three model groups (`studio/llm.py`), each with fallbacks if the main model fails:

| Group | Variable | Default | Used by |
|---|---|---|---|
| Writing | `WRITER_MODEL` | `gemini-4-argon` | Strategist, Series Writer, Showrunner, Screenwriter, Art Director, Storyboarder |
| Review | `CREATIVE_MODEL` | `gemini-4-hydrogen` | Reviewer |
| Fast | `FAST_MODEL` | `gemini-3.8-flash` | Casting, Sound Designer |
| Image | `IMAGE_MODEL` | `gemini-3-pro-image` (Nano Banana Pro) | reference sheets and shot images |

Cost uses `prices` in `config.py`; `price_changes` switches a price on a given date (Argon goes from US$ 2/10 to 4/20 per 1M tokens on Dec 1, 2026). Each Nano Banana Pro image costs about US$ 0.134 at 1K or 2K (`IMAGE_SIZE`, default 2K), plus the reasoning it does before drawing (`image_thinking_prices`). A ~3-minute chapter uses 40 to 65 images, counting the ones the Reviewer sends back, so raise `STORY_BUDGET_BRL` in `.env` to keep the per-chapter cap from pausing production.

## Tests

```bash
uv run pytest
```

The tests need the Postgres and Redis from the compose file. They use a `studio_test` database, which is created and wiped on every run.

## License

[MIT](LICENSE)
