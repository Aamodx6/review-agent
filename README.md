# Review Agent

**An open-source AI code reviewer that reads your pull requests for you.**

Review Agent looks at a pull request the moment it is opened and writes a review comment — but it is careful on purpose. Four specialist reviewers check the code in parallel (security, code quality, tests, docs), their notes are merged and de-duplicated, and the result is posted automatically only when the system is confident. Anything uncertain or critical goes to a human approval queue instead of straight to GitHub.

Everything runs on your own machine or server. No review data leaves your infrastructure, and every AI call is capped by a daily spending limit.

---

## Why this exists

Small teams and solo maintainers do not have a senior engineer free to review every pull request. Existing AI reviewers tend to either post nothing useful or flood a PR with confident-sounding noise.

Review Agent is built around one idea: **a review should either be trustworthy or be escalated.** So it always grounds its comments in the actual repository code, and it would rather ask a human than guess.

## What you get

- **Parallel review** — four focused reviewers run at the same time, each with its own job.
- **Grounded comments** — every reviewer retrieves the most relevant parts of your codebase before answering, so it talks about *your* code, not generic advice.
- **No duplicates** — a deterministic merger keeps the strongest finding per line range and scores overall confidence.
- **Automatic safety gate** — confident, non-critical reviews post themselves; risky ones wait for a human.
- **Hard budget limit** — a pre-call guard stops spending at a daily USD cap you set.
- **Full trace of every review** — which agent ran, what it cost, how long it took, what it decided.
- **Works with no keys** — without API keys it runs end to end against a fake model, so you can try it immediately.
- **Dashboard** — browse reviews, traces, costs, the human approval queue, and trigger repository indexing.

## How a review flows

```
GitHub pull request
        │  (signature checked, duplicates ignored)
        ▼
   review job queue
        │
        ▼
 security ─┬─ quality ─┬─ tests ─┬─ docs      ← four reviewers, in parallel
        └───┴──────────┴─────────┴───┘
                    ▼
               merge findings          (no AI involved — just code)
                    ▼
              confident?          ┌── yes ──► posted on GitHub
                                   └── no  ──► human review queue
```

Each reviewer, before answering:

1. Checks the daily budget guard and stops if the cap is reached.
2. Removes secrets from the diff and rejects prompt-injection attempts.
3. Searches indexed repository code for the most relevant context.
4. Calls the language model with a versioned prompt.
5. Records tokens, cost and latency as an event you can inspect later.

## Tech stack

| Part | Used |
| --- | --- |
| API | FastAPI + Uvicorn |
| Review workflow | LangGraph (parallel fan-out) |
| Model access | Any OpenAI-compatible endpoint; OpenRouter by default |
| Database | Tiger Cloud / TimescaleDB (vector + full-text search, time-series events) |
| Queue | Redis + ARQ |
| Dashboard | Next.js 15, React 19, TypeScript |
| Tooling | uv, pytest, ruff, mypy |

## Quick start

You need Docker, Python 3.12+ with [uv](https://docs.astral.sh/uv/), and Node.js with pnpm.

**1. Start the database and queue**

```bash
docker compose up -d
```

The database schema is applied automatically on first boot. Using a hosted Tiger Cloud instance instead? Run `scripts/migrations/2026-06-tiger-init.sql` against it yourself.

**2. Start the backend**

```bash
cd backend
cp .env.example .env        # fill in keys if you have them
uv sync
uv run uvicorn api.app:app --reload --port 8000
```

**3. Start the dashboard**

```bash
cd frontend
pnpm install
pnpm dev                    # http://localhost:3000
```

Send your first review without touching GitHub:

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

## Configuration

Settings come from environment variables or `backend/.env`.

| Variable | Default | What it does |
| --- | --- | --- |
| `TIGER_DATABASE_URL` | local `review_agent` database | Where reviews, events and code chunks are stored |
| `REDIS_URL` | `redis://localhost:6379/0` | Job queue |
| `OPENROUTER_API_KEY` | empty | Model key used for all reviews when set |
| `OPENAI_API_KEY` | empty | Fallback key, and enables OpenAI embeddings |
| `LLM_MODEL` | `openai/gpt-4o-mini` | Model used for OpenRouter calls |
| `GITHUB_WEBHOOK_SECRET` | `dev-webhook-secret` | Secret used to verify GitHub webhooks |
| `GITHUB_TOKEN` | empty | Needed to actually post reviews; without it a fake client is used |
| `DAILY_BUDGET_USD` | `10.0` | Hard daily spending cap |
| `CONFIDENCE_THRESHOLD` | `0.75` | Below this, a review goes to the human queue |

No keys? Leave them blank — the app still runs end to end using a fake model and in-memory storage.

## API at a glance

| Method | Path | What it does |
| --- | --- | --- |
| `GET` | `/health` | Is the service up? |
| `POST` | `/webhooks/github` | Receive a PR event and queue a review |
| `POST` | `/reviews/manual` | Review a diff right now, no GitHub needed |
| `GET` | `/reviews` · `/reviews/{id}` | List or read reviews |
| `GET` | `/reviews/{id}/trace` | Every event recorded for one review |
| `GET` | `/hitl/queue` | Reviews waiting for a human |
| `POST` | `/hitl/{id}/approve` · `/reject` · `/dispute` | Human decisions on a queued review |
| `POST` | `/memory/ingest` | Index repository files so reviews can look things up |
| `GET` | `/economics/health` | Today's spend vs. cap, cost and latency per reviewer |
| `GET` | `/economics/drift` | Where a reviewer's rejection rate is slipping |

## Testing

```bash
cd backend
uv run pytest        # 18 tests, no API keys required
```

Extra checks:

```bash
uv run ruff check .
uv run mypy .
cd ../frontend && pnpm typecheck
```

## Project layout

```
backend/
  api/            HTTP endpoints
  agents/         the specialist reviewer
  orchestrator/   review workflow, merging, approval gate
  memory/         embeddings and code search
  economics/      spending guard and cost reporting
  observability/  event log and drift detection
  security/       injection detection and secret masking
  reliability/    retries, timeouts, circuit breaker, idempotency
  integrations/   GitHub client
  job_queue/      background worker
  database/       connection pool and repositories
  tests/
frontend/src/app/  dashboard
scripts/migrations/  database schema
GLOSSARY.md        project vocabulary
```

## Contributing

Issues and pull requests are welcome. Good first steps: run the test suite, try a review with your own diff, and open an issue if something feels off. Please keep changes small and focused, and make sure `uv run pytest`, `uv run ruff check .` and `uv run mypy .` pass before opening a pull request.

## Status

Complete end to end and early in adoption: webhooks, parallel review, merging, human approval, GitHub posting, code search, cost control, tracing, and a dashboard all work. Still ahead for production use: distributed idempotency (a Redis implementation exists but is not enabled by default), GitHub App authentication, and CI.
