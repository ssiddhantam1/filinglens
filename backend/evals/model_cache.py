"""For Eval runs only: an identical prompt to the same model reuses the earlier reply.

It saves the free limits when a run is repeated. A reused reply counts its tokens, but its
Answer is left out of the latency scores. The app never uses this.
"""

from collections.abc import Iterator, Sequence

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, sessionmaker

from app import tracing
from app.db.models import CachedReply
from app.providers.base import ChatMessage, ChatModel
from evals.cache import digest
from evals.runner import Meter


class ModelCache:
    def __init__(self, sessions: sessionmaker[Session], meter: Meter) -> None:
        self._sessions, self._meter = sessions, meter
        self._usage: list[tuple[str, int, int]] = []  # of the reply being streamed

    def used(self, model: str, prompt: int, completion: int) -> None:
        """Give this to each chat model as the one to tell its token use."""
        self._usage.append((model, prompt, completion))
        self._meter.add(model, prompt, completion)

    def wrap(self, chat: ChatModel, identity: str) -> ChatModel:
        """`identity` names the model and anything else about it that changes a reply."""
        return _Cached(self, chat, identity)

    def reply(
        self, chat: ChatModel, identity: str, messages: Sequence[ChatMessage]
    ) -> Iterator[str]:
        key = digest(identity, list(messages))
        if not self._meter.retrying:  # a retry must not hear the same bad reply again
            with self._sessions() as session:
                kept = session.get(CachedReply, key)
            if kept:
                with tracing.step("model cache hit", "LLM") as span:
                    tracing.note(span, given={"model": identity, "messages": list(messages)})
                    tracing.note(span, made={"reply": kept.reply})
                for model, prompt, completion in kept.usage:
                    self._meter.add(model, prompt, completion)
                self._meter.reused += 1
                yield kept.reply
                return
        self._usage = []
        pieces = []
        for piece in chat.stream(messages):
            pieces.append(piece)
            yield piece
        values = {"reply": "".join(pieces), "usage": self._usage}
        with self._sessions.begin() as session:
            session.execute(
                insert(CachedReply)
                .values(key=key, **values)
                .on_conflict_do_update(index_elements=["key"], set_=values)
            )


class _Cached:
    def __init__(self, cache: ModelCache, chat: ChatModel, identity: str) -> None:
        self._cache, self._chat, self._identity = cache, chat, identity

    def stream(self, messages: Sequence[ChatMessage]) -> Iterator[str]:
        return self._cache.reply(self._chat, self._identity, messages)
