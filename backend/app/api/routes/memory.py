"""Let the user correct what a chat remembers. Every call returns the updated context."""

from fastapi import APIRouter, HTTPException, Request

from app.context.schemas import GoalEdit, MemoryItemCreate, MemoryItemEdit
from app.context.service import ContextMemoryService

router = APIRouter(prefix="/sessions/{session_id}/context", tags=["memory"])

# The handlers are ``async`` on purpose: they run between the steps of a background memory update
# instead of next to them, so neither side can overwrite the other.


def _memory(session_id: str, request: Request) -> ContextMemoryService:
    if request.app.state.repository.get_session(session_id, include_messages=False) is None:
        raise HTTPException(status_code=404, detail="Session not found")
    if request.app.state.orchestrator.is_rebuilding(session_id):
        raise HTTPException(status_code=409, detail="The memory is being rebuilt. Try again soon.")
    return request.app.state.context_memory


def _view(memory: ContextMemoryService, session_id: str) -> dict[str, object]:
    return memory.context_view(session_id) or {}


@router.post("/memory", status_code=201)
async def add_memory(
    session_id: str, payload: MemoryItemCreate, request: Request
) -> dict[str, object]:
    memory = _memory(session_id, request)
    if memory.add_item(session_id, payload.category, payload.text) is None:
        raise HTTPException(status_code=409, detail="That note already exists.")
    return _view(memory, session_id)


@router.patch("/memory/{item_id}")
async def edit_memory(
    session_id: str, item_id: str, payload: MemoryItemEdit, request: Request
) -> dict[str, object]:
    memory = _memory(session_id, request)
    if not memory.edit_item(session_id, item_id, payload.text):
        raise HTTPException(status_code=404, detail="That note no longer exists.")
    return _view(memory, session_id)


@router.delete("/memory/{item_id}")
async def delete_memory(session_id: str, item_id: str, request: Request) -> dict[str, object]:
    memory = _memory(session_id, request)
    if not memory.delete_item(session_id, item_id):
        raise HTTPException(status_code=404, detail="That note no longer exists.")
    return _view(memory, session_id)


@router.put("/goal")
async def set_goal(session_id: str, payload: GoalEdit, request: Request) -> dict[str, object]:
    memory = _memory(session_id, request)
    memory.set_goal(session_id, payload.goal)
    return _view(memory, session_id)


@router.delete("/topics")
async def delete_topic(session_id: str, name: str, request: Request) -> dict[str, object]:
    memory = _memory(session_id, request)
    if not memory.delete_topic(session_id, name):
        raise HTTPException(status_code=404, detail="That topic no longer exists.")
    return _view(memory, session_id)
