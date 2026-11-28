"""Modo sem custo (STUDIO_FAKE_MODELS=1): o estúdio inteiro roda sem chamar o Gemini.

Cada agente recebe um modelo falso (FunctionModel do Pydantic AI) que monta uma saída válida a
partir do contexto do próprio agente: o roteiro respeita a duração alvo e as plantações da bíblia, o
storyboard cobre todas as falas, a escalação usa vozes diferentes etc. As vozes viram silêncio com a
duração da fala e as imagens viram placeholders. Serve para testar a interface e o fluxo por R$ 0.
"""

import asyncio
import io
import json
import math
import wave

from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart, UserPromptPart
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, FunctionModel

from studio.config import settings

WORDS = ("hoje a gente testa o estúdio inteiro sem gastar nada e cada fala tem o tamanho certo para "
         "caber no vídeo do jeito que o roteiro pediu").split()
SAMPLE_RATE = 24_000


def enabled() -> bool:
    return settings.studio_fake_models


def model(deps) -> FunctionModel:
    """Um modelo falso que responde de acordo com o tipo de saída pedido pelo agente."""

    def build(messages, info: AgentInfo) -> tuple[str | None, dict]:
        """(nome da ferramenta de saída ou None se a saída é JSON nativo, os dados)."""
        if info.output_tools:
            tool = info.output_tools[0]
            name, title = tool.name, tool.parameters_json_schema.get("title", "")
        else:
            obj = info.model_request_parameters.output_object
            name, title = None, (obj.json_schema or {}).get("title") or obj.name
        builder = BUILDERS.get(title)
        if builder is None:
            raise RuntimeError(f"Modo sem custo: não sei responder '{title}'")
        return name, builder(deps, messages)

    def respond(messages, info: AgentInfo) -> ModelResponse:
        name, data = build(messages, info)
        part = ToolCallPart(name, data) if name else TextPart(json.dumps(data, ensure_ascii=False))
        return ModelResponse(parts=[part])

    async def stream(messages, info: AgentInfo):
        """Streaming falso: o JSON sai em pedaços, como um modelo de verdade escreveria."""
        name, data = build(messages, info)
        text = json.dumps(data, ensure_ascii=False)
        if name:
            yield {0: DeltaToolCall(name=name, json_args=text)}
            return
        for i in range(0, len(text), 12):
            yield text[i:i + 12]
            await asyncio.sleep(0.01)

    return FunctionModel(respond, stream_function=stream, model_name="fake")


def silence_wav(text: str) -> bytes:
    """Silêncio com a duração aproximada da fala (2,2 palavras por segundo)."""
    seconds = max(0.6, len(text.split()) / 2.2)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SAMPLE_RATE)
        w.writeframes(b"\x00\x00" * int(seconds * SAMPLE_RATE))
    return buf.getvalue()


# ------------------------------------------------------------------ saídas de exemplo

def _words(n: int, offset: int = 0) -> str:
    return " ".join(WORDS[(offset + i) % len(WORDS)] for i in range(n)).capitalize() + "."


def _last_user_text(messages) -> str:
    for m in reversed(messages):
        for p in reversed(getattr(m, "parts", [])):
            if isinstance(p, UserPromptPart) and isinstance(p.content, str):
                return p.content
    return ""


def _cast(deps) -> list[tuple[str, str]]:
    """(nome, papel) dos personagens: os da bíblia, os do conceito ou dois de exemplo."""
    if getattr(deps, "series", None):
        return [(c.name, c.role) for c in deps.series.characters[:2]]
    if getattr(deps, "concept", None):
        return [(c.name, c.role) for c in deps.concept.characters]
    return [("Ana", "protagonista"), ("Leo", "melhor amigo")]


