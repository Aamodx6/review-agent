"use client";

import { useEffect, useState } from "react";

interface Finding {
  id: string;
  agent_type: string;
  severity: string;
  summary: string;
  file_path: string;
  line_start: number;
  suggestion?: string;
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

  // Manual Review state
  const [reviewRepo, setReviewRepo] = useState("acme/shop");
  const [prNumber, setPrNumber] = useState("1");
  const [reviewTitle, setReviewTitle] = useState("Manual review");
  const [diffText, setDiffText] = useState("");
  const [runningReview, setRunningReview] = useState(false);
  const [reviewMsg, setReviewMsg] = useState<string | null>(null);

  // Ingest Repo state
  const [ingestRepo, setIngestRepo] = useState("acme/shop");
  const [ingestPath, setIngestPath] = useState("app/handler.py");
  const [ingestContent, setIngestContent] = useState("");
  const [ingesting, setIngesting] = useState(false);
  const [ingestMsg, setIngestMsg] = useState<string | null>(null);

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

  async function decideHitl(reviewId: string, action: "approve" | "reject" | "dispute") {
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

  async function handleRunManualReview(e: React.FormEvent) {
    e.preventDefault();
    if (!diffText.trim()) return;
    setRunningReview(true);
    setReviewMsg(null);
    try {
      const res = await fetch(`${API}/reviews/manual`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          repo: reviewRepo.trim() || "acme/shop",
          pr_number: Math.max(1, Number.parseInt(prNumber, 10) || 1),
          title: reviewTitle.trim() || "Manual review",
          diff: diffText,
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        setReviewMsg(`Error: ${data.detail ?? "Review failed"}`);
        return;
      }
      setReviewMsg(`Review ${data.status} (${data.findings.length} findings, conf ${Number(data.overall_confidence).toFixed(2)})`);
      await refresh();
      await loadTrace(data.review_id);
    } catch (err) {
      setReviewMsg(err instanceof Error ? `Error: ${err.message}` : "Request failed");
    } finally {
      setRunningReview(false);
    }
  }

  async function handleIngestRepo(e: React.FormEvent) {
    e.preventDefault();
    if (!ingestContent.trim() || !ingestPath.trim()) return;
    setIngesting(true);
    setIngestMsg(null);
    try {
      const res = await fetch(`${API}/memory/ingest`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          repo: ingestRepo.trim() || "acme/shop",
          files: [{ path: ingestPath.trim(), content: ingestContent }],
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        setIngestMsg(`Error: ${data.detail ?? "Ingest failed"}`);
        return;
      }
      setIngestMsg(`Indexed ${data.chunks_upserted} chunk(s) into ${ingestRepo.trim()}`);
    } catch (err) {
      setIngestMsg(err instanceof Error ? `Error: ${err.message}` : "Ingest failed");
    } finally {
      setIngesting(false);
    }
  }

  const card: React.CSSProperties = {
    background: "#fff",
    border: "1px solid #e5e5e5",
    borderRadius: 8,
    padding: 16,
    marginBottom: 16,
  };

  const inputStyle: React.CSSProperties = {
    width: "100%",
    boxSizing: "border-box",
    padding: "6px 8px",
    border: "1px solid #d4d4d4",
    borderRadius: 4,
    fontFamily: "inherit",
    fontSize: 14,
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
                  <td>{Math.round(a.p95_ms)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}

      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 16 }}>
        <section style={card}>
          <h2 style={{ marginTop: 0 }}>Run Manual Review</h2>
          <form onSubmit={(e) => void handleRunManualReview(e)} style={{ display: "flex", flexDirection: "column", gap: 8 }}>
            <div style={{ display: "grid", gridTemplateColumns: "2fr 1fr", gap: 8 }}>
              <input
                aria-label="Review Repo"
                value={reviewRepo}
                onChange={(e) => setReviewRepo(e.target.value)}
                placeholder="owner/repo"
                style={inputStyle}
              />
              <input
                aria-label="PR Number"
                type="number"
                min={1}
                value={prNumber}
                onChange={(e) => setPrNumber(e.target.value)}
                placeholder="PR #"
                style={inputStyle}
              />
            </div>
            <input
              aria-label="PR Title"
              value={reviewTitle}
              onChange={(e) => setReviewTitle(e.target.value)}
              placeholder="PR title"
              style={inputStyle}
            />
            <textarea
              aria-label="PR Diff"
              rows={5}
              value={diffText}
              onChange={(e) => setDiffText(e.target.value)}
              placeholder="Paste a PR diff or Python/JS snippet to review..."
              style={{ ...inputStyle, fontFamily: "monospace", fontSize: 13 }}
            />
            <button type="submit" disabled={runningReview || !diffText.trim()} style={{ padding: "8px 12px", cursor: "pointer" }}>
              {runningReview ? "Running Review..." : "Run Review"}
            </button>
            {reviewMsg && <p style={{ margin: 0, fontSize: 13, color: reviewMsg.startsWith("Error:") ? "#b91c1c" : "#166534" }}>{reviewMsg}</p>}
          </form>
        </section>

        <section style={card}>
          <h2 style={{ marginTop: 0 }}>Ingest Repo (RAG Context)</h2>
          <form onSubmit={(e) => void handleIngestRepo(e)} style={{ display: "flex", flexDirection: "column", gap: 8 }}>
            <input
              aria-label="Ingest Repo"
              value={ingestRepo}
              onChange={(e) => setIngestRepo(e.target.value)}
              placeholder="owner/repo"
              style={inputStyle}
            />
            <input
              aria-label="File Path"
              value={ingestPath}
              onChange={(e) => setIngestPath(e.target.value)}
              placeholder="path/to/file.py"
              style={inputStyle}
            />
            <textarea
              aria-label="File Content"
              rows={5}
              value={ingestContent}
              onChange={(e) => setIngestContent(e.target.value)}
              placeholder="Paste existing file content to index into code_chunks..."
              style={{ ...inputStyle, fontFamily: "monospace", fontSize: 13 }}
            />
            <button type="submit" disabled={ingesting || !ingestContent.trim() || !ingestPath.trim()} style={{ padding: "8px 12px", cursor: "pointer" }}>
              {ingesting ? "Ingesting..." : "Ingest File"}
            </button>
            {ingestMsg && <p style={{ margin: 0, fontSize: 13, color: ingestMsg.startsWith("Error:") ? "#b91c1c" : "#166534" }}>{ingestMsg}</p>}
          </form>
        </section>
      </div>

      <section style={card}>
        <h2 style={{ marginTop: 0 }}>Reviews &amp; HITL Queue ({reviews.length})</h2>
        {reviews.length === 0 ? (
          <p style={{ color: "#666" }}>No reviews yet. Run a manual review above or send a GitHub webhook to /webhooks/github.</p>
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
                      <button onClick={() => void decideHitl(r.review_id, "dispute")}>Dispute</button>
                    </>
                  )}
                </div>
              </div>
              {r.hitl_reason && <p style={{ margin: "4px 0", color: "#92400e" }}>HITL: {r.hitl_reason}</p>}
              <ul>
                {r.findings.map((f) => (
                  <li key={f.id} style={{ marginBottom: 6 }}>
                    <div>
                      <strong>[{f.severity} · {f.agent_type}]</strong> {f.file_path}:{f.line_start} — {f.summary} (conf {f.confidence.toFixed(2)})
                    </div>
                    {f.rationale && <div style={{ fontSize: 13, color: "#444" }}>Rationale: {f.rationale}</div>}
                    {f.suggestion && <div style={{ fontSize: 13, color: "#1d4ed8" }}>Suggestion: {f.suggestion}</div>}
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
