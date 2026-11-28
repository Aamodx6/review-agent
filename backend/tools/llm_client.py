"""LLM client boundary for structured specialist findings."""

import asyncio
import json
from dataclasses import dataclass
from typing import Any, Protocol

from openai import AsyncOpenAI
from pydantic import BaseModel

from models.enums import AgentType, Severity
from models.findings import Finding


@dataclass(frozen=True, slots=True)
class LLMResponse:
    findings: list[Finding]
    model: str
    tokens_in: int
    tokens_out: int
    cost_usd: float


class _FindingListPayload(BaseModel):
    findings: list[Finding]


class LLMClient(Protocol):
    async def review_diff(
        self,
        *,
        agent_type: AgentType,
        system_prompt: str,
        diff: str,
        context_snippets: list[str],
    ) -> LLMResponse: ...


class OpenAILLMClient:
    """Calls OpenAI-compatible Chat Completions (OpenAI or OpenRouter) with JSON output."""

    def __init__(
        self,
        api_key: str,
        model: str = "gpt-4o-mini",
        base_url: str | None = None,
        max_concurrency: int = 2,
    ) -> None:
        self._client = AsyncOpenAI(api_key=api_key, base_url=base_url)
        self._model = model
        self._semaphore = asyncio.Semaphore(max_concurrency)

    async def review_diff(
        self,
        *,
        agent_type: AgentType,
        system_prompt: str,
        diff: str,
        context_snippets: list[str],
    ) -> LLMResponse:
        context_block = "\n---\n".join(context_snippets) if context_snippets else "(none)"
        schema_format = (
            '{\n'
            '  "findings": [\n'
            '    {\n'
            f'      "agent_type": "{agent_type.value}",\n'
            '      "severity": "CRITICAL", // one of "CRITICAL", "HIGH", "MEDIUM", "LOW", "INFO"\n'
            '      "category": "short-slug",\n'
            '      "summary": "one-line description",\n'
            '      "file_path": "path/to/file",\n'
            '      "line_start": 1,\n'
            '      "line_end": 1,\n'
            '      "suggestion": "recommended fix or code snippet",\n'
            '      "confidence": 0.85,\n'
            '      "rationale": "technical rationale explaining the issue"\n'
            '    }\n'
            '  ]\n'
            '}'
        )
        user_msg = (
            f"Agent role: {agent_type.value}\n"
            f"Codebase context:\n{context_block}\n\n"
            f"PR Diff:\n{diff}\n\n"
            f"Strictly output valid JSON matching this schema:\n{schema_format}\n"
            "If no issues are found, return {\"findings\": []}."
        )
        async with self._semaphore:
            resp = await self._client.chat.completions.create(
                model=self._model,
                response_format={"type": "json_object"},
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_msg},
                ],
            )
        raw = resp.choices[0].message.content or '{"findings": []}'
        findings: list[Finding] = []
        try:
            data = json.loads(raw)
            raw_findings: list[Any] = []
            if isinstance(data, list):
                raw_findings = data
            elif isinstance(data, dict):
                val = data.get("findings", [])
                if isinstance(val, list):
                    raw_findings = val

            valid_severities = {s.value: s for s in Severity}
            for item in raw_findings:
                if not isinstance(item, dict):
                    continue
                sev_raw = str(item.get("severity", "MEDIUM")).strip().upper()
                severity = valid_severities.get(sev_raw, Severity.MEDIUM)

                try:
                    l_start = int(item.get("line_start") or item.get("line") or 1)
                except (ValueError, TypeError):
                    l_start = 1
                l_start = max(1, l_start)

                try:
                    l_end = int(item.get("line_end") or item.get("line") or l_start)
                except (ValueError, TypeError):
                    l_end = l_start
                l_end = max(l_start, l_end)

                try:
                    conf = float(item.get("confidence", 0.8))
                except (ValueError, TypeError):
                    conf = 0.8
                conf = max(0.0, min(1.0, conf))

                summary = str(
                    item.get("summary")
                    or item.get("issue")
                    or item.get("title")
                    or item.get("description")
                    or "Potential issue in review"
                ).strip()

                file_path = str(
                    item.get("file_path")
                    or item.get("file")
                    or item.get("path")
                    or "unknown"
                ).strip()

                category = str(
                    item.get("category")
                    or item.get("type")
                    or "general"
                ).strip()

                suggestion = str(
                    item.get("suggestion")
                    or item.get("fix")
                    or item.get("recommendation")
                    or ""
                ).strip()

                rationale = str(
                    item.get("rationale")
                    or item.get("reason")
                    or item.get("details")
                    or summary
                ).strip()

                findings.append(
                    Finding(
                        agent_type=agent_type,
                        severity=severity,
                        category=category,
                        summary=summary,
                        file_path=file_path,
                        line_start=l_start,
                        line_end=l_end,
                        suggestion=suggestion,
                        confidence=conf,
                        rationale=rationale,
                    )
                )
        except Exception:
            findings = []

        usage = resp.usage
        tokens_in = usage.prompt_tokens if usage else 0
        tokens_out = usage.completion_tokens if usage else 0
        cost_usd = (tokens_in * 0.00000015) + (tokens_out * 0.0000006)
        return LLMResponse(
            findings=findings,
            model=self._model,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            cost_usd=cost_usd,
        )


