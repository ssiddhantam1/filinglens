import uuid
from typing import Annotated

from fastapi import Depends, HTTPException, Request

from app.accounts.accounts import Account

SESSION_COOKIE = "filinglens_session"


def current_account(request: Request) -> Account:
    token = request.cookies.get(SESSION_COOKIE)
    user_id = request.app.state.session_tokens.user_of(token) if token else None
    account = request.app.state.accounts.find(user_id) if user_id else None
    if account is None:
        raise HTTPException(401, "Sign in to continue.")
    return account


def current_user(account: Annotated[Account, Depends(current_account)]) -> uuid.UUID:
    """The user making the request."""
    return account.id


CurrentUser = Annotated[uuid.UUID, Depends(current_user)]
