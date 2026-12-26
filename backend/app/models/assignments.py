import json
import logging

from app.models.registry import ModelRegistry
from app.persistence.repository import ChatRepository

logger = logging.getLogger(__name__)


class ModelAssignments:
    """Keeps the models chosen in Settings, so they survive a restart.

    Only roles the user changed are stored. The others keep following the configuration, so
    editing ``.env`` still works for them.
    """

    SETTING_KEY = "model_assignments"

    def __init__(self, repository: ChatRepository, registry: ModelRegistry) -> None:
        self.repository = repository
        self.registry = registry

    def restore(self) -> None:
        for role, model in self._stored().items():
            self.registry.assign_model(role, model)

    def assign(self, role: str, model: str) -> None:
        chosen = self._stored()
        if model == self.registry.defaults()[role]:
            chosen.pop(role, None)
        else:
            chosen[role] = model
        self.repository.save_application_setting(self.SETTING_KEY, json.dumps(chosen))
        self.registry.assign_model(role, model)

    def reset(self) -> None:
        self.repository.save_application_setting(self.SETTING_KEY, "{}")
        self.registry.restore_defaults()

    def _stored(self) -> dict[str, str]:
        raw = self.repository.get_application_setting(self.SETTING_KEY)
        if not raw:
            return {}
        try:
            value = json.loads(raw)
        except ValueError:
            logger.warning("Saved model choices could not be read; using the defaults.")
            return {}
        if not isinstance(value, dict):
            return {}
        return {
            role: model
            for role, model in value.items()
            if role in self.registry and isinstance(model, str) and model.strip()
        }
