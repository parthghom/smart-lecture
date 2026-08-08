// SmartLecture AI - Step 1 frontend
// Captures audio from a shared browser tab (e.g. Google Meet) and streams it
// to the backend over a WebSocket for live transcription.
//
// We use the Web Audio API (not MediaRecorder) to get raw PCM samples.
// This lets us build OVERLAPPING windows ourselves and encode clean,
// self-contained WAV files every window — avoiding both the WebM
// container-header problem AND the "word cut in half at a chunk boundary"
// problem, since each window includes a bit of the previous window's tail.

const WS_URL = "ws://localhost:8000/ws/transcribe";
const WINDOW_MS = 5000;   // how often we send a window to the backend
const OVERLAP_MS = 1000;  // how much of the previous window's audio to re-include

const startBtn = document.getElementById("startBtn");
const stopBtn = document.getElementById("stopBtn");
const statusEl = document.getElementById("status");
const transcriptEl = document.getElementById("transcript");

let mediaStream = null;
let socket = null;

let audioContext = null;
let sourceNode = null;
let processorNode = null;
let silentGainNode = null;
let sampleRate = 48000;
let audioChunks = []; // array of Float32Array pieces captured since the last send

function setStatus(text) {
  statusEl.textContent = text;
}

function appendTranscript(text) {
  transcriptEl.textContent += (transcriptEl.textContent ? " " : "") + text;
  transcriptEl.scrollTop = transcriptEl.scrollHeight;
}

async function startLecture() {
  try {
    // video: true is required by Chrome to allow capturing tab audio,
    // even though we only end up using the audio track.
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

    mediaStream = new MediaStream([audioTracks[0]]);
    displayStream.getVideoTracks().forEach((t) => t.stop());

    socket = new WebSocket(WS_URL);
    socket.binaryType = "arraybuffer";

    socket.onopen = () => {
      setStatus("Connected — listening...");
      beginRecording();
    };

    socket.onmessage = (event) => {
      const msg = JSON.parse(event.data);
      if (msg.type === "transcript" && msg.text) {
        appendTranscript(msg.text);
      }
    };

    socket.onerror = (err) => {
      console.error("WebSocket error:", err);
      setStatus("WebSocket error — check backend logs");
    };

    socket.onclose = () => {
      setStatus("Disconnected");
    };

    audioTracks[0].addEventListener("ended", stopLecture);

    startBtn.disabled = true;
    stopBtn.disabled = false;
  } catch (err) {
    console.error("Failed to start capture:", err);
    setStatus("Could not start capture: " + err.message);
  }
}

function beginRecording() {
  audioContext = new (window.AudioContext || window.webkitAudioContext)();
  sampleRate = audioContext.sampleRate;

  sourceNode = audioContext.createMediaStreamSource(mediaStream);

  // ScriptProcessorNode is deprecated but simple and universally supported;
  // fine for this stage. bufferSize 4096 = ~85ms chunks at 48kHz.
  processorNode = audioContext.createScriptProcessor(4096, 1, 1);
  processorNode.onaudioprocess = (event) => {
    const input = event.inputBuffer.getChannelData(0);
    // Copy the data out — the browser reuses the same buffer on the next callback.
    audioChunks.push(new Float32Array(input));
  };

  // We must connect the processor into the graph for onaudioprocess to fire,
  // but we DON'T want the audio to actually play out loud (that would echo
  // the lecture back to the user). Route through a silent gain node instead.
  silentGainNode = audioContext.createGain();
  silentGainNode.gain.value = 0;

  sourceNode.connect(processorNode);
  processorNode.connect(silentGainNode);
  silentGainNode.connect(audioContext.destination);

  audioChunks = [];
  window.smartLectureWindowTimer = setInterval(sendWindow, WINDOW_MS);
}

function concatFloat32(chunks) {
  let total = 0;
  for (const c of chunks) total += c.length;
  const result = new Float32Array(total);
  let offset = 0;
  for (const c of chunks) {
    result.set(c, offset);
    offset += c.length;
  }
  return result;
}

function encodeWav(samples, rate) {
  const buffer = new ArrayBuffer(44 + samples.length * 2);
  const view = new DataView(buffer);

  function writeString(offset, str) {
    for (let i = 0; i < str.length; i++) view.setUint8(offset + i, str.charCodeAt(i));
  }

  writeString(0, "RIFF");
  view.setUint32(4, 36 + samples.length * 2, true);
  writeString(8, "WAVE");
  writeString(12, "fmt ");
  view.setUint32(16, 16, true);       // fmt chunk size
  view.setUint16(20, 1, true);        // PCM
  view.setUint16(22, 1, true);        // mono
  view.setUint32(24, rate, true);
  view.setUint32(28, rate * 2, true); // byte rate (rate * blockAlign)
  view.setUint16(32, 2, true);        // block align
  view.setUint16(34, 16, true);       // bits per sample
  writeString(36, "data");
  view.setUint32(40, samples.length * 2, true);

  let offset = 44;
  for (let i = 0; i < samples.length; i++) {
    const s = Math.max(-1, Math.min(1, samples[i]));
    view.setInt16(offset, s < 0 ? s * 0x8000 : s * 0x7fff, true);
    offset += 2;
  }
  return buffer;
}

function sendWindow() {
  if (audioChunks.length === 0) return;

  const combined = concatFloat32(audioChunks);
  const overlapSamples = Math.floor((OVERLAP_MS / 1000) * sampleRate);

  // Keep the tail of this window as the start of the next window,
  // so the next window overlaps with this one instead of starting cold.
  const tail = combined.slice(Math.max(0, combined.length - overlapSamples));
  audioChunks = [tail];

  const wavBuffer = encodeWav(combined, sampleRate);
  if (socket && socket.readyState === WebSocket.OPEN) {
    socket.send(wavBuffer);
  }
}

function stopLecture() {
  if (window.smartLectureWindowTimer) {
    clearInterval(window.smartLectureWindowTimer);
    window.smartLectureWindowTimer = null;
  }
  if (processorNode) {
    processorNode.disconnect();
    processorNode.onaudioprocess = null;
    processorNode = null;
  }
  if (silentGainNode) {
    silentGainNode.disconnect();
    silentGainNode = null;
  }
  if (sourceNode) {
    sourceNode.disconnect();
    sourceNode = null;
  }
  if (audioContext) {
    audioContext.close();
    audioContext = null;
  }
  if (mediaStream) {
    mediaStream.getTracks().forEach((t) => t.stop());
    mediaStream = null;
  }
  if (socket) {
    socket.close();
  }
  audioChunks = [];

  startBtn.disabled = false;
  stopBtn.disabled = true;
  setStatus("Stopped");
}

startBtn.addEventListener("click", startLecture);
stopBtn.addEventListener("click", stopLecture);