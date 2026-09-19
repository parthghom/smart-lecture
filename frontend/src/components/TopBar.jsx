export default function TopBar({
  title,
  status,
  phase,
  canStart,
  canStop,
  onStart,
  onStop,
}) {
  return (
    <div className="main-topbar">
      <div className="main-topbar-left">
        <div className="main-topbar-title">{title}</div>
      </div>
      <div className="main-topbar-controls">
        <span className={`status-pill status-${phase}`} role="status" aria-live="polite">
          <span className={`status-dot status-${phase}`} />
          {status}
        </span>
        <button className="btn btn-primary" onClick={onStart} disabled={!canStart}>
          Start Lecture
        </button>
        <button className="btn btn-danger-outline" onClick={onStop} disabled={!canStop}>
          {phase === "stopping" ? "Stopping…" : "Stop Lecture"}
        </button>
      </div>
    </div>
  );
}