def concept(deps, messages) -> dict:
    idea = deps.briefing.idea
    return {
        "working_title": idea[:50].rstrip(" .") or "História de teste",
        "premise": f"Uma história de teste a partir da ideia: {idea[:200]}",
        "audience_insight": "Quem estuda quer ver que não está sozinho.",
        "angle": "Tudo dá certo no modo de teste.",
        "tone": "comédia leve",
        "hook": "Um alarme toca e a protagonista acorda assustada.",
        "beats": ["o problema aparece", "a tentativa errada", "a virada", "a resolução"],
        "characters": [{"name": n, "role": r, "essence": f"{n}, {r}, quer resolver o problema"}
                       for n, r in _cast(deps)],
        "use_narrator": True,
        "brand_role": "A marca aparece como a ferramenta que ajuda no final.",
    }


def script(deps, messages) -> dict:
    target = deps.briefing.target_duration_s
    n_scenes = max(3, round(target / 15))
    n_lines = 2 * n_scenes
    words = min(28, max(3, round((target - 1.1 * n_lines) * 2 / n_lines)))
    cast = _cast(deps)
    setups = []
    if deps.series and deps.chapter:
        scene_for = {"planta": 1, "reforça": min(2, n_scenes), "colhe": n_scenes}
        for action, items in deps.series.setups_for(deps.chapter).items():
            setups += [{"setup_id": s.id, "action": action, "scene": scene_for[action],
                        "how": f"{s.what} aparece em quadro"} for s in items]
    scenes = []
    for n in range(1, n_scenes + 1):
        speaker = cast[(n - 1) % len(cast)][0]
        props = [u for u in setups if u["scene"] == n]
        summary = f"{speaker} em cena {n}" + "".join(f"; {u['how']}" for u in props)
        scenes.append({"number": n, "location": "quarto", "time_of_day": "noite", "summary": summary,
                       "lines": [{"speaker": "Narrador", "text": _words(words, n), "emotion": "calmo"},
                                 {"speaker": speaker, "text": _words(words, n + 3), "emotion": "animado"}]})
    title = deps.concept.working_title if deps.concept else "História de teste"
    out = {
        "title": title, "logline": "Uma história de teste do estúdio.", "hook": "O alarme toca.",
        "characters": [{"name": n, "role": r, "personality": "curiosa e determinada",
                        "visual_description": f"{n}: cabelo castanho, camiseta azul, tênis branco",
                        "voice_description": "jovem, animada"} for n, r in cast],
        "scenes": scenes, "call_to_action": "", "setups": setups,
    }
    if deps.question_mode():
        _question(deps, out, words)
    return out


def _question(deps, out: dict, words: int) -> None:
    """Modo pergunta: abre com a resposta do anterior e termina com o Narrador perguntando A, B ou C."""
    if q := deps.previous_question:
        out["resolves_previous"] = (f"Ela escolheu {q.protagonist_choice}; a certa era {q.answer}. "
                                    f"{q.consequence}")
    if deps.last_chapter():
        return
    last = out["scenes"][-1]["lines"]
    last.reverse()                                       # a última fala passa a ser do Narrador
    last[-1]["text"] = f"{_words(max(1, words - 4), 7)[:-1]}: A, B ou C?"
    right = deps.series.chapter(deps.chapter).protagonist_right
    out["final_question"] = {
        "decision": "O que ela faz primeiro?", "options": ["conduta certa", "distrator um", "distrator dois"],
        "answer": "A", "protagonist_choice": "A" if right is not False else "B",
        "consequence": "o paciente melhora" if right is not False else "o paciente piora e a chefe corrige",
        "pearl": "o sinal que decide é o primeiro da fila"}


def casting(deps, messages) -> dict:
    from studio.providers.tts import VOICES
    fixed = deps.fixed_voices or {}
    speakers = list(dict.fromkeys(line.speaker for line in deps.script.all_lines()))
    free = [v for v in VOICES if v not in fixed.values()]
    out = []
    for sp in speakers:
        voice = fixed.get(sp) or free.pop(0)
        out.append({"speaker": sp, "voice": voice, "reason": "voz de teste"})
    return {"assignments": out}


