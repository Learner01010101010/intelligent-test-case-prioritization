import { useState } from "react";
import { planTimeBoxedSuite } from "../api/client";
import type { TimeBoxPlan } from "../types";

interface TimeBoxPlannerPanelProps {
  onSelectTest: (testId: number) => void;
}

const PRESET_MINUTES = [2, 5, 10, 15];

export function TimeBoxPlannerPanel({ onSelectTest }: TimeBoxPlannerPanelProps) {
  const [minutes, setMinutes] = useState<number>(5);
  const [respectDeps, setRespectDeps] = useState<boolean>(true);
  const [plan, setPlan] = useState<TimeBoxPlan | null>(null);
  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  const generatePlan = async (targetMinutes: number = minutes, depMode: boolean = respectDeps) => {
    const budgetSec = Math.max(10, targetMinutes * 60);
    setLoading(true);
    setError(null);
    try {
      const res = await planTimeBoxedSuite({
        budget_sec: budgetSec,
        respect_dependencies: depMode,
      });
      setPlan(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to generate time-boxed plan");
    } finally {
      setLoading(false);
    }
  };

  return (
    <section className="panel" aria-labelledby="timebox-heading">
      <div className="panel-header panel-header--wrap">
        <div>
          <h2 id="timebox-heading" className="panel-title">
            Time-Boxed Regression Planner
          </h2>
          <p className="panel-subtitle">
            Select the highest-risk subset of tests that fit within a strict release time budget
          </p>
        </div>

        <div className="timebox-controls">
          <div className="segmented-control" role="group" aria-label="Time budget presets">
            {PRESET_MINUTES.map((min) => (
              <button
                key={min}
                type="button"
                className={`seg-btn${minutes === min ? " is-active" : ""}`}
                onClick={() => {
                  setMinutes(min);
                  void generatePlan(min, respectDeps);
                }}
              >
                {min}m
              </button>
            ))}
          </div>

          <label className="timebox-input-wrap">
            <span>Minutes:</span>
            <input
              type="number"
              min="1"
              max="240"
              className="control-input control-input--narrow"
              value={minutes}
              onChange={(e) => setMinutes(Math.max(1, Number(e.target.value) || 1))}
            />
          </label>

          <label className="checkbox-label">
            <input
              type="checkbox"
              checked={respectDeps}
              onChange={(e) => setRespectDeps(e.target.checked)}
            />
            <span>Respect test dependencies</span>
          </label>

          <button
            type="button"
            className="btn-primary"
            disabled={loading}
            onClick={() => void generatePlan()}
          >
            {loading ? "Optimizing..." : "Build Execution Plan"}
          </button>
        </div>
      </div>

      {error && (
        <div className="inline-alert inline-alert--error" role="alert">
          {error}
        </div>
      )}

      {!plan ? (
        <div className="empty-state">
          Choose a time budget (e.g., <strong>5m</strong> or <strong>10m</strong>) to compute the optimal test subset.
        </div>
      ) : (
        <div className="timebox-results">
          <div className="timebox-summary-grid">
            <div className="timebox-stat">
              <span className="hero-label">Selected Tests</span>
              <strong>
                {plan.selected_items.length}{" "}
                <span className="muted-inline">({plan.excluded_count} deferred)</span>
              </strong>
            </div>
            <div className="timebox-stat">
              <span className="hero-label">Planned Duration</span>
              <strong>
                {plan.total_duration_sec.toFixed(0)}s / {plan.budget_sec.toFixed(0)}s{" "}
                <span className="muted-inline">({plan.budget_utilization_pct.toFixed(1)}%)</span>
              </strong>
            </div>
            <div className="timebox-stat">
              <span className="hero-label">Risk Coverage</span>
              <strong>{plan.suite_risk_coverage_pct.toFixed(1)}%</strong>
            </div>
            <div className="timebox-stat">
              <span className="hero-label">Total Priority Covered</span>
              <strong>{plan.total_priority_score.toFixed(1)} pts</strong>
            </div>
          </div>

          {plan.selected_items.length === 0 ? (
            <p className="muted-note">No tests fit within the requested budget.</p>
          ) : (
            <ol className="timebox-list">
              {plan.selected_items.map((item, idx) => (
                <li key={item.test_id}>
                  <button
                    type="button"
                    className="timebox-item-btn"
                    onClick={() => onSelectTest(item.test_id)}
                  >
                    <span className="timebox-seq">{idx + 1}</span>
                    <span className="test-code">{item.code}</span>
                    <span className="timebox-title">{item.title}</span>
                    <span className={`risk-badge risk-badge--${item.risk_level.toLowerCase()}`}>
                      {item.risk_level}
                    </span>
                    <span className="timebox-score">{item.priority_score.toFixed(1)} pts</span>
                    <span className="timebox-dur">{item.estimated_duration_sec.toFixed(0)}s</span>
                  </button>
                </li>
              ))}
            </ol>
          )}
        </div>
      )}
    </section>
  );
}
