from fastapi import APIRouter, status

from clinic_api.api.dependencies import Calls
from clinic_api.api.schemas import CallOut, CreatedOut, EndCallIn, StartCallIn, TurnIn

router = APIRouter(prefix="/calls", tags=["calls"])


@router.post("", status_code=status.HTTP_201_CREATED, response_model=CallOut)
def start_call(body: StartCallIn, calls: Calls) -> CallOut:
    return CallOut.model_validate(calls.start(**body.model_dump()))


@router.post("/{call_id}/turns", status_code=status.HTTP_201_CREATED, response_model=CreatedOut)
def log_turn(call_id: int, body: TurnIn, calls: Calls) -> CreatedOut:
    turn = calls.log_turn(call_id=call_id, **body.model_dump())
    return CreatedOut(id=turn.id)


@router.post("/{call_id}/end", response_model=CallOut)
def end_call(call_id: int, body: EndCallIn, calls: Calls) -> CallOut:
    return CallOut.model_validate(calls.end(call_id=call_id, outcome=body.outcome))
