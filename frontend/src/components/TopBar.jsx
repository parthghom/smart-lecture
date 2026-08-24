export default function TopBar({ title, status, isRecording, onStart, onStop }) {
  return (
    <div className="main-topbar">
      <div className="main-topbar-left">
        <div className="main-topbar-title">{title}</div>
      </div>
      <div className="main-topbar-controls">
        <span className="status-pill">
          <span className={`status-dot ${isRecording ? "live" : ""}`} />
          {status}
        </span>
        <button className="btn btn-primary" onClick={onStart} disabled={isRecording}>
          Start Lecture
        </button>
        <button className="btn btn-danger-outline" onClick={onStop} disabled={!isRecording}>
          Stop Lecture
        </button>
      </div>
    </div>
  );
}