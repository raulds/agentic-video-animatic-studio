"""Storage de arquivos. Hoje é uma pasta local; o banco guarda só o caminho relativo.

Trocar por S3/MinIO depois = reimplementar estas funções.
"""

from pathlib import Path

from studio.config import settings
from studio.utils import slugify


def story_dir(story_id) -> Path:
    path = settings.data_dir / "stories" / str(story_id)
    path.mkdir(parents=True, exist_ok=True)
    return path


def asset_relpath(story_id, owner: str, version: int, ext: str) -> str:
    """owner → caminho legível: 'shot:7' → shots/shot_07_v1.png, 'line:2.1' → audio/line_2.1_v1.wav."""
    kind, _, name = owner.partition(":")
    match kind:
        case "shot":
            folder, stem = "shots", f"shot_{int(name):02d}"
        case "ref":
            folder, stem = "refs", slugify(name)
        case "line":
            folder, stem = "audio", f"line_{name}"
        case _:
            folder, stem = kind, slugify(name) or kind
    rel = Path("stories") / str(story_id) / folder / f"{stem}_v{version}.{ext}"
    (settings.data_dir / rel).parent.mkdir(parents=True, exist_ok=True)
    return str(rel)


def absolute(relpath: str) -> Path:
    return (settings.data_dir / relpath).resolve()


def series_dir(series_id) -> Path:
    path = settings.data_dir / "series" / str(series_id)
    path.mkdir(parents=True, exist_ok=True)
    return path
