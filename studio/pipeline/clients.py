"""Perfis de cliente: o arquivo clients/<slug>.toml é a fonte; o banco guarda a cópia que os agentes leem.

Salvar grava o arquivo e o banco juntos. Como os agentes leem o perfil do banco a cada execução,
a mudança vale também para os próximos passos das histórias em andamento.
"""

import os
import re
import uuid

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from studio.config import settings
from studio.db import session
from studio.db.models import Client, Story
from studio.schemas import ClientProfile

SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{1,39}$")


class ClientError(ValueError):
    pass


def path_for(slug: str):
    if not SLUG.match(slug):
        raise ClientError("O identificador precisa ter de 2 a 40 letras minúsculas, números ou hífens "
                          "(ex.: 'minha-marca').")
    return settings.clients_dir / f"{slug}.toml"


def list_profiles() -> list[tuple[str, ClientProfile]]:
    out = []
    # O cliente padrão vem primeiro: é o que a interface já deixa escolhido.
    paths = sorted(settings.clients_dir.glob("*.toml"), key=lambda p: (p.stem != settings.default_client, p.stem))
    for path in paths:
        try:
            out.append((path.stem, ClientProfile.load(path)))
        except Exception:
            continue     # arquivo com erro: a CLI mostra o erro ao usar
    return out


def load(slug: str) -> ClientProfile:
    path = path_for(slug)
    if not path.exists():
        raise LookupError(f"Não existe o perfil clients/{slug}.toml")
    return ClientProfile.load(path)


def save(slug: str, profile: ClientProfile, create: bool = False) -> uuid.UUID:
    """Grava o arquivo (troca atômica) e atualiza o banco. `create` recusa um slug que já existe."""
    path = path_for(slug)
    if create and path.exists():
        raise ClientError(f"Já existe um cliente com o identificador '{slug}'.")
    if not create and not path.exists():
        raise LookupError(f"Não existe o perfil clients/{slug}.toml")
    settings.clients_dir.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".toml.tmp")
    tmp.write_text(profile.to_toml(), encoding="utf-8")
    ClientProfile.load(tmp)            # confere que o arquivo lê de volta igual antes de trocar
    os.replace(tmp, path)
    data = profile.model_dump(mode="json")
    with session() as s:
        stmt = insert(Client).values(id=uuid.uuid4(), slug=slug, profile=data)
        s.execute(stmt.on_conflict_do_update(index_elements=[Client.slug], set_={"profile": data}))
        return s.scalar(select(Client.id).where(Client.slug == slug))


def story_count(slug: str) -> int:
    with session() as s:
        return s.scalar(select(func.count()).select_from(Story).join(Client, Client.id == Story.client_id)
                        .where(Client.slug == slug)) or 0
