from datetime import datetime

from fastapi import APIRouter, HTTPException, Query, Request

from app.core.errors import ContextRebuildFailed, SessionBusy, SessionNotFound
from app.persistence.schemas import SessionCreate, SessionDetail, SessionSummary
from app.timestamps import as_stored

router = APIRouter(tags=["sessions"])


@router.get("/sessions", response_model=list[SessionSummary])
def list_sessions(request: Request, limit: int = Query(default=200, ge=1, le=500)):
    """Most recently updated sessions first, bounded so very long-lived databases stay fast."""
    return request.app.state.repository.list_sessions(limit=limit)


@router.post("/sessions", response_model=SessionSummary)
def create_session(payload: SessionCreate, request: Request):
    return request.app.state.repository.create_session(payload.preferred_mode, payload.title)


@router.get("/sessions/{session_id}", response_model=SessionDetail)
def get_session(
    session_id: str,
    request: Request,
    limit: int = Query(default=100, ge=1, le=200),
    before_created_at: datetime | None = None,
    before_id: int | None = Query(default=None, ge=1),
):
    if (before_created_at is None) != (before_id is None):
        raise HTTPException(
            status_code=422,
            detail="before_created_at and before_id must be provided together",
        )
    repository = request.app.state.repository
    session = repository.get_session(session_id, include_messages=False)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found")
    messages, has_more = repository.session_message_page(
        session_id,
        limit=limit,
        before_created_at=as_stored(before_created_at) if before_created_at else None,
        before_id=before_id,
    )
    return {
        "id": session.id,
        "title": session.title,
        "created_at": session.created_at,
        "updated_at": session.updated_at,
        "preferred_mode": session.preferred_mode,
        "messages": messages,
        "has_more": has_more,
        "next_before_created_at": (
            messages[0].created_at if has_more and messages else None
        ),
        "next_before_id": messages[0].id if has_more and messages else None,
    }


@router.get("/sessions/{session_id}/context")
def get_session_context(session_id: str, request: Request) -> dict[str, object]:
    context = request.app.state.context_memory.context_view(session_id)
    if context is None:
        raise HTTPException(status_code=404, detail="Session not found")
    return context


@router.post("/sessions/{session_id}/context/rebuild")
async def rebuild_session_context(session_id: str, request: Request) -> dict[str, object]:
    try:
        return await request.app.state.orchestrator.rebuild_context(session_id)
    except SessionNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except SessionBusy as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ContextRebuildFailed as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.delete("/sessions/{session_id}")
def delete_session(session_id: str, request: Request):
    if not request.app.state.repository.delete_session(session_id):
        raise HTTPException(status_code=404, detail="Session not found")
    return {"deleted": True}
