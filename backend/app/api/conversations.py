import uuid

from fastapi import APIRouter, HTTPException, Request

from app.answering.conversations import Summary, Transcript
from app.api.users import CurrentUser

router = APIRouter(prefix="/conversations")

MISSING = HTTPException(404, "No such Conversation.")


@router.get("")
def list_conversations(request: Request, user_id: CurrentUser) -> list[Summary]:
    return request.app.state.conversations.list_for(user_id)


@router.get("/{conversation_id}")
def read_conversation(
    request: Request, user_id: CurrentUser, conversation_id: uuid.UUID
) -> Transcript:
    transcript = request.app.state.conversations.read(user_id, conversation_id)
    if transcript is None:
        raise MISSING
    return transcript


@router.delete("/{conversation_id}", status_code=204)
def delete_conversation(request: Request, user_id: CurrentUser, conversation_id: uuid.UUID) -> None:
    if not request.app.state.conversations.delete(user_id, conversation_id):
        raise MISSING
