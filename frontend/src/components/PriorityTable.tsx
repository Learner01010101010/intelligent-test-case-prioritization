import type { ComponentNode, RankedTest, RankingMode, SortField } from "../types";

interface PriorityTableProps {
  tests: RankedTest[];
  components: ComponentNode[];
  loading: boolean;
  mode: RankingMode;
  onChangeMode: (mode: RankingMode) => void;
  riskFilter: string;
  onChangeRiskFilter: (risk: string) => void;
  trendFilter: string;
  onChangeTrendFilter: (trend: string) => void;
  componentFilter: number | undefined;
  onChangeComponentFilter: (compId: number | undefined) => void;
  searchQuery: string;
  onChangeSearchQuery: (q: string) => void;
  sortBy: SortField | "";
  onChangeSortBy: (field: SortField | "") => void;
  descending: boolean;
  onToggleDescending: () => void;
  selectedTestId: number | null;
  onSelectTest: (testId: number) => void;
  onQuickRecord: (testId: number) => void;
}

const RISK_COLOR_VAR: Record<string, string> = {
  CRITICAL: "#dc2626",
  HIGH: "#ea580c",
  MEDIUM: "#ca8a04",
  LOW: "#16a34a",
};

function renderRankDelta(delta: number) {
  if (delta > 0) {
    return (
      <span className="delta-badge delta-badge--up" title={`Moved up ${delta} rank(s)`}>
        ▲ +{delta}
      </span>
    );
  }
  if (delta < 0) {
    return (
      <span className="delta-badge delta-badge--down" title={`Moved down ${Math.abs(delta)} rank(s)`}>
        ▼ {delta}
      </span>
    );
  }
  return <span className="delta-badge delta-badge--flat">—</span>;
}

