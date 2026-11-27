"""Per-agent model routing for cost/quality efficiency (Phases 5 & 16)."""

from models.enums import AgentType

DEFAULT_MODEL_ROUTES: dict[AgentType, str] = {
    AgentType.SECURITY: "gpt-4o",
    AgentType.QUALITY: "gpt-4o-mini",
    AgentType.TESTS: "gpt-4o-mini",
    AgentType.DOCS: "gpt-4o-mini",
}


class ModelRouter:
    """Selects the model for each specialist concern."""

    def __init__(self, routes: dict[AgentType, str] | None = None) -> None:
        self._routes = dict(routes or DEFAULT_MODEL_ROUTES)

    def model_for(self, agent_type: AgentType) -> str:
        return self._routes.get(agent_type, "gpt-4o-mini")
