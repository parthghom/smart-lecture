import { useEffect, useMemo, useRef, useState } from "react";
import {
  AlertCircle,
  BookOpen,
  Check,
  CheckCircle2,
  FileText,
  GraduationCap,
  HelpCircle,
  RefreshCw,
  Sparkles,
  XCircle,
} from "lucide-react";
import { api } from "../api";

const QUESTION_TYPES = [
  { id: "mcqs", label: "MCQs", field: "mcq_count", defaultCount: 5 },
  {
    id: "short_answer_questions",
    label: "Short answer",
    field: "short_answer_count",
    defaultCount: 5,
  },
  {
    id: "brief_answer_questions",
    label: "Brief answer",
    field: "brief_answer_count",
    defaultCount: 3,
  },
];

const MATERIAL_CATEGORIES = [
  { value: "study_material", label: "Study material" },
  { value: "question_bank", label: "Question bank" },
  { value: "previous_exam", label: "Previous exam / test paper" },
];

const SOURCE_LABELS = {
  lecture_transcript: "Lecture transcript",
  lecturer_emphasis: "Lecturer emphasis",
  lecture_repetition: "Repeated lecture concept",
  previous_exam: "Previous exam / test paper",
  question_bank: "Question bank",
  study_material: "Study material",
  supplementary_ai: "Supplementary AI knowledge",
};

const PRIORITY_LABELS = {
  high_priority: "High priority",
  medium_priority: "Medium priority",
  additional_practice: "Additional practice",
};

function formatCreatedAt(value) {
  if (!value) return "Saved set";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "Saved set" : date.toLocaleString();
}

function ErrorMessage({ children }) {
  return (
    <div className="questions-error" role="alert">
      <AlertCircle size={16} />
      <span>{children}</span>
    </div>
  );
}

function EvidenceReferences({ ids, sources, onShowEvidence }) {
  if (!Array.isArray(ids) || ids.length === 0) return null;

  return (
    <div className="questions-evidence-list" aria-label="Question evidence">
      {ids.map((id) => {
        const source = sources?.[id];
        const isMaterial = id.startsWith("P");
        const page = source?.page_number != null ? ` · p. ${source.page_number}` : "";
        const label = isMaterial
          ? `${source?.file_name || "Course material"}${page}`
          : id;
        return (
          <button
            className={`questions-evidence-chip ${isMaterial ? "material" : "transcript"}`}
            type="button"
            key={id}
            title={isMaterial ? "Open the referenced course material" : `Show transcript entry ${id}`}
            onClick={() => {
              if (isMaterial) {
                if (!source?.file_url) return;
                const pageHash = source.page_number != null ? `#page=${source.page_number}` : "";
                window.open(`${source.file_url}${pageHash}`, "_blank", "noopener,noreferrer");
              } else {
                onShowEvidence(id);
              }
            }}
            disabled={isMaterial && !source?.file_url}
          >
            {isMaterial ? <FileText size={12} /> : <BookOpen size={12} />}
            {label}
          </button>
        );
      })}
    </div>
  );
}

