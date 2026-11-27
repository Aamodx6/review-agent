# Part III: The Architecture, Assembled

*Now, and only now, the boxes*

Every box below was earned in [Part I](./01-first-principles.md) and [Part II](./02-from-principles-to-data.md). As each section opens, it names the principle it fell out of. The diagrams are the carried pieces, drawn. Nothing here is new — it is the reasoning model made concrete.

---

## 3.1 Ingress & the Queue

From the ingress trigger and the decoupling we carried at L2 and L8: a GitHub webhook arrives, is validated, and is enqueued — never handled inline.

The ingress handler does exactly three things:

1. It verifies the GitHub HMAC-SHA256 signature on the payload, rejecting forgeries before any work.
2. It checks the idempotency key (the `X-GitHub-Delivery` UUID) so a retried delivery is acknowledged and dropped rather than reviewed twice — the idempotency defense from L8.
3. Then it enqueues the job to Redis + ARQ and returns `200` immediately.

GitHub expects a fast acknowledgment; the heavy work happens asynchronously in an ARQ worker. The queue decouples ingress from review. A slow LLM provider or a crashed orchestrator can never make the webhook endpoint time out. This is why the work is enqueued and not done in the request — correctness, not just performance.

```mermaid
flowchart LR
    github["GitHub PR"] --> ingress["INGRESS<br/>HMAC verify<br/>idempotency"]
    ingress --> redis["Redis<br/>ARQ queue"]
    redis --> orchestrator["ORCHESTRATOR<br/>LangGraph<br/>fan-out"]
    orchestrator --> hitl["HITL?<br/>confidence gate"]
    hitl -->|post_to_github| github
    ingress -.-> ack["200 OK - acknowledge fast<br/>enqueue review_job"]
```

*The PR lifecycle. Ingress validates and enqueues; the ARQ worker drives the orchestrator; the result returns through the confidence gate to GitHub.*

### Interrogating question

> Where does this break at 10,000 PRs per minute?

Queue depth outgrows worker drain rate; the single ARQ worker becomes the bottleneck. The modular-monolith answer (ADR-002): extract the webhook receiver as a stateless ingress service and the orchestrator as a separate worker pool — when the trigger is measured, not anticipated.

---

## 3.2 The Orchestrator

From the parallel-specialists fan-out we carried at L3: the orchestrator is a graph, not a pipeline. Nodes run simultaneously; state is checkpointed between them.

The orchestration engine is **LangGraph**. It defines the workflow as a directed graph of nodes (functions or LLM calls) and edges (what runs next). Parallel fan-out — running the four specialists at once — is first-class via the `Send` API. A typed state object flows through the graph, and LangGraph checkpoints that state to Redis at each node boundary, so a worker crash mid-review resumes from the last completed node rather than restarting. The checkpoint store is the same Redis the queue uses — one fewer dependency.

The graph lives in `backend/orchestrator/`:

- `graph.py` wires the `StateGraph` and the `Send` fan-out.
- `state.py` defines the typed state.
- `nodes.py` holds the node functions (`build_context`, the four specialist nodes, `aggregate`).
- `langgraph_engine.py` implements the engine interface.

The aggregator node is wired to run only after all four specialist nodes complete. The graph encodes that join; we do not orchestrate it by hand. This is the orchestration-deadlock defense from L8: every node has a timeout, and the join cannot hang forever on a single stalled agent.

---

## 3.3 Trade-off: LangGraph vs. Temporal

The orchestrator had two realistic candidates. The decision (ADR-001) turns on a clear need and the discipline that keeps it reversible.

The need is threefold: coordinate four parallel sub-agents, persist workflow state across steps so a crash does not lose work, and handle retries cleanly when an LLM or tool call fails.

### The two candidates (ADR-001)

| Dimension | LangGraph (chosen) | Temporal |
| --- | --- | --- |
| **Where it runs** | Inside our Python process — zero extra infrastructure | A separate server plus separate worker processes |
| **Parallel fan-out** | First-class via the `Send` API — exactly what four agents need | Supported, but heavier to express |
| **Checkpointing** | To the same Redis we already run for the queue | Durable, built-in, very strong guarantees |
| **LLM integration** | Tight tool-calling integration; fast local iteration | Generic; not LLM-specific |
| **Maturity / scale** | Newer; unproven at thousands of concurrent workflows | Battle-hardened (Uber, Netflix); excellent at scale |
| **Operational cost** | None beyond the app | Meaningful ops overhead before we understand our workflow shapes |

