from clinic_api.domain.errors import CallNotFound
from clinic_api.models import Call, CallTurn, Message
from clinic_api.repositories.base import Repository


class CallRepository(Repository[Call]):
    model = Call
    not_found = CallNotFound


class CallTurnRepository(Repository[CallTurn]):
    model = CallTurn


class MessageRepository(Repository[Message]):
    model = Message
