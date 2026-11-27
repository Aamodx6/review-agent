"""Pre-call BudgetGuard (ADR-004)."""

from core.exceptions import BudgetExceededError
from economics.cost_repository import CostRepository


class BudgetGuard:
    """Blocks LLM execution when daily spend reaches the configured cap."""

    def __init__(self, cost_repo: CostRepository, daily_cap_usd: float) -> None:
        self._cost_repo = cost_repo
        self._daily_cap_usd = daily_cap_usd

    async def check_or_raise(self) -> None:
        spent = await self._cost_repo.daily_spend_usd()
        if spent >= self._daily_cap_usd:
            raise BudgetExceededError(
                f"Daily budget cap reached: ${spent:.4f} >= ${self._daily_cap_usd:.4f}"
            )
