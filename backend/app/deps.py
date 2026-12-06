import logging
from functools import lru_cache
from fastapi import Cookie, Depends, HTTPException
from openai import AsyncOpenAI
from sqlalchemy.ext.asyncio import AsyncSession
from app.db import get_session
from app.models import User
from app.sessions import SessionStore
from app.redis_client import get_redis
from app.config import get_settings
from app.agent.mcp_manager import McpManager

COOKIE_NAME = "travel_session"

def get_session_store() -> SessionStore:
    return SessionStore(get_redis())

async def get_current_user(
    travel_session: str | None = Cookie(default=None),
    store: SessionStore = Depends(get_session_store),
    db: AsyncSession = Depends(get_session),
) -> User:
    if not travel_session:
        raise HTTPException(401, "Not authenticated")
    user_id = await store.get(travel_session)
    if user_id is None:
        raise HTTPException(401, "Invalid session")
    user = await db.get(User, user_id)
    if user is None:
        raise HTTPException(401, "Invalid session")
    if not user.is_active:
        raise HTTPException(403, "Account disabled")
    return user

async def require_admin(user: User = Depends(get_current_user)) -> User:
    if not user.is_admin:
        raise HTTPException(403, "Admin only")
    return user


# A hung LLM call must fail fast enough for the node fallbacks to answer well inside
# RUN_TIMEOUT_SECS (the SDK default is 600 s).
OPENAI_TIMEOUT_SECS = 60
OPENAI_MAX_RETRIES = 2


@lru_cache
def get_openai() -> AsyncOpenAI:
    return AsyncOpenAI(api_key=get_settings().openai_api_key,
                       timeout=OPENAI_TIMEOUT_SECS, max_retries=OPENAI_MAX_RETRIES)


@lru_cache
def get_mcp() -> McpManager:
    from app.agent.providers import server_specs
    return McpManager(server_specs(get_settings()))


@lru_cache
def get_providers():
    """The process-wide ProviderRegistry: its concurrency limits and circuit breakers are
    shared by the graph, the checkout redirect and the property page."""
    from app.agent.providers import ProviderRegistry
    return ProviderRegistry(get_mcp())


from app.agent.llm import OpenAILLM
from app.agent.graph import build_graph


log = logging.getLogger(__name__)

# Set by the app lifespan to the Postgres saver; tests and scripts without the lifespan fall
# back to an in-memory saver.
_checkpointer = None


def set_checkpointer(checkpointer) -> None:
    global _checkpointer
    _checkpointer = checkpointer
    get_graph.cache_clear()


@lru_cache
def get_graph():
    settings = get_settings()
    effort = settings.openai_reasoning_effort
    llm = OpenAILLM(get_openai(), settings.openai_model, settings.openai_model_fallback, effort)
    llm_fast = OpenAILLM(get_openai(), settings.openai_model_fast,
                         settings.openai_model_fast_fallback, effort)
    mcp = get_mcp()
    if _checkpointer is not None:
        checkpointer = _checkpointer
    else:
        from langgraph.checkpoint.memory import MemorySaver
        checkpointer = MemorySaver()
    return build_graph(llm, mcp, checkpointer=checkpointer, llm_fast=llm_fast,
                       providers=get_providers())


def thread_id(chat_id: int) -> str:
    return f"chat-{chat_id}"


async def forget_chats(chat_ids) -> None:
    """Delete the agent state of deleted chats. Best effort: a failure leaves orphan
    checkpoint rows, never blocks the delete."""
    checkpointer = _checkpointer  # in-memory fallback: nothing outlives the process anyway
    if checkpointer is None:
        return
    for chat_id in chat_ids:
        try:
            await checkpointer.adelete_thread(thread_id(chat_id))
        except Exception:
            log.exception("could not delete the agent state of chat %s", chat_id)
