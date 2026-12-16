"use client";

import { useMemo, useState } from "react";
import { auditCsvDataset, type ContextManifest, type Severity } from "@/lib/profiler";
import { SAMPLE_SCENARIOS } from "@/lib/sampleData";

export default function HomePage() {
  const [selectedScenarioId, setSelectedScenarioId] = useState(SAMPLE_SCENARIOS[0].id);
  const [csvInput, setCsvInput] = useState(SAMPLE_SCENARIOS[0].csv);
  const [manifestInput, setManifestInput] = useState(
    JSON.stringify(SAMPLE_SCENARIOS[0].manifest, null, 2)
  );
  const [severityFilter, setSeverityFilter] = useState<Severity | "all">("all");
  const [parseError, setParseError] = useState<string | null>(null);

  const report = useMemo(() => {
    try {
      const parsedManifest = JSON.parse(manifestInput) as ContextManifest;
      setParseError(null);
      return auditCsvDataset(csvInput, parsedManifest);
    } catch (err) {
      setParseError(err instanceof Error ? err.message : "Invalid manifest JSON");
      return auditCsvDataset(csvInput, {});
    }
  }, [csvInput, manifestInput]);

  const handleScenarioChange = (scenarioId: string) => {
    const found = SAMPLE_SCENARIOS.find((s) => s.id === scenarioId);
    if (!found) return;
    setSelectedScenarioId(found.id);
    setCsvInput(found.csv);
    setManifestInput(JSON.stringify(found.manifest, null, 2));
    setSeverityFilter("all");
  };

  const filteredIssues = report.issues.filter(
    (issue) => severityFilter === "all" || issue.severity === severityFilter
  );

  const downloadContract = () => {
    const blob = new Blob([JSON.stringify(report.mcpContextContract, null, 2)], {
      type: "application/json",
    });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `${report.datasetName}-mcp-contract.json`;
    link.click();
    URL.revokeObjectURL(url);
  };

  return (
    <main className="container">
      <header className="header">
        <div>
          <p className="eyebrow">MCP &amp; A2A Pre-Flight Gate</p>
          <h1>Enterprise Data-Quality &amp; Context Readiness Profiler</h1>
          <p className="subtitle">
            Audit schema hygiene, PII exposure, semantic documentation, and conflicting KPI
            definitions before connecting autonomous agents.
          </p>
        </div>
        <div style={{ minWidth: 270 }}>
          <label htmlFor="scenario-select">Load Sample Enterprise Scenario</label>
          <select
            id="scenario-select"
            value={selectedScenarioId}
            onChange={(e) => handleScenarioChange(e.target.value)}
          >
            {SAMPLE_SCENARIOS.map((scenario) => (
              <option key={scenario.id} value={scenario.id}>
                {scenario.label}
              </option>
            ))}
          </select>
        </div>
      </header>

      <section className="grid-2" aria-label="Dataset and Manifest Inputs">
        <div className="card">
          <label htmlFor="csv-input">Dataset CSV Payload</label>
          <textarea
            id="csv-input"
            value={csvInput}
            onChange={(e) => setCsvInput(e.target.value)}
            spellCheck={false}
          />
        </div>
        <div className="card">
          <label htmlFor="manifest-input">Context Manifest JSON (Columns &amp; Metrics)</label>
          <textarea
            id="manifest-input"
            value={manifestInput}
            onChange={(e) => setManifestInput(e.target.value)}
            spellCheck={false}
          />
          {parseError && (
            <p role="alert" className="sev-critical" style={{ marginBottom: 0, fontSize: "0.85rem" }}>
              Manifest JSON error: {parseError}
            </p>
          )}
        </div>
      </section>

      <section className="card score-banner" aria-live="polite">
        <div>
          <div className="muted" style={{ fontSize: "0.85rem" }}>
            Dataset: <strong>{report.datasetName}</strong> ({report.rowCount} rows &times;{" "}
            {report.columnCount} cols &middot; {report.duplicateRowCount} duplicate rows)
          </div>
          <div style={{ display: "flex", alignItems: "center", gap: "0.85rem", marginTop: "0.45rem" }}>
            <span className="score-value">{report.overallScore.toFixed(1)}</span>
            <span className="muted">/ 100</span>
            <span className={`badge tier-${report.readinessTier}`}>{report.readinessTier}</span>
          </div>
        </div>
        <div className="actions">
          <button type="button" className="btn" onClick={downloadContract}>
            Export MCP Context Contract
          </button>
        </div>
      </section>

      <section className="grid-2">
        <div className="card">
          <h2>Readiness Dimensions</h2>
          {report.dimensions.map((dim) => (
            <div key={dim.name} className="dim-row">
              <div className="dim-head">
                <span>
                  {dim.name} <span className="muted">({Math.round(dim.weight * 100)}%)</span>
                </span>
                <strong>{dim.score.toFixed(1)}</strong>
              </div>
              <div className="bar-track" role="progressbar" aria-valuenow={Math.round(dim.score)} aria-valuemin={0} aria-valuemax={100}>
                <div className="bar-fill" style={{ width: `${dim.score}%` }} />
              </div>
            </div>
          ))}
        </div>

        <div className="card">
          <h2>MCP / A2A Context Contract Preview</h2>
          <pre>{JSON.stringify(report.mcpContextContract, null, 2)}</pre>
        </div>
      </section>

      <section className="card" style={{ marginBottom: "1.25rem" }}>
        <h2 id="schema-table-heading">Column Schema &amp; Governance Profile</h2>
        <div
          className="table-scroll"
          tabIndex={0}
          role="region"
          aria-labelledby="schema-table-heading"
        >
          <table>
            <thead>
              <tr>
                <th scope="col">Column</th>
                <th scope="col">Inferred Type</th>
                <th scope="col">Nulls</th>
                <th scope="col">Distinct</th>
                <th scope="col">Documented</th>
                <th scope="col">PII Signals</th>
              </tr>
            </thead>
            <tbody>
              {report.columns.map((col) => (
                <tr key={col.name}>
                  <th scope="row">
                    <code>{col.name}</code>
                    {col.isCrypticName && <span className="muted"> (cryptic)</span>}
                  </th>
                  <td>
                    {col.inferredType} ({Math.round(col.typeConfidence * 100)}%)
                  </td>
                  <td>
                    {col.nullCount} ({Math.round(col.nullRatio * 100)}%)
                  </td>
                  <td>{col.distinctCount}</td>
                  <td>{col.isDocumented ? "Yes" : "No"}</td>
                  <td>{col.piiSignals.length > 0 ? col.piiSignals.join(", ") : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section className="card">
        <div
          style={{
            display: "flex",
            flexWrap: "wrap",
            justifyContent: "space-between",
            alignItems: "center",
            gap: "0.75rem",
            marginBottom: "0.85rem",
          }}
        >
          <h2 style={{ margin: 0 }}>Readiness Issues ({filteredIssues.length})</h2>
          <div style={{ minWidth: 180 }}>
            <label htmlFor="severity-filter" style={{ marginBottom: "0.25rem" }}>
              Filter by Severity
            </label>
            <select
              id="severity-filter"
              value={severityFilter}
              onChange={(e) => setSeverityFilter(e.target.value as Severity | "all")}
            >
              <option value="all">All Severities</option>
              <option value="critical">Critical</option>
              <option value="high">High</option>
              <option value="medium">Medium</option>
              <option value="low">Low</option>
            </select>
          </div>
        </div>

        {filteredIssues.length === 0 ? (
          <p className="muted">No readiness issues match this filter.</p>
        ) : (
          <ul className="issue-list">
            {filteredIssues.map((issue, idx) => (
              <li key={`${issue.code}-${issue.target}-${idx}`} className="issue-item">
                <div>
                  <strong className={`sev-${issue.severity}`}>[{issue.severity.toUpperCase()}]</strong>{" "}
                  <code>{issue.code}</code> &middot; <span className="muted">{issue.target}</span>
                </div>
                <p style={{ margin: "0.35rem 0 0.2rem" }}>{issue.message}</p>
                <p className="muted" style={{ margin: 0, fontSize: "0.85rem" }}>
                  Fix: {issue.recommendation}
                </p>
              </li>
            ))}
          </ul>
        )}
      </section>
    </main>
  );
}
