import { useState } from "react";
import { Plus, Search, HelpCircle, Settings, FolderPlus, Check, X, ChevronRight } from "lucide-react";

function formatDuration(seconds) {
  if (!seconds) return "—";
  if (seconds < 60) return `${seconds}s`;
  return `${Math.round(seconds / 60)} min`;
}

export default function Sidebar({
  subjects,
  activeSubjectId,
  activeLectureId,
  onSelectSubject,
  onSelectLecture,
  onNewLecture,
  onNewSubject,
}) {
  const [isAddingSubject, setIsAddingSubject] = useState(false);
  const [newSubjectName, setNewSubjectName] = useState("");
  const [collapsedIds, setCollapsedIds] = useState(new Set());

  const submitNewSubject = () => {
    const name = newSubjectName.trim();
    if (name) onNewSubject(name);
    setNewSubjectName("");
    setIsAddingSubject(false);
  };

  const cancelNewSubject = () => {
    setNewSubjectName("");
    setIsAddingSubject(false);
  };

  const toggleCollapsed = (subjectId) => {
    setCollapsedIds((prev) => {
      const next = new Set(prev);
      if (next.has(subjectId)) next.delete(subjectId);
      else next.add(subjectId);
      return next;
    });
  };

  return (
    <aside className="sidebar">
      <div className="sidebar-brand">
        <span className="sidebar-brand-name">SmartLecture.Ai</span>
      </div>

      <button className="sidebar-new-btn" onClick={() => onNewLecture()}>
        <Plus size={15} strokeWidth={2.4} />
        New Lecture
      </button>

      <div className="sidebar-search">
        <Search size={13} />
        <span>Search lectures</span>
      </div>

      <div className="sidebar-subjects-header">
        <span>Subjects</span>
        <button className="sidebar-icon-btn" onClick={() => setIsAddingSubject(true)} title="New subject">
          <FolderPlus size={16} />
        </button>
      </div>

      {isAddingSubject && (
        <div className="sidebar-new-subject-row">
          <input
            autoFocus
            className="sidebar-new-subject-input"
            placeholder="Subject name…"
            value={newSubjectName}
            onChange={(e) => setNewSubjectName(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") submitNewSubject();
              if (e.key === "Escape") cancelNewSubject();
            }}
          />
          <button className="sidebar-icon-btn confirm" onClick={submitNewSubject} title="Create">
            <Check size={14} />
          </button>
          <button className="sidebar-icon-btn" onClick={cancelNewSubject} title="Cancel">
            <X size={14} />
          </button>
        </div>
      )}

      <div className="sidebar-lectures">
        {subjects.length === 0 && !isAddingSubject && (
          <div className="sidebar-empty">No subjects yet — create one to get started.</div>
        )}

        {subjects.map((subject) => {
          const isCollapsed = collapsedIds.has(subject.id);
          return (
            <div key={subject.id} className="sidebar-subject">
              <div
                className={`sidebar-subject-header ${activeSubjectId === subject.id ? "active" : ""}`}
                onClick={() => onSelectSubject(subject.id)}
              >
                <button
                  className={`sidebar-chevron-btn ${isCollapsed ? "collapsed" : ""}`}
                  onClick={(e) => {
                    e.stopPropagation();
                    toggleCollapsed(subject.id);
                  }}
                  title={isCollapsed ? "Expand" : "Collapse"}
                >
                  <ChevronRight size={14} />
                </button>
                <span className="sidebar-subject-name">{subject.name}</span>
                <button
                  className="sidebar-icon-btn"
                  onClick={(e) => {
                    e.stopPropagation();
                    onNewLecture(subject.id);
                  }}
                  title={`New lecture in ${subject.name}`}
                >
                  <Plus size={14} />
                </button>
              </div>

              {!isCollapsed && (
                <>
                  {subject.lectures.length === 0 && (
                    <div className="sidebar-subject-empty">No lectures yet</div>
                  )}

                  {subject.lectures.map((lec) => (
                    <div
                      key={lec.id}
                      className={`sidebar-lecture-item ${activeLectureId === lec.id ? "active" : ""}`}
                      onClick={() => onSelectLecture(subject.id, lec.id, lec.title)}
                    >
                      <span className="sidebar-lecture-title">{lec.title}</span>
                      <span className="sidebar-lecture-meta">{formatDuration(lec.duration_seconds)}</span>
                    </div>
                  ))}
                </>
              )}
            </div>
          );
        })}
      </div>

      <div className="sidebar-footer">
        <div className="sidebar-footer-link">
          <HelpCircle size={15} />
          Help
        </div>
        <div className="sidebar-footer-link">
          <Settings size={15} />
          Settings
        </div>
        <div className="sidebar-account">
          <div className="sidebar-account-avatar">P</div>
          <div>
            <div className="sidebar-account-name">Parth Ghom</div>
            <div className="sidebar-account-email">parth.1251070216@vit.edu</div>
          </div>
        </div>
      </div>
    </aside>
  );
}