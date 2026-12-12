import { lazy, Suspense, useState, useEffect, useCallback, useRef } from "react";
import { FileText, HelpCircle, PanelLeft, Sparkles } from "lucide-react";
import { useTranscriptSocket } from "./hooks/useTranscriptSocket";
import { api } from "./api";
import { useAuth } from "./auth/AuthProvider";
import { getDisplayName } from "./lib/displayName";
import LandingPage from "./pages/LandingPage";
import Sidebar from "./components/Sidebar";
import TopBar from "./components/TopBar";
import TranscriptPanel from "./components/TranscriptPanel";
import SmartNotesPanel from "./components/SmartNotesPanel";
import UploadsPanel from "./components/UploadsPanel";
import ConfirmModal from "./components/ConfirmModal";
import TeacherEnrollmentDialog from "./components/TeacherEnrollmentDialog";

const QuestionsPanel = lazy(() => import("./components/QuestionsPanel"));

function App() {
  const { loading, session, signOut, user } = useAuth();

  const [subjects, setSubjects] = useState([]);
  const [activeSubjectId, setActiveSubjectId] = useState(null);
  const [activeLectureId, setActiveLectureId] = useState(null);
  const [activeLectureTitle, setActiveLectureTitle] = useState("");
  const [uploadsExpanded, setUploadsExpanded] = useState(false);
  const [materialsRefreshToken, setMaterialsRefreshToken] = useState(0);
  const [workspaceView, setWorkspaceView] = useState("transcript");
  const [audioSource, setAudioSource] = useState("tab");
  const [highlightedEvidenceId, setHighlightedEvidenceId] = useState(null);
  const [teacherVoiceSubject, setTeacherVoiceSubject] = useState(null);

  const [modalConfig, setModalConfig] = useState({
    isOpen: false,
    title: "",
    message: "",
    onConfirm: () => {},
  });

  const closeModal = () => {
    setModalConfig((prev) => ({ ...prev, isOpen: false }));
  };

  // Sidebar visibility is DERIVED from two independent flags, matching a
  // standard hover-to-peek / click-to-pin dock pattern:
  //   - pinned:   true once the user has explicitly clicked it open.
  //               Stays open regardless of hover until clicked again.
  //   - hovering: true only while the cursor is actually over the fixed
  //               toggle button OR the open sidebar panel itself.
  // sidebarOpen = pinned || hovering. Clicking to CLOSE also force-clears
  // hovering immediately, so a cursor left sitting on the button (which
  // never moves position) doesn't keep it open — it only reopens once
  // the user genuinely moves the mouse away and back.
  const [pinned, setPinned] = useState(true);
  const [hovering, setHovering] = useState(false);
  const sidebarOpen = pinned || hovering;

  const handleToggleClick = () => {
    setPinned((prevPinned) => {
      const next = !prevPinned;
      if (!next) setHovering(false); // closing via click always wins, immediately
      return next;
    });
  };

  const handleHoverEnter = () => setHovering(true);
  const handleHoverLeave = () => setHovering(false);

  const {
    phase,
    status,
    transcript,
    transcriptLectureId,
    isTranscriptLoading,
    isCaptureActive,
    canStart,
    canStop,
    startLecture,
    stopLecture,
    loadLecture,
    resetTranscript,
  } = useTranscriptSocket();

  const transcriptIsLoading =
    !!activeLectureId &&
    (isTranscriptLoading || transcriptLectureId !== activeLectureId);

  // Single source of truth for the displayed name, shared with the sidebar.
  const displayName = getDisplayName(user);

  const refreshSubjects = useCallback(async () => {
    const data = await api.getSubjects();
    setSubjects(data);
    return data;
  }, []);

  // Safety net for a user switch that does not go through handleLogout (e.g.
  // the session is replaced directly). Any change of user id drops every piece
  // of user-specific state before the new user's data is fetched, so User B can
  // never inherit User A's subjects, selection, or transcript.
  const currentUserId = session?.user?.id ?? null;
  const lastUserIdRef = useRef(currentUserId);
  useEffect(() => {
    if (lastUserIdRef.current === currentUserId) return;
    lastUserIdRef.current = currentUserId;
    setSubjects([]);
    setActiveSubjectId(null);
    setActiveLectureId(null);
    setActiveLectureTitle("");
    setUploadsExpanded(false);
    setMaterialsRefreshToken(0);
    setWorkspaceView("transcript");
    setHighlightedEvidenceId(null);
    resetTranscript();
  }, [currentUserId, resetTranscript]);

  useEffect(() => {
    if (!session) return;
    refreshSubjects().catch((err) => console.error("Failed to load subjects:", err));
  }, [refreshSubjects, session]);

  useEffect(() => {
    if (session && !isCaptureActive) loadLecture(activeLectureId);
  }, [activeLectureId, isCaptureActive, loadLecture, session]);

  const handleSelectSubject = (subjectId) => {
    if (isCaptureActive) return;
    setActiveSubjectId(subjectId);
  };

  const handleSelectLecture = (subjectId, lectureId, title) => {
    if (isCaptureActive) return;
    setActiveSubjectId(subjectId);
    setActiveLectureId(lectureId);
    setActiveLectureTitle(title);
    setWorkspaceView("transcript");
    setHighlightedEvidenceId(null);
  };

  const handleNewLecture = async (subjectId) => {
    if (isCaptureActive) return;
    let targetSubjectId = subjectId || activeSubjectId;

    if (!targetSubjectId) {
      if (subjects.length === 1) {
        targetSubjectId = subjects[0].id;
      } else if (subjects.length === 0) {
        alert("Create a subject first using the folder-plus icon in the sidebar.");
        return;
      } else {
        alert("Select a subject in the sidebar first, then use its + button to add a lecture.");
        return;
      }
    }

    const lecture = await api.createLecture(targetSubjectId, "");
    await refreshSubjects();
    setActiveSubjectId(targetSubjectId);
    setActiveLectureId(lecture.id);
    setActiveLectureTitle(lecture.title);
    setWorkspaceView("transcript");
    setHighlightedEvidenceId(null);
  };

  const handleNewSubject = async (name) => {
    if (isCaptureActive || !name || !name.trim()) return;
    const created = await api.createSubject(name.trim());
    await refreshSubjects();
    setActiveSubjectId(created.id);
  };

  const handleRenameLecture = async (lectureId, newTitle) => {
    if (isCaptureActive) return;
    await api.renameLecture(lectureId, newTitle);
    await refreshSubjects();
    if (lectureId === activeLectureId) {
      setActiveLectureTitle(newTitle);
    }
  };

  const handleRenameSubject = async (subjectId, newName) => {
    if (isCaptureActive) return;
    await api.renameSubject(subjectId, newName);
    await refreshSubjects();
  };

  const handleManageTeacherVoice = (subject) => {
    if (isCaptureActive) return;
    setTeacherVoiceSubject(subject);
  };

  const handleDeleteLectureClick = (lec) => {
    if (isCaptureActive) return;
    setModalConfig({
      isOpen: true,
      title: "Delete Lecture",
      message: `Are you sure you want to delete "${lec.title}"? This will delete its transcript, Smart Notes versions, and course material files. This action cannot be undone.`,
      onConfirm: async () => {
        closeModal();
        try {
          await api.deleteLecture(lec.id);
          if (activeLectureId === lec.id) {
            setActiveLectureId(null);
            setActiveLectureTitle("");
            setWorkspaceView("transcript");
            setHighlightedEvidenceId(null);
          }
          await refreshSubjects();
        } catch (err) {
          console.error("Failed to delete lecture:", err);
          alert("Failed to delete lecture.");
        }
      },
    });
  };

  const handleDeleteSubjectClick = (sub) => {
    if (isCaptureActive) return;
    setModalConfig({
      isOpen: true,
      title: "Delete Subject",
      message: `Are you sure you want to delete the subject "${sub.name}"? This will also delete ALL lectures, transcripts, Smart Notes versions, and course material files belonging to this subject. This action cannot be undone.`,
      onConfirm: async () => {
        closeModal();
        try {
          await api.deleteSubject(sub.id);
          if (activeSubjectId === sub.id) {
            setActiveSubjectId(null);
            setActiveLectureId(null);
            setActiveLectureTitle("");
          } else {
            const belonged = sub.lectures?.some((l) => l.id === activeLectureId);
            if (belonged) {
              setActiveLectureId(null);
              setActiveLectureTitle("");
            }
          }
          setWorkspaceView("transcript");
          setHighlightedEvidenceId(null);
          await refreshSubjects();
        } catch (err) {
          console.error("Failed to delete subject:", err);
          alert("Failed to delete subject.");
        }
      },
    });
  };

  const handleStart = async () => {
    if (!activeLectureId) {
      alert("Open a subject and create a lecture first, then hit Start.");
      return;
    }
    if (!canStart) return;
    setWorkspaceView("transcript");
    setHighlightedEvidenceId(null);
    await startLecture(activeLectureId, audioSource);
  };

  const handleStop = async () => {
    await stopLecture();
    try {
      await refreshSubjects();
    } catch (err) {
      console.error("Failed to refresh lecture duration:", err);
    }
  };

  const handleShowEvidence = (evidenceId) => {
    setHighlightedEvidenceId(evidenceId);
    setWorkspaceView("transcript");
  };

  const handleLogout = async () => {
    // Finish or cancel any in-flight capture before revoking its auth session.
    // Calling unconditionally also covers the brief frame before phase state
    // catches up with the hook's synchronous duplicate-start guard.
    await stopLecture();
    await signOut();
    setSubjects([]);
    setActiveSubjectId(null);
    setActiveLectureId(null);
    setActiveLectureTitle("");
    setUploadsExpanded(false);
    setMaterialsRefreshToken(0);
    setWorkspaceView("transcript");
    setHighlightedEvidenceId(null);
    // Transcript lives in useTranscriptSocket, so it must be cleared explicitly
    // or the next user would briefly see the previous user's transcript.
    resetTranscript();
  };

  if (loading) {
    return (
      <div className="auth-screen">
        <div className="auth-card">
          <p className="auth-subtitle">Loading…</p>
        </div>
      </div>
    );
  }

  if (!session) {
    return <LandingPage />;
  }

  return (
    <div className={`app-shell ${sidebarOpen ? "" : "sidebar-collapsed"}`}>
      <button
        className="sidebar-toggle-fixed"
        onMouseEnter={handleHoverEnter}
        onMouseLeave={handleHoverLeave}
        onClick={handleToggleClick}
        title={pinned ? "Collapse sidebar" : "Expand sidebar"}
      >
        <PanelLeft size={16} strokeWidth={2} />
      </button>

      <div
        className={`sidebar-wrapper ${sidebarOpen ? "" : "collapsed"}`}
        onMouseEnter={handleHoverEnter}
        onMouseLeave={handleHoverLeave}
      >
        <Sidebar
          subjects={subjects}
          activeSubjectId={activeSubjectId}
          activeLectureId={activeLectureId}
          onSelectSubject={handleSelectSubject}
          onSelectLecture={handleSelectLecture}
          onNewLecture={handleNewLecture}
          onNewSubject={handleNewSubject}
          onRenameLecture={handleRenameLecture}
          onRenameSubject={handleRenameSubject}
          onManageTeacherVoice={handleManageTeacherVoice}
          onDeleteSubject={handleDeleteSubjectClick}
          onDeleteLecture={handleDeleteLectureClick}
          isCaptureActive={isCaptureActive}
          onLogout={handleLogout}
          userEmail={user?.email}
        />
      </div>

      <div className="main-panel">
        <div className="main-column">
          <TopBar
            title={activeLectureTitle || "Select or start a lecture"}
            status={status}
            phase={phase}
            audioSource={audioSource}
            onAudioSourceChange={setAudioSource}
            isCaptureActive={isCaptureActive}
            canStart={canStart && !!activeLectureId}
            canStop={canStop}
            onStart={handleStart}
            onStop={handleStop}
          />
          {activeLectureId && (
            <div className="workspace-tabs" role="tablist" aria-label="Lecture workspace">
              <button
                type="button"
                role="tab"
                aria-selected={workspaceView === "transcript"}
                className={workspaceView === "transcript" ? "active" : ""}
                onClick={() => setWorkspaceView("transcript")}
              >
                <FileText size={14} />
                Transcript
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={workspaceView === "notes"}
                className={workspaceView === "notes" ? "active" : ""}
                onClick={() => setWorkspaceView("notes")}
                disabled={isCaptureActive}
                title={isCaptureActive ? "Stop capture before opening Smart Notes" : "Smart Notes"}
              >
                <Sparkles size={14} />
                Smart Notes
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={workspaceView === "questions"}
                className={workspaceView === "questions" ? "active" : ""}
                onClick={() => setWorkspaceView("questions")}
                disabled={isCaptureActive}
                title={isCaptureActive ? "Stop capture before opening Questions" : "Questions"}
              >
                <HelpCircle size={14} />
                Questions
              </button>
            </div>
          )}

          {workspaceView === "questions" && activeLectureId ? (
            <Suspense fallback={<div className="questions-loading">Opening Questions…</div>}>
              <QuestionsPanel
                activeLectureId={activeLectureId}
                activeSubjectId={activeSubjectId}
                activeLectureTitle={activeLectureTitle}
                transcript={transcriptLectureId === activeLectureId ? transcript : []}
                isTranscriptLoading={transcriptIsLoading}
                isCaptureActive={isCaptureActive}
                materialsRefreshToken={materialsRefreshToken}
                onShowEvidence={handleShowEvidence}
              />
            </Suspense>
          ) : workspaceView === "notes" && activeLectureId ? (
            <SmartNotesPanel
              activeLectureId={activeLectureId}
              transcript={transcript}
              isCaptureActive={isCaptureActive}
              onShowEvidence={handleShowEvidence}
            />
          ) : (
            <TranscriptPanel
              transcript={transcript}
              isTranscriptLoading={transcriptIsLoading}
              canStart={canStart}
              isCaptureActive={isCaptureActive}
              hasActiveLecture={!!activeLectureId}
              activeLectureId={activeLectureId}
              onStart={handleStart}
              onOpenNotes={() => setWorkspaceView("notes")}
              onOpenUploads={setUploadsExpanded}
              onMaterialUploaded={() => setMaterialsRefreshToken((t) => t + 1)}
              userName={displayName}
              audioSource={audioSource}
              highlightedEvidenceId={highlightedEvidenceId}
            />
          )}
        </div>

        <UploadsPanel
          expanded={uploadsExpanded}
          onToggle={setUploadsExpanded}
          activeSubjectId={activeSubjectId}
          activeLectureId={activeLectureId}
          refreshToken={materialsRefreshToken}
        />
      </div>

      <ConfirmModal
        isOpen={modalConfig.isOpen}
        title={modalConfig.title}
        message={modalConfig.message}
        onConfirm={modalConfig.onConfirm}
        onCancel={closeModal}
      />
      {teacherVoiceSubject && (
        <TeacherEnrollmentDialog
          subject={teacherVoiceSubject}
          onClose={() => setTeacherVoiceSubject(null)}
        />
      )}
    </div>
  );
}


export default App;
