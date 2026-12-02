import { useEffect, useState } from "react";
import { addComponentDependency, updateComponentChange } from "../api/client";
import type {
  ChangeSeverity,
  ComponentChangeResponse,
  ComponentGraph,
  ComponentNode,
  SimulatedImpactTest,
} from "../types";

interface ImpactSimulatorPanelProps {
  graph: ComponentGraph | null;
  onCommitted: () => Promise<void>;
  onSelectTest: (testId: number) => void;
}

const SEVERITIES: ChangeSeverity[] = ["NONE", "MINOR", "MODERATE", "MAJOR"];

export function ImpactSimulatorPanel({
  graph,
  onCommitted,
  onSelectTest,
}: ImpactSimulatorPanelProps) {
  const components = graph?.components ?? [];
  const edges = graph?.edges ?? [];

  const [selectedCompId, setSelectedCompId] = useState<number>(0);
  const [severity, setSeverity] = useState<ChangeSeverity>("MAJOR");
  const [previewData, setPreviewData] = useState<ComponentChangeResponse | null>(null);
  const [loadingAction, setLoadingAction] = useState<"simulate" | "commit" | "edge" | null>(
    null
  );
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const [edgeFromId, setEdgeFromId] = useState<number>(0);
  const [edgeDepId, setEdgeDepId] = useState<number>(0);

  useEffect(() => {
    if (components.length > 0 && !components.some((c) => c.id === selectedCompId)) {
      const first = components[0];
      setSelectedCompId(first.id);
      setSeverity(first.has_recent_change ? first.change_severity : "MAJOR");
    }
    if (components.length >= 2 && (edgeFromId === 0 || edgeDepId === 0)) {
      setEdgeFromId(components[0].id);
      setEdgeDepId(components[1].id);
    }
  }, [components, selectedCompId, edgeFromId, edgeDepId]);

  const handleSelectComponent = (comp: ComponentNode) => {
    setSelectedCompId(comp.id);
    setSeverity(comp.has_recent_change ? comp.change_severity : "MAJOR");
    setPreviewData(null);
    setStatusMessage(null);
    setErrorMessage(null);
  };

  const runChange = async (simulateOnly: boolean) => {
    if (!selectedCompId) return;
    setLoadingAction(simulateOnly ? "simulate" : "commit");
    setErrorMessage(null);
    setStatusMessage(null);
    try {
      const res = await updateComponentChange(selectedCompId, {
        has_recent_change: severity !== "NONE",
        change_severity: severity,
        simulate_only: simulateOnly,
      });
      setPreviewData(res);
      if (simulateOnly) {
        setStatusMessage(
          `Simulation complete: ${res.affected_tests.length} test(s) impacted (no database changes saved).`
        );
      } else {
        setStatusMessage(
          `Applied change to component and recalculated suite rankings (${res.affected_tests.length} test(s) shifted).`
        );
        await onCommitted();
      }
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Impact calculation failed");
    } finally {
      setLoadingAction(null);
    }
  };

  const handleAddDependency = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!edgeFromId || !edgeDepId) return;
    setLoadingAction("edge");
    setErrorMessage(null);
    setStatusMessage(null);
    try {
      const created = await addComponentDependency({
        component_id: edgeFromId,
        depends_on_component_id: edgeDepId,
      });
      setStatusMessage(
        `Added dependency: ${created.component_name} depends on ${created.depends_on_component_name}.`
      );
      setPreviewData(null);
      await onCommitted();
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Failed to add dependency");
    } finally {
      setLoadingAction(null);
    }
  };

  const displayedComponents = previewData ? previewData.components : components;
  const affectedTests: SimulatedImpactTest[] = previewData?.affected_tests ?? [];

  return (
    <section className="panel" aria-labelledby="impact-sim-heading">
      <div className="panel-header panel-header--wrap">
        <div>
          <h2 id="impact-sim-heading" className="panel-title">
            Component Change Impact Simulator (BFS Blast Radius)
          </h2>
          <p className="panel-subtitle">
            Toggle a component change to trace downstream impact hops (0.60^d decay) and preview rank spikes
          </p>
        </div>
        {previewData?.simulated && (
          <span className="sim-pill">Simulation Preview Mode</span>
        )}
      </div>

      {errorMessage && (
        <div className="inline-alert inline-alert--error" role="alert">
          {errorMessage}
        </div>
      )}
      {statusMessage && (
        <div className="inline-alert inline-alert--info" role="status">
          {statusMessage}
        </div>
      )}

      <div className="sim-layout">
        <div className="sim-controls-col">
          <div className="sim-control-card">
            <h3 className="sim-subhead">1. Select Component &amp; Change Severity</h3>
            <div className="sim-form-row">
              <label className="field-label" htmlFor="sim-component-select">
                Target Component
              </label>
              <select
                id="sim-component-select"
                className="control-select"
                value={selectedCompId}
                onChange={(e) => {
                  const found = components.find((c) => c.id === Number(e.target.value));
                  if (found) handleSelectComponent(found);
                }}
              >
                {components.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name} ({c.owner_team}) — {c.has_recent_change ? c.change_severity : "UNCHANGED"}
                  </option>
                ))}
              </select>
            </div>

            <div className="sim-form-row">
              <span className="field-label">Change Severity</span>
              <div className="segmented-control" role="group" aria-label="Change severity">
                {SEVERITIES.map((sev) => (
                  <button
                    key={sev}
                    type="button"
                    className={`seg-btn${severity === sev ? " is-active" : ""}`}
                    onClick={() => setSeverity(sev)}
                  >
                    {sev}
                  </button>
                ))}
              </div>
            </div>

            <div className="sim-actions">
              <button
                type="button"
                className="btn-outline"
                disabled={loadingAction !== null || !selectedCompId}
                onClick={() => void runChange(true)}
              >
                {loadingAction === "simulate" ? "Simulating..." : "Preview Impact"}
              </button>
              <button
                type="button"
                className="btn-primary"
                disabled={loadingAction !== null || !selectedCompId}
                onClick={() => void runChange(false)}
              >
                {loadingAction === "commit" ? "Applying..." : "Apply Change"}
              </button>
            </div>
          </div>

          <form className="sim-control-card" onSubmit={(e) => void handleAddDependency(e)}>
            <h3 className="sim-subhead">2. Add Dependency Edge (DAG Cycle Checked)</h3>
            <div className="edge-form-grid">
              <select
                className="control-select"
                aria-label="Dependent component"
                value={edgeFromId}
                onChange={(e) => setEdgeFromId(Number(e.target.value))}
              >
                {components.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </select>
              <span className="edge-arrow-label">depends on</span>
              <select
                className="control-select"
                aria-label="Upstream prerequisite component"
                value={edgeDepId}
                onChange={(e) => setEdgeDepId(Number(e.target.value))}
              >
                {components.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </select>
              <button
                type="submit"
                className="btn-outline btn-sm"
                disabled={loadingAction !== null || components.length < 2}
              >
                Add Edge
              </button>
            </div>
          </form>
        </div>

        <div className="sim-map-col">
          <h3 className="sim-subhead">Component Blast-Radius Map ({edges.length} edges)</h3>
          <div className="blast-node-grid">
            {displayedComponents.map((comp) => {
              const isSelected = comp.id === selectedCompId;
              const impactPct = Math.round(comp.blast_impact_score * 100);
              const hopLabel =
                comp.blast_hop_distance === null
                  ? "Unimpacted"
                  : comp.blast_hop_distance === 0
                    ? `Source (d=0 · ${comp.change_severity})`
                    : `Downstream d=${comp.blast_hop_distance}`;

              return (
                <button
                  key={comp.id}
                  type="button"
                  className={`blast-node${isSelected ? " is-selected" : ""}${
                    comp.blast_impact_score > 0 ? " is-impacted" : ""
                  }`}
                  onClick={() => handleSelectComponent(comp)}
                >
                  <div className="blast-node-top">
                    <strong>{comp.name}</strong>
                    <span className="blast-pct">{impactPct}%</span>
                  </div>
                  <div className="blast-node-meta">
                    <span>{hopLabel}</span>
                    <span>{comp.test_count} tests</span>
                  </div>
                  <div className="blast-bar-track" aria-hidden="true">
                    <div
                      className="blast-bar-fill"
                      style={{ width: `${impactPct}%` }}
                    />
                  </div>
                </button>
              );
            })}
          </div>
        </div>
      </div>

      {previewData && (
        <div className="sim-results-block">
          <h3 className="sim-subhead">
            Impacted Test Cases ({affectedTests.length})
          </h3>
          {affectedTests.length === 0 ? (
            <p className="muted-note">
              No test score or rank changes resulted from this configuration.
            </p>
          ) : (
            <div className="sim-table-wrap">
              <table className="compact-table">
                <thead>
                  <tr>
                    <th>Test</th>
                    <th>Component</th>
                    <th>Score Shift</th>
                    <th>Risk Shift</th>
                    <th>Rank Shift</th>
                    <th>BFS Path</th>
                  </tr>
                </thead>
                <tbody>
                  {affectedTests.slice(0, 12).map((item) => (
                    <tr
                      key={item.test_id}
                      className="priority-row"
                      onClick={() => onSelectTest(item.test_id)}
                    >
                      <td>
                        <span className="test-code">{item.code}</span>{" "}
                        <span className="compact-title">{item.title}</span>
                      </td>
                      <td>{item.component_name}</td>
                      <td className="num-cell">
                        {item.current_score.toFixed(1)} →{" "}
                        <strong>{item.simulated_score.toFixed(1)}</strong>{" "}
                        <span
                          className={
                            item.score_delta >= 0 ? "delta-badge--up" : "delta-badge--down"
                          }
                        >
                          ({item.score_delta >= 0 ? "+" : ""}
                          {item.score_delta.toFixed(1)})
                        </span>
                      </td>
                      <td>
                        <span
                          className={`risk-badge risk-badge--${item.simulated_risk.toLowerCase()}`}
                        >
                          {item.current_risk === item.simulated_risk
                            ? item.simulated_risk
                            : `${item.current_risk} → ${item.simulated_risk}`}
                        </span>
                      </td>
                      <td className="num-cell">
                        #{item.current_rank} → #{item.simulated_rank}
                      </td>
                      <td className="trace-cell">
                        {item.impact_trace.length > 0
                          ? item.impact_trace.join(" → ")
                          : "Direct / baseline"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </section>
  );
}
