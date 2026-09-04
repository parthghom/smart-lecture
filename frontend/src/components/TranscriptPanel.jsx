import { useRef } from "react";
import { Mic, UploadCloud, History } from "lucide-react";
import { api } from "../api";

export default function TranscriptPanel({
  transcript,
  onStart,
  isRecording,
  hasActiveLecture,
  activeLectureId,
  onOpenUploads,
  onMaterialUploaded,
  userName,
}) {
  const fileInputRef = useRef(null);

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
      alert("Upload failed — check backend logs.");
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

  const showHero = transcript.length === 0 && !isRecording;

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
              Start a lecture to capture, transcribe, and correct it against your course
              materials — live, as it happens.
            </p>
            <div className="hero-cards">
              <button className="hero-card" onClick={onStart}>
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
              <button className="hero-card" aria-disabled="true">
                <span className="hero-card-icon">
                  <History size={15} />
                </span>
                View Past Notes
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
        Teacher speech is marked with a gradient bar on the left as it's identified.
      </p>

      {transcript.map((entry, i) => (
        <div
          key={i}
          className={`transcript-block ${entry.isTeacher === false ? "" : "is-teacher"}`}
        >
          <div>
            <span className="transcript-speaker-tag">
              {entry.isTeacher === false ? "Other speaker" : "Teacher"}
            </span>
            <span className="transcript-block-text">{entry.text}</span>
          </div>
        </div>
      ))}
    </div>
  );
}