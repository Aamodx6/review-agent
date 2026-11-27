# 0001: LangGraph Behind WorkflowEngine Interface

Status: accepted

We use LangGraph (`StateGraph` + `Send` API) with Redis checkpointing for Phases 1–12 because it runs in-process with zero extra infrastructure and supports parallel specialist fan-out natively. All orchestrator callers depend only on the abstract `WorkflowEngine` interface (`core/workflow_engine.py`), so Temporal can be swapped in at Phase 13+ without changing other modules.
