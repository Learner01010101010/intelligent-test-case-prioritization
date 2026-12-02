import type { DashboardKpis } from "../types";

interface KpiCardsProps {
  kpis: DashboardKpis;
}

export function KpiCards({ kpis }: KpiCardsProps) {
  const highRiskTotal = kpis.critical_count + kpis.high_count;

  return (
    <section className="kpi-grid" aria-label="Suite overview metrics">
      <article className="kpi-card">
        <span className="kpi-label">Active Test Cases</span>
        <strong className="kpi-value">{kpis.active_tests}</strong>
        <span className="kpi-meta">
          {kpis.total_executions.toLocaleString()} historical runs logged
        </span>
      </article>

      <article className="kpi-card kpi-card--danger">
        <span className="kpi-label">Critical &amp; High Risk</span>
        <strong className="kpi-value">{highRiskTotal}</strong>
        <span className="kpi-meta">
          {kpis.critical_count} critical · {kpis.high_count} high
        </span>
      </article>

      <article className="kpi-card kpi-card--accent">
        <span className="kpi-label">Avg Priority Score</span>
        <strong className="kpi-value">
          {kpis.avg_priority_score.toFixed(1)}
          <span className="kpi-unit">/100</span>
        </strong>
        <span className="kpi-meta">
          {kpis.changed_components_count} changed component(s) active
        </span>
      </article>

      <article className="kpi-card kpi-card--success">
        <span className="kpi-label">Recent Pass Rate</span>
        <strong className="kpi-value">{kpis.recent_pass_rate.toFixed(1)}%</strong>
        <span className="kpi-meta">
          {kpis.flaky_tests_count} flaky test alert(s) detected
        </span>
      </article>
    </section>
  );
}
