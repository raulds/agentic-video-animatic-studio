"""Cânone da série: o que os capítulos aprovados fixam e os próximos herdam.

- Ao aprovar o ROTEIRO de um capítulo: as vozes escaladas entram no cânone.
- Ao aprovar a ARTE de um capítulo: o estilo, o visual de cada personagem e a ficha de referência
  (o arquivo da imagem) entram no cânone.

Quem entrou primeiro fica: um capítulo posterior só acrescenta personagens novos. Assim a Duda
tem a mesma ficha, o mesmo estilo e a mesma voz em todos os capítulos, e o estúdio não paga de
novo para gerar o que já existe.
"""

from sqlalchemy.orm import Session

from studio.db.models import Series, Story
from studio.pipeline import repo
from studio.schemas import Casting, CharacterLook, Script, StyleBible, VoiceAssignment

STYLE_FIELDS = ("style", "palette", "lighting", "style_prompt", "avoid")


def record(s: Session, story: Story) -> None:
    """Chamado quando um checkpoint de um capítulo é aprovado."""
    if not story.series_id or story.stage not in ("script", "art"):
        return
    series = s.get(Series, story.series_id, with_for_update=True)
    canon = {k: dict(v) if isinstance(v, dict) else v for k, v in (series.canon or {}).items()}
    origin = canon.setdefault("from", {})
    if story.stage == "script" and (casting := repo.load(s, story.id, "casting")):
        voices = canon.setdefault("voices", {})
        for a in casting.assignments:
            if a.speaker not in voices:
                voices[a.speaker] = a.voice
                origin[f"voice:{a.speaker}"] = story.chapter
    if story.stage == "art" and (style := repo.load(s, story.id, "style_bible")):
        if "style" not in canon:
            canon["style"] = style.model_dump(include=set(STYLE_FIELDS))
            origin["style"] = story.chapter
        looks, refs = canon.setdefault("looks", {}), canon.setdefault("refs", {})
        for look in style.characters:
            ref = repo.current_asset(s, story.id, f"ref:{look.name}")
            if look.name not in looks and ref:
                looks[look.name] = look.model_dump()
                refs[look.name] = ref.path
                origin[f"look:{look.name}"] = story.chapter
    series.canon = canon     # JSONB: reatribuir para o SQLAlchemy salvar


def casting(canon: dict, script: Script) -> Casting | None:
    """A escalação inteira vem do cânone, se todas as vozes já foram fixadas."""
    voices = canon.get("voices", {})
    speakers = list(dict.fromkeys(ln.speaker for ln in script.all_lines()))
    if not voices or any(sp not in voices for sp in speakers):
        return None
    return Casting(assignments=[VoiceAssignment(speaker=sp, voice=voices[sp], reason="voz fixa da série")
                                for sp in speakers])


def style(canon: dict, script: Script) -> StyleBible | None:
    """A bíblia de estilo inteira vem do cânone, se todos os personagens já têm visual fixado."""
    looks = canon.get("looks", {})
    if "style" not in canon or any(c.name not in looks for c in script.characters):
        return None
    return StyleBible(**canon["style"],
                      characters=[CharacterLook(**looks[c.name]) for c in script.characters])


def enforce(canon: dict, bible: StyleBible) -> StyleBible:
    """Saída do Diretor de Arte num capítulo com personagens novos: mantém estilo e visuais do cânone."""
    if "style" in canon:
        bible = bible.model_copy(update=canon["style"])
    looks = canon.get("looks", {})
    return bible.model_copy(update={"characters": [
        CharacterLook(**looks[c.name]) if c.name in looks else c for c in bible.characters]})
