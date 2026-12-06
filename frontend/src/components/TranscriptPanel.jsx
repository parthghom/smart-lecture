import { useEffect, useRef } from "react";
import { Mic, UploadCloud, History } from "lucide-react";
import { api } from "../api";

export default function TranscriptPanel({
  transcript,
  isTranscriptLoading = false,
  onStart,
  canStart,
  isCaptureActive,
  hasActiveLecture,
  activeLectureId,
  onOpenNotes,
  onOpenUploads,
  onMaterialUploaded,
  userName,
  audioSource,
  highlightedEvidenceId,
}) {
  const fileInputRef = useRef(null);
  const transcriptBlockRefs = useRef({});

  useEffect(() => {
    if (!highlightedEvidenceId) return;
    const node = transcriptBlockRefs.current[highlightedEvidenceId];
    if (node) node.scrollIntoView({ behavior: "smooth", block: "center" });
  }, [highlightedEvidenceId]);

  const handleUploadClick = () => {
    fileInputRef.current?.click();
  };

  const handleFilePicked = async (e) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file || !activeLectureId) return;
    try {
      await api.uploadLectureMaterial(activeLectureId, file);
      onMaterialUploaded?.();
      onOpenUploads(true);
    } catch (err) {
      console.error("Lecture material upload failed:", err);
      alert("Upload failed — check the backend connection and try again.");
    }
  };

  if (!hasActiveLecture) {
    return (
      <div className="transcript-scroll">
        <div className="hero">
          <div className="welcome-block">
            <div className="hero-icon">
              <Mic size={22} strokeWidth={2} />
            </div>
            <h1 className="welcome-title">
              Welcome back, <span className="accent-word">{userName}</span>.
            </h1>
            <p className="hero-subtitle">
              Pick a lecture from the sidebar, or open a subject and create a new one to get
              started.
            </p>
          </div>
        </div>
      </div>
    );
  }

  if (isTranscriptLoading) {
    return (
      <div className="transcript-scroll">
        <div className="transcript-loading" role="status" aria-live="polite">
          Loading this lecture’s transcript…
        </div>
      </div>
    );
  }

  const showHero = transcript.length === 0 && !isCaptureActive;

  if (showHero) {
    return (
      <div className="transcript-scroll">
        <div className="hero">
          <div className="hero-glass-card">
            <div className="hero-icon">
              <Mic size={24} strokeWidth={2} />
            </div>
            <h1 className="hero-title">
              Ready when <span className="accent-word">you</span> are.
            </h1>
            <p className="hero-subtitle">
              Choose Browser tab for online lecture audio, Microphone for someone speaking nearby,
              or Tab + microphone to capture both. Your selection is shown above.
            </p>
            <div className="hero-cards">
              <button className="hero-card" onClick={onStart} disabled={!canStart}>
                <span className="hero-card-icon">
                  <Mic size={15} />
                </span>
                Start Lecture
              </button>
              <button className="hero-card" onClick={handleUploadClick}>
                <span className="hero-card-icon">
                  <UploadCloud size={15} />
                </span>
                Upload Materials
              </button>
              <input ref={fileInputRef} type="file" hidden onChange={handleFilePicked} />
              <button className="hero-card" onClick={onOpenNotes}>
                <span className="hero-card-icon">
                  <History size={15} />
                </span>
                View Smart Notes
              </button>
            </div>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="transcript-scroll">
      <p className="transcript-intro">
        Audio source: {audioSource === "microphone"
          ? "microphone"
          : audioSource === "both"
            ? "browser tab and microphone"
            : "browser tab"}. Unclear speaker roles are left unlabeled.
      </p>

      {transcript.map((entry, i) => {
        const evidenceId = `T${entry.turnNumber || i + 1}`;
        return (
          <div
            key={evidenceId}
            ref={(node) => {
              transcriptBlockRefs.current[evidenceId] = node;
            }}
            className={`transcript-block lecture-audio ${
              highlightedEvidenceId === evidenceId ? "is-evidence-highlighted" : ""
            }`}
          >
            <div>
              <span className="transcript-speaker-tag">
                Lecture audio · {evidenceId}
                {entry.speakerRole ? ` · ${entry.speakerRole}` : ""}
              </span>
              <span className="transcript-block-text">{entry.text}</span>
            </div>
          </div>
        );
      })}
    </div>
  );
}