class RuleBasedFakeLLMClient:
    """Deterministic specialist client for tests and offline dry-runs."""

    async def review_diff(
        self,
        *,
        agent_type: AgentType,
        system_prompt: str,
        diff: str,
        context_snippets: list[str],
    ) -> LLMResponse:
        findings: list[Finding] = []
        lower = diff.lower()
        if agent_type == AgentType.SECURITY and ("select " in lower and "f\"" in lower or "eval(" in lower):
            findings.append(
                Finding(
                    agent_type=AgentType.SECURITY,
                    severity=Severity.CRITICAL,
                    category="injection",
                    summary="Potential injection vulnerability in diff",
                    file_path="app/handler.py",
                    line_start=10,
                    line_end=12,
                    suggestion="Use parameterized queries or safe parsing.",
                    confidence=0.92,
                    rationale="Diff introduces dynamic string interpolation in a sensitive sink.",
                )
            )
        elif agent_type == AgentType.QUALITY and "todo" in lower:
            findings.append(
                Finding(
                    agent_type=AgentType.QUALITY,
                    severity=Severity.MEDIUM,
                    category="incomplete-logic",
                    summary="Unresolved TODO left in production diff",
                    file_path="app/handler.py",
                    line_start=15,
                    line_end=15,
                    confidence=0.80,
                    rationale="TODO marker indicates unfinished implementation.",
                )
            )
        elif agent_type == AgentType.TESTS and "def " in lower and "test_" not in lower:
            findings.append(
                Finding(
                    agent_type=AgentType.TESTS,
                    severity=Severity.MEDIUM,
                    category="missing-test",
                    summary="New function added without corresponding unit test",
                    file_path="app/handler.py",
                    line_start=1,
                    line_end=5,
                    confidence=0.78,
                    rationale="Diff adds a function without test coverage.",
                )
            )
        elif agent_type == AgentType.DOCS and "def " in lower and '"""' not in diff:
            findings.append(
                Finding(
                    agent_type=AgentType.DOCS,
                    severity=Severity.LOW,
                    category="missing-docstring",
                    summary="Public function missing docstring",
                    file_path="app/handler.py",
                    line_start=1,
                    line_end=2,
                    confidence=0.82,
                    rationale="No docstring present on new function.",
                )
            )

        return LLMResponse(
            findings=findings,
            model="fake-deterministic-v1",
            tokens_in=max(1, len(diff) // 4),
            tokens_out=max(1, len(findings) * 40),
            cost_usd=0.0005,
        )
