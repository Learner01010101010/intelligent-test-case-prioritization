import { useEffect, useRef } from "react";
import type { TestDetail } from "../types";

interface ScoreExplanationDrawerProps {
  open: boolean;
  loading: boolean;
  error: string | null;
  detail: TestDetail | null;
  onClose: () => void;
  onSelectTest: (testId: number) => void;
}

export function ScoreExplanationDrawer({
  open,
  loading,
  error,
  detail,
  onClose,
  onSelectTest,
}: ScoreExplanationDrawerProps) {
  const dialogRef = useRef<HTMLDialogElement | null>(null);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;

    if (open && !dialog.open) {
      dialog.showModal();
    } else if (!open && dialog.open) {
      dialog.close();
    }
  }, [open]);

  return (
    <dialog
      ref={dialogRef}
      className="explain-dialog"
      aria-label={detail ? `Score explanation for ${detail.code}` : "Score explanation"}
      onCancel={(e) => {
        e.preventDefault();
        onClose();
      }}
      onClick={(e) => {
        if (e.target === dialogRef.current) {
          onClose();
        }
      }}
    >
      <div className="explain-sheet">
        <header className="drawer-header">
          <div>
            {detail ? (
              <>
                <div className="drawer-badges">
                  <span className="test-code">{detail.code}</span>
                  <span className={`risk-badge risk-badge--${detail.risk_level.toLowerCase()}`}>
                    {detail.risk_level}
                  </span>
                  <span className={`trend-pill trend-pill--${detail.trend_label.toLowerCase()}`}>
                    {detail.trend_label}
                  </span>
                </div>
                <h2 className="drawer-title">{detail.title}</h2>
                <p className="drawer-meta">
                  Component: <strong>{detail.component_name}</strong> · Criticality:{" "}
                  <strong>{detail.business_criticality}</strong> · Est:{" "}
                  <strong>{detail.estimated_duration_sec.toFixed(0)}s</strong>
                </p>
              </>
            ) : (
              <h2 className="drawer-title">Score Explanation</h2>
            )}
          </div>
          <button
            type="button"
            className="btn-ghost drawer-close-btn"
            aria-label="Close explanation drawer"
            autoFocus
            onClick={onClose}
          >
            ✕
          </button>
        </header>

        <div className="drawer-body">
          {loading && <div className="drawer-state">Loading score breakdown...</div>}
          {error && <div className="drawer-error">{error}</div>}

          {!loading && !error && detail && (
            <>
              <section className="drawer-score-hero">
                <div className="hero-score-box">
                  <span className="hero-label">Priority Score</span>
                  <strong className="hero-score">
                    {detail.priority_score.toFixed(2)}
                    <span>/100</span>
                  </strong>
                </div>
                <div className="hero-stat-pair">
                  <span className="hero-label">Heap Rank</span>
                  <strong>#{detail.rank_position}</strong>
                </div>
                <div className="hero-stat-pair">
                  <span className="hero-label">Schedule Pos</span>
                  <strong>#{detail.schedule_position}</strong>
                </div>
                <div className="hero-stat-pair">
                  <span className="hero-label">Failure Rate</span>
                  <strong>{(detail.failure_rate * 100).toFixed(0)}%</strong>
                </div>
              </section>

              <section className="drawer-section">
                <h3 className="section-heading">Why It Ranked Here</h3>
                <ul className="reason-list">
                  {detail.summary_reasons.map((reason, idx) => (
                    <li key={idx}>{reason}</li>
                  ))}
                </ul>
              </section>

              <section className="drawer-section">
                <h3 className="section-heading">6-Factor Score Breakdown</h3>
                <div className="factor-list">
                  {detail.factor_breakdown.map((factor) => {
                    const fillPct =
                      factor.weight > 0
                        ? Math.min(100, (factor.points_earned / factor.weight) * 100)
                        : 0;
                    return (
                      <div key={factor.key} className="factor-item">
                        <div className="factor-top">
                          <span className="factor-name">{factor.name}</span>
                          <span className="factor-pts">
                            <strong>{factor.points_earned.toFixed(2)}</strong> /{" "}
                            {factor.weight.toFixed(0)} pts ({factor.percentage_of_score.toFixed(1)}%)
                          </span>
                        </div>
                        <div className="factor-track" aria-hidden="true">
                          <div className="factor-fill" style={{ width: `${fillPct}%` }} />
                        </div>
                        <span className="factor-raw">{factor.raw_metric}</span>
                      </div>
                    );
                  })}
                </div>
              </section>

              <section className="drawer-section">
                <h3 className="section-heading">Component Blast-Radius Trace</h3>
                {detail.impact_trace.length === 0 ? (
                  <p className="muted-note">
                    No active upstream component changes affecting {detail.component_name}.
                  </p>
                ) : (
                  <ol className="trace-chain">
                    {detail.impact_trace.map((step, idx) => (
                      <li key={idx} className="trace-step">
                        {step}
                      </li>
                    ))}
                  </ol>
                )}
              </section>

              <section className="drawer-section">
                <h3 className="section-heading">Test Dependencies</h3>
                <div className="dep-columns">
                  <div>
                    <h4 className="dep-subheading">
                      Prerequisites ({detail.prerequisites.length})
                    </h4>
                    {detail.prerequisites.length === 0 ? (
                      <p className="muted-note">None — can run immediately.</p>
                    ) : (
                      <div className="dep-chip-list">
                        {detail.prerequisites.map((dep) => (
                          <button
                            key={dep.id}
                            type="button"
                            className="dep-link-chip"
                            onClick={() => onSelectTest(dep.id)}
                          >
                            <span>{dep.code}</span>
                            <small>{dep.priority_score.toFixed(0)}</small>
                          </button>
                        ))}
                      </div>
                    )}
                  </div>

                  <div>
                    <h4 className="dep-subheading">
                      Downstream Blocked ({detail.dependents.length})
                    </h4>
                    {detail.dependents.length === 0 ? (
                      <p className="muted-note">No downstream dependents.</p>
                    ) : (
                      <div className="dep-chip-list">
                        {detail.dependents.map((dep) => (
                          <button
                            key={dep.id}
                            type="button"
                            className="dep-link-chip"
                            onClick={() => onSelectTest(dep.id)}
                          >
                            <span>{dep.code}</span>
                            <small>{dep.priority_score.toFixed(0)}</small>
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                </div>
              </section>

              <section className="drawer-section">
                <h3 className="section-heading">
                  Recent Execution Timeline ({detail.recent_executions.length})
                </h3>
                {detail.recent_executions.length === 0 ? (
                  <p className="muted-note">
                    No runs recorded yet (scored using cold-start baseline).
                  </p>
                ) : (
                  <>
                    <div className="timeline-strip" aria-label="Recent pass/fail strip">
                      {detail.recent_executions
                        .slice(0, 15)
                        .reverse()
                        .map((ex) => (
                          <span
                            key={ex.id}
                            className={`status-pip status-pip--${ex.status.toLowerCase()}`}
                            title={`${ex.build_version}: ${ex.status} (${ex.duration_sec.toFixed(1)}s)`}
                          >
                            {ex.status[0]}
                          </span>
                        ))}
                    </div>

                    <ul className="exec-history-list">
                      {detail.recent_executions.slice(0, 8).map((ex) => (
                        <li key={ex.id} className="exec-history-item">
                          <span className={`exec-status exec-status--${ex.status.toLowerCase()}`}>
                            {ex.status}
                          </span>
                          <span className="exec-build">{ex.build_version}</span>
                          <span className="exec-dur">{ex.duration_sec.toFixed(1)}s</span>
                          <span className="exec-date">
                            {new Date(ex.executed_at).toLocaleDateString()}
                          </span>
                        </li>
                      ))}
                    </ul>
                  </>
                )}
              </section>
            </>
          )}
        </div>
      </div>
    </dialog>
  );
}
