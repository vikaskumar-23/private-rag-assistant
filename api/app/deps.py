from typing import Annotated

from fastapi import Depends, Request

from app.state import AppState


def get_state(request: Request) -> AppState:
    return request.app.state.prag


StateDep = Annotated[AppState, Depends(get_state)]
