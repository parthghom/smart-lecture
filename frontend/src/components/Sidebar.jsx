import { useState } from "react";
import { Plus, Search, HelpCircle, Settings, FolderPlus, Check, X, ChevronRight, MoreHorizontal, LogOut } from "lucide-react";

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
  onRenameLecture,
  onRenameSubject,
  onManageTeacherVoice,
  onDeleteSubject,
  onDeleteLecture,
  isCaptureActive,
  onLogout,
  userEmail,
}) {
  const [isAddingSubject, setIsAddingSubject] = useState(false);
  const [newSubjectName, setNewSubjectName] = useState("");
  const [collapsedIds, setCollapsedIds] = useState(new Set());
  const [editingLectureId, setEditingLectureId] = useState(null);
  const [editDraftTitle, setEditDraftTitle] = useState("");
  
  const [editingSubjectId, setEditingSubjectId] = useState(null);
  const [editSubjectDraftName, setEditSubjectDraftName] = useState("");
  const [activeDropdown, setActiveDropdown] = useState(null); // { type: 'subject' | 'lecture', id: number }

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

  const startRename = (lec) => {
    if (isCaptureActive) return;
    setEditingLectureId(lec.id);
    setEditDraftTitle(lec.title);
  };

  const confirmRename = async () => {
    const trimmed = editDraftTitle.trim();
    if (!trimmed) return; // reject empty/whitespace
    await onRenameLecture(editingLectureId, trimmed);
    setEditingLectureId(null);
    setEditDraftTitle("");
  };

  const cancelRename = () => {
    setEditingLectureId(null);
    setEditDraftTitle("");
  };

  const startRenameSubject = (sub) => {
    if (isCaptureActive) return;
    setEditingSubjectId(sub.id);
    setEditSubjectDraftName(sub.name);
    setActiveDropdown(null);
  };

  const confirmRenameSubject = async () => {
    const trimmed = editSubjectDraftName.trim();
    if (!trimmed) return; // reject empty/whitespace
    await onRenameSubject(editingSubjectId, trimmed);
    setEditingSubjectId(null);
    setEditSubjectDraftName("");
  };

  const cancelRenameSubject = () => {
    setEditingSubjectId(null);
    setEditSubjectDraftName("");
  };

  const handleDropdownToggle = (e, type, id) => {
    e.stopPropagation();
    if (isCaptureActive) return;
    if (activeDropdown && activeDropdown.type === type && activeDropdown.id === id) {
      setActiveDropdown(null);
    } else {
      setActiveDropdown({ type, id });
    }
  };

  const triggerRenameLecture = (lec) => {
    startRename(lec);
    setActiveDropdown(null);
  };

  const triggerDeleteLecture = (lec) => {
    onDeleteLecture(lec);
    setActiveDropdown(null);
  };

  const triggerDeleteSubject = (sub) => {
    onDeleteSubject(sub);
    setActiveDropdown(null);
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
      {activeDropdown && (
        <div className="dropdown-backdrop" onClick={() => setActiveDropdown(null)} />
      )}
      <div className="sidebar-brand">
        <span className="sidebar-brand-name">SmartLecture.Ai</span>
      </div>

      <button className="sidebar-new-btn" onClick={() => onNewLecture()} disabled={isCaptureActive}>
        <Plus size={15} strokeWidth={2.4} />
        New Lecture
      </button>

      <div className="sidebar-search">
        <Search size={13} />
        <span>Search lectures</span>
      </div>

      <div className="sidebar-subjects-header">
        <span>Subjects</span>
        <button className="sidebar-icon-btn" onClick={() => setIsAddingSubject(true)} title="New subject" disabled={isCaptureActive}>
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
          const isEditingThisSubject = editingSubjectId === subject.id;
          return (
            <div key={subject.id} className="sidebar-subject">
              {isEditingThisSubject ? (
                <div className="sidebar-lecture-item editing sidebar-subject-editing">
                  <input
                    autoFocus
                    className="sidebar-new-subject-input"
                    value={editSubjectDraftName}
                    onChange={(e) => setEditSubjectDraftName(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter") confirmRenameSubject();
                      if (e.key === "Escape") cancelRenameSubject();
                    }}
                    onClick={(e) => e.stopPropagation()}
                  />
                  <button
                    className="sidebar-icon-btn confirm"
                    onClick={(e) => { e.stopPropagation(); confirmRenameSubject(); }}
                    title="Confirm rename"
                  >
                    <Check size={14} />
                  </button>
                  <button
                    className="sidebar-icon-btn"
                    onClick={(e) => { e.stopPropagation(); cancelRenameSubject(); }}
                    title="Cancel"
                  >
                    <X size={14} />
                  </button>
                </div>
              ) : (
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
                  
                  <div className="sidebar-dropdown-container">
                    <button
                      className={`sidebar-icon-btn subject-actions-btn ${
                        activeDropdown?.type === "subject" && activeDropdown?.id === subject.id ? "active" : ""
                      }`}
                      onClick={(e) => handleDropdownToggle(e, "subject", subject.id)}
                      title={isCaptureActive ? "Cannot perform actions while capture is active" : "Subject options"}
                      disabled={isCaptureActive}
                    >
                      <MoreHorizontal size={14} />
                    </button>
                    {activeDropdown?.type === "subject" && activeDropdown?.id === subject.id && (
                      <div className="sidebar-dropdown-menu" onClick={(e) => e.stopPropagation()}>
                        <button
                          className="dropdown-item"
                          onClick={() => {
                            onManageTeacherVoice(subject);
                            setActiveDropdown(null);
                          }}
                        >
                          Teacher voice setup
                        </button>
                        <button className="dropdown-item" onClick={() => startRenameSubject(subject)}>
                          Rename
                        </button>
                        <button className="dropdown-item destructive" onClick={() => triggerDeleteSubject(subject)}>
                          Delete
                        </button>
                      </div>
                    )}
                  </div>

                  <button
                    className="sidebar-icon-btn"
                    onClick={(e) => {
                      e.stopPropagation();
                      onNewLecture(subject.id);
                    }}
                    title={`New lecture in ${subject.name}`}
                    disabled={isCaptureActive}
                  >
                    <Plus size={14} />
                  </button>
                </div>
              )}

              {!isCollapsed && !isEditingThisSubject && (
                <>
                  {subject.lectures.length === 0 && (
                    <div className="sidebar-subject-empty">No lectures yet</div>
                  )}

                  {subject.lectures.map((lec) =>
                    editingLectureId === lec.id ? (
                      <div key={lec.id} className="sidebar-lecture-item editing">
                        <input
                          autoFocus
                          className="sidebar-new-subject-input"
                          value={editDraftTitle}
                          onChange={(e) => setEditDraftTitle(e.target.value)}
                          onKeyDown={(e) => {
                            if (e.key === "Enter") confirmRename();
                            if (e.key === "Escape") cancelRename();
                          }}
                          onClick={(e) => e.stopPropagation()}
                        />
                        <button
                          className="sidebar-icon-btn confirm"
                          onClick={(e) => { e.stopPropagation(); confirmRename(); }}
                          title="Confirm rename"
                        >
                          <Check size={14} />
                        </button>
                        <button
                          className="sidebar-icon-btn"
                          onClick={(e) => { e.stopPropagation(); cancelRename(); }}
                          title="Cancel"
                        >
                          <X size={14} />
                        </button>
                      </div>
                    ) : (
                      <div
                        key={lec.id}
                        className={`sidebar-lecture-item ${activeLectureId === lec.id ? "active" : ""}`}
                        onClick={() => onSelectLecture(subject.id, lec.id, lec.title)}
                      >
                        <span className="sidebar-lecture-title">{lec.title}</span>
                        <span className="sidebar-lecture-meta">{formatDuration(lec.duration_seconds)}</span>
                        
                        <div className="sidebar-dropdown-container">
                          <button
                            className={`sidebar-icon-btn lecture-actions-btn ${
                              activeDropdown?.type === "lecture" && activeDropdown?.id === lec.id ? "active" : ""
                            }`}
                            onClick={(e) => handleDropdownToggle(e, "lecture", lec.id)}
                            title={isCaptureActive ? "Cannot perform actions while capture is active" : "Lecture options"}
                            disabled={isCaptureActive}
                          >
                            <MoreHorizontal size={14} />
                          </button>
                          {activeDropdown?.type === "lecture" && activeDropdown?.id === lec.id && (
                            <div className="sidebar-dropdown-menu" onClick={(e) => e.stopPropagation()}>
                              <button className="dropdown-item" onClick={() => triggerRenameLecture(lec)}>
                                Rename
                              </button>
                              <button className="dropdown-item destructive" onClick={() => triggerDeleteLecture(lec)}>
                                Delete
                              </button>
                            </div>
                          )}
                        </div>
                      </div>
                    )
                  )}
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
          <div className="sidebar-account-avatar">
            {userEmail?.[0]?.toUpperCase() || "U"}
          </div>
          <div className="sidebar-account-meta">
            <div className="sidebar-account-email">{userEmail || "Signed in"}</div>
          </div>
          <button
            className="sidebar-icon-btn logout-btn"
            onClick={onLogout}
            title="Log out"
          >
            <LogOut size={15} />
          </button>
        </div>
      </div>
    </aside>
  );
}
