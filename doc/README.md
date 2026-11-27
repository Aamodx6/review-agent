# PR Review Agent — Architecture & Design Study

A first-principles design study for building an automated PR review agent: from the thinking mindset and reasoning model, through unified data architecture on Tiger Cloud, to the assembled system and 20-phase implementation plan.

## Contents

| Part | Title | Focus |
| --- | --- | --- |
| [Part 0](./00-the-thinking-mindset.md) | **The Thinking Mindset** | Universal 5-move design template, 7 failure modes, HITL spectrum, 20-phase lifecycle |
| [Part I](./01-first-principles.md) | **First Principles** | L0–L9 reasoning model: selectivity, 4 specialists, `Finding` contract, RAG, memory, events spine, HITL gate |
| [Part II](./02-from-principles-to-data.md) | **From Principles to Data** | Collapsing memory, truth, and time into one Tiger Cloud (TimescaleDB + `pgvectorscale`) spine (ADR-003) |
| [Part III](./03-the-architecture-assembled.md) | **The Architecture, Assembled** | Ingress & Redis/ARQ, LangGraph vs. Temporal (ADR-001), specialists & aggregator, hybrid retrieval, events spine, full diagram |
| [Part IV](./04-the-implementation-plan.md) | **The Implementation Plan** | 20-phase build roadmap, 23-module monolith map (ADR-002), 4-phase Tiger integration plan |
| [Closing](./05-closing-transferable-framework.md) | **How to Reuse This** | The 11 transferable design questions |
