import { useRef, useState, useCallback } from "react";
import { api } from "../api";
import { supabase } from "../lib/supabase";

const WS_BASE = "ws://localhost:8000/ws/transcribe";
const WINDOW_MS = 5000;   // how often we send a window to the backend
const OVERLAP_MS = 1500;  // how much of the previous window's audio to re-include

/**
 * Encapsulates the whole capture pipeline: tab-audio capture via
 * getDisplayMedia, raw PCM recording via the Web Audio API, overlapping
 * WAV window encoding, and the WebSocket connection to the backend.
 *
 * Recording is always scoped to a lecture_id, passed into startLecture().
 * loadLecture() fetches a saved transcript for read-only viewing when the
 * user selects a past lecture from the sidebar without recording.
 *
 * Returns { status, transcript, startLecture, stopLecture, loadLecture }.
 */
export function useTranscriptSocket() {
  const [status, setStatus] = useState("Idle");
  const [transcript, setTranscript] = useState([]); // array of { text, isTeacher }

  const socketRef = useRef(null);
  const mediaStreamRef = useRef(null);
  const audioContextRef = useRef(null);
  const sourceNodeRef = useRef(null);
  const processorNodeRef = useRef(null);
  const silentGainRef = useRef(null);
  const audioChunksRef = useRef([]);
  const windowTimerRef = useRef(null);
  const sampleRateRef = useRef(48000);
  const lectureIdRef = useRef(null);
  const startedAtRef = useRef(null);

  const concatFloat32 = (chunks) => {
    let total = 0;
    for (const c of chunks) total += c.length;
    const result = new Float32Array(total);
    let offset = 0;
    for (const c of chunks) {
      result.set(c, offset);
      offset += c.length;
    }
    return result;
  };

  const encodeWav = (samples, rate) => {
    const buffer = new ArrayBuffer(44 + samples.length * 2);
    const view = new DataView(buffer);

    const writeString = (offset, str) => {
      for (let i = 0; i < str.length; i++) view.setUint8(offset + i, str.charCodeAt(i));
    };

    writeString(0, "RIFF");
    view.setUint32(4, 36 + samples.length * 2, true);
    writeString(8, "WAVE");
    writeString(12, "fmt ");
    view.setUint32(16, 16, true);
    view.setUint16(20, 1, true);
    view.setUint16(22, 1, true);
    view.setUint32(24, rate, true);
    view.setUint32(28, rate * 2, true);
    view.setUint16(32, 2, true);
    view.setUint16(34, 16, true);
    writeString(36, "data");
    view.setUint32(40, samples.length * 2, true);

    let offset = 44;
    for (let i = 0; i < samples.length; i++) {
      const s = Math.max(-1, Math.min(1, samples[i]));
      view.setInt16(offset, s < 0 ? s * 0x8000 : s * 0x7fff, true);
      offset += 2;
    }
    return buffer;
  };

  const sendWindow = useCallback(() => {
    if (audioChunksRef.current.length === 0) return;

    const combined = concatFloat32(audioChunksRef.current);
    const overlapSamples = Math.floor((OVERLAP_MS / 1000) * sampleRateRef.current);
    const tail = combined.slice(Math.max(0, combined.length - overlapSamples));
    audioChunksRef.current = [tail];

    const wavBuffer = encodeWav(combined, sampleRateRef.current);
    if (socketRef.current && socketRef.current.readyState === WebSocket.OPEN) {
      socketRef.current.send(wavBuffer);
    }
  }, []);

  const beginRecording = useCallback(() => {
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    const audioContext = new AudioCtx();
    audioContextRef.current = audioContext;
    sampleRateRef.current = audioContext.sampleRate;

    const sourceNode = audioContext.createMediaStreamSource(mediaStreamRef.current);
    sourceNodeRef.current = sourceNode;

    const processorNode = audioContext.createScriptProcessor(4096, 1, 1);
    processorNode.onaudioprocess = (event) => {
      const input = event.inputBuffer.getChannelData(0);
      audioChunksRef.current.push(new Float32Array(input));
    };
    processorNodeRef.current = processorNode;

    const silentGain = audioContext.createGain();
    silentGain.gain.value = 0;
    silentGainRef.current = silentGain;

    sourceNode.connect(processorNode);
    processorNode.connect(silentGain);
    silentGain.connect(audioContext.destination);

    audioChunksRef.current = [];
    windowTimerRef.current = setInterval(sendWindow, WINDOW_MS);
  }, [sendWindow]);

  const loadLecture = useCallback(async (lectureId) => {
    if (!lectureId) {
      setTranscript([]);
      return;
    }
    try {
      const lecture = await api.getLecture(lectureId);
      setTranscript(lecture.transcript || []);
    } catch (err) {
      console.error("Failed to load lecture transcript:", err);
      setTranscript([]);
    }
  }, []);

  const stopLecture = useCallback(() => {
    if (windowTimerRef.current) {
      clearInterval(windowTimerRef.current);
      windowTimerRef.current = null;
    }
    if (processorNodeRef.current) {
      processorNodeRef.current.disconnect();
      processorNodeRef.current.onaudioprocess = null;
      processorNodeRef.current = null;
    }
    if (silentGainRef.current) {
      silentGainRef.current.disconnect();
      silentGainRef.current = null;
    }
    if (sourceNodeRef.current) {
      sourceNodeRef.current.disconnect();
      sourceNodeRef.current = null;
    }
    if (audioContextRef.current) {
      audioContextRef.current.close();
      audioContextRef.current = null;
    }
    if (mediaStreamRef.current) {
      mediaStreamRef.current.getTracks().forEach((t) => t.stop());
      mediaStreamRef.current = null;
    }
    if (socketRef.current) {
      socketRef.current.close();
      socketRef.current = null;
    }
    audioChunksRef.current = [];

    const lectureId = lectureIdRef.current;
    const startedAt = startedAtRef.current;
    if (lectureId && startedAt) {
      const elapsedSeconds = Math.round((Date.now() - startedAt) / 1000);
      api.updateLectureDuration(lectureId, elapsedSeconds).catch((err) =>
        console.error("Failed to save lecture duration:", err)
      );
    }
    lectureIdRef.current = null;
    startedAtRef.current = null;

    setStatus("Stopped");
  }, []);

  const startLecture = useCallback(
    async (lectureId) => {
      if (!lectureId) {
        setStatus("No active lecture selected");
        return;
      }

      try {
        const displayStream = await navigator.mediaDevices.getDisplayMedia({
          video: true,
          audio: true,
        });

        const audioTracks = displayStream.getAudioTracks();
        if (audioTracks.length === 0) {
          setStatus("No audio track found — did you check 'Share tab audio'?");
          displayStream.getTracks().forEach((t) => t.stop());
          return;
        }

        mediaStreamRef.current = new MediaStream([audioTracks[0]]);
        displayStream.getVideoTracks().forEach((t) => t.stop());

        lectureIdRef.current = lectureId;
        startedAtRef.current = Date.now();

        // Preload whatever was already saved for this lecture (resuming a
        // partially-recorded session) so new chunks append, not overwrite.
        await loadLecture(lectureId);

        const { data: sessionData } = await supabase.auth.getSession();
        const token = sessionData.session?.access_token;

        const socket = new WebSocket(`${WS_BASE}?lecture_id=${lectureId}`);
        socket.binaryType = "arraybuffer";
        socketRef.current = socket;

        socket.onopen = () => {
          if (token) socket.send(token); // authenticate before streaming audio
          setStatus("Connected — listening...");
          beginRecording();
        };

        socket.onmessage = (event) => {
          const msg = JSON.parse(event.data);
          if (msg.type === "transcript" && msg.text) {
            setTranscript((prev) => [...prev, { text: msg.text, isTeacher: msg.is_teacher }]);
          }
        };

        socket.onerror = (err) => {
          console.error("WebSocket error:", err);
          setStatus("WebSocket error — check backend logs");
        };

        socket.onclose = () => {
          setStatus("Disconnected");
        };

        audioTracks[0].addEventListener("ended", () => stopLecture());
      } catch (err) {
        console.error("Failed to start capture:", err);
        setStatus("Could not start capture: " + err.message);
      }
    },
    [beginRecording, loadLecture, stopLecture]
  );

  /**
   * Drop all transcript/status state without touching the network. Used on
   * logout and on user switch so User B never sees User A's transcript.
   */
  const resetTranscript = useCallback(() => {
    setTranscript([]);
    setStatus("Idle");
  }, []);

  return { status, transcript, startLecture, stopLecture, loadLecture, resetTranscript };
}