export function PriorityTable({
  tests,
  components,
  loading,
  mode,
  onChangeMode,
  riskFilter,
  onChangeRiskFilter,
  trendFilter,
  onChangeTrendFilter,
  componentFilter,
  onChangeComponentFilter,
  searchQuery,
  onChangeSearchQuery,
  sortBy,
  onChangeSortBy,
  descending,
  onToggleDescending,
  selectedTestId,
  onSelectTest,
  onQuickRecord,
}: PriorityTableProps) {
  const hasFilters =
    Boolean(riskFilter) ||
    Boolean(trendFilter) ||
    componentFilter !== undefined ||
    Boolean(searchQuery) ||
    Boolean(sortBy);

  const resetFilters = () => {
    onChangeRiskFilter("");
    onChangeTrendFilter("");
    onChangeComponentFilter(undefined);
    onChangeSearchQuery("");
    onChangeSortBy("");
  };

  return (
    <section className="panel" aria-labelledby="priority-table-heading">
      <div className="panel-header panel-header--wrap">
        <div>
          <h2 id="priority-table-heading" className="panel-title">
            Prioritized Execution Queue
          </h2>
          <p className="panel-subtitle">
            {mode === "priority"
              ? "Pure Priority Rank via IndexedMaxHeap — highest risk score executes first"
              : "Dependency-Safe Execution Order via Kahn's Topological Sort + Max-Heap"}
          </p>
        </div>

        <div className="segmented-control" role="group" aria-label="Ranking mode">
          <button
            type="button"
            className={`seg-btn${mode === "priority" ? " is-active" : ""}`}
            onClick={() => {
              onChangeSortBy("");
              onChangeMode("priority");
            }}
          >
            Pure Priority Rank
          </button>
          <button
            type="button"
            className={`seg-btn${mode === "schedule" ? " is-active" : ""}`}
            onClick={() => {
              onChangeSortBy("");
              onChangeMode("schedule");
            }}
          >
            Dependency-Safe Schedule
          </button>
        </div>
      </div>

      <div className="table-toolbar">
        <input
          type="search"
          className="control-input control-input--search"
          placeholder="Search code, title, or component..."
          aria-label="Search test cases"
          value={searchQuery}
          onChange={(e) => onChangeSearchQuery(e.target.value)}
        />

        <select
          className="control-select"
          aria-label="Filter by risk level"
          value={riskFilter}
          onChange={(e) => onChangeRiskFilter(e.target.value)}
        >
          <option value="">All Risk Tiers</option>
          <option value="CRITICAL">CRITICAL</option>
          <option value="HIGH">HIGH</option>
          <option value="MEDIUM">MEDIUM</option>
          <option value="LOW">LOW</option>
        </select>

        <select
          className="control-select"
          aria-label="Filter by trend"
          value={trendFilter}
          onChange={(e) => onChangeTrendFilter(e.target.value)}
        >
          <option value="">All Trends</option>
          <option value="DEGRADING">DEGRADING</option>
          <option value="FLAKY">FLAKY</option>
          <option value="IMPROVING">IMPROVING</option>
          <option value="STABLE">STABLE</option>
        </select>

        <select
          className="control-select"
          aria-label="Filter by component"
          value={componentFilter ?? ""}
          onChange={(e) =>
            onChangeComponentFilter(e.target.value ? Number(e.target.value) : undefined)
          }
        >
          <option value="">All Components</option>
          {components.map((comp) => (
            <option key={comp.id} value={comp.id}>
              {comp.name}
            </option>
          ))}
        </select>

        <div className="sort-group">
          <select
            className="control-select"
            aria-label="Sort by field"
            value={sortBy}
            onChange={(e) => onChangeSortBy(e.target.value as SortField | "")}
          >
            <option value="">
              Sort: {mode === "schedule" ? "Schedule Order" : "Heap Rank"}
            </option>
            <option value="priority_score">Priority Score</option>
            <option value="risk_level">Risk Tier</option>
            <option value="efficiency">Efficiency (Score/s)</option>
            <option value="duration">Duration</option>
            <option value="code">Test Code</option>
          </select>

          {sortBy && (
            <button
              type="button"
              className="btn-ghost btn-sm"
              onClick={onToggleDescending}
              title={descending ? "Descending order" : "Ascending order"}
            >
              {descending ? "↓ Desc" : "↑ Asc"}
            </button>
          )}
        </div>

        {hasFilters && (
          <button type="button" className="btn-ghost btn-sm" onClick={resetFilters}>
            Reset
          </button>
        )}
      </div>

      <div
        tabIndex={0}
        role="region"
        aria-labelledby="priority-table-heading"
        className="table-wrapper"
      >
        <table className="priority-table">
          <thead>
            <tr>
              <th>{mode === "schedule" ? "Exec #" : "Rank"}</th>
              <th>Delta</th>
              <th>Test Case</th>
              <th>Component</th>
              <th>Priority Score</th>
              <th>Risk</th>
              <th>Trend</th>
              <th>Est. Time</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>
            {loading && tests.length === 0 ? (
              <tr>
                <td colSpan={9} className="table-empty-cell">
                  Loading prioritized test cases...
                </td>
              </tr>
            ) : tests.length === 0 ? (
              <tr>
                <td colSpan={9} className="table-empty-cell">
                  No test cases match the selected filters.
                </td>
              </tr>
            ) : (
              tests.map((test) => {
                const pos = mode === "schedule" ? test.schedule_position : test.rank_position;
                const isSelected = selectedTestId === test.test_id;
                const barColor = RISK_COLOR_VAR[test.risk_level] ?? "#64748b";

                return (
                  <tr
                    key={test.test_id}
                    className={`priority-row${isSelected ? " is-selected" : ""}`}
                    onClick={() => onSelectTest(test.test_id)}
                  >
                    <th>
                      <span className="rank-num">#{pos}</span>
                    </th>
                    <td>{renderRankDelta(test.rank_delta)}</td>
                    <td>
                      <div className="test-cell">
                        <div className="test-cell-top">
                          <span className="test-code">{test.code}</span>
                          {test.prerequisite_ids.length > 0 && (
                            <span className="dep-chip" title="Requires prerequisite tests">
                              Needs {test.prerequisite_ids.length}
                            </span>
                          )}
                          {test.dependent_ids.length > 0 && (
                            <span className="dep-chip dep-chip--blocks" title="Blocks downstream tests">
                              Blocks {test.dependent_ids.length}
                            </span>
                          )}
                        </div>
                        <span className="test-title">{test.title}</span>
                      </div>
                    </td>
                    <td>
                      <span className="component-pill">{test.component_name}</span>
                    </td>
                    <td>
                      <div className="score-cell">
                        <div className="score-row">
                          <strong>{test.priority_score.toFixed(1)}</strong>
                          <span className="score-max">/100</span>
                        </div>
                        <div className="score-track" aria-hidden="true">
                          <div
                            className="score-fill"
                            style={{
                              width: `${Math.min(100, Math.max(0, test.priority_score))}%`,
                              backgroundColor: barColor,
                            }}
                          />
                        </div>
                      </div>
                    </td>
                    <td>
                      <span className={`risk-badge risk-badge--${test.risk_level.toLowerCase()}`}>
                        {test.risk_level}
                      </span>
                    </td>
                    <td>
                      <span className={`trend-pill trend-pill--${test.trend_label.toLowerCase()}`}>
                        {test.trend_label}
                      </span>
                    </td>
                    <td className="num-cell">{test.estimated_duration_sec.toFixed(0)}s</td>
                    <td>
                      <div className="row-actions">
                        <button
                          type="button"
                          className="btn-outline btn-sm"
                          onClick={(e) => {
                            e.stopPropagation();
                            onSelectTest(test.test_id);
                          }}
                        >
                          Explain
                        </button>
                        <button
                          type="button"
                          className="btn-ghost btn-sm"
                          onClick={(e) => {
                            e.stopPropagation();
                            onQuickRecord(test.test_id);
                          }}
                        >
                          Log Run
                        </button>
                      </div>
                    </td>
                  </tr>
                );
              })
            )}
          </tbody>
        </table>
      </div>
    </section>
  );
}
