"use client";

import { useEffect, useState } from "react";

interface Finding {
  id: string;
  agent_type: string;
  severity: string;
  summary: string;
  file_path: string;
  line_start: number;
  confidence: number;
  rationale: string;
}

interface Review {
  review_id: string;
  repo: string;
  pr_number: number;
  status: string;
  overall_confidence: number;
  hitl_reason: string | null;
  findings: Finding[];
}

interface TraceEvent {
  ts: string;
  agent: string;
  event_type: string;
  latency_ms: number | null;
  cost_usd: number | null;
  outcome: string | null;
}

interface Economics {
  daily_spend_usd: number;
  daily_budget_usd: number;
  agents: { agent: string; llm_calls: number; cost_usd: number; p95_ms: number }[];
}

const API = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export default function DashboardPage() {
  const [reviews, setReviews] = useState<Review[]>([]);
  const [economics, setEconomics] = useState<Economics | null>(null);
  const [selectedTrace, setSelectedTrace] = useState<{ id: string; events: TraceEvent[] } | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function refresh() {
    try {
      const [revRes, econRes] = await Promise.all([
        fetch(`${API}/reviews`),
        fetch(`${API}/economics/health`),
      ]);
      if (!revRes.ok || !econRes.ok) throw new Error("Backend unavailable");
      setReviews(await revRes.json());
      setEconomics(await econRes.json());
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load");
    }
  }

  useEffect(() => {
    void refresh();
  }, []);

  async function decideHitl(reviewId: string, action: "approve" | "reject") {
    await fetch(`${API}/hitl/${reviewId}/${action}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ reviewer: "dashboard-user", comment: `${action}d via UI` }),
    });
    await refresh();
  }

  async function loadTrace(reviewId: string) {
    const res = await fetch(`${API}/reviews/${reviewId}/trace`);
    if (res.ok) setSelectedTrace({ id: reviewId, events: await res.json() });
  }

  const card: React.CSSProperties = {
    background: "#fff",
    border: "1px solid #e5e5e5",
    borderRadius: 8,
    padding: 16,
    marginBottom: 16,
  };

  return (
    <main style={{ maxWidth: 960, margin: "0 auto" }}>
      <header style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 20 }}>
        <h1 style={{ margin: 0 }}>PR Review Agent</h1>
        <button onClick={() => void refresh()} style={{ padding: "6px 12px", cursor: "pointer" }}>
          Refresh
        </button>
      </header>

      {error && <p style={{ color: "#b91c1c" }}>API Error: {error} ({API})</p>}

      {economics && (
        <section style={card}>
          <h2 style={{ marginTop: 0 }}>Economics (Daily Spend: ${economics.daily_spend_usd.toFixed(4)} / ${economics.daily_budget_usd})</h2>
          <table style={{ width: "100%", borderCollapse: "collapse", textAlign: "left" }}>
            <thead>
              <tr>
                <th>Agent</th>
                <th>LLM Calls</th>
                <th>Cost (USD)</th>
                <th>p95 (ms)</th>
              </tr>
            </thead>
            <tbody>
              {economics.agents.map((a) => (
                <tr key={a.agent}>
                  <td>{a.agent}</td>
                  <td>{a.llm_calls}</td>
                  <td>${a.cost_usd.toFixed(5)}</td>
                  <td>{a.p95_ms}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}

      <section style={card}>
        <h2 style={{ marginTop: 0 }}>Reviews &amp; HITL Queue ({reviews.length})</h2>
        {reviews.length === 0 ? (
          <p style={{ color: "#666" }}>No reviews yet. Send a GitHub webhook to /webhooks/github.</p>
        ) : (
          reviews.map((r) => (
            <div key={r.review_id} style={{ borderTop: "1px solid #eee", padding: "12px 0" }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                <strong>
                  {r.repo} #{r.pr_number} — {r.status} (conf {r.overall_confidence.toFixed(2)})
                </strong>
                <div style={{ display: "flex", gap: 8 }}>
                  <button onClick={() => void loadTrace(r.review_id)}>Trace</button>
                  {r.status === "pending_hitl" && (
                    <>
                      <button onClick={() => void decideHitl(r.review_id, "approve")}>Approve</button>
                      <button onClick={() => void decideHitl(r.review_id, "reject")}>Reject</button>
                    </>
                  )}
                </div>
              </div>
              {r.hitl_reason && <p style={{ margin: "4px 0", color: "#92400e" }}>HITL: {r.hitl_reason}</p>}
              <ul>
                {r.findings.map((f) => (
                  <li key={f.id}>
                    <strong>[{f.severity} · {f.agent_type}]</strong> {f.file_path}:{f.line_start} — {f.summary} (conf {f.confidence.toFixed(2)})
                  </li>
                ))}
              </ul>
            </div>
          ))
        )}
      </section>

      {selectedTrace && (
        <section style={card}>
          <h2 style={{ marginTop: 0 }}>Trace Spine ({selectedTrace.id})</h2>
          <ul>
            {selectedTrace.events.map((e, i) => (
              <li key={i}>
                <code>{e.ts}</code> — <strong>{e.agent}</strong> · {e.event_type}
                {e.latency_ms !== null ? ` (${e.latency_ms}ms)` : ""}
                {e.cost_usd !== null ? ` $${e.cost_usd.toFixed(5)}` : ""}
                {e.outcome ? ` → ${e.outcome}` : ""}
              </li>
            ))}
          </ul>
        </section>
      )}
    </main>
  );
}
