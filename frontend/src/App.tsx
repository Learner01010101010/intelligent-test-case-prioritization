import { useCallback, useEffect, useState } from "react";
import {
  fetchComponentsGraph,
  fetchDashboard,
  fetchRankedTests,
  fetchTestDetail,
} from "./api/client";
import { FailureTrendChart } from "./components/FailureTrendChart";
import { ImpactSimulatorPanel } from "./components/ImpactSimulatorPanel";
import { KpiCards } from "./components/KpiCards";
import { PriorityTable } from "./components/PriorityTable";
import { RecordResultModal } from "./components/RecordResultModal";
import { RiskDistributionChart } from "./components/RiskDistributionChart";
import { ScoreExplanationDrawer } from "./components/ScoreExplanationDrawer";
import { TimeBoxPlannerPanel } from "./components/TimeBoxPlannerPanel";
import type {
  ComponentGraph,
  DashboardData,
  ExecutionRecordResult,
  RankedTest,
  RankingMode,
  SortField,
  TestDetail,
} from "./types";

export default function App() {
  const [dashboard, setDashboard] = useState<DashboardData | null>(null);
  const [componentGraph, setComponentGraph] = useState<ComponentGraph | null>(null);
  const [tests, setTests] = useState<RankedTest[]>([]);
  const [groupBy, setGroupBy] = useState<"build" | "date">("build");

  const [mode, setMode] = useState<RankingMode>("priority");
  const [riskFilter, setRiskFilter] = useState<string>("");
  const [trendFilter, setTrendFilter] = useState<string>("");
  const [componentFilter, setComponentFilter] = useState<number | undefined>(undefined);
  const [searchQuery, setSearchQuery] = useState<string>("");
  const [sortBy, setSortBy] = useState<SortField | "">("");
  const [descending, setDescending] = useState<boolean>(true);

  const [loadingOverview, setLoadingOverview] = useState<boolean>(true);
  const [loadingTests, setLoadingTests] = useState<boolean>(true);
  const [errorBanner, setErrorBanner] = useState<string | null>(null);
  const [toastMessage, setToastMessage] = useState<string | null>(null);

  const [selectedTestId, setSelectedTestId] = useState<number | null>(null);
  const [detailLoading, setDetailLoading] = useState<boolean>(false);
  const [detailError, setDetailError] = useState<string | null>(null);
  const [testDetail, setTestDetail] = useState<TestDetail | null>(null);

  const [recordModalOpen, setRecordModalOpen] = useState<boolean>(false);
  const [recordInitialTestId, setRecordInitialTestId] = useState<number | null>(null);

  const loadOverview = useCallback(async () => {
    setLoadingOverview(true);
    try {
      const [dashData, compGraph] = await Promise.all([
        fetchDashboard(groupBy),
        fetchComponentsGraph(),
      ]);
      setDashboard(dashData);
      setComponentGraph(compGraph);
      setErrorBanner(null);
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : "Failed to load dashboard data");
    } finally {
      setLoadingOverview(false);
    }
  }, [groupBy]);

  const loadTests = useCallback(async () => {
    setLoadingTests(true);
    try {
      const items = await fetchRankedTests({
        mode,
        risk_level: riskFilter || undefined,
        trend: trendFilter || undefined,
        component_id: componentFilter,
        search: searchQuery.trim() || undefined,
        sort_by: sortBy || undefined,
        descending,
      });
      setTests(items);
      setErrorBanner(null);
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : "Failed to load ranked tests");
    } finally {
      setLoadingTests(false);
    }
  }, [mode, riskFilter, trendFilter, componentFilter, searchQuery, sortBy, descending]);

  const refreshAll = useCallback(async () => {
    await Promise.all([loadOverview(), loadTests()]);
  }, [loadOverview, loadTests]);

  useEffect(() => {
    void loadOverview();
  }, [loadOverview]);

  useEffect(() => {
    void loadTests();
  }, [loadTests]);

  const handleSelectTest = useCallback(async (testId: number) => {
    setSelectedTestId(testId);
    setDetailLoading(true);
    setDetailError(null);
    try {
      const detail = await fetchTestDetail(testId);
      setTestDetail(detail);
    } catch (err) {
      setDetailError(err instanceof Error ? err.message : "Failed to load score details");
      setTestDetail(null);
    } finally {
      setDetailLoading(false);
    }
  }, []);

  const handleCloseDrawer = useCallback(() => {
    setSelectedTestId(null);
  }, []);

  const handleOpenRecordModal = useCallback((testId: number | null) => {
    setRecordInitialTestId(testId);
    setRecordModalOpen(true);
  }, []);

  const handleRecordedExecution = useCallback(
    async (result: ExecutionRecordResult) => {
      const updated = result.updated_ranks[0];
      const rec = result.recorded[0];
      if (updated && rec) {
        const deltaLabel =
          updated.rank_delta > 0
            ? ` (▲ +${updated.rank_delta})`
            : updated.rank_delta < 0
              ? ` (▼ ${updated.rank_delta})`
              : "";
        setToastMessage(
          `Logged ${rec.status} for ${updated.code}: score ${updated.priority_score.toFixed(1)} (${updated.risk_level}), rank #${updated.rank_position}${deltaLabel}.`
        );
      }
      await refreshAll();
      if (selectedTestId !== null) {
        void handleSelectTest(selectedTestId);
      }
    },
    [refreshAll, selectedTestId, handleSelectTest]
  );

  return (
    <div className="app-shell">
      <header className="top-bar">
        <div>
          <p className="eyebrow">DSA-Driven QA Intelligence</p>
          <h1 className="app-title">Test Case Prioritization &amp; Risk Analysis Engine</h1>
        </div>
        <div className="top-bar-actions">
          <button
            type="button"
            className="btn-primary"
            onClick={() => handleOpenRecordModal(null)}
            disabled={tests.length === 0}
          >
            + Record Execution
          </button>
          <button
            type="button"
            className="btn-outline"
            onClick={() => void refreshAll()}
            disabled={loadingOverview || loadingTests}
          >
            {loadingOverview || loadingTests ? "Refreshing..." : "Refresh Data"}
          </button>
        </div>
      </header>

      {errorBanner && (
        <div className="alert-banner" role="alert">
          <span>Unable to reach backend API: {errorBanner}</span>
        </div>
      )}

      {toastMessage && (
        <div className="toast-banner" role="status">
          <span>{toastMessage}</span>
          <button
            type="button"
            className="btn-ghost btn-sm"
            onClick={() => setToastMessage(null)}
          >
            Dismiss
          </button>
        </div>
      )}

      <main className="dashboard-main">
        {dashboard ? (
          <>
            <KpiCards kpis={dashboard.kpis} />

            <div className="charts-grid">
              <RiskDistributionChart
                items={dashboard.risk_distribution}
                activeRiskFilter={riskFilter}
                onSelectRisk={setRiskFilter}
              />
              <FailureTrendChart
                points={dashboard.failure_trends}
                groupBy={groupBy}
                onChangeGroupBy={setGroupBy}
              />
            </div>
          </>
        ) : (
          <div className="panel loading-placeholder">
            {loadingOverview ? "Loading suite analytics..." : "Dashboard unavailable."}
          </div>
        )}

        <PriorityTable
          tests={tests}
          components={componentGraph?.components ?? []}
          loading={loadingTests}
          mode={mode}
          onChangeMode={setMode}
          riskFilter={riskFilter}
          onChangeRiskFilter={setRiskFilter}
          trendFilter={trendFilter}
          onChangeTrendFilter={setTrendFilter}
          componentFilter={componentFilter}
          onChangeComponentFilter={setComponentFilter}
          searchQuery={searchQuery}
          onChangeSearchQuery={setSearchQuery}
          sortBy={sortBy}
          onChangeSortBy={setSortBy}
          descending={descending}
          onToggleDescending={() => setDescending((prev) => !prev)}
          selectedTestId={selectedTestId}
          onSelectTest={handleSelectTest}
          onQuickRecord={handleOpenRecordModal}
        />

        <div className="workflow-grid">
          <ImpactSimulatorPanel
            graph={componentGraph}
            onCommitted={refreshAll}
            onSelectTest={handleSelectTest}
          />
          <TimeBoxPlannerPanel onSelectTest={handleSelectTest} />
        </div>
      </main>

      <ScoreExplanationDrawer
        open={selectedTestId !== null}
        loading={detailLoading}
        error={detailError}
        detail={testDetail}
        onClose={handleCloseDrawer}
        onSelectTest={handleSelectTest}
      />

      <RecordResultModal
        open={recordModalOpen}
        tests={tests}
        initialTestId={recordInitialTestId}
        onClose={() => setRecordModalOpen(false)}
        onRecorded={handleRecordedExecution}
      />
    </div>
  );
}
