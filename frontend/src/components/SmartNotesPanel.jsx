import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { AlertCircle, BookOpen, RefreshCw, Sparkles } from "lucide-react";
import { api } from "../api";

function evidenceCount(transcript) {
  return transcript.filter(
    (entry) => typeof entry?.text === "string" && entry.text.trim(),
  ).length;
}

function EvidenceRefs({ ids, onShowEvidence }) {
  if (!Array.isArray(ids) || ids.length === 0) return null;

  return (
    <span className="notes-evidence-list" aria-label="Transcript evidence">
      {ids.map((evidenceId) => (
        <button
          key={evidenceId}
          type="button"
          className="notes-evidence-chip"
          onClick={() => onShowEvidence(evidenceId)}
          title={`Show transcript evidence ${evidenceId}`}
        >
          {evidenceId}
        </button>
      ))}
    </span>
  );
}

function formatCreatedAt(value) {
  if (!value) return "Saved version";
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return "Saved version";
  return parsed.toLocaleString();
}

export default function SmartNotesPanel({
  activeLectureId,
  transcript,
  isCaptureActive,
  onShowEvidence,
}) {
  const [notes, setNotes] = useState([]);
  const [selectedNoteId, setSelectedNoteId] = useState(null);
  const [loading, setLoading] = useState(false);
  const [generating, setGenerating] = useState(false);
  const [error, setError] = useState("");
  const loadRequestRef = useRef(0);
  const generationRequestRef = useRef(0);

  const loadNotes = useCallback(async (lectureId) => {
    const requestId = loadRequestRef.current + 1;
    loadRequestRef.current = requestId;
    setLoading(true);
    setError("");

    try {
      const data = await api.getLectureNotes(lectureId);
      if (requestId !== loadRequestRef.current) return;
      const versions = Array.isArray(data) ? data : [];
      setNotes(versions);
      setSelectedNoteId(versions[0]?.id ?? null);
    } catch (err) {
      if (requestId !== loadRequestRef.current) return;
      setNotes([]);
      setSelectedNoteId(null);
      setError(err.message || "Could not load Smart Notes.");
    } finally {
      if (requestId === loadRequestRef.current) setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadRequestRef.current += 1;
    generationRequestRef.current += 1;
    setNotes([]);
    setSelectedNoteId(null);
    setError("");
    setLoading(false);
    setGenerating(false);

    if (activeLectureId) void loadNotes(activeLectureId);

    return () => {
      loadRequestRef.current += 1;
      generationRequestRef.current += 1;
    };
  }, [activeLectureId, loadNotes]);

  const selectedNote = useMemo(
    () => notes.find((note) => String(note.id) === String(selectedNoteId)) || notes[0],
    [notes, selectedNoteId],
  );

  const transcriptEntryCount = evidenceCount(transcript);
  const isStale =
    selectedNote && selectedNote.source_entry_count !== transcriptEntryCount;

  const handleGenerate = async () => {
    if (!activeLectureId || transcriptEntryCount === 0 || isCaptureActive || generating) return;

    const lectureId = activeLectureId;
    const requestId = generationRequestRef.current + 1;
    generationRequestRef.current = requestId;
    setGenerating(true);
    setError("");

    try {
      const generated = await api.generateLectureNotes(lectureId);
      if (requestId !== generationRequestRef.current) return;
      setNotes((previous) => [
        generated,
        ...previous.filter((note) => note.id !== generated.id),
      ]);
      setSelectedNoteId(generated.id);
    } catch (err) {
      if (requestId !== generationRequestRef.current) return;
      setError(err.message || "Smart Notes generation failed.");
    } finally {
      if (requestId === generationRequestRef.current) setGenerating(false);
    }
  };

  if (!activeLectureId) {
    return (
      <div className="smart-notes-scroll">
        <div className="notes-empty-state">
          <BookOpen size={24} />
          <h2>Select a lecture first</h2>
          <p>Smart Notes are saved separately for each lecture.</p>
        </div>
      </div>
    );
  }

  const content = selectedNote?.content || null;

  return (
    <div className="smart-notes-scroll">
      <div className="notes-toolbar">
        <div>
          <div className="notes-title-row">
            <Sparkles size={18} />
            <h2>Smart Notes</h2>
            <span className="notes-grounding-badge">Transcript grounded</span>
          </div>
          <p className="notes-toolbar-subtext">
            Uses only saved transcript evidence. Course materials are not included in this first
            version.
          </p>
        </div>

        <button
          className="btn btn-primary notes-generate-btn"
          type="button"
          onClick={handleGenerate}
          disabled={
            generating || loading || isCaptureActive || transcriptEntryCount === 0
          }
        >
          <RefreshCw size={14} className={generating ? "spin" : ""} />
          {generating
            ? "Generating…"
            : notes.length > 0
              ? "Generate new version"
              : "Generate Smart Notes"}
        </button>
      </div>

      <div className="notes-privacy-notice">
        Generation sends this lecture’s transcript to the Groq API configured by your backend. The
        API key remains on the backend and is never sent to the browser.
      </div>

      {isCaptureActive && (
        <div className="notes-inline-message">
          Stop the active lecture before generating notes so the transcript snapshot is complete.
        </div>
      )}

      {transcriptEntryCount === 0 && !loading && (
        <div className="notes-empty-state compact">
          <BookOpen size={22} />
          <h2>No transcript evidence yet</h2>
          <p>Record the lecture first, then generate evidence-linked notes.</p>
        </div>
      )}

      {loading && <div className="notes-loading">Loading saved note versions…</div>}

      {generating && (
        <div className="notes-generating-card" role="status" aria-live="polite">
          <RefreshCw size={18} className="spin" />
          <div>
            <strong>Building grounded notes…</strong>
            <span>Long transcripts may take a minute. Keep this page open.</span>
          </div>
        </div>
      )}

      {error && (
        <div className="notes-error" role="alert">
          <AlertCircle size={17} />
          <span>{error}</span>
        </div>
      )}

      {!loading && !content && transcriptEntryCount > 0 && !generating && !error && (
        <div className="notes-empty-state compact">
          <Sparkles size={22} />
          <h2>Turn this transcript into study notes</h2>
          <p>
            Claims will link back to transcript blocks such as T1 and T2, so you can verify the
            source.
          </p>
        </div>
      )}

      {content && (
        <article className="notes-document">
          <div className="notes-version-bar">
            <div>
              <span className="notes-version-label">
                {formatCreatedAt(selectedNote.created_at)}
              </span>
              <span className="notes-model-label">
                {selectedNote.provider} · {selectedNote.model}
              </span>
            </div>

            {notes.length > 1 && (
              <label className="notes-version-select-label">
                Version
                <select
                  value={selectedNote.id}
                  onChange={(event) => setSelectedNoteId(event.target.value)}
                >
                  {notes.map((note, index) => (
                    <option key={note.id} value={note.id}>
                      {notes.length - index} · {formatCreatedAt(note.created_at)}
                    </option>
                  ))}
                </select>
              </label>
            )}
          </div>

          <div className="notes-source-strip">
            <span>{selectedNote.source_entry_count} transcript blocks</span>
            <span>Language: {content.language || "same as transcript"}</span>
            {isStale && (
              <span className="notes-stale-label">
                Transcript changed — generate a new version when ready
              </span>
            )}
          </div>

          <section className="notes-summary">
            <h3>Lecture overview</h3>
            <p>{content.summary?.text}</p>
            <EvidenceRefs
              ids={content.summary?.evidence_ids}
              onShowEvidence={onShowEvidence}
            />
          </section>

          {content.sections?.map((section, sectionIndex) => (
            <section className="notes-section" key={`${section.heading}-${sectionIndex}`}>
              <h3>{section.heading}</h3>
              <ul>
                {section.points?.map((point, pointIndex) => (
                  <li key={`${sectionIndex}-${pointIndex}`}>
                    <span>{point.text}</span>
                    <EvidenceRefs
                      ids={point.evidence_ids}
                      onShowEvidence={onShowEvidence}
                    />
                  </li>
                ))}
              </ul>
            </section>
          ))}

          {content.key_terms?.length > 0 && (
            <section className="notes-section">
              <h3>Key terms</h3>
              <div className="notes-term-grid">
                {content.key_terms.map((item, index) => (
                  <div className="notes-term-card" key={`${item.term}-${index}`}>
                    <strong>{item.term}</strong>
                    <p>{item.explanation}</p>
                    <EvidenceRefs
                      ids={item.evidence_ids}
                      onShowEvidence={onShowEvidence}
                    />
                  </div>
                ))}
              </div>
            </section>
          )}

          {content.formulas?.length > 0 && (
            <section className="notes-section">
              <h3>Explicit formulas</h3>
              {content.formulas.map((item, index) => (
                <div className="notes-formula" key={`${item.expression}-${index}`}>
                  <code>{item.expression}</code>
                  <p>{item.explanation}</p>
                  <EvidenceRefs
                    ids={item.evidence_ids}
                    onShowEvidence={onShowEvidence}
                  />
                </div>
              ))}
            </section>
          )}

          {content.unclear_points?.length > 0 && (
            <section className="notes-section notes-unclear-section">
              <h3>Unclear or incomplete points</h3>
              <ul>
                {content.unclear_points.map((item, index) => (
                  <li key={index}>
                    <span>{item.text}</span>
                    <EvidenceRefs
                      ids={item.evidence_ids}
                      onShowEvidence={onShowEvidence}
                    />
                  </li>
                ))}
              </ul>
            </section>
          )}
        </article>
      )}
    </div>
  );
}
