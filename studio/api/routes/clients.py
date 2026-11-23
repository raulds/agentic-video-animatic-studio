"""Perfis de cliente: ler, corrigir e criar (o arquivo clients/<slug>.toml e o banco juntos)."""

from fastapi import APIRouter

from studio.api import schemas as S
from studio.api.views import NotFound
from studio.pipeline import clients
from studio.schemas import ClientProfile

router = APIRouter(prefix="/clients", tags=["clientes"])


def _detail(slug: str, profile: ClientProfile) -> S.ClientDetail:
    draft = profile.draft_fields()
    return S.ClientDetail(slug=slug, name=profile.name, draft=bool(draft), profile=profile, draft_fields=draft,
                          stories=clients.story_count(slug))


def _load(slug: str) -> ClientProfile:
    try:
        return clients.load(slug)
    except LookupError as e:
        raise NotFound(str(e)) from e


@router.get("", response_model=list[S.ClientOut])
def list_clients():
    return [S.ClientOut(slug=slug, name=p.name, draft=bool(p.draft_fields())) for slug, p in clients.list_profiles()]


@router.get("/{slug}", response_model=S.ClientDetail)
def get_client(slug: str):
    return _detail(slug, _load(slug))


@router.put("/{slug}", response_model=S.ClientDetail)
def save_client(slug: str, profile: ClientProfile):
    """Salva o perfil. Vale para os próximos passos dos agentes, inclusive de histórias em andamento."""
    _load(slug)
    clients.save(slug, profile)
    return _detail(slug, profile)


@router.post("", response_model=S.ClientDetail, status_code=201)
def create_client(body: S.CreateClient):
    clients.save(body.slug, body.profile, create=True)
    return _detail(body.slug, body.profile)
