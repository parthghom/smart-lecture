import { useEffect, useRef, useState } from "react";
import { Mic, Square, Trash2, Upload, X } from "lucide-react";
import { api } from "../api";

const MIN_RECORDING_SECONDS = 5;
const MAX_RECORDING_SECONDS = 25;
const MAX_UPLOAD_SECONDS = 60;
const MAX_UPLOAD_BYTES = 20 * 1024 * 1024;
const SUPPORTED_AUDIO_FILE = /\.(webm|wav|mp3|m4a|ogg|flac|aac)$/i;

function readAudioDuration(file) {
  return new Promise((resolve, reject) => {
    const objectUrl = URL.createObjectURL(file);
    const audio = document.createElement("audio");
    audio.preload = "metadata";
    audio.onloadedmetadata = () => {
      const duration = audio.duration;
      URL.revokeObjectURL(objectUrl);
      if (Number.isFinite(duration)) resolve(duration);
      else reject(new Error("Could not read the audio duration."));
    };
    audio.onerror = () => {
      URL.revokeObjectURL(objectUrl);
      reject(new Error("This audio file could not be opened. Try another file."));
    };
    audio.src = objectUrl;
  });
}

export default function TeacherEnrollmentDialog({ subject, onClose }) {
  const [profile, setProfile] = useState(null);
  const [isLoading, setIsLoading] = useState(true);
  const [isRecording, setIsRecording] = useState(false);
  const [isSaving, setIsSaving] = useState(false);
  const [recordingSeconds, setRecordingSeconds] = useState(0);
  const [recording, setRecording] = useState(null);
  const [recordingFilename, setRecordingFilename] = useState("");
  const [previewUrl, setPreviewUrl] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const recorderRef = useRef(null);
  const streamRef = useRef(null);
  const chunksRef = useRef([]);
  const recordingStartedAtRef = useRef(0);
  const timerRef = useRef(null);
  const previewUrlRef = useRef("");
  const fileInputRef = useRef(null);

  useEffect(() => {
    let cancelled = false;
    api.getTeacherVoice(subject.id)
      .then((result) => {
        if (!cancelled) setProfile(result);
      })
      .catch((err) => {
        if (!cancelled) setError(err.message || "Could not load teacher voice status.");
      })
      .finally(() => {
        if (!cancelled) setIsLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [subject.id]);

  useEffect(() => () => {
    if (timerRef.current) clearInterval(timerRef.current);
    if (recorderRef.current?.state === "recording") recorderRef.current.stop();
    streamRef.current?.getTracks().forEach((track) => track.stop());
    if (previewUrlRef.current) URL.revokeObjectURL(previewUrlRef.current);
  }, []);

  const clearPreview = () => {
    if (previewUrlRef.current) URL.revokeObjectURL(previewUrlRef.current);
    previewUrlRef.current = "";
    setPreviewUrl("");
  };

  const stopRecording = () => {
    if (recorderRef.current?.state === "recording") recorderRef.current.stop();
  };

  const startRecording = async () => {
    setError("");
    setNotice("");
    setRecording(null);
    setRecordingFilename("");
    clearPreview();

    if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) {
      setError("This browser cannot record audio. Please use a recent version of Chrome.");
      return;
    }

    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
      });
      streamRef.current = stream;

      const preferredMime = "audio/webm;codecs=opus";
      const options = MediaRecorder.isTypeSupported(preferredMime)
        ? { mimeType: preferredMime }
        : undefined;
      const recorder = new MediaRecorder(stream, options);
      chunksRef.current = [];
      recordingStartedAtRef.current = Date.now();
      recorderRef.current = recorder;

      recorder.ondataavailable = (event) => {
        if (event.data?.size) chunksRef.current.push(event.data);
      };
      recorder.onerror = () => {
        setError("Audio recording failed. Please try again.");
        setIsRecording(false);
        stream.getTracks().forEach((track) => track.stop());
      };
      recorder.onstop = () => {
        if (timerRef.current) clearInterval(timerRef.current);
        timerRef.current = null;
        stream.getTracks().forEach((track) => track.stop());
        streamRef.current = null;
        setIsRecording(false);

        const duration = Math.min(
          MAX_RECORDING_SECONDS,
          Math.round((Date.now() - recordingStartedAtRef.current) / 1000),
        );
        setRecordingSeconds(duration);
        if (duration < MIN_RECORDING_SECONDS) {
          setRecording(null);
          setError("Please record at least 5 seconds of speech.");
          return;
        }

        const blob = new Blob(chunksRef.current, {
          type: recorder.mimeType || "audio/webm",
        });
        setRecording(blob);
        const url = URL.createObjectURL(blob);
        previewUrlRef.current = url;
        setPreviewUrl(url);
        setNotice("Listen to the sample, then save it for this subject.");
      };

      recorder.start(250);
      setIsRecording(true);
      setRecordingSeconds(0);
      timerRef.current = setInterval(() => {
        const elapsed = Math.floor((Date.now() - recordingStartedAtRef.current) / 1000);
        setRecordingSeconds(elapsed);
        if (elapsed >= MAX_RECORDING_SECONDS) recorder.stop();
      }, 250);
    } catch (err) {
      streamRef.current?.getTracks().forEach((track) => track.stop());
      streamRef.current = null;
      setError(
        err?.name === "NotAllowedError"
          ? "Microphone access was blocked. Allow microphone access in your browser, then try again."
          : "Could not start the microphone. Check that it is connected and try again.",
      );
    }
  };

  const handleAudioFile = async (event) => {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;

    setError("");
    setNotice("");
    setRecording(null);
    setRecordingFilename("");
    clearPreview();

    if (!SUPPORTED_AUDIO_FILE.test(file.name)) {
      setError("Choose a WAV, MP3, M4A, WebM, OGG, FLAC, or AAC audio file.");
      return;
    }
    if (file.size > MAX_UPLOAD_BYTES) {
      setError("The audio file must be 20 MB or smaller.");
      return;
    }

    try {
      const duration = await readAudioDuration(file);
      if (duration < MIN_RECORDING_SECONDS) {
        setError("Please choose at least 5 seconds of clear speech.");
        return;
      }
      if (duration > MAX_UPLOAD_SECONDS) {
        setError("Please choose an audio file that is 1 minute or shorter.");
        return;
      }

      const url = URL.createObjectURL(file);
      previewUrlRef.current = url;
      setPreviewUrl(url);
      setRecording(file);
      setRecordingFilename(file.name);
      setRecordingSeconds(Math.ceil(duration));
      setNotice(`${file.name} is ready. Listen to the sample, then save it for this subject.`);
    } catch (err) {
      setError(err.message || "Could not read this audio file.");
    }
  };

  const saveRecording = async () => {
    if (!recording) return;
    setError("");
    setNotice("");
    setIsSaving(true);
    try {
      const result = await api.saveTeacherVoice(
        subject.id,
        recording,
        recordingFilename || "teacher-voice.webm",
      );
      setProfile(result);
      setRecording(null);
      setRecordingFilename("");
      clearPreview();
      setNotice("Teacher voice saved for this subject.");
    } catch (err) {
      setError(err.message || "Could not save the teacher voice sample.");
    } finally {
      setIsSaving(false);
    }
  };

  const resetEnrollment = async () => {
    if (!profile?.enrolled) return;
    const confirmed = window.confirm(
      `Remove the saved teacher voice for ${subject.name}? You can enroll again later.`,
    );
    if (!confirmed) return;
    setError("");
    setNotice("");
    try {
      await api.deleteTeacherVoice(subject.id);
      setProfile({ enrolled: false });
      setNotice("Saved teacher voice removed for this subject.");
    } catch (err) {
      setError(err.message || "Could not remove the saved teacher voice.");
    }
  };

  return (
    <div className="modal-backdrop" onClick={isRecording || isSaving ? undefined : onClose}>
      <section
        className="modal-container teacher-voice-modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="teacher-voice-title"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="teacher-voice-modal-heading">
          <div>
            <p className="teacher-voice-eyebrow">Subject setup</p>
            <h2 id="teacher-voice-title" className="modal-title">Teacher voice</h2>
            <p className="teacher-voice-subject">{subject.name}</p>
          </div>
          <button
            type="button"
            className="sidebar-icon-btn"
            onClick={onClose}
            disabled={isRecording || isSaving}
            aria-label="Close teacher voice setup"
          >
            <X size={18} />
          </button>
        </div>

        <p className="modal-message">
          Record the teacher alone for 5–25 seconds, or upload a clear audio file up to 1 minute.
          The app saves a voice embedding for this subject and discards the audio after processing.
        </p>

        <div className={`teacher-voice-status ${profile?.enrolled ? "is-enrolled" : ""}`}>
          {isLoading
            ? "Checking enrollment…"
            : profile?.enrolled
              ? "Teacher voice enrolled for this subject"
              : "No teacher voice enrolled yet"}
        </div>

        {isRecording && (
          <div className="teacher-recording-indicator" role="status">
            <span className="teacher-recording-dot" />
            Recording · {recordingSeconds}s / {MAX_RECORDING_SECONDS}s
          </div>
        )}

        {previewUrl && <audio className="teacher-voice-preview" controls src={previewUrl} />}
        {notice && <p className="teacher-voice-notice" role="status">{notice}</p>}
        {error && <p className="teacher-voice-error" role="alert">{error}</p>}

        <div className="teacher-voice-actions">
          <input
            ref={fileInputRef}
            className="teacher-voice-file-input"
            type="file"
            accept=".webm,.wav,.mp3,.m4a,.ogg,.flac,.aac,audio/*"
            onChange={handleAudioFile}
            disabled={isLoading || isRecording || isSaving}
            aria-label="Choose a teacher voice audio file"
          />
          {isRecording ? (
            <button type="button" className="btn btn-danger" onClick={stopRecording}>
              <Square size={15} /> Stop recording
            </button>
          ) : (
            <>
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => fileInputRef.current?.click()}
                disabled={isLoading || isSaving}
              >
                <Upload size={16} /> Upload audio file
              </button>
              <button
                type="button"
                className="btn btn-primary"
                onClick={startRecording}
                disabled={isLoading || isSaving}
              >
                <Mic size={16} /> {profile?.enrolled ? "Record a new sample" : "Record teacher voice"}
              </button>
            </>
          )}
          {recording && !isRecording && (
            <button
              type="button"
              className="btn btn-primary"
              onClick={saveRecording}
              disabled={isSaving}
            >
              {isSaving ? "Saving…" : "Save for this subject"}
            </button>
          )}
          {profile?.enrolled && !isRecording && (
            <button
              type="button"
              className="btn btn-secondary teacher-reset-btn"
              onClick={resetEnrollment}
              disabled={isSaving}
            >
              <Trash2 size={15} /> Reset enrollment
            </button>
          )}
          <button
            type="button"
            className="btn btn-secondary"
            onClick={onClose}
            disabled={isRecording || isSaving}
          >
            Close
          </button>
        </div>
      </section>
    </div>
  );
}
