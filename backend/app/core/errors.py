class CodeMeshError(Exception):
    code = "CODEMESH_ERROR"


class OllamaUnavailable(CodeMeshError):
    code = "OLLAMA_UNAVAILABLE"


class ModelNotInstalled(CodeMeshError):
    code = "MODEL_NOT_INSTALLED"


class RouterFailure(CodeMeshError):
    code = "ROUTER_FAILURE"


class GenerationTimeout(CodeMeshError):
    code = "GENERATION_TIMEOUT"


class GenerationFailed(CodeMeshError):
    """The model runtime reported an error or stopped before finishing an answer."""

    code = "GENERATION_FAILED"


class SessionNotFound(CodeMeshError):
    code = "SESSION_NOT_FOUND"


class SessionBusy(CodeMeshError):
    code = "SESSION_BUSY"


class ContextRebuildFailed(CodeMeshError):
    code = "CONTEXT_REBUILD_FAILED"


class EmptyModelResponse(CodeMeshError):
    code = "EMPTY_RESPONSE"
