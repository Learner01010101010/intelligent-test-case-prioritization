import { useState } from "react";
import type { SuiteTrendPoint } from "../types";

interface FailureTrendChartProps {
  points: SuiteTrendPoint[];
  groupBy: "build" | "date";
  onChangeGroupBy: (next: "build" | "date") => void;
}

export function FailureTrendChart({
  points,
  groupBy,
  onChangeGroupBy,
}: FailureTrendChartProps) {
  const [hoveredIdx, setHoveredIdx] = useState<number | null>(null);

  const width = 560;
  const height = 210;
  const padLeft = 42;
  const padRight = 18;
  const padTop = 18;
  const padBottom = 38;
  const plotW = width - padLeft - padRight;
  const plotH = height - padTop - padBottom;

  const maxRuns = Math.max(1, ...points.map((p) => p.total_runs));
  const stepX = points.length > 1 ? plotW / (points.length - 1) : plotW / 2;

  const coords = points.map((pt, idx) => {
    const x = points.length > 1 ? padLeft + idx * stepX : padLeft + plotW / 2;
    const failPct = pt.failure_rate * 100;
    const y = padTop + plotH - (failPct / 100) * plotH;
    const barH = (pt.total_runs / maxRuns) * (plotH * 0.45);
    return { x, y, failPct, barH, pt };
  });

  const linePath = coords
    .map((c, idx) => `${idx === 0 ? "M" : "L"} ${c.x.toFixed(1)} ${c.y.toFixed(1)}`)
    .join(" ");

  const areaPath =
    coords.length > 0
      ? `${linePath} L ${coords[coords.length - 1].x.toFixed(1)} ${(padTop + plotH).toFixed(1)} L ${coords[0].x.toFixed(1)} ${(padTop + plotH).toFixed(1)} Z`
      : "";

  const activePoint = hoveredIdx !== null ? coords[hoveredIdx] : coords[coords.length - 1];

  return (
    <section className="panel" aria-labelledby="failure-trend-heading">
      <div className="panel-header">
        <div>
          <h2 id="failure-trend-heading" className="panel-title">
            Failure Rate &amp; Volume Trend
          </h2>
          <p className="panel-subtitle">
            {activePoint
              ? `${activePoint.pt.bucket}: ${(activePoint.pt.failure_rate * 100).toFixed(1)}% fail rate (${activePoint.pt.failed + activePoint.pt.errored}/${activePoint.pt.total_runs} runs)`
              : "No execution history available"}
          </p>
        </div>

        <div className="segmented-control" role="group" aria-label="Trend grouping">
          <button
            type="button"
            className={`seg-btn${groupBy === "build" ? " is-active" : ""}`}
            onClick={() => onChangeGroupBy("build")}
          >
            By Build
          </button>
          <button
            type="button"
            className={`seg-btn${groupBy === "date" ? " is-active" : ""}`}
            onClick={() => onChangeGroupBy("date")}
          >
            By Date
          </button>
        </div>
      </div>

      {points.length === 0 ? (
        <div className="empty-state">No execution trend points recorded yet.</div>
      ) : (
        <div className="trend-svg-wrap">
          <svg
            viewBox={`0 0 ${width} ${height}`}
            className="trend-svg"
            role="img"
            aria-label="Suite failure rate trend line chart"
          >
            {[0, 25, 50, 75, 100].map((tick) => {
              const y = padTop + plotH - (tick / 100) * plotH;
              return (
                <g key={tick}>
                  <line
                    x1={padLeft}
                    y1={y}
                    x2={width - padRight}
                    y2={y}
                    stroke="var(--border-subtle)"
                    strokeDasharray="3 3"
                  />
                  <text
                    x={padLeft - 8}
                    y={y + 4}
                    textAnchor="end"
                    className="chart-axis-text"
                  >
                    {tick}%
                  </text>
                </g>
              );
            })}

            {coords.map((c, idx) => (
              <rect
                key={`bar-${c.pt.bucket}`}
                x={c.x - 8}
                y={padTop + plotH - c.barH}
                width={16}
                height={c.barH}
                rx={3}
                fill={
                  hoveredIdx === idx
                    ? "rgba(59, 130, 246, 0.28)"
                    : "rgba(148, 163, 184, 0.18)"
                }
              />
            ))}

            {areaPath && <path d={areaPath} fill="rgba(220, 38, 38, 0.10)" />}
            {linePath && (
              <path
                d={linePath}
                fill="none"
                stroke="#dc2626"
                strokeWidth="2.5"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
            )}

            {coords.map((c, idx) => {
              const showLabel =
                points.length <= 8 ||
                idx === 0 ||
                idx === points.length - 1 ||
                idx % Math.ceil(points.length / 6) === 0;
              return (
                <g
                  key={c.pt.bucket}
                  className="trend-point-group"
                  onMouseEnter={() => setHoveredIdx(idx)}
                  onMouseLeave={() => setHoveredIdx(null)}
                >
                  <circle
                    cx={c.x}
                    cy={c.y}
                    r={hoveredIdx === idx ? 5.5 : 3.8}
                    fill={hoveredIdx === idx ? "#dc2626" : "#ffffff"}
                    stroke="#dc2626"
                    strokeWidth="2"
                  />
                  <circle cx={c.x} cy={c.y} r={14} fill="transparent" />
                  {showLabel && (
                    <text
                      x={c.x}
                      y={height - 12}
                      textAnchor="middle"
                      className="chart-axis-text"
                    >
                      {groupBy === "date" ? c.pt.bucket.slice(5) : c.pt.bucket}
                    </text>
                  )}
                </g>
              );
            })}
          </svg>
        </div>
      )}
    </section>
  );
}
