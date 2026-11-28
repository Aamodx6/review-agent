# PR Review Agent

An automated pull-request review system that reclaims senior-engineer attention: four grounded specialist agents review a diff in parallel, a deterministic aggregator merges and de-duplicates their findings, and a confidence-weighted gate auto-posts safe reviews to GitHub while routing uncertain or critical ones to a human queue.

Built as a modular monolith in Python (FastAPI + LangGraph) with a Next.js dashboard, backed by a single Tiger Cloud / TimescaleDB data spine.

## How it works

```
GitHub webhook ──► verify HMAC ──► idempotency check ──► ARQ job
                                                        │
                        ┌───────────────────────────────┘
                        ▼
              LangGraph StateGraph
     ┌──────────────┬─────────┬──────────┬─────────────┐
     │  security    │ quality │  tests   │    docs     │   4 parallel specialists
     └──────┬───────┴────┬────┴────┬─────┴──────┬──────┘   (Send fan-out)
            └────────────┴─────────┴────────────┘
                        ▼
                  Aggregator                      de-dupe by location,
            (deterministic, no LLM)               avg confidence
                        ▼
                   HITL gate
          ┌─────────────┴─────────────┐
          ▼                           ▼
   confidence ≥ threshold        low confidence or
   and no CRITICAL  ──────────►  CRITICAL finding
          │                           │
          ▼                           ▼
   auto-post to GitHub         human approval queue
```

Each specialist:

1. Checks the **BudgetGuard** (hard stop if the daily USD cap is already spent).
2. Redacts secrets from the diff and rejects prompt-injection payloads.
3. Embeds the diff and runs **hybrid retrieval** (vector cosine + Postgres full-text, fused with reciprocal rank fusion) over indexed repository chunks.
4. Calls the LLM with a versioned prompt and returns structured `Finding` objects.
5. Emits `span.start` / `llm.call` / `span.end` events on the append-only events spine (tokens, cost, latency, outcome).

The aggregator keeps the highest-confidence finding per `(file_path, line_start, line_end)`, computes overall confidence, and decides between `POSTED` and `PENDING_HITL`.

## Tech stack

| Layer | Choice |
| --- | --- |
| API | FastAPI + Uvicorn |
| Orchestration | LangGraph (`StateGraph` + `Send` parallel fan-out) |
| LLM access | OpenAI-compatible client; OpenRouter supported via `OPENROUTER_API_KEY` |
| Storage | Tiger Cloud / TimescaleDB: `pgvectorscale` DiskANN vectors, GIN full-text, `agent_events` hypertable, continuous aggregates |
| Queue | Redis + ARQ |
| Frontend | Next.js 15 (App Router), React 19, TypeScript |
| Tooling | uv, pytest, ruff, mypy (strict) |

## Repository layout

```
backend/
  api/app.py              FastAPI app: webhooks, reviews, HITL, trace, economics, memory ingest
  agents/base_agent.py    Shared specialist agent (grounding, budget, events)
  orchestrator/           LangGraph engine + deterministic aggregator / HITL gate
  memory/                 Embedders and hybrid vector+FTS retrieval store
  economics/              BudgetGuard and cost repository
  observability/          Event sink, workflow context, drift detection
  security/guards.py      Prompt-injection detection, secret masking
  reliability/            Retry, timeout, circuit breaker, idempotency
  integrations/           GitHub REST client (+ offline fake)
  job_queue/              ARQ worker and review job execution
  database/               Connection pool and review repositories
  tests/                  pytest suite
frontend/src/app/         Next.js dashboard (reviews, traces, economics, manual review, ingest)
scripts/migrations/       Idempotent Tiger schema
docs/adr/                 Architecture decision records
docs/design-study/        First-principles design study and 20-phase plan
GLOSSARY.md               Ubiquitous language for the domain
```

## Getting started

### 1. Start Postgres (TimescaleDB) and Redis

```bash
docker compose up -d
```

The schema in `scripts/migrations/2026-06-tiger-init.sql` is applied automatically on first boot of the `tigerdb` service. For a managed Tiger Cloud instance, run that file against it instead.

### 2. Backend

