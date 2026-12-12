import { supabase } from "./lib/supabase";

const API_BASE = (
  import.meta.env.VITE_API_BASE_URL || "http://localhost:8000/api"
).replace(/\/$/, "");

async function authHeaders() {
  const { data } = await supabase.auth.getSession();
  const token = data.session?.access_token;
  return token ? { Authorization: `Bearer ${token}` } : {};
}

async function responseError(res, fallback) {
  try {
    const payload = await res.json();
    if (typeof payload?.detail === "string") return new Error(payload.detail);
  } catch {
    // The backend or proxy returned a non-JSON error page.
  }
  return new Error(`${fallback} (${res.status})`);
}

async function request(path, options = {}) {
  const res = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      ...(await authHeaders()),
      ...(options.headers || {}),
    },
  });
  if (!res.ok) {
    throw await responseError(res, `API ${path} failed`);
  }
  return res.json();
}

export const api = {
  getSubjects: () => request("/subjects"),
  createSubject: (name) =>
    request("/subjects", { method: "POST", body: JSON.stringify({ name }) }),
  createLecture: (subjectId, title) =>
    request(`/subjects/${subjectId}/lectures`, {
      method: "POST",
      body: JSON.stringify({ title }),
    }),
  getLecture: (lectureId) => request(`/lectures/${lectureId}`),
  getLectureNotes: (lectureId) => request(`/lectures/${lectureId}/notes`),
  generateLectureNotes: (lectureId) =>
    request(`/lectures/${lectureId}/notes/generate`, { method: "POST" }),
  getLectureQuestionSets: (lectureId) =>
    request(`/lectures/${lectureId}/questions`),
  generateLectureQuestionSet: (lectureId, options) =>
    request(`/lectures/${lectureId}/questions/generate`, {
      method: "POST",
      body: JSON.stringify(options),
    }),
  renameLecture: (lectureId, title) =>
    request(`/lectures/${lectureId}/title`, {
      method: "PATCH",
      body: JSON.stringify({ title }),
    }),
  updateLectureDuration: (lectureId, durationSeconds) =>
    request(`/lectures/${lectureId}/duration`, {
      method: "PATCH",
      body: JSON.stringify({ duration_seconds: durationSeconds }),
    }),
  renameSubject: (subjectId, name) =>
    request(`/subjects/${subjectId}/name`, {
      method: "PATCH",
      body: JSON.stringify({ name }),
    }),
  getTeacherVoice: (subjectId) =>
    request(`/subjects/${subjectId}/teacher-voice`),
  saveTeacherVoice: async (subjectId, recording, filename = "teacher-voice.webm") => {
    const formData = new FormData();
    formData.append("file", recording, filename);
    const res = await fetch(`${API_BASE}/subjects/${subjectId}/teacher-voice`, {
      method: "POST",
      headers: { ...(await authHeaders()) },
      body: formData,
    });
    if (!res.ok) throw await responseError(res, "Teacher voice enrollment failed");
    return res.json();
  },
  deleteTeacherVoice: (subjectId) =>
    request(`/subjects/${subjectId}/teacher-voice`, { method: "DELETE" }),
  deleteLecture: (lectureId) =>
    request(`/lectures/${lectureId}`, { method: "DELETE" }),
  deleteSubject: (subjectId) =>
    request(`/subjects/${subjectId}`, { method: "DELETE" }),

  getMaterialsPanel: (subjectId) =>
    request(`/subjects/${subjectId}/materials-panel`),

  uploadSubjectMaterial: async (subjectId, file) => {
    const formData = new FormData();
    formData.append("file", file);
    const res = await fetch(`${API_BASE}/subjects/${subjectId}/materials`, {
      method: "POST",
      headers: { ...(await authHeaders()) },
      body: formData,
    });
    if (!res.ok) throw await responseError(res, "Upload failed");
    return res.json();
  },

  uploadLectureMaterial: async (lectureId, file) => {
    const formData = new FormData();
    formData.append("file", file);
    const res = await fetch(`${API_BASE}/lectures/${lectureId}/materials`, {
      method: "POST",
      headers: { ...(await authHeaders()) },
      body: formData,
    });
    if (!res.ok) throw await responseError(res, "Upload failed");
    return res.json();
  },
  deleteSubjectMaterial: (subjectId, materialId) =>
    request(`/subjects/${subjectId}/materials/${materialId}`, { method: "DELETE" }),
  deleteLectureMaterial: (lectureId, materialId) =>
    request(`/lectures/${lectureId}/materials/${materialId}`, { method: "DELETE" }),
};
