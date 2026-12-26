import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.router import api_router
from app.config import Settings, get_settings
from app.context.intelligence import ContextIntelligence
from app.context.settings import ContextSettingsService
from app.context_mesh.service import ContextMeshService
from app.core.local_access import LocalAccessMiddleware
from app.core.orchestrator import Orchestrator
from app.logging_config import configure_logging
from app.models.assignments import ModelAssignments
from app.models.ollama_client import OllamaClient
from app.models.registry import build_model_registry
from app.persistence.repository import ChatRepository
from app.routing.service import RouterService

logger = logging.getLogger(__name__)


async def _warm_up(router_service: RouterService) -> None:
    try:
        await router_service.warm_up()
    except Exception as exc:  # Ollama may simply not be running yet
        logger.info("router_warm_up_skipped error=%s", exc)


def _names(value: str) -> list[str]:
    return [name.strip() for name in value.split(",") if name.strip()]


def create_app(settings: Settings | None = None) -> FastAPI:
    runtime_settings = settings or get_settings()
    gateway = OllamaClient(runtime_settings)
    models = build_model_registry(runtime_settings)
    repository = ChatRepository(runtime_settings)
    model_assignments = ModelAssignments(repository, models)
    model_assignments.restore()
    context_settings = ContextSettingsService(repository)
    router_service = RouterService(gateway, models, runtime_settings)
    context_intelligence = ContextIntelligence(gateway, models, runtime_settings)
    orchestrator = Orchestrator(
        settings=runtime_settings,
        gateway=gateway,
        repository=repository,
        models=models,
        router=router_service,
        context_intelligence=context_intelligence,
        context_settings=context_settings,
    )
    context_mesh = ContextMeshService(repository, runtime_settings, models, context_settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        configure_logging(runtime_settings.log_level)
        warm_up = None
        if runtime_settings.warm_router_on_startup:
            warm_up = asyncio.create_task(_warm_up(router_service))
        try:
            yield
        finally:
            if warm_up is not None:
                warm_up.cancel()
                await asyncio.gather(warm_up, return_exceptions=True)
            await orchestrator.shutdown()

    app = FastAPI(title="CodeMesh Local API", version="0.1.0", lifespan=lifespan)
    app.state.settings = runtime_settings
    app.state.gateway = gateway
    app.state.models = models
    app.state.model_assignments = model_assignments
    app.state.repository = repository
    app.state.router_service = router_service
    app.state.context_memory = orchestrator.context_memory
    app.state.context_settings = context_settings
    app.state.context_intelligence = context_intelligence
    app.state.orchestrator = orchestrator
    app.state.context_mesh = context_mesh
    origins = _names(runtime_settings.allowed_origins)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    # Added last, so it runs first.
    app.add_middleware(
        LocalAccessMiddleware, hosts=_names(runtime_settings.allowed_hosts), origins=origins
    )
    app.include_router(api_router)
    return app


app = create_app()
