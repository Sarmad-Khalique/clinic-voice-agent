from clinic_api.domain.errors import CallNotFound
from clinic_api.models import Call, CallTurn, Message
from clinic_api.repositories.base import EntityRepository, Repository


class CallRepository(EntityRepository[Call]):
    model = Call
    not_found = CallNotFound


class CallTurnRepository(Repository[CallTurn, int]):
    model = CallTurn


class MessageRepository(Repository[Message, int]):
    model = Message
