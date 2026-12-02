import { useEffect, useRef, useState } from "react";
import { recordTestExecution } from "../api/client";
import type { ExecutionRecordResult, ExecutionStatus, RankedTest } from "../types";

interface RecordResultModalProps {
  open: boolean;
  tests: RankedTest[];
  initialTestId: number | null;
  onClose: () => void;
  onRecorded: (result: ExecutionRecordResult) => Promise<void>;
}

const STATUSES: ExecutionStatus[] = ["PASS", "FAIL", "ERROR", "SKIP"];

export function RecordResultModal({
  open,
  tests,
  initialTestId,
  onClose,
  onRecorded,
}: RecordResultModalProps) {
  const dialogRef = useRef<HTMLDialogElement | null>(null);
  const [testCaseId, setTestCaseId] = useState<number>(0);
  const [status, setStatus] = useState<ExecutionStatus>("FAIL");
  const [durationSec, setDurationSec] = useState<string>("15");
  const [buildVersion, setBuildVersion] = useState<string>("v2.4.12");
  const [notes, setNotes] = useState<string>("");
  const [submitting, setSubmitting] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;

    if (open && !dialog.open) {
      dialog.showModal();
    } else if (!open && dialog.open) {
      dialog.close();
    }
  }, [open]);

  useEffect(() => {
    if (!open) return;
    setError(null);
    const chosen =
      (initialTestId !== null && tests.find((t) => t.test_id === initialTestId)) ||
      tests[0];
    if (chosen) {
      setTestCaseId(chosen.test_id);
      setDurationSec(String(Math.round(chosen.estimated_duration_sec)));
    }
    setNotes("");
  }, [open, initialTestId, tests]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!testCaseId) return;
    setSubmitting(true);
    setError(null);
    try {
      const parsedDuration = Math.max(0, Number(durationSec) || 0);
      const res = await recordTestExecution({
        test_case_id: testCaseId,
        status,
        duration_sec: status === "SKIP" ? 0 : parsedDuration,
        build_version: buildVersion.trim() || "local",
        notes: notes.trim(),
      });
      await onRecorded(res);
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to record execution");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <dialog
      ref={dialogRef}
      className="modal-dialog"
      aria-label="Record test execution result"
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
      <form className="modal-card" onSubmit={(e) => void handleSubmit(e)}>
        <header className="modal-header">
          <div>
            <h2 className="panel-title">Record Test Execution Result</h2>
            <p className="panel-subtitle">
              Updates history and recalculates IndexedMaxHeap priorities immediately
            </p>
          </div>
          <button
            type="button"
            className="btn-ghost drawer-close-btn"
            aria-label="Close record result modal"
            onClick={onClose}
          >
            ✕
          </button>
        </header>

        <div className="modal-body">
          {error && (
            <div className="inline-alert inline-alert--error" role="alert">
              {error}
            </div>
          )}

          <div className="sim-form-row">
            <label className="field-label" htmlFor="exec-test-select">
              Test Case
            </label>
            <select
              id="exec-test-select"
              className="control-select"
              value={testCaseId}
              onChange={(e) => {
                const nextId = Number(e.target.value);
                setTestCaseId(nextId);
                const found = tests.find((t) => t.test_id === nextId);
                if (found) {
                  setDurationSec(String(Math.round(found.estimated_duration_sec)));
                }
              }}
            >
              {tests.map((t) => (
                <option key={t.test_id} value={t.test_id}>
                  {t.code} — {t.title} (#{t.rank_position}, {t.risk_level})
                </option>
              ))}
            </select>
          </div>

          <div className="sim-form-row">
            <span className="field-label">Execution Outcome</span>
            <div className="segmented-control" role="group" aria-label="Execution outcome">
              {STATUSES.map((st) => (
                <button
                  key={st}
                  type="button"
                  className={`seg-btn${status === st ? " is-active" : ""}`}
                  onClick={() => setStatus(st)}
                >
                  {st}
                </button>
              ))}
            </div>
          </div>

          <div className="modal-two-col">
            <div className="sim-form-row">
              <label className="field-label" htmlFor="exec-build-input">
                Build Version
              </label>
              <input
                id="exec-build-input"
                type="text"
                className="control-input"
                required
                maxLength={64}
                value={buildVersion}
                onChange={(e) => setBuildVersion(e.target.value)}
              />
            </div>

            <div className="sim-form-row">
              <label className="field-label" htmlFor="exec-duration-input">
                Duration (seconds)
              </label>
              <input
                id="exec-duration-input"
                type="number"
                min="0"
                step="0.5"
                className="control-input"
                disabled={status === "SKIP"}
                value={status === "SKIP" ? "0" : durationSec}
                onChange={(e) => setDurationSec(e.target.value)}
              />
            </div>
          </div>

          <div className="sim-form-row">
            <label className="field-label" htmlFor="exec-notes-input">
              Notes (optional)
            </label>
            <input
              id="exec-notes-input"
              type="text"
              className="control-input"
              placeholder="e.g., Regression after auth token payload update"
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
            />
          </div>
        </div>

        <footer className="modal-footer">
          <button type="button" className="btn-outline" onClick={onClose}>
            Cancel
          </button>
          <button
            type="submit"
            className="btn-primary"
            disabled={submitting || !testCaseId}
          >
            {submitting ? "Recording..." : "Save Result & Re-Rank"}
          </button>
        </footer>
      </form>
    </dialog>
  );
}
