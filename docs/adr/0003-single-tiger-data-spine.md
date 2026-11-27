# 0003: Single Tiger Cloud (TimescaleDB + pgvectorscale) Data Spine

Status: accepted

Memory (`code_chunks` with DiskANN + GIN FTS), relational truth (`pr_review_records`, `finding_records`, `hitl_reviews`, `hitl_feedback`), and time-series events (`agent_events` hypertable + `agent_health_1m` / `pr_cost_hourly` continuous aggregates) live in one Postgres-compatible Tiger Cloud database instead of separate Qdrant, Postgres, and time-series stores. Redis remains solely for the ARQ job queue and LangGraph checkpoints.
