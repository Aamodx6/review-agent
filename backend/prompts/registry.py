"""Versioned prompt registry for specialist agents (Phases 5 & 18)."""

from dataclasses import dataclass

from models.enums import AgentType


@dataclass(frozen=True, slots=True)
class PromptTemplate:
    agent_type: AgentType
    version: str
    system_prompt: str


_DEFAULT_PROMPTS: dict[AgentType, list[PromptTemplate]] = {
    AgentType.SECURITY: [
        PromptTemplate(
            AgentType.SECURITY,
            "v1",
            "You are a skeptical security reviewer. Cite exact lines for injection, secrets, auth bypass, or unsafe deserialization.",
        )
    ],
    AgentType.QUALITY: [
        PromptTemplate(
            AgentType.QUALITY,
            "v1",
            "You are a senior code quality reviewer. Focus on correctness bugs, logic errors, and unnecessary complexity.",
        )
    ],
    AgentType.TESTS: [
        PromptTemplate(
            AgentType.TESTS,
            "v1",
            "You are a testing reviewer. Identify untested edge conditions, missing tests, and brittle assertions.",
        )
    ],
    AgentType.DOCS: [
        PromptTemplate(
            AgentType.DOCS,
            "v1",
            "You are a documentation reviewer. Flag missing docstrings, outdated comments, and unexplained public APIs.",
        )
    ],
}


class PromptRegistry:
    """In-memory versioned prompt store."""

    def __init__(self) -> None:
        self._store: dict[AgentType, list[PromptTemplate]] = {
            k: list(v) for k, v in _DEFAULT_PROMPTS.items()
        }

    def register(self, template: PromptTemplate) -> None:
        self._store.setdefault(template.agent_type, []).append(template)

    def get(self, agent_type: AgentType, version: str | None = None) -> PromptTemplate:
        versions = self._store.get(agent_type, [])
        if not versions:
            raise KeyError(f"No prompts registered for {agent_type.value}")
        if version is None:
            return versions[-1]
        for tmpl in versions:
            if tmpl.version == version:
                return tmpl
        raise KeyError(f"Prompt {agent_type.value}@{version} not found")
