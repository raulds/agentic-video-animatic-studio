"""Regras da bíblia, da ficha e da preservação dos capítulos produzidos (sem banco)."""

import json

from studio.agents.series_writer import preserve, problems
from studio.schemas.interview import StorySheet
from studio.schemas.series import SeriesBible


def bible(n=3, **override) -> SeriesBible:
    data = {
        "title": "O Residente", "logline": "l", "premise": "p", "tone": "t", "world": "w",
        "characters": [{"name": "Téo", "role": "protagonista", "personality": "ansioso", "want": "passar",
                        "arc": "ganha confiança"}],
        "season_arc": "arco", "episode_structure": ["gancho", "tentativa", "virada"],
        "tropes": [{"name": "mentor ranzinza", "treatment": "subvertido", "how": "é gentil"}],
        "setups": [{"id": "estetoscopio", "what": "estetoscópio", "how": "visual", "plant_chapter": 1,
                    "plant": "no pescoço", "payoff_chapter": n, "payoff": "salva"},
                   {"id": "frase", "what": "frase", "how": "fala", "plant_chapter": 1, "plant": "diz",
                    "payoff_chapter": min(2, n), "payoff": "repete"}][: 1 if n == 1 else 2],
        "chapters": [{"number": i, "title": f"Cap {i}", "summary": f"Resumo {i}", "episode_case": f"Caso {i}",
                      "season_progress": f"Avanço {i}", "hook": "h", "cliffhanger": "c"} for i in range(1, n + 1)],
    }
    return SeriesBible.model_validate({**data, **override})


def test_old_bible_loads_and_hides_visual_from_the_agent():
    old = bible(3).model_dump()
    old["characters"][0].update(visual_description="óculos vermelhos", voice_description="jovem")
    b = SeriesBible.model_validate({**old, "visual_direction": "2D"})
    assert "óculos vermelhos" in b.as_prompt(1)
    assert "visual_description" not in json.dumps(SeriesBible.model_json_schema())


def test_valid_bibles_have_no_problems():
    assert problems(bible(3), 3) == []
    assert problems(bible(1), 1) == []


def test_setup_rules():
    b = bible(5, setups=[
        {"id": "x", "what": "w", "how": "visual", "plant_chapter": 1, "plant": "p", "payoff_chapter": 5, "payoff": "y"},
        {"id": "x", "what": "w", "how": "fala", "plant_chapter": 3, "plant": "p", "payoff_chapter": 2,
         "payoff": "y", "reinforce_chapters": [4]}])
    found = "\n".join(problems(b, 5))
    for expected in ("repetidos", "DEPOIS", "reforço", "reforços [4]"):
        assert expected in found


def test_new_setup_cannot_be_planted_in_a_produced_chapter():
    previous = bible(4, setups=[])
    new = bible(4)
    assert any("já foi produzido" in p for p in problems(new, 4, previous, [1, 2]))


def test_preserve_keeps_produced_chapters_and_planted_setups():
    old = bible(3)
    new = bible(3, chapters=[{**c.model_dump(), "title": "MUDOU"} for c in old.chapters])
    new.setups[0].plant, new.setups[0].payoff = "MUDOU", "colheita nova"
    kept = preserve(old, new, [1])
    assert kept.chapters[0].title == "Cap 1" and kept.chapters[1].title == "MUDOU"
    assert kept.setup("estetoscopio").plant == "no pescoço"
    assert kept.setup("estetoscopio").payoff == "colheita nova"


def test_chapter_prompt_lists_what_to_plant_reinforce_and_pay():
    b = bible(4, setups=[{"id": "e", "what": "estetoscópio", "how": "visual", "plant_chapter": 1, "plant": "p",
                          "reinforce_chapters": [2], "payoff_chapter": 4, "payoff": "y"}])
    assert "PLANTE [e]" in b.as_prompt(1)
    assert "REFORCE [e]" in b.as_prompt(2)
    assert "COLHA [e]" in b.as_prompt(4)


def test_sheet_required_fields_and_merge():
    sheet = StorySheet(kind="serie", duration_s=45)
    assert {"chapters", "long_arc"} <= set(sheet.missing())
    assert "long_arc" not in StorySheet(kind="avulsa").missing()
    merged = sheet.merge(StorySheet(premise="p"))
    assert merged.kind == "serie" and merged.premise == "p"
    assert StorySheet().merge(StorySheet(kind="avulsa")).chapters == 1
