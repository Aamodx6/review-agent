# Part 0: The Thinking Mindset

*The lens before the system*

Before any code-review-specific design, four reusable instruments: a template that turns any messy workflow into an agentic system, a catalog of the ways agentic systems fail, a spectrum for deciding how much human stays in the loop, and a lifecycle that scaffolds the whole build. None of these are about PR review yet. They are the way of seeing that the rest of the study uses.

> **The driving question:** How do you design an agent that reviews code as well as a careful senior engineer — and proves its work?

---

## 0.1 The Universal Design Template

After enough systems, intuition becomes a repeatable process. Five moves turn any workflow, in any domain, into an agentic design. We will apply all five to PR review in [Part I](./01-first-principles.md).

### Move 1. Map the mess

Document what actually happens today, not the process document nobody follows. Watch the person doing the work. Record the trigger that starts it, every step in the middle, the deliverable at the end, where the human is actually thinking versus mechanically shuffling information, and where it breaks.

### Move 2. Name the trigger and the output

Every automatable workflow has a precise trigger and a precise output. *"A claim email arrives at claims@company.com,"* not *"claims come in."* *"A structured review is posted to the PR,"* not *"code gets reviewed."* If you cannot state both in one sentence each, you have not looked closely enough.

### Move 3. Assign components

Take each step and assign it to a component type:

- Detecting that work is needed is a **trigger**.
- Fetching data is a **tool/API**.
- Reading unstructured input or writing language is an **LLM**.
- A score or classification that must be identical every time is **deterministic ML**.
- A judgment with legal, financial, or safety stakes is a **human checkpoint**.

> **Most common mistake:** Assigning an LLM to a step that should be deterministic. If the output must be the same every time given the same input — a severity score, a routing class — it must be deterministic. If the output is language and some variation is acceptable, it can be an LLM.

### Move 4. Choose autonomy

Decide how much the system does on its own versus how much it defers to a human. This is not a default — it is a design choice driven by the consequence of error. [Section 0.3](#03-the-human-in-the-loop-spectrum) gives the full spectrum.

### Move 5. Design for failure

Walk each component and break it on purpose. What happens when the LLM hallucinates, the API times out, or two parallel agents conflict? Every component should fail gracefully.

> The system should degrade to **slower but correct**, never **fast but wrong**. The worst failure mode is a wrong answer delivered with confidence.

---

## 0.2 The Failure Modes Catalog

Every agentic system fails. The only question is whether it fails safely. Seven recurring modes, and how to design against each. We will run this catalog against code review in L8.

### Seven general agentic failure modes

| Mode | What happens | Design against it with |
| --- | --- | --- |
| **Hallucination in a critical path** | The model states something plausible but false in a place that matters | Citation requirement, a fact-check layer, human review for high stakes, prompts that permit "I don't know" |
| **Model drift** | Accurate at deployment, degrades as the world changes | Monitoring dashboard, alert thresholds, periodic retraining, rules fallback |
| **Tool / API timeout** | An external system stalls and the pipeline hangs | Timeout-and-retry, graceful degradation on partial data, circuit breaker on a dead service |
| **Feedback-loop poisoning** | Bad feedback is stored and degrades future behavior | Minimum evidence threshold, audit for protected proxies, decay on old feedback, human reset |
| **Orchestration deadlock** | Two parallel steps wait on each other; a merge never receives an input | Timeouts on every step, health checks, idempotent operations, dead-letter queue |
| **Human bottleneck** | Auto-handling works, but the escalation queue grows faster than humans clear it | Escalation-rate monitoring, queue prioritization, threshold tuning under load, honest capacity planning |
| **The "almost-right" problem** | Output 90% correct, 10% subtly wrong, while reviewers drift into complacency | Rotate reviewers, flag low-confidence outputs, random audits, inject known-wrong inputs to test vigilance |

---

## 0.3 The Human-in-the-Loop Spectrum

Not every system needs the same level of human involvement. The right level is a design choice, not a default. Five levels, and the three factors that pick one.

| Level | Description | Where it fits |
| --- | --- | --- |
| **Full automation** | System handles everything; human samples periodically | Routine, low-stakes, reversible work |
| **Human reviews output** | System produces, human verifies before it goes out | Drafts with reputational stakes |
| **Human handles exceptions** | System auto-handles easy cases, human sees the hard ones | Anomalies, low-confidence cases, escalations |
| **Human decides, system prepares** | System gathers all context, human makes the call | High-consequence, irreversible decisions |
| **Full human with AI assist** | Human does the work, system helps at specific steps | Early-stage, low-trust, or creative work |

Three factors choose the level:

1. **Consequence of error:** A wrong style comment is annoying; a missed SQL injection is dangerous.
2. **Reversibility:** An auto-posted review can be disputed and removed; a merged migration cannot be un-run easily.
3. **System maturity:** New systems need more oversight; proven ones earn less.

> Start with more human involvement than you think you need. Reduce it as the system proves itself. It is far easier to remove a checkpoint than to recover from removing it too early.

---

## 0.4 The 20-Phase Production Lens

Beginners design the happy path: receive, reason, respond. Senior engineers add the back half: observe, secure, recover, govern, optimize, learn. A twenty-phase lifecycle names every phase, and our build plan in [Part IV](./04-the-implementation-plan.md) follows it exactly.

### The production lifecycle as a thinking scaffold

| Phase | Concern |
| --- | --- |
| **0 Cognitive Design** | What thinking should the system perform; autonomy level; HITL boundaries |
| **1 System Architecture** | Boundaries, style, module graph, ADRs |
| **2 Frontend** | Dashboard shell, streaming, agent transparency |
| **3 Backend & API** | FastAPI, webhook, idempotency, state |
| **4 Workflow Orchestration** | Topology, checkpointing, parallel fan-out |
| **5 LLM & Reasoning** | Model routing, structured output, prompt registry |
| **6 Memory Architecture** | RAG, hybrid retrieval, the vector lane |
| **7 Tooling & Sandboxing** | Tool registry, permissions, Docker isolation |
| **8 Multi-Agent Systems** | Roles, contracts, the aggregator |
| **9 Evaluation** | Golden datasets, LLM-as-judge, regression gates |
| **10 Observability** | Traces, token cost, alerts — the events spine |
| **11 Security** | Threat model, prompt injection, RBAC, Zero Trust |
| **12 Reliability** | Circuit breakers, idempotency, checkpointing |
| **13 Infrastructure** | Containers, queues, data-layer provisioning |
| **14 Data Engineering** | Ingestion pipelines, schema, encoding |
| **15 Governance** | Audit trails, explainability, residency |
| **16 Economics** | Token cost attribution, budget caps, routing efficiency |
| **17 Developer Experience** | Prompt playground, trace viewer, replay |
| **18 CI/CD for AI** | Prompt versioning, eval gates, canary releases |
| **19 Human-in-the-Loop** | Approval workflows, escalation, dispute |
| **20 Continuous Learning** | Feedback loops, drift detection |

---

## Part 0 — Carry Forward

Four reusable instruments, none specific to code review yet:

- A **five-move design template**: map the mess, name trigger & output, assign components, choose autonomy, design for failure.
- A **seven-mode failure catalog** to run against any agentic design.
- A **five-level HITL spectrum**, chosen by consequence, reversibility, and maturity.
- A **twenty-phase lifecycle** that scaffolds the build and forces the back half into view.

---

[← Index](./README.md) · [Next: Part I — First Principles →](./01-first-principles.md)
