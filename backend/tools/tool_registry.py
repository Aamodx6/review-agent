"""Scoped tool registry and isolated command sandbox (Phase 7)."""

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from models.enums import AgentType


@dataclass(frozen=True, slots=True)
class ToolSpec:
    name: str
    allowed_agents: frozenset[AgentType]
    handler: Callable[..., Awaitable[Any]]


class ToolRegistry:
    """Enforces per-agent capability scope on tool invocations."""

    def __init__(self) -> None:
        self._tools: dict[str, ToolSpec] = {}

    def register(self, spec: ToolSpec) -> None:
        self._tools[spec.name] = spec

    async def invoke(self, name: str, agent_type: AgentType, **kwargs: Any) -> Any:
        spec = self._tools.get(name)
        if spec is None:
            raise KeyError(f"Unknown tool: {name}")
        if agent_type not in spec.allowed_agents:
            raise PermissionError(f"Agent {agent_type.value} cannot invoke {name}")
        return await spec.handler(**kwargs)


async def run_sandboxed(cmd: list[str], *, timeout_s: float = 10.0) -> tuple[int, str, str]:
    """Run a read-only check command with a hard timeout (no shell=True)."""
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=timeout_s)
    except TimeoutError:
        proc.kill()
        await proc.wait()
        raise
    return proc.returncode or 0, stdout.decode("utf-8", errors="replace"), stderr.decode("utf-8", errors="replace")
