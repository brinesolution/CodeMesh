# models

Purpose: isolate Ollama transport and model lifecycle from business logic.

Entry points: `ollama_client.py`, `gateway.py`, `registry.py` with `assignments.py` (which model has which role, kept after a restart), `lifecycle.py` (which specialist is active, and unloading idle models when RAM runs short).

Tests: `../../tests/unit/test_registry.py`, `../../tests/unit/test_lifecycle.py`, `../../tests/integration/test_memory_release.py`.

