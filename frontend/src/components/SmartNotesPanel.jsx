import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { AlertCircle, BookOpen, FileText, RefreshCw, Sparkles, ToggleLeft, ToggleRight } from "lucide-react";
import { api } from "../api";

function evidenceCount(transcript) {
  return transcript.filter(
    (entry) => typeof entry?.text === "string" && entry.text.trim(),
  ).length;
}

function EvidenceRefs({ ids, onShowEvidence, pdfSources }) {
  if (!Array.isArray(ids) || ids.length === 0) return null;

  return (
    <span className="notes-evidence-list" aria-label="Lecture references">
      {ids.map((evidenceId) => {
        const isPdf = evidenceId.startsWith("P");
        let label = evidenceId;
        if (isPdf && pdfSources?.[evidenceId]) {
            const source = pdfSources[evidenceId];
            const pageStr = source.page_number != null ? ` (Pg ${source.page_number})` : "";
            label = `${source.file_name}${pageStr}`;
        } else if (isPdf) {
            label = "Course material";
        }
        return (
          <button
            key={evidenceId}
            type="button"
            className={`notes-evidence-chip ${isPdf ? "pdf" : "transcript"}`}
            onClick={() => {
                if (isPdf) {
                    const source = pdfSources?.[evidenceId];
                    if (source?.file_url) {
                        const url = source.file_url;
                        window.open(source.page_number != null ? `${url}#page=${source.page_number}` : url, "_blank");
                    }
                } else {
                    onShowEvidence(evidenceId);
                }
            }}
            title={isPdf ? `Open PDF: ${label}` : `Open transcript reference ${evidenceId}`}
          >
            {label}
          </button>
        );
      })}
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
  const [citationsVisible, setCitationsVisible] = useState(false);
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
          <p>Your Smart Notes are organised separately for every lecture.</p>
        </div>
      </div>
    );
  }

  const content = selectedNote?.content || null;

  return (
    <div className="smart-notes-scroll">
      <div className="notes-toolbar">
        <div className="notes-title-lockup">
          <span className="notes-title-icon" aria-hidden="true">
            <Sparkles size={20} />
          </span>
          <div>
            <div className="notes-title-row">
              <h2>Smart Notes</h2>
              <span className="notes-grounding-badge">Curriculum grounded</span>
            </div>
            <p className="notes-toolbar-subtext">
              Clear summaries, key concepts, and revision-ready insights from every lecture.
            </p>
          </div>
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

      {isCaptureActive && (
        <div className="notes-inline-message">
          Finish the active lecture before generating notes so every new idea is included.
        </div>
      )}

      {transcriptEntryCount === 0 && !loading && (
        <div className="notes-empty-state compact">
          <BookOpen size={22} />
          <h2>No lecture content yet</h2>
          <p>Record the lecture first, then turn it into clear, revision-ready notes.</p>
        </div>
      )}

      {loading && <div className="notes-loading">Loading your saved notes…</div>}

      {generating && (
        <div className="notes-generating-card" role="status" aria-live="polite">
          <span className="notes-generating-icon">
            <RefreshCw size={18} className="spin" />
          </span>
          <div>
            <strong>Preparing your Smart Notes…</strong>
            <span>Long lectures may take a minute. Keep this page open.</span>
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
          <h2>Turn this lecture into Smart Notes</h2>
          <p>
            Create a structured overview, key concepts, and helpful lecture references for quick
            revision.
          </p>
        </div>
      )}

      {content && (
        <article className={`notes-document${citationsVisible ? "" : " citations-hidden"}`}>
          <div className="notes-version-bar">
            <div className="notes-version-meta">
              <span className="notes-version-icon" aria-hidden="true">
                <FileText size={15} />
              </span>
              <div>
                <span className="notes-version-kicker">Saved study note</span>
                <span className="notes-version-label">
                  {formatCreatedAt(selectedNote.created_at)}
                </span>
              </div>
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
            <span>
              <BookOpen size={12} />
              {selectedNote.source_entry_count} lecture moments
            </span>
            <span>Language · {content.language || "Same as lecture"}</span>
            <button
              type="button"
              className="notes-citations-toggle"
              role="switch"
              aria-checked={citationsVisible}
              onClick={() => setCitationsVisible((visible) => !visible)}
            >
              {citationsVisible ? <ToggleRight size={18} /> : <ToggleLeft size={18} />}
              {citationsVisible ? "Hide citations" : "Show citations"}
            </button>
            {isStale && (
              <span className="notes-stale-label">
                Lecture updated — generate a fresh version when ready
              </span>
            )}
          </div>

          <section className="notes-summary">
            <div className="notes-section-heading">
              <span className="notes-section-icon featured" aria-hidden="true">
                <Sparkles size={17} />
              </span>
              <div>
                <span className="notes-section-eyebrow">At a glance</span>
                <h3>Lecture overview</h3>
              </div>
            </div>
            <p>{content.summary?.text}</p>
            <EvidenceRefs
              ids={content.summary?.evidence_ids}
              onShowEvidence={onShowEvidence}
              pdfSources={content.pdf_sources}
            />
          </section>

          {content.sections?.map((section, sectionIndex) => (
            <section className="notes-section" key={`${section.heading}-${sectionIndex}`}>
              <div className="notes-section-heading">
                <span className="notes-section-number" aria-hidden="true">
                  {String(sectionIndex + 1).padStart(2, "0")}
                </span>
                <div>
                  <span className="notes-section-eyebrow">Core concept</span>
                  <h3>{section.heading}</h3>
                </div>
              </div>
              <ul>
                {section.points?.map((point, pointIndex) => (
                  <li key={`${sectionIndex}-${pointIndex}`}>
                    <span>{point.text}</span>
                    <EvidenceRefs
                      ids={point.evidence_ids}
                      onShowEvidence={onShowEvidence}
                      pdfSources={content.pdf_sources}
                    />
                  </li>
                ))}
              </ul>
            </section>
          ))}

          {content.key_terms?.length > 0 && (
            <section className="notes-section notes-key-terms-section">
              <div className="notes-section-heading">
                <span className="notes-section-icon" aria-hidden="true">
                  <BookOpen size={17} />
                </span>
                <div>
                  <span className="notes-section-eyebrow">Quick recall</span>
                  <h3>Key terms</h3>
                </div>
              </div>
              <div className="notes-term-grid">
                {content.key_terms.map((item, index) => (
                  <div className="notes-term-card" key={`${item.term}-${index}`}>
                    <span className="notes-term-marker" aria-hidden="true">
                      {index + 1}
                    </span>
                    <div className="notes-term-copy">
                      <strong>{item.term}</strong>
                      <p>{item.explanation}</p>
                      <EvidenceRefs
                        ids={item.evidence_ids}
                        onShowEvidence={onShowEvidence}
                        pdfSources={content.pdf_sources}
                      />
                    </div>
                  </div>
                ))}
              </div>
            </section>
          )}

          {content.formulas?.length > 0 && (
            <section className="notes-section notes-formulas-section">
              <div className="notes-section-heading">
                <span className="notes-section-icon" aria-hidden="true">
                  <FileText size={17} />
                </span>
                <div>
                  <span className="notes-section-eyebrow">Reference sheet</span>
                  <h3>Important formulas</h3>
                </div>
              </div>
              {content.formulas.map((item, index) => (
                <div className="notes-formula" key={`${item.expression}-${index}`}>
                  <code>{item.expression}</code>
                  <p>{item.explanation}</p>
                  <EvidenceRefs
                    ids={item.evidence_ids}
                    onShowEvidence={onShowEvidence}
                    pdfSources={content.pdf_sources}
                  />
                </div>
              ))}
            </section>
          )}

          {content.unclear_points?.length > 0 && (
            <section className="notes-section notes-unclear-section">
              <div className="notes-section-heading">
                <span className="notes-section-icon warning" aria-hidden="true">
                  <AlertCircle size={17} />
                </span>
                <div>
                  <span className="notes-section-eyebrow">Worth revisiting</span>
                  <h3>Points to review</h3>
                </div>
              </div>
              <ul>
                {content.unclear_points.map((item, index) => (
                  <li key={index}>
                    <span>{item.text}</span>
                    <EvidenceRefs
                      ids={item.evidence_ids}
                      onShowEvidence={onShowEvidence}
                      pdfSources={content.pdf_sources}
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
