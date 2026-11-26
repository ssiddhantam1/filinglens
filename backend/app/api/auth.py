import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.accounts.accounts import Account, EmailTaken
from app.api.users import SESSION_COOKIE, current_account

router = APIRouter(prefix="/auth")

Email = Annotated[
    str,
    StringConstraints(strip_whitespace=True, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$"),
]


class NewAccount(BaseModel):
    email: Email
    password: str = Field(min_length=8, max_length=200)


class Credentials(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=200)


class AccountOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str


@router.post("/register", status_code=201, response_model=AccountOut)
def register(request: Request, response: Response, body: NewAccount) -> Account:
    if not request.app.state.settings.allow_registration:
        raise HTTPException(403, "Registration is closed.")
    try:
        account = request.app.state.accounts.register(body.email, body.password)
    except EmailTaken as error:
        raise HTTPException(409, "There is already an account for this email.") from error
    _start_session(request, response, account)
    return account


@router.post("/login", response_model=AccountOut)
def login(request: Request, response: Response, body: Credentials) -> Account:
    account = request.app.state.accounts.sign_in(body.email, body.password)
    if account is None:
        raise HTTPException(401, "Wrong email or password.")
    _start_session(request, response, account)
    return account


@router.post("/logout", status_code=204)
def logout(response: Response) -> None:
    response.delete_cookie(SESSION_COOKIE)


@router.get("/me", response_model=AccountOut)
def me(account: Annotated[Account, Depends(current_account)]) -> Account:
    return account


def _start_session(request: Request, response: Response, account: Account) -> None:
    tokens = request.app.state.session_tokens
    response.set_cookie(
        SESSION_COOKIE,
        tokens.issue(account.id),
        max_age=int(tokens.lifetime.total_seconds()),
        httponly=True,  # scripts in the page cannot read it
        samesite="strict",  # other sites cannot make requests with it
        secure=request.app.state.settings.secure_cookies,
    )
