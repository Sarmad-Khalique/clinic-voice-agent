from fastapi import APIRouter, status

from clinic_api.api.dependencies import Messages
from clinic_api.api.schemas import CreatedOut, MessageIn

router = APIRouter(prefix="/messages", tags=["messages"])


@router.post("", status_code=status.HTTP_201_CREATED, response_model=CreatedOut)
def take_message(body: MessageIn, messages: Messages) -> CreatedOut:
    """Record a callback message (e.g. when the caller can't be identified)."""
    return CreatedOut(id=messages.take(**body.model_dump()).id)
