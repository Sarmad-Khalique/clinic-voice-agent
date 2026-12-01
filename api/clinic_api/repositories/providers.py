from sqlalchemy import select

from clinic_api.domain.errors import ProviderNotFound
from clinic_api.models import Provider
from clinic_api.repositories.base import EntityRepository


class ProviderRepository(EntityRepository[Provider]):
    model = Provider
    not_found = ProviderNotFound

    def list_all(self) -> list[Provider]:
        return list(self.session.scalars(select(Provider).order_by(Provider.name)))
