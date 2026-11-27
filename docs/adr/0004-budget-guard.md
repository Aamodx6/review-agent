# 0004: Pre-Call BudgetGuard Against Continuous Aggregates

Status: accepted

`BudgetGuard` checks the running daily spend (from `agent_health_1m` in Tiger Cloud, or the configured repository) before every specialist LLM call and hard-blocks execution if the daily USD cap is exceeded, preventing runaway token costs.
