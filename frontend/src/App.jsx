import { useState, useEffect, useCallback } from "react";
import { PanelLeft } from "lucide-react";
import { useTranscriptSocket } from "./hooks/useTranscriptSocket";
import { api } from "./api";
import Sidebar from "./components/Sidebar";
import TopBar from "./components/TopBar";
import TranscriptPanel from "./components/TranscriptPanel";
import UploadsPanel from "./components/UploadsPanel";

function App() {
  const [subjects, setSubjects] = useState([]);
  const [activeSubjectId, setActiveSubjectId] = useState(null);
  const [activeLectureId, setActiveLectureId] = useState(null);
  const [activeLectureTitle, setActiveLectureTitle] = useState("");
  const [uploadsExpanded, setUploadsExpanded] = useState(false);
  const [materialsRefreshToken, setMaterialsRefreshToken] = useState(0);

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

  const { status, transcript, startLecture, stopLecture, loadLecture } = useTranscriptSocket();
  const isRecording = status === "Connected — listening...";

  const refreshSubjects = useCallback(async () => {
    const data = await api.getSubjects();
    setSubjects(data);
    return data;
  }, []);

  useEffect(() => {
    refreshSubjects().catch((err) => console.error("Failed to load subjects:", err));
  }, [refreshSubjects]);

  useEffect(() => {
    if (!isRecording) loadLecture(activeLectureId);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeLectureId]);

  const handleSelectSubject = (subjectId) => {
    setActiveSubjectId(subjectId);
  };

  const handleSelectLecture = (subjectId, lectureId, title) => {
    if (isRecording) return;
    setActiveSubjectId(subjectId);
    setActiveLectureId(lectureId);
    setActiveLectureTitle(title);
  };

  const handleNewLecture = async (subjectId) => {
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
  };

  const handleNewSubject = async (name) => {
    if (!name || !name.trim()) return;
    const created = await api.createSubject(name.trim());
    await refreshSubjects();
    setActiveSubjectId(created.id);
  };

  const handleStart = async () => {
    if (!activeLectureId) {
      alert("Open a subject and create a lecture first, then hit Start.");
      return;
    }
    startLecture(activeLectureId);
  };

  const handleStop = () => {
    stopLecture();
    setTimeout(refreshSubjects, 300);
  };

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
        />
      </div>

      <div className="main-panel">
        <div className="main-column">
          <TopBar
            title={activeLectureTitle || "Select or start a lecture"}
            status={status}
            isRecording={isRecording}
            onStart={handleStart}
            onStop={handleStop}
          />
          <TranscriptPanel
            transcript={transcript}
            isRecording={isRecording}
            hasActiveLecture={!!activeLectureId}
            activeLectureId={activeLectureId}
            onStart={handleStart}
            onOpenUploads={setUploadsExpanded}
            onMaterialUploaded={() => setMaterialsRefreshToken((t) => t + 1)}
          />
        </div>

        <UploadsPanel
          expanded={uploadsExpanded}
          onToggle={setUploadsExpanded}
          activeSubjectId={activeSubjectId}
          activeLectureId={activeLectureId}
          refreshToken={materialsRefreshToken}
        />
      </div>
    </div>
  );
}

export default App;