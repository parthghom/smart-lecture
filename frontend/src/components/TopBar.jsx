export default function TopBar({
  title,
  status,
  phase,
  audioSource,
  onAudioSourceChange,
  transcriptionLanguage,
  onTranscriptionLanguageChange,
  isCaptureActive,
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
        <label className="audio-source-control">
          <span>Audio source</span>
          <select
            aria-label="Lecture audio source"
            className="audio-source-select"
            value={audioSource}
            onChange={(event) => onAudioSourceChange(event.target.value)}
            disabled={isCaptureActive}
          >
            <option value="tab">Browser tab</option>
            <option value="microphone">Microphone</option>
            <option value="both">Tab + microphone</option>
          </select>
        </label>
        <label className="audio-source-control">
          <span>Language</span>
          <select
            aria-label="Transcription language"
            className="audio-source-select"
            value={transcriptionLanguage}
            onChange={(event) => onTranscriptionLanguageChange(event.target.value)}
            disabled={isCaptureActive}
          >
            <option value="en">English</option>
            <option value="auto">Auto detect</option>
          </select>
        </label>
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
