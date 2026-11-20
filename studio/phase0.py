"""Fase 0: briefing → roteiro → storyboard, salvando tudo em JSON.

Uso:
    uv run python -m studio.phase0 --idea "..." [--client revisio] [--duration 45] [--format 9:16]

Saída: data/stories/<data>-<slug>/
    briefing.json, script.json, script.md, storyboard.json, runs.json (tokens e tempo de cada agente)
"""

import argparse
import asyncio
import json
import time
from datetime import datetime
from pathlib import Path

from studio.agents.deps import StudioDeps
from studio.agents.screenwriter import write_script
from studio.agents.storyboarder import make_storyboard
from studio.config import settings
from studio.schemas import Briefing, ClientProfile, Script
from studio.utils import slugify


def run_record(agent: str, result, seconds: float) -> dict:
    usage = result.usage
    return {
        "agent": agent,
        "model": result.response.model_name,   # o modelo que de fato respondeu (pode ser o reserva)
        "seconds": round(seconds, 1),
        "requests": usage.requests,
        "input_tokens": usage.input_tokens,
        "output_tokens": usage.output_tokens,
    }


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--idea", help="Ideia da história (obrigatória sem --resume)")
    parser.add_argument("--resume", help="Pasta de uma história: reaproveita o script.json e refaz só o storyboard")
    parser.add_argument("--client", default="revisio")
    parser.add_argument("--duration", type=int, default=45)
    parser.add_argument("--format", choices=["9:16", "16:9"], default="9:16")
    parser.add_argument("--platform", default="instagram")
    parser.add_argument("--notes", default="")
    args = parser.parse_args()

    client = ClientProfile.load(settings.clients_dir / f"{args.client}.toml")
    runs = []

    if args.resume:
        out = Path(args.resume)
        briefing = Briefing.model_validate_json((out / "briefing.json").read_text())
        script = Script.model_validate_json((out / "script.json").read_text())
        if (out / "runs.json").exists():
            runs = [r for r in json.loads((out / "runs.json").read_text()) if r["agent"] == "screenwriter"]
        print(f"[1/2] Roteiro reaproveitado: '{script.title}'")
    else:
        if not args.idea:
            parser.error("--idea é obrigatório (ou use --resume)")
        briefing = Briefing(idea=args.idea, platform=args.platform, format=args.format,
                            target_duration_s=args.duration, notes=args.notes)
        out = settings.data_dir / "stories" / f"{datetime.now():%Y%m%d-%H%M}-{slugify(args.idea)}"
        out.mkdir(parents=True, exist_ok=True)
        (out / "briefing.json").write_text(briefing.model_dump_json(indent=2))

        print(f"[1/2] Roteirista ({settings.creative_model})...")
        start = time.perf_counter()
        result = await write_script(StudioDeps(client=client, briefing=briefing))
        runs.append(run_record("screenwriter", result, time.perf_counter() - start))
        script = result.output
        (out / "script.json").write_text(script.model_dump_json(indent=2))
        (out / "script.md").write_text(script.to_markdown())
        (out / "runs.json").write_text(json.dumps(runs, indent=2))
        print(f"      '{script.title}': {len(script.scenes)} cenas, {len(script.all_lines())} falas, "
              f"~{script.estimated_duration_s():.0f}s ({runs[-1]['seconds']}s, {runs[-1]['requests']} chamadas)")

    deps = StudioDeps(client=client, briefing=briefing)

    # Na Fase 2, aqui entra o checkpoint humano: aprovar o roteiro antes de seguir.

    print(f"[2/2] Storyboarder ({settings.creative_model})...")
    deps.script = script
    start = time.perf_counter()
    result = await make_storyboard(deps)
    runs.append(run_record("storyboarder", result, time.perf_counter() - start))
    board = result.output
    (out / "storyboard.json").write_text(board.model_dump_json(indent=2))
    print(f"      {len(board.shots)} shots ({runs[-1]['seconds']}s, {runs[-1]['requests']} chamadas)")

    (out / "runs.json").write_text(json.dumps(runs, indent=2))
    print(f"\nPronto: {out}")


if __name__ == "__main__":
    asyncio.run(main())
