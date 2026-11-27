# PR Review Agent

An automated pull-request review system that reclaims senior-engineer attention by running parallel grounded specialist agents and routing uncertain or critical findings through a human-in-the-loop gate.

## Language

**Finding**:
A single structured review issue produced by a specialist agent, carrying `agent_type`, `severity`, `category`, `summary`, `file_path`, `line_start`, `line_end`, `suggestion`, `confidence`, and `rationale`.
_Avoid_: Comment, annotation, lint warning

**Specialist**:
One of four independent review passes (`security`, `quality`, `tests`, `docs`) that evaluates a PR diff with retrieved codebase context and emits `Finding` objects.
_Avoid_: Reviewer bot, sub-prompt

**Aggregator**:
The deterministic merge step that combines all four specialists' `Finding` lists, deduplicates overlapping locations, computes `overall_confidence`, and routes the review through the HITL gate.
_Avoid_: Summarizer, finalizer

**HITL Gate**:
The confidence-weighted decision boundary that auto-posts high-confidence non-critical reviews to GitHub and routes low-confidence or `CRITICAL` reviews to a human approval queue.
_Avoid_: Manual review, escalation filter

**Events Spine**:
The append-only time-ordered stream of `agent_events` rows recording every span, LLM call, tool call, and decision for tracing, auditing, and cost attribution.
_Avoid_: Log stream, telemetry dump

**BudgetGuard**:
The pre-call check that reads daily spend and blocks LLM execution before any call when the configured daily budget cap is exceeded.
_Avoid_: Rate limiter, quota checker

**Code Chunk**:
An indexed slice of repository source stored in `code_chunks` with both a 256-dimensional vector embedding and a full-text `tsvector` for hybrid retrieval.
_Avoid_: Document, snippet
