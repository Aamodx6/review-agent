# Part IV: The Implementation Plan

*From design to code*

The architecture is derived; now the build. This part enumerates everything that gets built, in what order, and how each step proves itself green before the next begins. No code is shown — this is the inventory and the sequence, so the full scope is visible before a line is written.

---

## 4.1 The 20-Phase Build Roadmap

The build follows the [0.4 lifecycle](./00-the-thinking-mindset.md#04-the-20-phase-production-lens) exactly. Each phase proves one thing, ends green, and has a written gate before the next starts. Tiger Cloud is load-bearing in five phases, marked below.

### The build roadmap — phase, what it proves, its gate

| # | Phase | What it proves / its green gate | Tiger |
| --- | --- | --- | --- |
| **0** | Cognitive Design | Autonomy level and HITL boundaries are decided and written | |
| **1** | System Architecture | Module graph and ADRs exist; dependency rule defined | |
| **2** | Frontend Engineering | Dashboard shell renders; streaming wired | |
| **3** | Backend & API | FastAPI up; webhook validates HMAC; idempotency holds | |
| **4** | Workflow Orchestration | LangGraph fans out to 4 nodes in parallel; checkpoints resume | |
| **5** | LLM & Reasoning | Model routing per agent; prompt registry versioned | |
| **6** | Memory Architecture | RAG on `pgvectorscale`; hybrid retrieval returns top-k | **Tiger** |
| **7** | Tooling & Sandboxing | Tool registry enforces scope; Docker sandbox isolates | |
| **8** | Multi-Agent Systems | 4 specialists + contracts + aggregator produce one review | |
| **9** | Evaluation | Golden dataset runs; LLM-as-judge scores; regression gate blocks | |
| **10** | Observability & Tracing | OTel spans land in the `agent_events` hypertable | **Tiger** |
| **11** | Security | Threat model written; RBAC enforced; audit trail immutable | |
| **12** | Reliability | Retries, circuit breakers, idempotency verified under fault injection | |
| **13** | Infrastructure | Tiger Cloud provisioned; Tiger MCP wired | **Tiger** |
| **14** | Data Engineering | Ingestion pipeline runs; hypertable schema designed and migrated | **Tiger** |
| **15** | Governance | Audit logs queryable; explainability per finding | |
| **16** | Economics & Cost Control | Per-agent cost via continuous aggregates; `BudgetGuard` hard-blocks | **Tiger** |
| **17** | Developer Experience | Prompt playground and trace viewer usable | |
| **18** | CI/CD for AI | Prompt versioning; eval gates; canary release path | |
| **19** | Human-in-the-Loop | Approval queue, escalation, dispute, feedback all wired | |
| **20** | Continuous Learning | Drift detection reads continuous aggregates | **Tiger** |

---

## 4.2 The Module Map

This is the exact code we will build, in modular-monolith form: one process, 23 internal modules, inward-only dependencies (ADR-002). Below is the full surface area — every module and its files — so the scope is visible before the first commit.

### The 23 modules of the monolith, plus migrations and frontend

| Module | Files | Purpose |
| --- | --- | --- |
| `agents/` | `base_agent`, `contracts`, `security_agent`, `quality_agent`, `test_agent`, `docs_agent` | The four specialists and their shared base + `Finding` contract |
| `api/` | `reviews`, `economics_router`, `hitl_router`, `queue`, `schemas` | REST endpoints for reviews, economics, HITL, queue status |
| `auth/` | `dependencies` | RBAC dependencies for FastAPI routes |
| `core/` | `workflow_engine`, `exceptions` | The abstract orchestration interface and shared exception types |
| `data/` | `ingestion`, `freshness` | Code-chunk ingestion pipeline and re-embed freshness tracking |
| `database/` | `postgres`, `models`, `repository` | Async engine + Tiger pool + `init_tiger_schema`; ORM models; repos |
| `economics/` | `cost_repository`, `budget`, `routing_advisor` | Reads aggregate views; `BudgetGuard`; model-routing advice |
| `evaluation/` | `golden_dataset`, `judge`, `regression_gate` | Golden PRs, LLM-as-judge, regression gate for CI |
| `hitl/` | `queue`, `escalation`, `feedback`, `dispute` | Approval queue, escalation engine, feedback capture, dispute API |
| `integrations/` | `github_client`, `github_models` | GitHub REST wrapper with retry; GitHub payload models |
| `job_queue/` | `arq_worker` | ARQ worker process consuming review jobs from Redis |
| `memory/` | `tiger_client`, `embedder`, `context_retriever`, `redis_client` | `TigerMemoryClient` (`pgvectorscale` + hybrid), embedding, retrieval, session cache. `qdrant_client` retired per ADR-003 |
| `models/` | `enums`, `findings`, `review`, `webhook` | Pydantic schemas: `Finding`, `Review`, `WebhookEvent`, enums |
| `observability/` | `events`, `tracing`, `audit`, `alerting`, `logging`, `workflow_context` | `emit_agent_event` → hypertable; OTel; audit; alerts; `ContextVar` |
| `orchestrator/` | `graph`, `nodes`, `state`, `langgraph_engine` | LangGraph `StateGraph`, node functions, typed state, engine impl |
| `prompts/` | `registry`, `templates/` | Prompt registry + versioned prompt files per agent |
| `reliability/` | `retry`, `circuit_breaker`, `idempotency`, `timeout` | The L8 reliability mechanics |
| `security/` | `threat_model`, `injection_guard`, `rbac`, `masking` | Threat model, prompt-injection guard, RBAC, secret masking |
| `tools/` | `tool_registry`, `model_router`, `llm_client`, `sandbox`, `capability_scope` | Tool catalog, model routing, LLM client, Docker sandbox, scoping |
| `webhook_receiver/` | `validator`, `parser`, `router` | HMAC validation, payload parsing, event routing to the queue |
| `migrations` | `scripts/migrations/2026-06-tiger-init.sql` | Idempotent schema DDL — the lanes and tables from [Part II](./02-from-principles-to-data.md) |
| `frontend/` | `src/app`, `components`, `lib` | Next.js: review dashboard, HITL queue, trace viewer, economics page reading continuous aggregates |

> **Read this as a contract:** This is the exact code we will build, in this order, each phase ending green. The dependency rule from ADR-002 holds throughout: `core` depends on nothing; outer modules depend inward only; `observability` is cross-cutting, injected as middleware. You can delete any outer module and the inner ones still compile.

---

## 4.3 The Tiger Integration Plan

The migration onto the single data spine is staged in four phases (ADR-003), each independently verifiable.

### The four-phase Tiger integration (ADR-003)

| Phase | What happens | Verified by |
| --- | --- | --- |
| **A · Infra** | Provision Tiger Cloud, run `2026-06-tiger-init.sql`, verify extensions (`timescaledb`, `vector`, `vectorscale`) | Extensions present; hypertable and aggregates listed |
| **B · Events** | Wire `emit_agent_event()` in the orchestrator nodes and the LLM client | Every span, `llm.call`, `tool.call` lands in `agent_events` |
| **C · Memory** | Retire `qdrant_client.py`; test hybrid retrieval end-to-end on `code_chunks` | DiskANN + FTS return top-k; recall verified |
| **D · Dashboard** | Wire the continuous-aggregate endpoints to the frontend economics page | Per-agent cost and p95 latency render from `agent_health_1m` |

The migration is greenfield — there is no live data to move — so it does not need to be zero-downtime. Each phase leaves the system green before the next begins, the same discipline the 20-phase roadmap uses.

---

[← Part III: The Architecture, Assembled](./03-the-architecture-assembled.md) · [Index](./README.md) · [Next: Closing — The Transferable Framework →](./05-closing-transferable-framework.md)
