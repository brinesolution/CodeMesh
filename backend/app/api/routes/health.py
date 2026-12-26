from fastapi import APIRouter, Request, Response

router = APIRouter(tags=["health"])


@router.get("/health")
async def health(request: Request, response: Response) -> dict[str, object]:
    runtime = request.app.state
    database_ready = runtime.repository.check_database()
    runtime_health = await runtime.gateway.health()
    configured = [
        {
            "key": spec.key,
            "model": spec.model,
            "installed": spec.model in {model.name for model in runtime_health.models},
        }
        for spec in runtime.models.values()
    ]
    if not database_ready:
        response.status_code = 503
    return {
        "status": "ok" if database_ready else "unavailable",
        "backend": "up",
        "ollama": "up" if runtime_health.reachable else "down",
        "database": "up" if database_ready else "down",
        "models": configured,
    }
