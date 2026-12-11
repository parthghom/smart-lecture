import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AlertCircle,
  Bell,
  BookOpen,
  Calendar,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  ClipboardList,
  Code2,
  FileText,
  GraduationCap,
  HelpCircle,
  Lightbulb,
  RefreshCw,
  Sparkles,
  ToggleLeft,
  ToggleRight,
  User,
  Zap,
} from "lucide-react";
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
          const pageStr =
            source.page_number != null ? ` (Pg ${source.page_number})` : "";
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
                  window.open(
                    source.page_number != null
                      ? `${url}#page=${source.page_number}`
                      : url,
                    "_blank",
                  );
                }
              } else {
                onShowEvidence(evidenceId);
              }
            }}
            title={
              isPdf
                ? `Open PDF: ${label}`
                : `Open transcript reference ${evidenceId}`
            }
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

function formatLectureDate(value) {
  if (!value) return "";
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return value;
  return parsed.toLocaleDateString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}

const SOURCE_LABELS = {
  transcript: { label: "Spoken in lecture", cls: "source-transcript" },
  curriculum: { label: "Course material", cls: "source-curriculum" },
  both: { label: "Lecture + Material", cls: "source-both" },
  ai_clarification: { label: "AI clarification", cls: "source-ai" },
};

function StructuredNotebook({ content, onShowEvidence }) {
  const overview = content.lecture_overview || {};
  const topics = Array.isArray(content.topics_and_concepts)
    ? content.topics_and_concepts
    : [];
  const definitions = Array.isArray(content.important_definitions)
    ? content.important_definitions
    : [];
  const examples = Array.isArray(content.examples_and_demonstrations)
    ? content.examples_and_demonstrations
    : [];
  const takeaways = Array.isArray(content.key_takeaways)
    ? content.key_takeaways
    : [];
  const assignments = Array.isArray(content.assignments_and_tasks)
    ? content.assignments_and_tasks
    : [];
  const announcements = Array.isArray(content.announcements)
    ? content.announcements
    : [];
  const examPrep = content.exam_preparation || {};
  const doubts = Array.isArray(content.doubts_and_questions)
    ? content.doubts_and_questions
    : [];
  const quickRev = content.quick_revision || {};
  const unclear = Array.isArray(content.unclear_points)
    ? content.unclear_points
    : [];
  const pdfSources = content.pdf_sources;

  const [collapsedTopics, setCollapsedTopics] = useState({});

  const toggleTopic = (idx) => {
    setCollapsedTopics((prev) => ({ ...prev, [idx]: !prev[idx] }));
  };

  const hasExamPrep =
    examPrep.teacher_emphasized_topics?.length > 0 ||
    examPrep.important_questions?.length > 0 ||
    examPrep.suggested_revision_topics?.length > 0;

  const hasQuickRev =
    quickRev.takeaways?.length > 0 ||
    quickRev.definitions?.length > 0 ||
    quickRev.formulas?.length > 0 ||
    quickRev.topics_to_revise?.length > 0;

  const navItems = [
    { id: "nb-overview", label: "Overview", show: true },
    { id: "nb-topics", label: "Topics", show: topics.length > 0 },
    { id: "nb-definitions", label: "Definitions", show: definitions.length > 0 },
    { id: "nb-examples", label: "Examples", show: examples.length > 0 },
    { id: "nb-takeaways", label: "Takeaways", show: takeaways.length > 0 },
    { id: "nb-assignments", label: "Assignments", show: assignments.length > 0 },
    { id: "nb-announcements", label: "Announcements", show: announcements.length > 0 },
    { id: "nb-exam", label: "Exam Prep", show: hasExamPrep },
    { id: "nb-doubts", label: "Doubts", show: doubts.length > 0 },
    { id: "nb-revision", label: "Quick Revision", show: hasQuickRev },
  ].filter((item) => item.show);

  const jumpTo = (id) => {
    const el = document.getElementById(id);
    if (el) el.scrollIntoView({ behavior: "smooth", block: "start" });
  };

  return (
    <>
      {navItems.length > 2 && (
        <nav className="nb-jump-bar" aria-label="Notebook sections">
          {navItems.map((item) => (
            <button
              key={item.id}
              type="button"
              className="nb-jump-pill"
              onClick={() => jumpTo(item.id)}
            >
              {item.label}
            </button>
          ))}
        </nav>
      )}

      {/* 1. Lecture Overview */}
      <section id="nb-overview" className="notes-summary nb-overview">
        <div className="notes-section-heading">
          <span className="notes-section-icon featured" aria-hidden="true">
            <Sparkles size={17} />
          </span>
          <div>
            <span className="notes-section-eyebrow">Lecture overview</span>
            <h3>{overview.title || "Lecture Summary"}</h3>
          </div>
        </div>

        {(overview.subject || overview.lecture_date || overview.teacher) && (
          <div className="nb-meta-pills">
            {overview.subject && (
              <span className="nb-meta-pill">
                <BookOpen size={12} /> {overview.subject}
              </span>
            )}
            {overview.lecture_date && (
              <span className="nb-meta-pill">
                <Calendar size={12} /> {formatLectureDate(overview.lecture_date)}
              </span>
            )}
            {overview.teacher && (
              <span className="nb-meta-pill">
                <User size={12} /> {overview.teacher}
              </span>
            )}
          </div>
        )}

        <p>{overview.summary?.text}</p>
        <EvidenceRefs
          ids={overview.summary?.evidence_ids}
          onShowEvidence={onShowEvidence}
          pdfSources={pdfSources}
        />

        {overview.topics_covered?.length > 0 && (
          <div className="nb-subblock">
            <span className="nb-subblock-label">Topics covered</span>
            <div className="nb-chip-row">
              {overview.topics_covered.map((t, i) => (
                <span key={i} className="nb-topic-chip">
                  {t}
                </span>
              ))}
            </div>
          </div>
        )}

        {overview.learning_objectives?.length > 0 && (
          <div className="nb-subblock">
            <span className="nb-subblock-label">Learning objectives</span>
            <ul className="nb-compact-list">
              {overview.learning_objectives.map((obj, i) => (
                <li key={i}>{obj}</li>
              ))}
            </ul>
          </div>
        )}
      </section>

      {/* 6. Assignments & Tasks (placed high for quick student visibility if present) */}
      {assignments.length > 0 && (
        <section id="nb-assignments" className="notes-section nb-assignments-section">
          <div className="notes-section-heading">
            <span className="notes-section-icon warning" aria-hidden="true">
              <ClipboardList size={17} />
            </span>
            <div>
              <span className="notes-section-eyebrow">Action items</span>
              <h3>Assignments &amp; Student Tasks</h3>
            </div>
          </div>
          <div className="nb-card-stack">
            {assignments.map((item, idx) => (
              <div className="nb-action-card" key={idx}>
                <div className="nb-action-header">
                  <strong>{item.title}</strong>
                  {item.due_date && (
                    <span className="nb-due-badge">Due: {item.due_date}</span>
                  )}
                </div>
                {item.description && <p>{item.description}</p>}
                <div className="nb-action-meta">
                  {item.topic && <span>Topic: {item.topic}</span>}
                  {item.submission_method && (
                    <span>Submit via: {item.submission_method}</span>
                  )}
                  {item.instructions && <span>Note: {item.instructions}</span>}
                </div>
                <EvidenceRefs
                  ids={item.evidence_ids}
                  onShowEvidence={onShowEvidence}
                  pdfSources={pdfSources}
                />
              </div>
            ))}
          </div>
        </section>
      )}

      {/* 7. Announcements */}
      {announcements.length > 0 && (
        <section id="nb-announcements" className="notes-section nb-announcements-section">
          <div className="notes-section-heading">
            <span className="notes-section-icon featured" aria-hidden="true">
              <Bell size={17} />
            </span>
            <div>
              <span className="notes-section-eyebrow">Class notices</span>
              <h3>Announcements &amp; Instructions</h3>
            </div>
          </div>
          <div className="nb-card-stack">
            {announcements.map((item, idx) => (
              <div className="nb-action-card" key={idx}>
                <div className="nb-action-header">
                  <strong>{item.title}</strong>
                  {item.date_or_time && (
                    <span className="nb-date-badge">{item.date_or_time}</span>
                  )}
                </div>
                {item.details && <p>{item.details}</p>}
                <EvidenceRefs
                  ids={item.evidence_ids}
                  onShowEvidence={onShowEvidence}
                  pdfSources={pdfSources}
                />
              </div>
            ))}
          </div>
        </section>
      )}

      {/* 2. Topics and Concepts Explained */}
      {topics.length > 0 && (
        <section id="nb-topics" className="notes-section nb-topics-wrapper">
          <div className="notes-section-heading">
            <span className="notes-section-icon" aria-hidden="true">
              <BookOpen size={17} />
            </span>
            <div>
              <span className="notes-section-eyebrow">Core academic notes</span>
              <h3>Topics &amp; Concepts Explained</h3>
            </div>
          </div>

          <div className="nb-topics-list">
            {topics.map((group, tIdx) => {
              const isCollapsed = Boolean(collapsedTopics[tIdx]);
              return (
                <div className="nb-topic-card" key={`${group.topic}-${tIdx}`}>
                  <button
                    type="button"
                    className="nb-topic-toggle"
                    aria-expanded={!isCollapsed}
                    onClick={() => toggleTopic(tIdx)}
                  >
                    <span className="nb-topic-num">
                      {String(tIdx + 1).padStart(2, "0")}
                    </span>
                    <span className="nb-topic-title">{group.topic}</span>
                    <span className="nb-topic-count">
                      {group.concepts?.length || 0}{" "}
                      {group.concepts?.length === 1 ? "concept" : "concepts"}
                    </span>
                    {isCollapsed ? (
                      <ChevronRight size={16} />
                    ) : (
                      <ChevronDown size={16} />
                    )}
                  </button>

                  {!isCollapsed && (
                    <div className="nb-concepts-list">
                      {group.concepts?.map((concept, cIdx) => {
                        const srcInfo =
                          SOURCE_LABELS[concept.source_type] ||
                          SOURCE_LABELS.transcript;
                        return (
                          <div
                            className="nb-concept-item"
                            key={`${concept.name}-${cIdx}`}
                          >
                            <div className="nb-concept-header">
                              <h4>{concept.name}</h4>
                              <span className={`nb-source-badge ${srcInfo.cls}`}>
                                {srcInfo.label}
                              </span>
                            </div>

                            {concept.definition && (
                              <div className="nb-concept-field">
                                <span className="nb-field-label">Definition:</span>{" "}
                                <span>{concept.definition}</span>
                              </div>
                            )}

                            {concept.explanation && (
                              <p className="nb-concept-explanation">
                                {concept.explanation}
                              </p>
                            )}

                            {concept.important_rules?.length > 0 && (
                              <div className="nb-concept-sub">
                                <span className="nb-field-label">Important rules</span>
                                <ul>
                                  {concept.important_rules.map((r, i) => (
                                    <li key={i}>{r}</li>
                                  ))}
                                </ul>
                              </div>
                            )}

                            {concept.examples?.length > 0 && (
                              <div className="nb-concept-sub">
                                <span className="nb-field-label">Examples</span>
                                <ul>
                                  {concept.examples.map((ex, i) => (
                                    <li key={i}>{ex}</li>
                                  ))}
                                </ul>
                              </div>
                            )}

                            {concept.formulas?.length > 0 && (
                              <div className="nb-concept-formulas">
                                {concept.formulas.map((f, i) => (
                                  <code key={i}>{f}</code>
                                ))}
                              </div>
                            )}

                            <EvidenceRefs
                              ids={concept.evidence_ids}
                              onShowEvidence={onShowEvidence}
                              pdfSources={pdfSources}
                            />
                          </div>
                        );
                      })}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </section>
      )}

      {/* 3. Important Definitions */}
      {definitions.length > 0 && (
        <section id="nb-definitions" className="notes-section notes-key-terms-section">
          <div className="notes-section-heading">
            <span className="notes-section-icon" aria-hidden="true">
              <FileText size={17} />
            </span>
            <div>
              <span className="notes-section-eyebrow">Quick recall</span>
              <h3>Important Definitions &amp; Technical Terms</h3>
            </div>
          </div>
          <div className="notes-term-grid">
            {definitions.map((item, index) => (
              <div className="notes-term-card" key={`${item.term}-${index}`}>
                <span className="notes-term-marker" aria-hidden="true">
                  {index + 1}
                </span>
                <div className="notes-term-copy">
                  <div className="nb-def-header">
                    <strong>{item.term}</strong>
                    {item.topic && <span className="nb-mini-tag">{item.topic}</span>}
                  </div>
                  {item.definition && <p>{item.definition}</p>}
                  {item.simple_explanation && (
                    <p className="nb-simple-exp">
                      <em>In simple terms:</em> {item.simple_explanation}
                    </p>
                  )}
                  {item.example && (
                    <p className="nb-def-example">
                      <em>Example:</em> {item.example}
                    </p>
                  )}
                  <EvidenceRefs
                    ids={item.evidence_ids}
                    onShowEvidence={onShowEvidence}
                    pdfSources={pdfSources}
                  />
                </div>
              </div>
            ))}
          </div>
        </section>
      )}

      {/* 4. Examples & Demonstrations */}
      {examples.length > 0 && (
        <section id="nb-examples" className="notes-section">
          <div className="notes-section-heading">
            <span className="notes-section-icon" aria-hidden="true">
              <Code2 size={17} />
            </span>
            <div>
              <span className="notes-section-eyebrow">Worked problems</span>
              <h3>Examples, Problems &amp; Demonstrations</h3>
            </div>
          </div>
          <div className="nb-card-stack">
            {examples.map((item, idx) => (
              <div className="nb-example-card" key={idx}>
                {item.title && <strong>{item.title}</strong>}
                {item.description && <p>{item.description}</p>}
                {item.code_or_steps && (
                  <pre className="nb-code-block">
                    <code>{item.code_or_steps}</code>
                  </pre>
                )}
                <EvidenceRefs
                  ids={item.evidence_ids}
                  onShowEvidence={onShowEvidence}
                  pdfSources={pdfSources}
                />
              </div>
            ))}
          </div>
        </section>
      )}

      {/* 5. Key Takeaways */}
      {takeaways.length > 0 && (
        <section id="nb-takeaways" className="notes-section">
          <div className="notes-section-heading">
            <span className="notes-section-icon" aria-hidden="true">
              <Lightbulb size={17} />
            </span>
            <div>
              <span className="notes-section-eyebrow">Core rules &amp; insights</span>
              <h3>Important Points &amp; Key Takeaways</h3>
            </div>
          </div>
          <ul>
            {takeaways.map((point, idx) => (
              <li key={idx}>
                <span>{point.text}</span>
                <EvidenceRefs
                  ids={point.evidence_ids}
                  onShowEvidence={onShowEvidence}
                  pdfSources={pdfSources}
                />
              </li>
            ))}
          </ul>
        </section>
      )}

      {/* 8. Exam Preparation */}
      {hasExamPrep && (
        <section id="nb-exam" className="notes-section">
          <div className="notes-section-heading">
            <span className="notes-section-icon featured" aria-hidden="true">
              <GraduationCap size={17} />
            </span>
            <div>
              <span className="notes-section-eyebrow">Exam focus</span>
              <h3>Exam Preparation &amp; Important Questions</h3>
            </div>
          </div>

          {examPrep.teacher_emphasized_topics?.length > 0 && (
            <div className="nb-subblock">
              <span className="nb-subblock-label">
                Emphasized by teacher in class
              </span>
              <ul>
                {examPrep.teacher_emphasized_topics.map((item, idx) => (
                  <li key={idx}>
                    <span>{item.text}</span>
                    <EvidenceRefs
                      ids={item.evidence_ids}
                      onShowEvidence={onShowEvidence}
                      pdfSources={pdfSources}
                    />
                  </li>
                ))}
              </ul>
            </div>
          )}

          {examPrep.important_questions?.length > 0 && (
            <div className="nb-subblock">
              <span className="nb-subblock-label">Important questions</span>
              <ul>
                {examPrep.important_questions.map((item, idx) => (
                  <li key={idx}>
                    <span>{item.text}</span>
                    <EvidenceRefs
                      ids={item.evidence_ids}
                      onShowEvidence={onShowEvidence}
                      pdfSources={pdfSources}
                    />
                  </li>
                ))}
              </ul>
            </div>
          )}

          {examPrep.suggested_revision_topics?.length > 0 && (
            <div className="nb-subblock">
              <span className="nb-subblock-label">
                AI-suggested revision topics (not a teacher instruction)
              </span>
              <div className="nb-chip-row">
                {examPrep.suggested_revision_topics.map((t, i) => (
                  <span key={i} className="nb-topic-chip nb-ai-chip">
                    {t}
                  </span>
                ))}
              </div>
            </div>
          )}
        </section>
      )}

      {/* 9. Doubts & Questions */}
      {doubts.length > 0 && (
        <section id="nb-doubts" className="notes-section">
          <div className="notes-section-heading">
            <span className="notes-section-icon" aria-hidden="true">
              <HelpCircle size={17} />
            </span>
            <div>
              <span className="notes-section-eyebrow">Classroom Q&amp;A</span>
              <h3>Doubts &amp; Questions Raised</h3>
            </div>
          </div>
          <div className="nb-card-stack">
            {doubts.map((item, idx) => (
              <div className="nb-example-card" key={idx}>
                <div className="nb-action-header">
                  <strong>Q: {item.question}</strong>
                  <span
                    className={`nb-mini-tag ${item.resolved ? "resolved" : "open"}`}
                  >
                    {item.resolved ? (
                      <>
                        <CheckCircle2 size={11} /> Resolved
                      </>
                    ) : (
                      "Open"
                    )}
                  </span>
                </div>
                {item.response && <p>A: {item.response}</p>}
                <EvidenceRefs
                  ids={item.evidence_ids}
                  onShowEvidence={onShowEvidence}
                  pdfSources={pdfSources}
                />
              </div>
            ))}
          </div>
        </section>
      )}

      {/* 10. Quick Revision Summary */}
      {hasQuickRev && (
        <section id="nb-revision" className="notes-section nb-revision-section">
          <div className="notes-section-heading">
            <span className="notes-section-icon featured" aria-hidden="true">
              <Zap size={17} />
            </span>
            <div>
              <span className="notes-section-eyebrow">5-minute review</span>
              <h3>Quick Revision Summary</h3>
            </div>
          </div>

          <div className="nb-revision-grid">
            {quickRev.takeaways?.length > 0 && (
              <div className="nb-revision-card">
                <span className="nb-subblock-label">Key takeaways</span>
                <ul className="nb-compact-list">
                  {quickRev.takeaways.map((item, i) => (
                    <li key={i}>{item}</li>
                  ))}
                </ul>
              </div>
            )}
            {quickRev.definitions?.length > 0 && (
              <div className="nb-revision-card">
                <span className="nb-subblock-label">Key definitions</span>
                <ul className="nb-compact-list">
                  {quickRev.definitions.map((item, i) => (
                    <li key={i}>{item}</li>
                  ))}
                </ul>
              </div>
            )}
            {quickRev.formulas?.length > 0 && (
              <div className="nb-revision-card">
                <span className="nb-subblock-label">Key formulas</span>
                <div className="nb-concept-formulas">
                  {quickRev.formulas.map((f, i) => (
                    <code key={i}>{f}</code>
                  ))}
                </div>
              </div>
            )}
            {quickRev.topics_to_revise?.length > 0 && (
              <div className="nb-revision-card">
                <span className="nb-subblock-label">Topics to revise</span>
                <div className="nb-chip-row">
                  {quickRev.topics_to_revise.map((t, i) => (
                    <span key={i} className="nb-topic-chip">
                      {t}
                    </span>
                  ))}
                </div>
              </div>
            )}
          </div>
        </section>
      )}

      {/* Unclear points */}
      {unclear.length > 0 && (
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
            {unclear.map((item, index) => (
              <li key={index}>
                <span>{item.text}</span>
                <EvidenceRefs
                  ids={item.evidence_ids}
                  onShowEvidence={onShowEvidence}
                  pdfSources={pdfSources}
                />
              </li>
            ))}
          </ul>
        </section>
      )}
    </>
  );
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
    () =>
      notes.find((note) => String(note.id) === String(selectedNoteId)) ||
      notes[0],
    [notes, selectedNoteId],
  );

  const transcriptEntryCount = evidenceCount(transcript);
  const isStale =
    selectedNote && selectedNote.source_entry_count !== transcriptEntryCount;

  const handleGenerate = async () => {
    if (
      !activeLectureId ||
      transcriptEntryCount === 0 ||
      isCaptureActive ||
      generating
    )
      return;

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
  const isStructuredV2 = Boolean(
    content?.lecture_overview && Array.isArray(content?.topics_and_concepts),
  );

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
              Structured lecture notebook with concepts, assignments, exam prep,
              and curriculum citations.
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
          Finish the active lecture before generating notes so every new idea is
          included.
        </div>
      )}

      {transcriptEntryCount === 0 && !loading && (
        <div className="notes-empty-state compact">
          <BookOpen size={22} />
          <h2>No lecture content yet</h2>
          <p>
            Record the lecture first, then turn it into clear, revision-ready
            notes.
          </p>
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

      {!loading &&
        !content &&
        transcriptEntryCount > 0 &&
        !generating &&
        !error && (
          <div className="notes-empty-state compact">
            <Sparkles size={22} />
            <h2>Turn this lecture into Smart Notes</h2>
            <p>
              Create a structured overview, key concepts, assignments, and
              helpful lecture references for quick revision.
            </p>
          </div>
        )}

      {content && (
        <article
          className={`notes-document${citationsVisible ? "" : " citations-hidden"}`}
        >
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
              {citationsVisible ? (
                <ToggleRight size={18} />
              ) : (
                <ToggleLeft size={18} />
              )}
              {citationsVisible ? "Hide citations" : "Show citations"}
            </button>
            {isStale && (
              <span className="notes-stale-label">
                Lecture updated — generate a fresh version when ready
              </span>
            )}
          </div>

          {isStructuredV2 ? (
            <StructuredNotebook
              content={content}
              onShowEvidence={onShowEvidence}
            />
          ) : (
            <>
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
                <section
                  className="notes-section"
                  key={`${section.heading}-${sectionIndex}`}
                >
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
                    <div
                      className="notes-formula"
                      key={`${item.expression}-${index}`}
                    >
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
            </>
          )}
        </article>
      )}
    </div>
  );
}
