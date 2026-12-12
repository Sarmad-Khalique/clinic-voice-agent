from datetime import datetime

from fastapi import APIRouter

from clinic_api.api.dependencies import Reports
from clinic_api.api.schemas import LatencyReportOut

router = APIRouter(prefix="/reports", tags=["reports"])


@router.get("/latency", response_model=LatencyReportOut)
def latency(reports: Reports, since: datetime | None = None) -> LatencyReportOut:
    """Median and p95 per-turn latency. `since` (ISO 8601) limits it to recent turns."""
    return LatencyReportOut.model_validate(reports.latency(since=since))