def style(deps, messages) -> dict:
    return {
        "style": "ilustração digital 2D", "palette": "azul, amarelo e branco", "lighting": "luz suave",
        "style_prompt": "flat 2D illustration, soft light", "avoid": ["texto na imagem"],
        "characters": [{"name": c.name, "visual_description": c.visual_description,
                        "silhouette": f"{c.name} de camiseta azul"} for c in deps.script.characters],
    }


def storyboard(deps, messages) -> dict:
    script = deps.script
    names = {c.name for c in script.characters}
    visual = {s.id for s in deps.series.setups if s.how == "visual"} if deps.series else set()
    shots = []
    for i, scene in enumerate(script.scenes, start=1):
        shots.append({
            "number": i, "scene_number": scene.number, "framing": "medium",
            "characters": sorted({ln.speaker for ln in scene.lines} & names),
            "image_prompt": scene.summary, "camera": {"type": "ken_burns" if i % 2 else "zoom_in"},
            "transition_in": "cut" if i == 1 else "dissolve", "line_ids": [ln.id for ln in scene.lines],
            "sfx": ["passos"] if i == 1 else [],
            "setup_ids": [u.setup_id for u in script.setups if u.scene == scene.number and u.setup_id in visual],
        })
    return {"music_mood": "lo-fi leve", "shots": shots}


def review(deps, messages) -> dict:
    return {"approved": True, "issues": [], "fixed_prompt": ""}


def sound_queries(deps, messages) -> dict:
    return {"sfx": [], "music": "lofi chill"}


def sound_design(deps, messages) -> dict:
    music = next((s.id for s in deps.library if s.kind == "music"), None)
    return {"cues": [], "music_id": music, "music_volume": 0.4, "notes": "Modo de teste."}