**The decision:** use LangGraph for Phases 1–12. The discipline that makes this safe is a single abstract interface, `backend/core/workflow_engine.py`, with three methods — `run(workflow_id, input)`, `resume(workflow_id, state)`, `get_state(workflow_id)`. The LangGraph implementation lives in `backend/orchestrator/langgraph_engine.py`. All orchestrator code imports from `core.workflow_engine`, never from LangGraph directly. If scale demands Temporal at Phase 13+, we write a Temporal implementation of the same interface and swap it in — nothing else in the codebase changes.

This is the *"defer the expensive decision, keep the door open"* principle: make the cheaper choice now, and pay for Temporal only when scale actually demands it. Revisit if sustained concurrent workflows exceed 50 per minute, if cross-service coordination is needed, or if Redis checkpointing proves insufficient against data loss.

### The question we ask

> Can I make the cheaper decision now and hide the harder one behind an interface, so swapping it later changes one file, not the system?

*Generalizes to:* Any decision you are unsure about. Put it behind a narrow interface, pick the simple implementation, and let the seam be where the future swap happens. Premature commitment to the *"scalable"* option is its own kind of debt.

---

## 3.4 Specialists & the Aggregator

From the four concerns we carried at L1 and the `Finding` contract from L2: four specialists run in parallel, each returning structured findings, merged by one aggregator.

The four specialists — `security`, `quality`, `tests`, `docs` — share a base shape in `backend/agents/base_agent.py` (`BudgetGuard` check, retrieval call, LLM call, event emission, error handling) and differ only in their domain prompt and post-processing. Each returns a list of `Finding` objects (defined in `agents/contracts.py`) matching the L2 contract: `agent_type`, `severity`, `category`, `summary`, `file_path`, `line_start`/`line_end`, `suggestion`, `confidence`, `rationale`. Structured output is what makes the next step deterministic — the aggregator merges data, not prose.

The aggregator merges all four lists, deduplicates findings that multiple agents raised on the same file and line (keeping the highest-confidence one and noting the agreement), computes an `overall_confidence`, and applies the L7 HITL gate: post automatically when confident and free of `CRITICAL` findings, otherwise insert into the human approval queue.

```mermaid
flowchart LR
    O["ORCHESTRATOR<br/>LangGraph<br/>Send API"]

    subgraph parallel["PARALLEL"]
        direction TB
        S["security<br/>agent"]
        Q["quality<br/>agent"]
        T["tests<br/>agent"]
        D["docs<br/>agent"]
    end

    A["AGGREGATOR<br/>merge + dedup<br/>score + route"]
    H["HITL<br/>confidence<br/>gate"]
    G["GitHub"]

    O --> S
    O --> Q
    O --> T
    O --> D
    S --> A
    Q --> A
    T --> A
    D --> A
    A --> H
    H --> G
```

*Fan-out via LangGraph `Send` API. All four specialists run simultaneously. The aggregator merges, deduplicates, scores, and routes through the HITL gate before posting to GitHub.*

---

## 3.5 The Retrieval Path

From the grounding problem at L4 and the data shapes at L5: each specialist queries the vector lane for codebase context relevant to the diff. Retrieval is hybrid — vector and keyword in parallel.

The retrieval layer is `backend/memory/`:

- `tiger_client.py` (`TigerMemoryClient`)
- `embedder.py` (`text-embedding-3-large`, 256-dim)
- `context_retriever.py` (hybrid merge)

Pure vector search finds meaning but misses exact identifiers; pure keyword search finds exact strings but misses semantic relevance. The layer runs both against `code_chunks`: DiskANN ANN search over the 256-dim embeddings, and full-text search over the `content_tsv` GIN index. A hybrid merge fuses the two result sets by reciprocal rank (RRF) and returns the top-k chunks into the specialist's prompt. The `repo_file_index` table tracks freshness so the ingestion pipeline only re-embeds files that changed.

```mermaid
flowchart LR
    PR["PR diff"] --> Embed["Embed<br/>256-dim"]
    Embed --> DiskANN["DiskANN<br/>ANN search"]
    Embed --> FTS["FTS<br/>keyword (GIN)"]
    DiskANN --> Merge["Hybrid merge<br/>RRF · top-k"]
    FTS --> Merge
    Merge --> Specialist["Specialist<br/>agent prompt"]
```

*Retrieval path. The diff is embedded and queried against both the DiskANN vector index and the FTS GIN index — the two lanes of one table — merged by reciprocal rank fusion into the specialist prompt.*

### Interrogating question

> What happens when the embeddings go stale — a function is refactored but its chunk still describes the old version?

