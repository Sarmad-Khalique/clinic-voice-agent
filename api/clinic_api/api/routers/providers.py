from fastapi import APIRouter

from clinic_api.api.dependencies import Providers
from clinic_api.api.schemas import ProviderOut

router = APIRouter(prefix="/providers", tags=["providers"])


@router.get("", response_model=list[ProviderOut])
def list_providers(providers: Providers) -> list[ProviderOut]:
    """All doctors, ordered by name."""
    return [ProviderOut.model_validate(p) for p in providers.list_all()]
