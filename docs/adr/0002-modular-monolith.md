# 0002: Modular Monolith With Inward-Only Dependencies

Status: accepted

The backend is structured as a single-process modular monolith with inward-only dependencies: `core/` depends on nothing, domain and infrastructure modules depend inward, and `observability/` is cross-cutting. This avoids premature microservice overhead while preserving clean seams to extract `webhook_receiver/` or worker pools if throughput demands it.
