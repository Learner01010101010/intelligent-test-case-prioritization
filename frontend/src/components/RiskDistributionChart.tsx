import type { RiskDistributionItem, RiskLevel } from "../types";

interface RiskDistributionChartProps {
  items: RiskDistributionItem[];
  activeRiskFilter: string;
  onSelectRisk: (risk: string) => void;
}

const RISK_COLORS: Record<RiskLevel, string> = {
  CRITICAL: "#dc2626",
  HIGH: "#ea580c",
  MEDIUM: "#ca8a04",
  LOW: "#16a34a",
};

export function RiskDistributionChart({
  items,
  activeRiskFilter,
  onSelectRisk,
}: RiskDistributionChartProps) {
  const total = items.reduce((sum, item) => sum + item.count, 0);
  const radius = 52;
  const circumference = 2 * Math.PI * radius;

  let cumulativeOffset = 0;
  const segments = items.map((item) => {
    const fraction = total > 0 ? item.count / total : 0;
    const dashLength = fraction * circumference;
    const segment = {
      ...item,
      dashLength,
      dashOffset: -cumulativeOffset,
      color: RISK_COLORS[item.risk_level],
    };
    cumulativeOffset += dashLength;
    return segment;
  });

  return (
    <section className="panel" aria-labelledby="risk-dist-heading">
      <div className="panel-header">
        <div>
          <h2 id="risk-dist-heading" className="panel-title">
            Risk Distribution
          </h2>
          <p className="panel-subtitle">Click a tier to filter the execution queue</p>
        </div>
        {activeRiskFilter && (
          <button
            type="button"
            className="btn-ghost btn-sm"
            onClick={() => onSelectRisk("")}
          >
            Clear filter
          </button>
        )}
      </div>

      <div className="risk-chart-layout">
        <div className="donut-wrap">
          <svg viewBox="0 0 140 140" className="donut-svg" role="img" aria-label="Risk tier distribution donut chart">
            <circle
              cx="70"
              cy="70"
              r={radius}
              fill="none"
              stroke="var(--border-subtle)"
              strokeWidth="18"
            />
            {segments.map(
              (seg) =>
                seg.dashLength > 0 && (
                  <circle
                    key={seg.risk_level}
                    cx="70"
                    cy="70"
                    r={radius}
                    fill="none"
                    stroke={seg.color}
                    strokeWidth="18"
                    strokeDasharray={`${seg.dashLength} ${circumference}`}
                    strokeDashoffset={seg.dashOffset}
                    transform="rotate(-90 70 70)"
                    className="donut-segment"
                    onClick={() =>
                      onSelectRisk(
                        activeRiskFilter === seg.risk_level ? "" : seg.risk_level
                      )
                    }
                  />
                )
            )}
            <text x="70" y="66" textAnchor="middle" className="donut-center-value">
              {total}
            </text>
            <text x="70" y="83" textAnchor="middle" className="donut-center-label">
              TESTS
            </text>
          </svg>
        </div>

        <ul className="risk-legend">
          {segments.map((seg) => {
            const isSelected = activeRiskFilter === seg.risk_level;
            return (
              <li key={seg.risk_level}>
                <button
                  type="button"
                  className={`risk-legend-btn${isSelected ? " is-selected" : ""}`}
                  onClick={() => onSelectRisk(isSelected ? "" : seg.risk_level)}
                >
                  <span className="risk-legend-top">
                    <span className="risk-dot" style={{ backgroundColor: seg.color }} />
                    <span className="risk-legend-name">{seg.risk_level}</span>
                    <span className="risk-legend-nums">
                      <strong>{seg.count}</strong> ({seg.percentage.toFixed(1)}%)
                    </span>
                  </span>
                  <span className="risk-bar-track">
                    <span
                      className="risk-bar-fill"
                      style={{
                        width: `${seg.percentage}%`,
                        backgroundColor: seg.color,
                      }}
                    />
                  </span>
                </button>
              </li>
            );
          })}
        </ul>
      </div>
    </section>
  );
}
