"""LangGraph StateGraph orchestrator with Send API parallel fan-out (ADR-001)."""

import operator
from typing import Annotated, Any, NotRequired, TypedDict, cast
from uuid import UUID

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Send

from agents.base_agent import SpecialistAgent
from models.enums import AgentType, EventType, ReviewStatus
from models.findings import Finding, ReviewResult
from observability.events import AgentEvent, EventSink
from orchestrator.aggregator import deduplicate_findings, evaluate_hitl_gate
from reliability.timeout import with_timeout


class ReviewGraphState(TypedDict):
    review_id: str
    repo: str
    pr_number: int
    head_sha: str
    diff: str
    agent_type: NotRequired[str]
    findings: Annotated[list[Finding], operator.add]
    failed_specialists: Annotated[list[str], operator.add]
    result: ReviewResult | None


class LangGraphWorkflowEngine:
    """Implements core.workflow_engine.WorkflowEngine using LangGraph Send fan-out."""

    def __init__(
        self,
        *,
        specialists: dict[AgentType, SpecialistAgent],
        event_sink: EventSink,
        confidence_threshold: float = 0.75,
        specialist_timeout_s: float = 60.0,
    ) -> None:
        self._specialists = specialists
        self._events = event_sink
        self._threshold = confidence_threshold
        self._timeout_s = specialist_timeout_s
        self._checkpointer = MemorySaver()
        self._graph = self._build_graph()

    def _build_graph(self) -> Any:
        def fan_out(state: ReviewGraphState) -> list[Send]:
            return [
                Send(
                    "run_specialist",
                    {
                        "review_id": state["review_id"],
                        "repo": state["repo"],
                        "diff": state["diff"],
                        "agent_type": agent_type.value,
                    },
                )
                for agent_type in self._specialists
            ]

        async def run_specialist(dispatch: ReviewGraphState) -> dict[str, Any]:
            agent_type = AgentType(dispatch["agent_type"])
            agent = self._specialists[agent_type]
            review_id = UUID(dispatch["review_id"])
            try:
                findings = await with_timeout(
                    agent.run(
                        review_id=review_id,
                        repo=dispatch["repo"],
                        diff=dispatch["diff"],
                    ),
                    self._timeout_s,
                )
            except Exception as exc:  # noqa: BLE001
                reason = f"{agent_type.value}: {type(exc).__name__}"
                await self._events.emit(
                    AgentEvent(
                        review_id=review_id,
                        agent=agent_type,
                        event_type=EventType.ESCALATION,
                        outcome="error",
                        payload={"error_type": type(exc).__name__, "error": str(exc)},
                    )
                )
                return {"findings": [], "failed_specialists": [reason]}
            return {"findings": findings}

        async def aggregate(state: ReviewGraphState) -> dict[str, Any]:
            deduped = deduplicate_findings(state.get("findings", []))
            failed_specialists = state.get("failed_specialists", [])
            status, confidence, hitl_reason = evaluate_hitl_gate(
                deduped,
                confidence_threshold=self._threshold,
                failed_specialists=failed_specialists,
            )
            review_id = UUID(state["review_id"])
            await self._events.emit(
                AgentEvent(
                    review_id=review_id,
                    agent=AgentType.AGGREGATOR,
                    event_type=(
                        EventType.ESCALATION
                        if status == ReviewStatus.PENDING_HITL
                        else EventType.DECISION
                    ),
                    outcome=status.value,
                    confidence=confidence,
                    payload={
                        "finding_count": len(deduped),
                        "hitl_reason": hitl_reason,
                        "failed_specialists": failed_specialists,
                    },
                )
            )
            return {
                "result": ReviewResult(
                    review_id=review_id,
                    repo=state["repo"],
                    pr_number=state["pr_number"],
                    head_sha=state["head_sha"],
                    status=status,
                    overall_confidence=confidence,
                    findings=deduped,
                    hitl_reason=hitl_reason,
                )
            }

        builder: StateGraph[ReviewGraphState] = StateGraph(ReviewGraphState)
        builder.add_node("run_specialist", cast(Any, run_specialist))
        builder.add_node("aggregate", aggregate)
        builder.add_conditional_edges(START, fan_out, ["run_specialist"])
        builder.add_edge("run_specialist", "aggregate")
        builder.add_edge("aggregate", END)
        return builder.compile(checkpointer=self._checkpointer)

    async def run(self, workflow_id: str, input_data: dict[str, Any]) -> dict[str, Any]:
        initial: ReviewGraphState = {
            "review_id": input_data["review_id"],
            "repo": input_data["repo"],
            "pr_number": input_data["pr_number"],
            "head_sha": input_data["head_sha"],
            "diff": input_data["diff"],
            "findings": [],
            "failed_specialists": [],
            "result": None,
        }
        config = {"configurable": {"thread_id": workflow_id}}
        out: dict[str, Any] = await self._graph.ainvoke(initial, config=config)
        return out

    async def resume(self, workflow_id: str, state: dict[str, Any]) -> dict[str, Any]:
        config = {"configurable": {"thread_id": workflow_id}}
        out: dict[str, Any] = await self._graph.ainvoke(state, config=config)
        return out

    async def get_state(self, workflow_id: str) -> dict[str, Any] | None:
        config = {"configurable": {"thread_id": workflow_id}}
        snap = await self._graph.aget_state(config)
        return dict(snap.values) if snap and snap.values else None
