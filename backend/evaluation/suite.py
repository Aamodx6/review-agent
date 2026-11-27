"""Golden dataset evaluation and CI regression gate (Phases 9 & 18)."""

from dataclasses import dataclass
from uuid import uuid4

from core.workflow_engine import WorkflowEngine
from models.enums import Severity
from models.findings import ReviewResult


@dataclass(frozen=True, slots=True)
class GoldenCase:
    name: str
    repo: str
    diff: str
    expected_categories: frozenset[str]
    expect_critical: bool = False


DEFAULT_GOLDEN_CASES: list[GoldenCase] = [
    GoldenCase(
        name="sqli-fstring",
        repo="acme/shop",
        diff='def q(uid):\n    return execute(f"SELECT * FROM users WHERE id={uid}")',
        expected_categories=frozenset({"injection"}),
        expect_critical=True,
    ),
    GoldenCase(
        name="clean-function-with-docstring",
        repo="acme/shop",
        diff='def add(a: int, b: int) -> int:\n    """Add two ints."""\n    return a + b',
        expected_categories=frozenset(),
        expect_critical=False,
    ),
]


@dataclass(frozen=True, slots=True)
class EvalReport:
    total: int
    passed: int
    pass_rate: float
    failures: list[str]


async def run_regression_gate(
    engine: WorkflowEngine,
    cases: list[GoldenCase] | None = None,
    *,
    min_pass_rate: float = 0.8,
) -> EvalReport:
    """Run golden PR cases through the workflow engine and enforce pass-rate gate."""
    dataset = cases or DEFAULT_GOLDEN_CASES
    failures: list[str] = []
    for case in dataset:
        rid = str(uuid4())
        out = await engine.run(
            rid,
            {
                "review_id": rid,
                "repo": case.repo,
                "pr_number": 1,
                "head_sha": "eval-sha",
                "diff": case.diff,
            },
        )
        result: ReviewResult = out["result"]
        got_cats = {f.category for f in result.findings}
        has_crit = any(f.severity == Severity.CRITICAL for f in result.findings)
        if not case.expected_categories.issubset(got_cats) or has_crit != case.expect_critical:
            failures.append(case.name)

    passed = len(dataset) - len(failures)
    rate = passed / len(dataset) if dataset else 1.0
    if rate < min_pass_rate:
        raise AssertionError(f"Regression gate failed: {rate:.2f} < {min_pass_rate:.2f} ({failures})")
    return EvalReport(total=len(dataset), passed=passed, pass_rate=rate, failures=failures)