def bible(deps, messages) -> dict:
    """Bíblia válida. Numa revisão, parte da anterior e só completa o que falta."""
    n = deps.chapters
    first_free = max(deps.locked, default=0) + 1
    if deps.previous:
        data = deps.previous.model_dump()
        data["logline"] = data["logline"].removesuffix(" (revisada)") + " (revisada)"
    else:
        sheet = deps.sheet
        data = {
            "title": (deps.idea[:40].rstrip(" .") or "Série de teste"),
            "logline": f"Uma série de teste: {deps.idea[:120]}",
            "premise": sheet.premise if sheet and sheet.premise else deps.idea,
            "tone": sheet.tone if sheet and sheet.tone else "comédia leve",
            "world": "Uma cidade grande, hoje.",
            "characters": [{"name": "Ana", "role": "protagonista", "personality": "ansiosa e engraçada",
                            "want": "passar na prova", "obstacle": "o medo", "arc": "ganha confiança"},
                           {"name": "Leo", "role": "melhor amigo", "personality": "calmo",
                            "want": "ajudar a Ana", "obstacle": "a preguiça", "arc": "assume responsabilidade"}],
            "season_arc": "Começo no capítulo 1, virada no meio, desfecho no último.",
            "chapters": [],
        }
    data.setdefault("episode_structure", [])
    if not data["episode_structure"]:
        data["episode_structure"] = ["gancho", "tentativa errada", "virada", "resolução"]
    if not data.get("tropes"):
        data["tropes"] = [{"name": "plano perfeito que dá errado", "treatment": "subvertido",
                           "how": "o plano dá certo no último segundo"}]
    by_number = {c["number"]: c for c in data.get("chapters", [])}
    data["chapters"] = [{**{"number": i, "title": f"Capítulo {i}", "summary": f"O que acontece no capítulo {i}.",
                            "hook": "o alarme toca", "cliffhanger": "um novo problema aparece",
                            "episode_case": "", "season_progress": ""}, **by_number.get(i, {})}
                        for i in range(1, n + 1)]
    for c in data["chapters"]:
        c["episode_case"] = c.get("episode_case") or f"O caso do capítulo {c['number']}."
        c["season_progress"] = c.get("season_progress") or f"O arco avança no capítulo {c['number']}."
    if deps.episode_mode == "pergunta":                  # ela erra no 2º, 5º, 8º...: cerca de 1 em 3
        for c in data["chapters"]:
            if c["number"] not in deps.locked:
                c["topic"] = c.get("topic") or f"o tema {c['number']}"
                if c.get("protagonist_right") is None:
                    c["protagonist_right"] = c["number"] % 3 != 2
    if not data.get("setups"):
        if n == 1:
            data["setups"] = [{"id": "caneta", "what": "a caneta da sorte", "how": "visual", "plant_chapter": 1,
                               "plant": "está na mesa", "payoff_chapter": 1, "payoff": "salva a prova"}]
        elif n - first_free >= 1:
            plant, last = first_free, n
            reinforce = [math.ceil((plant + last) / 2)] if last - plant >= 3 else []
            data["setups"] = [
                {"id": "caneta", "what": "a caneta da sorte", "how": "visual", "plant_chapter": plant,
                 "plant": "está na mesa", "reinforce_chapters": reinforce, "payoff_chapter": last,
                 "payoff": "salva a prova"},
                {"id": "bordao", "what": "o bordão 'vai dar certo'", "how": "fala", "plant_chapter": plant,
                 "plant": "o Leo diz", "payoff_chapter": plant + 1, "payoff": "a Ana repete"}]
            # temporadas longas pedem mais plantações (ver series_writer.setup_range)
            from studio.agents.series_writer import setup_range
            free = list(range(first_free, n + 1))
            for k in range(2, setup_range(n)[0]):
                start = free[(k * (len(free) - 1)) // setup_range(n)[0]]
                end = min(n, start + 1 + k % 3)
                data["setups"].append({
                    "id": f"pista-{k}", "what": f"a pista {k}", "how": "visual", "plant_chapter": start,
                    "plant": "aparece no fundo", "reinforce_chapters": [start + 1] if end - start >= 3 else [],
                    "payoff_chapter": end, "payoff": "resolve o caso"})
    return data


def interview_turn(deps, messages) -> dict:
    """Primeira rodada: preenche a ficha inteira e pergunta se pode escrever. Depois: pronto."""
    sheet = deps.sheet
    if sheet.missing():
        idea = _last_user_text(messages).removeprefix("A ideia: ")
        kind = sheet.kind or "serie"
        return {"message": "Modo de teste: preenchi a ficha com valores de exemplo. Posso escrever a bíblia?",
                "options": ["Pode escrever", "Quero ajustar a ficha"],
                "sheet": {"kind": kind, "chapters": sheet.chapters or (1 if kind == "avulsa" else 3),
                          "duration_s": sheet.duration_s or 45, "audience": "quem estuda para provas",
                          "premise": idea or "uma história de teste", "protagonists": "Ana, que quer passar",
                          "tone": "comédia leve", "long_arc": "a Ana ganha confiança",
                          "short_arc": "caso da semana", "setups": "a caneta da sorte",
                          "engagement": "uma pergunta para o público comentar",
                          "tropes": "plano perfeito que dá errado"},
                "ready": False}
    if "ajustar" in _last_user_text(messages).lower():
        return {"message": "O que você quer mudar? Pode editar a ficha ao lado ou me dizer aqui.",
                "options": ["Está bom assim, pode escrever"], "sheet": {}, "ready": False}
    return {"message": "Fechado, vou escrever a bíblia.", "options": [], "sheet": {}, "ready": True}


BUILDERS = {
    "StoryConcept": concept, "Script": script, "Casting": casting, "StyleBible": style,
    "Storyboard": storyboard, "ShotReview": review, "SoundQueries": sound_queries,
    "SoundDesign": sound_design, "SeriesBible": bible, "InterviewTurn": interview_turn,
}
