import secrets
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status

from aiduty.core.alerts import AlertGroup
from aiduty.core.duty import DutyDesk

router = APIRouter()


def authorize(request: Request, authorization: Annotated[str, Header()] = "") -> None:
    if not secrets.compare_digest(authorization, f"Bearer {request.app.state.token}"):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid token")


def get_desk(request: Request) -> DutyDesk:
    return request.app.state.desk


@router.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@router.post("/alerts", status_code=status.HTTP_202_ACCEPTED, dependencies=[Depends(authorize)])
async def receive_alerts(
    group: AlertGroup, desk: Annotated[DutyDesk, Depends(get_desk)]
) -> dict[str, str]:
    desk.submit(group)
    return {"status": "accepted"}
