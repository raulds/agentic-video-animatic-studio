"""Biblioteca de sons: SFX e trilhas reaproveitados entre histórias.

Fontes:
- manual: você baixa (ex.: Pixabay Music, que permite uso comercial sem crédito) e importa com
  `studio sounds add`;
- freesound: busca automática no Freesound, só CC0 (domínio público), com a chave gratuita da API.
  Baixa a prévia em alta qualidade (MP3 ~128 kbps), que basta para vídeo em rede social.

Todo arquivo importado é convertido para FLAC 48 kHz estéreo com volume normalizado (loudnorm),
para que sons de fontes diferentes tenham o mesmo volume percebido.
"""

import re
import tempfile
from pathlib import Path

import httpx
from sqlalchemy import Text, cast, or_, select

from studio.config import settings
from studio.db import session
from studio.db.models import Sound
from studio.render.ffmpeg import probe_duration, run
from studio.utils import slugify

LOUDNESS = {"sfx": -18, "music": -20}     # LUFS alvo; a trilha ainda é abaixada na mixagem
FREESOUND = "https://freesound.org/apiv2"


class SoundLibraryError(RuntimeError):
    pass


def absolute(sound: Sound) -> Path:
    return (settings.library_dir / sound.path).resolve()


def import_file(src: Path, kind: str, name: str, description: str = "", tags: list[str] | None = None,
                license: str = "", author: str = "", url: str = "", source: str = "manual",
                source_id: str = "") -> Sound:
    if kind not in LOUDNESS:
        raise SoundLibraryError("kind deve ser 'sfx' ou 'music'")
    with session() as s:
        if source_id and (existing := s.scalar(select(Sound).where(Sound.source == source,
                                                                   Sound.source_id == source_id))):
            return existing
    rel = Path(kind) / f"{source}-{source_id or slugify(name)}-{slugify(name, 30)}.flac"
    dest = settings.library_dir / rel
    dest.parent.mkdir(parents=True, exist_ok=True)
    run(["ffmpeg", "-y", "-i", str(src), "-af", f"loudnorm=I={LOUDNESS[kind]}:TP=-1.5:LRA=11",
         "-ar", "48000", "-ac", "2", str(dest)])
    sound = Sound(kind=kind, name=name, description=description, tags=tags or [],
                  duration_s=probe_duration(dest), path=str(rel), source=source, source_id=source_id,
                  url=url, license=license, author=author)
    with session() as s:
        s.add(sound)
    return sound


def catalog(kind: str | None = None, query: str = "", limit: int = 200) -> list[Sound]:
    """Lista a biblioteca; `query` filtra por palavras no nome, descrição ou tags."""
    stmt = select(Sound).order_by(Sound.kind, Sound.name).limit(limit)
    if kind:
        stmt = stmt.where(Sound.kind == kind)
    for word in re.findall(r"\w{3,}", query.lower()):
        like = f"%{word}%"
        stmt = stmt.where(or_(Sound.name.ilike(like), Sound.description.ilike(like),
                              cast(Sound.tags, Text).ilike(like)))
    with session() as s:
        return list(s.scalars(stmt))


def by_ids(ids) -> dict[int, Sound]:
    ids = [i for i in ids if i is not None]
    if not ids:
        return {}
    with session() as s:
        return {snd.id: snd for snd in s.scalars(select(Sound).where(Sound.id.in_(ids)))}


# ------------------------------------------------------------------ Freesound

def freesound_enabled() -> bool:
    return bool(settings.freesound_api_key)


def freesound_search(query: str, kind: str, limit: int = 5) -> list[dict]:
    if not freesound_enabled():
        raise SoundLibraryError("Defina FREESOUND_API_KEY no .env (grátis em https://freesound.org/apiv2/apply)")
    licenses = " OR ".join(f'"{name}"' for name in settings.freesound_licenses)
    duration = "[0.2 TO 10]" if kind == "sfx" else "[30 TO 400]"
    resp = httpx.get(f"{FREESOUND}/search/text/", timeout=30, params={
        "query": query,
        "filter": f"license:({licenses}) duration:{duration}",
        "fields": "id,name,description,tags,license,username,duration,previews,url,num_downloads",
        "sort": "score",
        "page_size": limit,
        "token": settings.freesound_api_key,
    })
    resp.raise_for_status()
    return resp.json()["results"]


def _license_name(url: str) -> str:
    if "publicdomain/zero" in url:
        return "CC0"
    if "/by/" in url:
        return "CC BY (Attribution)"
    return url


def freesound_fetch(query: str, kind: str, limit: int = 3) -> list[Sound]:
    """Busca no Freesound e importa os melhores resultados que ainda não estão na biblioteca."""
    imported = []
    for r in freesound_search(query, kind, limit):
        with session() as s:
            if existing := s.scalar(select(Sound).where(Sound.source == "freesound",
                                                        Sound.source_id == str(r["id"]))):
                imported.append(existing)
                continue
        preview = r["previews"]["preview-hq-mp3"]
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "preview.mp3"
            with httpx.stream("GET", preview, timeout=60, follow_redirects=True) as resp:
                resp.raise_for_status()
                with src.open("wb") as f:
                    for chunk in resp.iter_bytes():
                        f.write(chunk)
            imported.append(import_file(
                src, kind, name=r["name"][:200], description=(r.get("description") or "")[:1000],
                tags=r.get("tags", [])[:20], license=_license_name(r["license"]), author=r["username"],
                url=r["url"], source="freesound", source_id=str(r["id"])))
    return imported