The `repo_file_index.last_indexed_at` drives incremental re-embedding; the `code_chunks_unique_idx` on `(repo, path, chunk_index)` lets the upsert overwrite stale chunks. The real question is whether a weekly full reindex is cheaper than on-demand freshness — it depends on repo churn.

---

## 3.6 The Events Spine in Operation

From the trust-and-proof principle at L6: every action is one row in `agent_events`, and three consumers read that one table.

The observability layer (`backend/observability/`: `events.py`, `tracing.py`, `audit.py`) emits an event for every span, LLM call, tool call, and decision, carrying the `span_id`/`parent_span` chain, cost, latency, confidence, and outcome.

- The **trace viewer** reconstructs any review with `SELECT ... WHERE review_id = $1 ORDER BY ts`.
- The **audit trail** is the same append-only table, immutable by construction.
- The **cost ledger** reads the continuous aggregates — and so does the `BudgetGuard`, which reads the day's running cost from `agent_health_1m` at the top of every agent run and hard-blocks before any LLM call if the daily cap is exceeded (ADR-004).

Continuous aggregates also surface drift: a rising `rejection_rate` per agent is the calibration signal for continuous learning.

```mermaid
flowchart BT
    span["span.start/end"] -.-> events["agent_events<br/>TimescaleDB hypertable · partitioned by 1 day"]
    llm["llm.call"] -.-> events
    tool["tool.call"] -.-> events
    decision["decision"] -.-> events

    events --> trace["Trace Viewer"]
    events --> audit["Audit Trail"]
    events --> cost["Cost Ledger"]

    classDef output fill:#ffffff,stroke:#cfc9bc,stroke-width:1px,color:#000000;
    classDef eventStore fill:#fff7f7,stroke:#a33b3b,stroke-width:2px,color:#000000;
    classDef eventType fill:transparent,stroke:transparent,color:#777777;

    class trace,audit,cost output;
    class events eventStore;
    class span,llm,tool,decision eventType;
```

*The `agent_events` hypertable serves three consumers from one table — the trace viewer, the audit trail, and the cost ledger are three queries against one time-ordered spine.*

---

## 3.7 The Full System

Every carried piece, in one picture. GitHub to ingress to queue to the four-agent fan-out to the aggregator and HITL gate, with the Tiger Cloud spine beneath all of it and the Next.js dashboard reading the aggregates.

```mermaid
flowchart LR
    GH["GitHub PR"] --> ING["FASTAPI INGRESS<br/>HMAC · idempotency"]
    ING --> REDIS["Redis<br/>ARQ queue"]
    REDIS --> WORKER["ARQ WORKER<br/>LangGraph engine"]

    WORKER --> SEC["security"]
    WORKER --> QUAL["quality"]
    WORKER --> TESTS["tests"]
    WORKER --> DOCS["docs"]

    DOCS --> AGG["AGGREGATOR<br/>merge · dedup · score"]
    AGG --> HITL["HITL gate<br/>confidence"]
    HITL -->|post_to_github| GH

    NEXT["Next.js<br/>dashboard"] -.-> DB["Tiger Cloud · TimescaleDB - one managed Postgres<br/>pgvectorscale · DiskANN · code_chunk · agent_events hypertable · partitioned 1-day · agent_health_1m · pr_cost_hourly"]
    WORKER -.-> DB
    SEC -.-> DB
    HITL -.->|deployed on Railway| DB

    style DB fill:#fffafa,stroke:#a33,stroke-width:2px
    style NEXT fill:#fff,stroke:#c9c3b8
    style HITL fill:#fff,stroke:#c9c3b8
    style AGG fill:#fff,stroke:#c9c3b8
```

*The full system. GitHub → FastAPI ingress → Redis/ARQ → LangGraph (four parallel agents) → aggregator → HITL gate → GitHub. Tiger Cloud is the shared spine beneath every component; the Next.js dashboard reads the continuous aggregates.*

---

## Part III — Carry Forward

The reasoning model, now drawn:

- **Ingress** (HMAC + idempotency) and **Redis/ARQ** decoupling — from L2, L8.
- **LangGraph fan-out** with Redis checkpointing, abstracted behind `core/workflow_engine.py` — from L3, ADR-001.
- **Four specialists** returning `Findings`, merged and routed by the aggregator through the confidence gate — from L1, L2, L7.
- **Hybrid DiskANN + FTS retrieval** and the **`agent_events` spine** — from L4, L5, L6, all on the one Tiger Cloud store from [Part II](./02-from-principles-to-data.md).

---

[← Part II: From Principles to Data](./02-from-principles-to-data.md) · [Index](./README.md) · [Next: Part IV — The Implementation Plan →](./04-the-implementation-plan.md)