```bash
cd backend
cp .env.example .env        # then fill in your keys
uv sync
uv run uvicorn api.app:app --reload --port 8000
```

### 3. Frontend

```bash
cd frontend
pnpm install
pnpm dev                    # http://localhost:3000
```

The dashboard reads `NEXT_PUBLIC_API_URL` (defaults to `http://localhost:8000`).

## Configuration

Settings load from environment variables and `backend/.env`:

| Variable | Default | Purpose |
| --- | --- | --- |
| `TIGER_DATABASE_URL` | `postgres://postgres:postgres@localhost:5432/review_agent?sslmode=disable` | Data spine. A non-localhost URL activates a real asyncpg pool. |
| `REDIS_URL` | `redis://localhost:6379/0` | ARQ queue and checkpoints |
| `OPENROUTER_API_KEY` | empty | If set, used for all specialist LLM calls |
| `OPENAI_API_KEY` | empty | Used when no OpenRouter key is set; also enables OpenAI embeddings |
| `LLM_MODEL` | `openai/gpt-4o-mini` | Model for OpenRouter calls |
| `GITHUB_WEBHOOK_SECRET` | `dev-webhook-secret` | HMAC secret for `X-Hub-Signature-256` verification |
| `GITHUB_TOKEN` | empty | Enables real review posting; otherwise a fake in-memory client is used |
| `DAILY_BUDGET_USD` | `10.0` | Hard daily spend cap enforced before every LLM call |
| `CONFIDENCE_THRESHOLD` | `0.75` | Below this, reviews are routed to the HITL queue |

Without API keys the system still runs end to end using a deterministic fake LLM client and in-memory stores, which is how the test suite exercises it.

## API

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/health` | Liveness |
| `POST` | `/webhooks/github` | GitHub PR webhook: signature check, idempotency, queue review |
| `POST` | `/reviews/manual` | Run a review synchronously against a supplied diff |
| `GET` | `/reviews` | List reviews |
| `GET` | `/reviews/{id}` | Fetch a single review |
| `GET` | `/reviews/{id}/trace` | Ordered events spine for a review |
| `GET` | `/hitl/queue` | Reviews awaiting human approval |
| `POST` | `/hitl/{id}/approve` | Approve and post to GitHub |
| `POST` | `/hitl/{id}/reject` | Reject a review |
| `POST` | `/hitl/{id}/dispute` | Mark a review as disputed (feeds drift detection) |
| `POST` | `/memory/ingest` | Chunk, embed, and index repository files |
| `GET` | `/economics/health` | Daily spend vs. cap, per-agent cost and p95 latency |
| `GET` | `/economics/drift` | Per-agent rejection-rate drift |

Example manual review:

```bash
curl -X POST http://localhost:8000/reviews/manual \
  -H 'Content-Type: application/json' \
  -d '{
    "repo": "acme/shop",
    "pr_number": 1,
    "title": "Add checkout handler",
    "diff": "--- a/app/cart.py\n+++ b/app/cart.py\n+def checkout(cart, token):\n+    print(token)\n"
  }'
```

## Testing

```bash
cd backend
uv run pytest
```

Other checks:

```bash
uv run ruff check .
uv run mypy .
cd ../frontend && pnpm typecheck
```

## Design decisions

Architecture decisions are recorded in [`docs/adr/`](docs/adr):

- **0001** — LangGraph behind a `WorkflowEngine` interface (Temporal can be swapped in later)
- **0002** — Modular monolith with inward-only dependencies
- **0003** — Single Tiger Cloud spine for memory, truth, and time
- **0004** — Pre-call BudgetGuard against continuous aggregates

The reasoning behind the system, from first principles through the 20-phase build plan, is in [`docs/design-study/`](docs/design-study/README.md).

## Domain language

`Finding`, `Specialist`, `Aggregator`, `HITL Gate`, `Events Spine`, `BudgetGuard`, and `Code Chunk` are defined in [`GLOSSARY.md`](GLOSSARY.md).

## Status

Early but complete end to end: webhook ingress, parallel review, aggregation, HITL, GitHub posting, hybrid retrieval, cost control, observability, and a dashboard. Production hardening still to do includes distributed idempotency (Redis implementation exists but is not wired in by default), real GitHub App auth, and CI.