function QuestionCard({
  question,
  sources,
  onShowEvidence,
  selectedOption,
  isChecked,
  onSelectOption,
  onCheckOption,
  showAnswer,
  onToggleAnswer,
}) {
  const isMCQ = question.type === "mcqs";
  const isCorrect = selectedOption === question.correct_option;
  return (
    <article className="questions-card">
      <div className="questions-card-heading">
        <span className={`questions-priority ${question.importance || "additional_practice"}`}>
          {PRIORITY_LABELS[question.importance] || PRIORITY_LABELS.additional_practice}
        </span>
        {question.repeated_paper_count >= 2 && (
          <span className="questions-repeat-badge">
            AI flagged a similar question in {question.repeated_paper_count} selected past papers
          </span>
        )}
        {question.teacher_repetition_count >= 2 && (
          <span className="questions-repeat-badge">AI flagged a repeated lecture concept</span>
        )}
      </div>

      <h3>{question.question}</h3>

      {isMCQ ? (
        <div className="questions-options" role="radiogroup" aria-label="Answer options">
          {(question.options || []).map((option, index) => {
            const selected = selectedOption === index;
            const correct = isChecked && index === question.correct_option;
            const incorrect = isChecked && selected && !isCorrect;
            return (
              <label
                className={`questions-option ${selected ? "selected" : ""} ${correct ? "correct" : ""} ${incorrect ? "incorrect" : ""}`}
                key={`${question.id}-${index}`}
              >
                <input
                  type="radio"
                  name={`answer-${question.id}`}
                  checked={selected}
                  onChange={() => onSelectOption(index)}
                  disabled={isChecked}
                />
                <span className="questions-option-letter">{String.fromCharCode(65 + index)}</span>
                <span>{option}</span>
                {correct && <CheckCircle2 size={15} aria-label="Correct answer" />}
                {incorrect && <XCircle size={15} aria-label="Incorrect answer" />}
              </label>
            );
          })}
          {!isChecked ? (
            <button
              className="btn btn-primary questions-answer-button"
              type="button"
              disabled={selectedOption == null}
              onClick={onCheckOption}
            >
              <Check size={14} /> Check answer
            </button>
          ) : (
            <div className={`questions-feedback ${isCorrect ? "correct" : "incorrect"}`} role="status">
              {isCorrect ? <CheckCircle2 size={15} /> : <XCircle size={15} />}
              <span>{isCorrect ? "Correct" : `Not quite. Correct answer: ${question.options?.[question.correct_option]}`}</span>
            </div>
          )}
          {isChecked && question.explanation && (
            <p className="questions-answer-copy"><strong>Why:</strong> {question.explanation}</p>
          )}
        </div>
      ) : (
        <div className="questions-written-answer">
          {showAnswer ? (
            <>
              <div className="questions-answer-copy"><strong>Suggested answer</strong><p>{question.answer}</p></div>
              <button className="questions-text-button" type="button" onClick={onToggleAnswer}>Hide answer</button>
            </>
          ) : (
            <button className="questions-reveal-button" type="button" onClick={onToggleAnswer}>Show suggested answer</button>
          )}
        </div>
      )}

      <div className="questions-source-tags">
        {(question.source_labels || []).map((source) => (
          <span className={`questions-source-tag ${source}`} key={`${question.id}-${source}`}>
            {SOURCE_LABELS[source] || source}
          </span>
        ))}
      </div>
      <EvidenceReferences
        ids={question.evidence_ids}
        sources={sources}
        onShowEvidence={onShowEvidence}
      />
    </article>
  );
}

