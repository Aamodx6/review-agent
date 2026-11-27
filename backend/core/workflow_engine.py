"""Abstract workflow orchestration interface (ADR-001)."""

from typing import Any, Protocol


class WorkflowEngine(Protocol):
    """Narrow seam hiding LangGraph (Phases 1-12) or Temporal (Phase 13+)."""

    async def run(self, workflow_id: str, input_data: dict[str, Any]) -> dict[str, Any]: ...

    async def resume(self, workflow_id: str, state: dict[str, Any]) -> dict[str, Any]: ...

    async def get_state(self, workflow_id: str) -> dict[str, Any] | None: ...
