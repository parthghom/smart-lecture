import { useEffect, useRef, useState } from "react";
import { UploadCloud, FileText, FileCode, Download, Trash2, X, Folder } from "lucide-react";
import { api } from "../api";

const CODE_TYPES = new Set(["HTML", "CSS", "JS", "JSX"]);

function FileIcon({ type }) {
  return CODE_TYPES.has(type) ? <FileCode size={16} /> : <FileText size={16} />;
}

function MaterialRow({ material, onDelete, isDeleting }) {
  return (
    <div className="upload-item">
      <div className="upload-item-icon">
        <FileIcon type={material.file_type} />
      </div>
      <div className="upload-item-info">
        <div className="upload-item-name">{material.file_name}</div>
        <div className="upload-item-meta">{material.file_type}</div>
      </div>
      <div className="upload-item-actions">
        <a
          className="upload-item-download"
          href={material.file_url}
          target="_blank"
          rel="noreferrer"
          title="Download"
          aria-label={`Download ${material.file_name}`}
        >
          <Download size={14} />
        </a>
        <button
          type="button"
          className="upload-item-delete"
          onClick={onDelete}
          disabled={isDeleting}
          title={isDeleting ? "Deleting…" : "Delete material"}
          aria-label={`Delete ${material.file_name}`}
        >
          <Trash2 size={14} />
        </button>
      </div>
    </div>
  );
}

export default function UploadsPanel({ expanded, onToggle, activeSubjectId, activeLectureId, refreshToken }) {
  const [panelData, setPanelData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [uploadingSubjectFile, setUploadingSubjectFile] = useState(false);
  const [deletingMaterialKey, setDeletingMaterialKey] = useState(null);
  const subjectFileInputRef = useRef(null);
  const lectureRefs = useRef({});

  const totalCount =
    (panelData?.subject_materials?.length || 0) +
    (panelData?.lectures?.reduce((sum, l) => sum + l.materials.length, 0) || 0);

  useEffect(() => {
    if (!expanded || !activeSubjectId) return;
    setLoading(true);
    api
      .getMaterialsPanel(activeSubjectId)
      .then(setPanelData)
      .catch((err) => console.error("Failed to load materials panel:", err))
      .finally(() => setLoading(false));
  }, [expanded, activeSubjectId, refreshToken]);

  useEffect(() => {
    if (!expanded || !panelData || !activeLectureId) return;
    const node = lectureRefs.current[activeLectureId];
    if (node) node.scrollIntoView({ block: "start" });
  }, [expanded, panelData, activeLectureId]);

  const handleSubjectFilePick = async (e) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file || !activeSubjectId) return;
    setUploadingSubjectFile(true);
    try {
      await api.uploadSubjectMaterial(activeSubjectId, file);
      const fresh = await api.getMaterialsPanel(activeSubjectId);
      setPanelData(fresh);
    } catch (err) {
      console.error("Subject material upload failed:", err);
      alert("Upload failed — check backend logs.");
    } finally {
      setUploadingSubjectFile(false);
    }
  };

  const handleDeleteMaterial = async (scope, parentId, material) => {
    const confirmed = window.confirm(
      `Delete “${material.file_name}” from ${scope === "subject" ? "this subject" : "this lecture"}? This removes the uploaded file.`,
    );
    if (!confirmed) return;

    const materialKey = `${scope}:${material.id}`;
    setDeletingMaterialKey(materialKey);
    try {
      if (scope === "subject") {
        await api.deleteSubjectMaterial(parentId, material.id);
      } else {
        await api.deleteLectureMaterial(parentId, material.id);
      }
    } catch (err) {
      console.error("Material deletion failed:", err);
      alert(err.message || "Could not delete this material. Please try again.");
      setDeletingMaterialKey(null);
      return;
    }

    // The delete request succeeded, so remove the item from the current panel
    // immediately. Avoid a second request whose failure could incorrectly tell
    // the user that deletion failed after the file was already removed.
    setPanelData((current) => {
      if (!current) return current;
      if (scope === "subject") {
        return {
          ...current,
          subject_materials: current.subject_materials.filter(
            (item) => item.id !== material.id,
          ),
        };
      }
      return {
        ...current,
        lectures: current.lectures.map((lecture) =>
          lecture.id === parentId
            ? {
                ...lecture,
                materials: lecture.materials.filter((item) => item.id !== material.id),
              }
            : lecture,
        ),
      };
    });
    setDeletingMaterialKey(null);
  };

  if (!expanded) {
    return (
      <button className="uploads-toggle-btn" onClick={() => onToggle(true)} title="Course materials">
        <Folder size={17} />
        {totalCount > 0 && <span className="uploads-toggle-badge">{totalCount}</span>}
      </button>
    );
  }

  if (!activeSubjectId) {
    return (
      <aside className="uploads-panel">
        <div className="uploads-panel-inner">
          <div className="uploads-panel-header">
            <div className="uploads-header">Course Materials</div>
            <button className="uploads-collapse-btn" onClick={() => onToggle(false)} title="Close">
              <X size={14} />
            </button>
          </div>
          <div className="uploads-subtext">Select a subject to see its materials.</div>
        </div>
      </aside>
    );
  }

  return (
    <aside className="uploads-panel">
      <div className="uploads-panel-inner">
        <div className="uploads-panel-header">
          <div className="uploads-header">Course Materials</div>
          <button className="uploads-collapse-btn" onClick={() => onToggle(false)} title="Close">
            <X size={14} />
          </button>
        </div>

        {loading && <div className="uploads-subtext">Loading…</div>}

        {!loading && panelData && (
          <>
            <div className="materials-section">
              <div className="materials-section-header">
                <span className="materials-section-title">Subject Uploads</span>
              </div>
              <div className="materials-section-subtext">
                Syllabus, Reference Books, resources that applies to the whole subject.
              </div>

              <button
                className="materials-upload-btn"
                onClick={() => subjectFileInputRef.current?.click()}
                disabled={uploadingSubjectFile}
              >
                <UploadCloud size={14} />
                {uploadingSubjectFile ? "Uploading…" : "Upload Subject Material"}
              </button>
              <input ref={subjectFileInputRef} type="file" hidden onChange={handleSubjectFilePick} />

              {panelData.subject_materials.length === 0 && (
                <div className="materials-empty">No subject material uploaded yet</div>
              )}

              <div className="uploads-list">
                {panelData.subject_materials.map((m) => (
                  <MaterialRow
                    key={`subject:${m.id}`}
                    material={m}
                    onDelete={() => handleDeleteMaterial("subject", activeSubjectId, m)}
                    isDeleting={deletingMaterialKey === `subject:${m.id}`}
                  />
                ))}
              </div>
            </div>

            {panelData.lectures.map((lec) => (
              <div
                key={lec.id}
                className="materials-section"
                ref={(node) => {
                  lectureRefs.current[lec.id] = node;
                }}
              >
                <div className="materials-section-header">
                  <span className="materials-section-title">{lec.title} Uploads</span>
                </div>

                {lec.materials.length === 0 && (
                  <div className="materials-empty">No files uploaded for this lecture yet</div>
                )}

                <div className="uploads-list">
                  {lec.materials.map((m) => (
                    <MaterialRow
                      key={`lecture:${m.id}`}
                      material={m}
                      onDelete={() => handleDeleteMaterial("lecture", lec.id, m)}
                      isDeleting={deletingMaterialKey === `lecture:${m.id}`}
                    />
                  ))}
                </div>
              </div>
            ))}
          </>
        )}
      </div>
    </aside>
  );
}