export default function QuestionsPanel({
  activeLectureId,
  activeSubjectId,
  activeLectureTitle,
  transcript,
  isTranscriptLoading,
  isCaptureActive,
  materialsRefreshToken,
  onShowEvidence,
}) {
  const [questionSets, setQuestionSets] = useState([]);
  const [selectedSetId, setSelectedSetId] = useState("");
  const [loading, setLoading] = useState(false);
  const [generating, setGenerating] = useState(false);
  const [error, setError] = useState("");
  const [materialError, setMaterialError] = useState("");
  const [materialsLoading, setMaterialsLoading] = useState(false);
  const [materials, setMaterials] = useState([]);
  const [includeMaterials, setIncludeMaterials] = useState(true);
  const [materialIncluded, setMaterialIncluded] = useState({});
  const [materialCategories, setMaterialCategories] = useState({});
  const [counts, setCounts] = useState({ mcq_count: 5, short_answer_count: 5, brief_answer_count: 3 });
  const [focusTopic, setFocusTopic] = useState("");
  const [activeType, setActiveType] = useState("mcqs");
  const [answers, setAnswers] = useState({});
  const [checkedAnswers, setCheckedAnswers] = useState({});
  const [revealedAnswers, setRevealedAnswers] = useState({});
  const loadIdRef = useRef(0);
  const generationIdRef = useRef(0);

  useEffect(() => {
    const loadId = loadIdRef.current + 1;
    loadIdRef.current = loadId;
    setQuestionSets([]);
    setSelectedSetId("");
    setAnswers({});
    setCheckedAnswers({});
    setRevealedAnswers({});
    generationIdRef.current += 1;
    setGenerating(false);
    setError("");
    if (!activeLectureId) return undefined;

    setLoading(true);
    api.getLectureQuestionSets(activeLectureId)
      .then((rows) => {
        if (loadId !== loadIdRef.current) return;
        const list = Array.isArray(rows) ? rows : [];
        setQuestionSets(list);
        setSelectedSetId(list[0] ? String(list[0].id) : "");
      })
      .catch((err) => {
        if (loadId === loadIdRef.current) setError(err.message || "Could not load saved question sets.");
      })
      .finally(() => {
        if (loadId === loadIdRef.current) setLoading(false);
      });
    return () => {
      if (loadIdRef.current === loadId) loadIdRef.current += 1;
    };
  }, [activeLectureId]);

  useEffect(() => {
    let cancelled = false;
    setMaterials([]);
    setMaterialError("");
    if (!activeSubjectId || !activeLectureId) return undefined;

    setMaterialsLoading(true);
    api.getMaterialsPanel(activeSubjectId)
      .then((panel) => {
        if (cancelled) return;
        const subjectMaterials = (panel?.subject_materials || []).map((material) => ({
          ...material,
          scope: "subject",
          parent_label: "Subject material",
        }));
        const lecture = (panel?.lectures || []).find(
          (item) => String(item.id) === String(activeLectureId),
        );
        const lectureMaterials = (lecture?.materials || []).map((material) => ({
          ...material,
          scope: "lecture",
          parent_label: "This lecture",
        }));
        const nextMaterials = [...subjectMaterials, ...lectureMaterials];
        setMaterials(nextMaterials);
        setMaterialIncluded((current) => {
          const next = { ...current };
          nextMaterials.forEach((material) => {
            const key = `${material.scope}:${material.id}`;
            if (next[key] == null) next[key] = true;
          });
          return next;
        });
      })
      .catch((err) => {
        if (!cancelled) setMaterialError(err.message || "Could not load course materials.");
      })
      .finally(() => {
        if (!cancelled) setMaterialsLoading(false);
      });
    return () => { cancelled = true; };
  }, [activeSubjectId, activeLectureId, materialsRefreshToken]);

  const selectedSet = useMemo(
    () => questionSets.find((item) => String(item.id) === String(selectedSetId)) || questionSets[0] || null,
    [questionSets, selectedSetId],
  );
  const content = selectedSet?.content || {};
  const groups = content.questions || {};
  const currentQuestions = Array.isArray(groups[activeType]) ? groups[activeType] : [];
  const transcriptCount = transcript.filter((entry) => typeof entry?.text === "string" && entry.text.trim()).length;
  const totalCount = counts.mcq_count + counts.short_answer_count + counts.brief_answer_count;
  const selectedMaterials = includeMaterials
    ? materials.filter((material) => materialIncluded[`${material.scope}:${material.id}`] !== false).map((material) => {
        const key = `${material.scope}:${material.id}`;
        return {
          scope: material.scope,
          material_id: Number(material.id),
          category: materialCategories[key] || "study_material",
        };
      })
    : [];

  const handleGenerate = async (event) => {
    event.preventDefault();
    if (!activeLectureId || isCaptureActive || generating || totalCount <= 0 || totalCount > 30) return;
    const requestId = generationIdRef.current + 1;
    generationIdRef.current = requestId;
    setGenerating(true);
    setError("");
    try {
      const created = await api.generateLectureQuestionSet(activeLectureId, {
        ...counts,
        focus_topic: focusTopic.trim(),
        material_sources: selectedMaterials,
      });
      if (requestId !== generationIdRef.current) return;
      setQuestionSets((current) => [created, ...current.filter((item) => item.id !== created.id)]);
      setSelectedSetId(String(created.id));
      setAnswers({});
      setCheckedAnswers({});
      setRevealedAnswers({});
    } catch (err) {
      if (requestId === generationIdRef.current) {
        setError(err.message || "Question generation failed. Please try again.");
      }
    } finally {
      if (requestId === generationIdRef.current) setGenerating(false);
    }
  };

  const setCount = (field, value) => {
    const parsed = Number(value);
    setCounts((current) => ({ ...current, [field]: Number.isFinite(parsed) ? parsed : 0 }));
  };

  const questionKey = (question) => `${selectedSet?.id}:${question.id}`;

  return (
    <div className="questions-scroll">
      <div className="questions-content">
        <header className="questions-header">
          <div className="questions-title-lockup">
            <span className="questions-title-icon"><GraduationCap size={19} /></span>
            <div>
              <div className="questions-title-row">
                <h2>Important Questions &amp; Answers</h2>
                <span className="questions-grounding-badge"><Sparkles size={12} /> Evidence guided</span>
              </div>
              <p>Practice concepts from {activeLectureTitle || "this lecture"}, with cited course sources and clear provenance.</p>
            </div>
          </div>
          {questionSets.length > 0 && (
            <label className="questions-saved-select">
              <span>Saved set</span>
              <select value={selectedSetId} onChange={(event) => {
                setSelectedSetId(event.target.value);
                setAnswers({});
                setCheckedAnswers({});
                setRevealedAnswers({});
              }}>
                {questionSets.map((item) => (
                  <option key={item.id} value={String(item.id)}>
                    {formatCreatedAt(item.created_at)}
                  </option>
                ))}
              </select>
            </label>
          )}
        </header>

        <form className="questions-generator" onSubmit={handleGenerate}>
          <div className="questions-generator-heading">
            <div><h3>Build a practice set</h3><p>Choose question types and classify the course files below.</p></div>
            <button className="btn btn-primary" type="submit" disabled={
              generating || loading || (includeMaterials && materialsLoading) || isCaptureActive || isTranscriptLoading || transcriptCount === 0 || totalCount <= 0 || totalCount > 30
            }>
              <RefreshCw size={14} className={generating ? "spin" : ""} />
              {generating ? "Generating questions…" : questionSets.length ? "Generate new set" : "Generate questions"}
            </button>
          </div>

          <label className="questions-focus-field">
            <span>Focus topic <small>(optional)</small></span>
            <input value={focusTopic} maxLength={300} onChange={(event) => setFocusTopic(event.target.value)} placeholder="e.g. heap sort, key definitions, exam topics" />
          </label>

          <div className="questions-count-grid">
            {QUESTION_TYPES.map((type) => (
              <label key={type.id}>
                <span>{type.label}</span>
                <select value={counts[type.field]} onChange={(event) => setCount(type.field, event.target.value)}>
                  {[0, 2, 5, 8, 10, 15, 20].map((count) => <option key={count} value={count}>{count}{count === 0 ? " (skip)" : ""}</option>)}
                </select>
              </label>
            ))}
            <div className={`questions-total-count ${totalCount > 30 ? "over-limit" : ""}`}>{totalCount} / 30 questions</div>
          </div>
          <p className="questions-answer-guidance">Short answers are designed for 1–3 sentences. Brief answers aim for 3–6 sentences or structured points.</p>

          <div className="questions-material-heading">
            <label className="questions-material-toggle">
              <input type="checkbox" checked={includeMaterials} onChange={(event) => setIncludeMaterials(event.target.checked)} />
              <span>Include relevant uploaded course materials</span>
            </label>
          <span>File categories are used for this set only and do not change uploaded files.</span>
          </div>
          {materialError && <div className="questions-material-error">{materialError} Transcript-only practice can still be generated.</div>}
          {materialsLoading && <div className="questions-material-empty">Loading course materials…</div>}
          {!materialsLoading && includeMaterials && materials.length === 0 && !materialError && (
            <div className="questions-material-empty">No uploaded files for this subject or lecture. Questions will use the transcript and labeled supplementary AI knowledge.</div>
          )}
          {!materialsLoading && includeMaterials && materials.length > 0 && (
            <div className="questions-material-list">
              {materials.map((material) => {
                const key = `${material.scope}:${material.id}`;
                return (
                  <div className="questions-material-row" key={key}>
                    <label className="questions-material-select">
                      <input
                        type="checkbox"
                        checked={materialIncluded[key] !== false}
                        disabled={!includeMaterials}
                        onChange={(event) => setMaterialIncluded((current) => ({ ...current, [key]: event.target.checked }))}
                        aria-label={`Include ${material.file_name}`}
                      />
                      <span className="questions-material-file"><FileText size={14} /> <strong>{material.file_name}</strong><small>{material.parent_label}</small></span>
                    </label>
                    <label className="questions-material-category">
                      <span className="sr-only">Classify {material.file_name}</span>
                      <select
                        value={materialCategories[key] || "study_material"}
                        disabled={!includeMaterials || materialIncluded[key] === false}
                        onChange={(event) => setMaterialCategories((current) => ({ ...current, [key]: event.target.value }))}
                      >
                        {MATERIAL_CATEGORIES.map((category) => <option key={category.value} value={category.value}>{category.label}</option>)}
                      </select>
                    </label>
                  </div>
                );
              })}
            </div>
          )}
          {isCaptureActive && <p className="questions-capture-note">Stop the lecture before creating a set so the latest transcript is included.</p>}
        </form>

        {error && <ErrorMessage>{error}</ErrorMessage>}
        {loading && <div className="questions-loading">Loading saved question sets…</div>}
        {isTranscriptLoading && !loading && <div className="questions-loading">Loading the lecture transcript…</div>}
        {!isTranscriptLoading && transcriptCount === 0 && !loading && (
          <div className="questions-empty-state"><BookOpen size={23} /><h3>No lecture transcript yet</h3><p>Record a lecture first. You can then generate a question bank from its transcript and selected course files.</p></div>
        )}

        {selectedSet && (
          <section className="questions-study-area">
            <div className="questions-study-heading">
              <div><h3>Your question bank</h3><p>{selectedSet.source_entry_count} transcript entries in this saved snapshot</p></div>
              {selectedSet.created_at && <span>{formatCreatedAt(selectedSet.created_at)}</span>}
            </div>
            <div className="questions-type-tabs" role="tablist" aria-label="Question types">
              {QUESTION_TYPES.map((type) => (
                <button type="button" role="tab" aria-selected={activeType === type.id} className={activeType === type.id ? "active" : ""} key={type.id} onClick={() => setActiveType(type.id)}>
                  {type.label}<span>{groups[type.id]?.length || 0}</span>
                </button>
              ))}
            </div>
            <div className="questions-provenance-note"><HelpCircle size={14} /><span>Priority reflects the supporting evidence. Source labels identify the transcript, lecturer emphasis, selected file category, or supplementary AI knowledge; they are not exam predictions.</span></div>
            {currentQuestions.length === 0 ? (
              <div className="questions-empty-state compact"><HelpCircle size={21} /><h3>No questions in this category</h3><p>Choose another question type or generate a new set with a non-zero count for this type.</p></div>
            ) : (
              <div className="questions-card-list">
                {currentQuestions.map((question) => {
                  const key = questionKey(question);
                  return (
                    <QuestionCard
                      key={key}
                      question={question}
                      sources={content.sources || {}}
                      onShowEvidence={onShowEvidence}
                      selectedOption={answers[key]}
                      isChecked={Boolean(checkedAnswers[key])}
                      onSelectOption={(option) => setAnswers((current) => ({ ...current, [key]: option }))}
                      onCheckOption={() => setCheckedAnswers((current) => ({ ...current, [key]: true }))}
                      showAnswer={Boolean(revealedAnswers[key])}
                      onToggleAnswer={() => setRevealedAnswers((current) => ({ ...current, [key]: !current[key] }))}
                    />
                  );
                })}
              </div>
            )}
          </section>
        )}

        {!loading && questionSets.length === 0 && transcriptCount > 0 && !error && (
          <div className="questions-empty-state"><GraduationCap size={23} /><h3>Make this lecture exam ready</h3><p>Generate an evidence-linked mix of multiple-choice, short-answer, and brief-answer practice.</p></div>
        )}
      </div>
    </div>
  );
}
