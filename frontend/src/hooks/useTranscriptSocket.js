import { useRef, useState, useCallback, useEffect } from "react";
import { api } from "../api";
import { supabase } from "../lib/supabase";

const CONFIGURED_WS_BASE = (
  import.meta.env.VITE_WS_BASE_URL || "ws://localhost:8000"
).replace(/\/$/, "");

const WS_ENDPOINT = CONFIGURED_WS_BASE.endsWith("/ws/transcribe")
  ? CONFIGURED_WS_BASE
  : `${CONFIGURED_WS_BASE}/ws/transcribe`;

const WINDOW_MS = 5000;

// Do not resend old audio.
// The backend receives each audio sample only once.
const OVERLAP_MS = 0;

const CONNECTION_TIMEOUT_MS = 15000;
const READY_TIMEOUT_MS = 15000;
const STOP_ACK_TIMEOUT_MS = 45000;

const ACTIVE_PHASES = new Set([
  "selecting",
  "loading",
  "connecting",
  "authenticating",
  "recording",
  "stopping",
]);

function concatFloat32(chunks) {
  let total = 0;

  for (const chunk of chunks) {
    total += chunk.length;
  }

  const result = new Float32Array(total);
  let offset = 0;

  for (const chunk of chunks) {
    result.set(chunk, offset);
    offset += chunk.length;
  }

  return result;
}

function encodeWav(samples, rate) {
  const buffer = new ArrayBuffer(44 + samples.length * 2);
  const view = new DataView(buffer);

  const writeString = (offset, value) => {
    for (let i = 0; i < value.length; i += 1) {
      view.setUint8(
        offset + i,
        value.charCodeAt(i)
      );
    }
  };

  writeString(0, "RIFF");

  view.setUint32(
    4,
    36 + samples.length * 2,
    true
  );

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

  view.setUint32(
    40,
    samples.length * 2,
    true
  );

  let offset = 44;

  for (let i = 0; i < samples.length; i += 1) {
    const sample = Math.max(
      -1,
      Math.min(1, samples[i])
    );

    view.setInt16(
      offset,
      sample < 0
        ? sample * 0x8000
        : sample * 0x7fff,
      true
    );

    offset += 2;
  }

  return buffer;
}

function parseTranscriptLine(text) {
  if (typeof text !== "string") {
    return { text: "", turnNumber: null, speakerRole: null };
  }

  let normalized = text.trim();
  const turnMatch = normalized.match(/^T(\d+)\s+/i);
  const turnNumber = turnMatch ? Number(turnMatch[1]) : null;
  if (turnMatch) normalized = normalized.slice(turnMatch[0].length);

  const roleMatch = normalized.match(/^(Teacher|Student)\s*:\s*/i);
  const speakerRole = roleMatch
    ? roleMatch[1][0].toUpperCase() + roleMatch[1].slice(1).toLowerCase()
    : null;
  if (roleMatch) normalized = normalized.slice(roleMatch[0].length);
  else normalized = normalized.replace(/^(?:Speaker\s+\d+|UNKNOWN)\s*:\s*/i, "");

  return { text: normalized.trim(), turnNumber, speakerRole };
}

function normalizeTranscriptEntry(entry) {
  if (!entry) {
    return entry;
  }

  if (typeof entry === "string") {
    const parsed = parseTranscriptLine(entry);
    return {
      ...parsed,
      source: "lecture_audio",
    };
  }

  const parsed = parseTranscriptLine(entry.text || "");
  const suppliedRole = ["Teacher", "Student"].includes(entry.role)
    ? entry.role
    : ["Teacher", "Student"].includes(entry.speakerRole)
      ? entry.speakerRole
      : null;

  return {
    ...entry,
    text: parsed.text,
    turnNumber: entry.turn_number ?? entry.turnNumber ?? parsed.turnNumber,
    speakerRole: suppliedRole || parsed.speakerRole,
  };
}

export function useTranscriptSocket() {
  const [status, setStatus] = useState("Idle");
  const [phase, setPhase] = useState("idle");
  const [transcript, setTranscript] = useState([]);
  const [transcriptLectureId, setTranscriptLectureId] = useState(null);
  const [isTranscriptLoading, setIsTranscriptLoading] = useState(false);

  const phaseRef = useRef("idle");
  const activeRef = useRef(false);
  const operationIdRef = useRef(0);
  const stopRequestedRef = useRef(false);
  const intentionalCloseRef = useRef(false);

  const socketRef = useRef(null);
  const mediaStreamRef = useRef(null);
  const microphoneStreamRef = useRef(null);
  const audioContextRef = useRef(null);
  const sourceNodesRef = useRef([]);
  const processorNodeRef = useRef(null);
  const silentGainRef = useRef(null);

  const audioChunksRef = useRef([]);

  /*
   * Kept for compatibility with the existing capture lifecycle.
   * Because OVERLAP_MS is now 0, this remains empty.
   */
  const overlapTailRef = useRef(new Float32Array(0));

  const windowTimerRef = useRef(null);
  const connectionTimerRef = useRef(null);
  const readyTimerRef = useRef(null);
  const sampleRateRef = useRef(48000);
  const trackEndedHandlerRef = useRef(null);
  const activeAudioTracksRef = useRef([]);

  const lectureIdRef = useRef(null);
  const startedAtRef = useRef(null);
  const stopPromiseRef = useRef(null);
  const stopAckRef = useRef(null);
  const loadRequestIdRef = useRef(0);

  const updatePhase = useCallback(
    (nextPhase, nextStatus) => {
      phaseRef.current = nextPhase;
      setPhase(nextPhase);

      if (nextStatus !== undefined) {
        setStatus(nextStatus);
      }
    },
    []
  );

  const clearConnectionTimers = useCallback(() => {
    if (connectionTimerRef.current) {
      clearTimeout(connectionTimerRef.current);
      connectionTimerRef.current = null;
    }

    if (readyTimerRef.current) {
      clearTimeout(readyTimerRef.current);
      readyTimerRef.current = null;
    }
  }, []);

  const resolveStopAck = useCallback(
    (confirmed) => {
      const pending = stopAckRef.current;

      if (!pending) {
        return;
      }

      clearTimeout(pending.timeoutId);

      stopAckRef.current = null;

      pending.resolve(confirmed);
    },
    []
  );

  const freezeAudioCapture = useCallback(() => {
    if (windowTimerRef.current) {
      clearInterval(windowTimerRef.current);
      windowTimerRef.current = null;
    }

    if (processorNodeRef.current) {
      processorNodeRef.current.onaudioprocess = null;

      try {
        processorNodeRef.current.disconnect();
      } catch {
      }

      processorNodeRef.current = null;
    }

    if (silentGainRef.current) {
      try {
        silentGainRef.current.disconnect();
      } catch {
      }

      silentGainRef.current = null;
    }

    sourceNodesRef.current.forEach((sourceNode) => {
      try {
        sourceNode.disconnect();
      } catch {
      }
    });
    sourceNodesRef.current = [];

    activeAudioTracksRef.current.forEach((track) => {
      if (trackEndedHandlerRef.current) {
        track.removeEventListener("ended", trackEndedHandlerRef.current);
      }
    });
    activeAudioTracksRef.current = [];

    [mediaStreamRef.current, microphoneStreamRef.current]
      .filter(Boolean)
      .forEach((stream) => {
        stream.getTracks().forEach((track) => track.stop());
      });
    mediaStreamRef.current = null;
    microphoneStreamRef.current = null;

    trackEndedHandlerRef.current = null;

    const audioContext =
      audioContextRef.current;

    if (audioContext) {
      audioContext.close().catch(() => {});
      audioContextRef.current = null;
    }
  }, []);

  const flushPendingAudioFrame = useCallback(async () => {
    if (windowTimerRef.current) {
      clearInterval(windowTimerRef.current);
      windowTimerRef.current = null;
    }

    const processor = processorNodeRef.current;
    const audioContext = audioContextRef.current;

    if (
      !processor ||
      !audioContext ||
      audioContext.state !== "running"
    ) {
      return;
    }

    await new Promise((resolve) => {
      const previousHandler = processor.onaudioprocess;
      let timeoutId = null;
      let finished = false;

      const finish = () => {
        if (finished) {
          return;
        }

        finished = true;

        if (timeoutId) {
          clearTimeout(timeoutId);
        }

        if (processor.onaudioprocess === wrappedHandler) {
          processor.onaudioprocess = previousHandler;
        }

        resolve();
      };

      const wrappedHandler = (event) => {
        try {
          previousHandler?.(event);
        } finally {
          finish();
        }
      };

      processor.onaudioprocess = wrappedHandler;

      const quantumMs = Math.ceil(
        ((processor.bufferSize || 4096) /
          audioContext.sampleRate) *
          1000
      );

      timeoutId = setTimeout(
        finish,
        Math.min(250, Math.max(100, quantumMs + 50))
      );
    });
  }, []);

  const clearAudioBuffers = useCallback(() => {
    audioChunksRef.current = [];
    overlapTailRef.current =
      new Float32Array(0);
  }, []);

  const closeSocket = useCallback(
    (code = 1000, reason = "Client closed") => {
      const socket = socketRef.current;

      socketRef.current = null;

      if (!socket) {
        return;
      }

      socket.onopen = null;
      socket.onmessage = null;
      socket.onerror = null;
      socket.onclose = null;

      if (
        socket.readyState === WebSocket.CONNECTING ||
        socket.readyState === WebSocket.OPEN
      ) {
        try {
          socket.close(code, reason);
        } catch {
        }
      }
    },
    []
  );

  const releaseResources = useCallback(() => {
    clearConnectionTimers();
    resolveStopAck(false);
    freezeAudioCapture();
    clearAudioBuffers();
    closeSocket();
  }, [
    clearAudioBuffers,
    clearConnectionTimers,
    closeSocket,
    freezeAudioCapture,
    resolveStopAck,
  ]);

  const saveDuration = useCallback(
    async () => {
      const lectureId = lectureIdRef.current;
      const startedAt = startedAtRef.current;

      lectureIdRef.current = null;
      startedAtRef.current = null;

      if (!lectureId || !startedAt) {
        return;
      }

      const elapsedSeconds = Math.max(
        0,
        Math.round(
          (Date.now() - startedAt) / 1000
        )
      );

      try {
        await api.updateLectureDuration(
          lectureId,
          elapsedSeconds
        );
      } catch (err) {
        console.error(
          "Failed to save lecture duration:",
          err
        );
      }
    },
    []
  );

  const loadLecture = useCallback(
    async (lectureId) => {
      const requestId =
        loadRequestIdRef.current + 1;

      loadRequestIdRef.current = requestId;
      setIsTranscriptLoading(true);
      setTranscript([]);

      if (!lectureId) {
        setTranscriptLectureId(null);
        setIsTranscriptLoading(false);
        return;
      }

      try {
        const lecture =
          await api.getLecture(lectureId);

        if (
          requestId ===
          loadRequestIdRef.current
        ) {
          const savedTranscript =
            lecture.transcript || [];

          setTranscript(
            savedTranscript.map(
              normalizeTranscriptEntry
            )
          );
          setTranscriptLectureId(lectureId);
          setIsTranscriptLoading(false);
        }
      } catch (err) {
        if (
          requestId ===
          loadRequestIdRef.current
        ) {
          console.error(
            "Failed to load lecture transcript:",
            err
          );

          setTranscript([]);
          setTranscriptLectureId(lectureId);
          setIsTranscriptLoading(false);
        }
      }
    },
    []
  );

  /*
   * Send only NEW audio captured since the previous window.
   *
   * Previously:
   *
   *   5 sec new audio
   *   +
   *   20 sec old audio
   *
   * was sent every 5 seconds.
   *
   * That caused the same speech to be repeatedly transcribed.
   *
   * Now:
   *
   *   5 sec new audio
   *
   * is sent exactly once.
   */
  const sendWindow = useCallback(
    (isFinal = false) => {
      const socket = socketRef.current;

      if (
        !socket ||
        socket.readyState !== WebSocket.OPEN
      ) {
        return false;
      }

      if (
        audioChunksRef.current.length === 0
      ) {
        return false;
      }

      const freshAudio =
        concatFloat32(
          audioChunksRef.current
        );

      if (freshAudio.length === 0) {
        return false;
      }

      const wavBuffer = encodeWav(
        freshAudio,
        sampleRateRef.current
      );

      try {
        socket.send(wavBuffer);
      } catch (err) {
        audioChunksRef.current = [
          freshAudio,
        ];

        console.error(
          "Failed to send audio window:",
          err
        );

        return false;
      }

      audioChunksRef.current = [];

      /*
       * No overlap is currently used.
       */
      overlapTailRef.current =
        new Float32Array(0);

      return true;
    },
    []
  );

  const beginRecording = useCallback(
    async () => {
      const inputStreams = [
        mediaStreamRef.current,
        microphoneStreamRef.current,
      ].filter(Boolean);

      if (inputStreams.length === 0) {
        throw new Error(
          "The selected audio source is no longer available."
        );
      }

      const AudioCtx =
        window.AudioContext ||
        window.webkitAudioContext;

      if (!AudioCtx) {
        throw new Error(
          "Web Audio is not supported by this browser."
        );
      }

      const audioContext = new AudioCtx();

      audioContextRef.current =
        audioContext;

      sampleRateRef.current =
        audioContext.sampleRate;

      const processorNode =
        audioContext.createScriptProcessor(
          4096,
          1,
          1
        );

      processorNode.onaudioprocess =
        (event) => {
          const input =
            event.inputBuffer.getChannelData(
              0
            );

          audioChunksRef.current.push(
            new Float32Array(input)
          );
        };

      processorNodeRef.current =
        processorNode;

      const silentGain =
        audioContext.createGain();

      silentGain.gain.value = 0;

      silentGainRef.current =
        silentGain;

      clearAudioBuffers();

      inputStreams.forEach((stream) => {
        const sourceNode = audioContext.createMediaStreamSource(stream);
        const sourceGain = audioContext.createGain();
        sourceGain.gain.value = 1 / inputStreams.length;
        sourceNode.connect(sourceGain);
        sourceGain.connect(processorNode);
        sourceNodesRef.current.push(sourceNode, sourceGain);
      });

      processorNode.connect(
        silentGain
      );

      silentGain.connect(
        audioContext.destination
      );

      if (
        audioContext.state === "suspended"
      ) {
        await audioContext.resume();
      }

      windowTimerRef.current =
        setInterval(
          () => sendWindow(false),
          WINDOW_MS
        );
    },
    [clearAudioBuffers, sendWindow]
  );

  const handleUnexpectedDisconnect =
    useCallback(
      async (event) => {
        if (intentionalCloseRef.current) {
          return;
        }

        const disconnectedPhase =
          phaseRef.current;

        operationIdRef.current += 1;

        activeRef.current = false;
        stopRequestedRef.current = false;

        clearConnectionTimers();
        resolveStopAck(false);
        freezeAudioCapture();
        clearAudioBuffers();

        const reason =
          event?.reason?.trim();

        let message;

        if (reason) {
          message = `Connection closed — ${reason}`;
        } else if (
          disconnectedPhase === "connecting"
        ) {
          message =
            "Could not connect — check that the backend is running";
        } else if (
          disconnectedPhase ===
          "authenticating"
        ) {
          message =
            "Authentication failed — your session may have expired";
        } else {
          message =
            "Connection lost — capture stopped and local resources were released";
        }

        updatePhase(
          "error",
          message
        );

        await saveDuration();
      },
      [
        clearAudioBuffers,
        clearConnectionTimers,
        freezeAudioCapture,
        resolveStopAck,
        saveDuration,
        updatePhase,
      ]
    );

  const stopLecture = useCallback(
    async () => {
      if (stopPromiseRef.current) {
        return stopPromiseRef.current;
      }

      const hasResources =
        activeRef.current ||
        mediaStreamRef.current ||
        microphoneStreamRef.current ||
        socketRef.current ||
        audioContextRef.current;

      if (!hasResources) {
        return false;
      }

      stopRequestedRef.current =
        true;

      intentionalCloseRef.current =
        true;

      operationIdRef.current += 1;

      const stopOperationId =
        operationIdRef.current;

      updatePhase(
        "stopping",
        "Stopping — saving final audio…"
      );

      const stopOperation =
        (async () => {
          await flushPendingAudioFrame();
          freezeAudioCapture();
          clearConnectionTimers();

          const socket =
            socketRef.current;

          let serverConfirmed = false;
          let confirmationExpected =
            false;

          let finalWindowFailed =
            false;

          if (
            socket?.readyState ===
            WebSocket.OPEN
          ) {
            confirmationExpected = true;

            const hadFinalAudio =
              audioChunksRef.current
                .length > 0;

            const finalWindowSent =
              sendWindow(true);

            finalWindowFailed =
              hadFinalAudio &&
              !finalWindowSent;

            const acknowledgement =
              new Promise((resolve) => {
                const timeoutId =
                  setTimeout(() => {
                    stopAckRef.current =
                      null;

                    resolve(false);
                  }, STOP_ACK_TIMEOUT_MS);

                stopAckRef.current = {
                  resolve,
                  timeoutId,
                };
              });

            try {
              socket.send(
                JSON.stringify({
                  type: "stop",
                })
              );

              serverConfirmed =
                await acknowledgement;
            } catch (err) {
              console.error(
                "Failed to finish the lecture gracefully:",
                err
              );

              resolveStopAck(false);
            }
          }

          clearAudioBuffers();
          closeSocket();

          await saveDuration();

          if (
            operationIdRef.current !==
            stopOperationId
          ) {
            return false;
          }

          activeRef.current = false;
          stopRequestedRef.current =
            false;

          intentionalCloseRef.current =
            false;

          if (finalWindowFailed) {
            updatePhase(
              "stopped",
              "Stopped — final browser audio could not be sent; earlier audio was still saved"
            );
          } else if (
            confirmationExpected &&
            !serverConfirmed
          ) {
            updatePhase(
              "stopped",
              "Stopped — backend confirmation timed out; reopen the lecture to verify the final text"
            );
          } else {
            updatePhase(
              "stopped",
              "Stopped — lecture saved"
            );
          }

          return (
            !finalWindowFailed &&
            (serverConfirmed ||
              !confirmationExpected)
          );
        })();

      stopPromiseRef.current =
        stopOperation;

      try {
        return await stopOperation;
      } finally {
        stopPromiseRef.current = null;
      }
    },
    [
      clearAudioBuffers,
      clearConnectionTimers,
      closeSocket,
      flushPendingAudioFrame,
      freezeAudioCapture,
      resolveStopAck,
      saveDuration,
      sendWindow,
      updatePhase,
    ]
  );

  const startLecture = useCallback(
    async (lectureId, audioSource = "tab") => {
      if (!lectureId) {
        updatePhase(
          "error",
          "No active lecture selected"
        );

        return false;
      }

      if (activeRef.current) {
        return false;
      }

      const operationId =
        operationIdRef.current + 1;

      operationIdRef.current =
        operationId;

      activeRef.current = true;

      stopRequestedRef.current =
        false;

      intentionalCloseRef.current =
        false;

      const captureTab = audioSource !== "microphone";
      const captureMicrophone = audioSource !== "tab";
      let displayStream = null;
      let microphoneStream = null;
      let microphoneRequested = false;

      try {
        updatePhase(
          "selecting",
          captureTab
            ? "Select the lecture tab and enable ‘Share tab audio’…"
            : "Allow microphone access to capture your voice…"
        );

        if (captureTab) {
          displayStream = await navigator.mediaDevices.getDisplayMedia({
            video: true,
            audio: true,
          });

          const tabAudioTrack = displayStream.getAudioTracks()[0];
          displayStream.getVideoTracks().forEach((track) => track.stop());
          if (!tabAudioTrack) {
            throw new Error(
              "No tab audio track found. Choose a browser tab and enable ‘Share tab audio’."
            );
          }
          mediaStreamRef.current = new MediaStream([tabAudioTrack]);
        }

        if (captureMicrophone) {
          microphoneRequested = true;
          updatePhase(
            "selecting",
            "Allow microphone access to capture your voice…"
          );
          microphoneStream = await navigator.mediaDevices.getUserMedia({
            audio: true,
            video: false,
          });
          const microphoneTrack = microphoneStream.getAudioTracks()[0];
          if (!microphoneTrack) {
            throw new Error("No microphone audio track was available.");
          }
          microphoneStreamRef.current = new MediaStream([microphoneTrack]);
        }

        if (
          operationId !== operationIdRef.current ||
          stopRequestedRef.current
        ) {
          [displayStream, microphoneStream].filter(Boolean).forEach((stream) => {
            stream.getTracks().forEach((track) => track.stop());
          });
          releaseResources();
          return false;
        }

        trackEndedHandlerRef.current = () => {
          void stopLecture();
        };
        activeAudioTracksRef.current = [
          mediaStreamRef.current,
          microphoneStreamRef.current,
        ]
          .filter(Boolean)
          .flatMap((stream) => stream.getAudioTracks());
        activeAudioTracksRef.current.forEach((track) => {
          track.addEventListener("ended", trackEndedHandlerRef.current);
        });

        lectureIdRef.current =
          lectureId;

        updatePhase(
          "loading",
          "Loading saved transcript…"
        );

        await loadLecture(lectureId);

        if (
          operationId !==
            operationIdRef.current ||
          stopRequestedRef.current
        ) {
          releaseResources();
          return false;
        }

        const {
          data: sessionData,
          error: sessionError,
        } = await supabase.auth.getSession();

        if (sessionError) {
          throw sessionError;
        }

        if (
          operationId !==
            operationIdRef.current ||
          stopRequestedRef.current
        ) {
          releaseResources();
          return false;
        }

        const token =
          sessionData.session
            ?.access_token;

        if (!token) {
          throw new Error(
            "Your login session expired. Please sign in again."
          );
        }

        updatePhase(
          "connecting",
          "Connecting to transcription service…"
        );

        const socket =
          new WebSocket(
            `${WS_ENDPOINT}?lecture_id=${lectureId}&language=auto`
          );

        socket.binaryType =
          "arraybuffer";

        socketRef.current = socket;

        connectionTimerRef.current =
          setTimeout(() => {
            if (
              socket.readyState ===
              WebSocket.CONNECTING
            ) {
              setStatus(
                "Connection timed out — check that the backend is running"
              );

              socket.close(
                4408,
                "Connection timed out"
              );
            }
          }, CONNECTION_TIMEOUT_MS);

        socket.onopen = () => {
          if (
            connectionTimerRef.current
          ) {
            clearTimeout(
              connectionTimerRef.current
            );

            connectionTimerRef.current =
              null;
          }

          if (
            stopRequestedRef.current
          ) {
            socket.close(
              1000,
              "Lecture stopped before authentication"
            );

            return;
          }

          updatePhase(
            "authenticating",
            "Authenticating lecture…"
          );

          socket.send(token);

          readyTimerRef.current =
            setTimeout(() => {
              setStatus(
                "Authentication timed out — check backend logs"
              );

              socket.close(
                4401,
                "Backend ready timeout"
              );
            }, READY_TIMEOUT_MS);
        };

        socket.onmessage =
          async (event) => {
            let message;

            try {
              message = JSON.parse(
                event.data
              );
            } catch {
              console.error(
                "Backend sent a non-JSON WebSocket message"
              );

              setStatus(
                "Received an invalid message from the backend"
              );

              return;
            }

            if (
              message.type === "stopped"
            ) {
              resolveStopAck(true);
              return;
            }

            if (
              message.type ===
                "transcript" &&
              message.text
            ) {
              const normalizedEntry = normalizeTranscriptEntry(message);

              if (!normalizedEntry?.text) {
                return;
              }

              setTranscript(
                (previous) => [
                  ...previous,
                  normalizedEntry,
                ]
              );

              if (
                phaseRef.current ===
                "recording"
              ) {
                setStatus(
                  "Live — listening…"
                );
              }

              return;
            }

            if (
              message.type === "error"
            ) {
              const detail =
                message.message ||
                "The backend could not process this audio window";

              setStatus(
                `Transcription issue — ${detail}`
              );

              return;
            }

            if (
              message.type !== "ready"
            ) {
              return;
            }

            if (
              readyTimerRef.current
            ) {
              clearTimeout(
                readyTimerRef.current
              );

              readyTimerRef.current =
                null;
            }

            if (
              stopRequestedRef.current ||
              operationId !==
                operationIdRef.current ||
              phaseRef.current !==
                "authenticating"
            ) {
              return;
            }

            try {
              await beginRecording();

              if (
                operationId !==
                  operationIdRef.current ||
                stopRequestedRef.current
              ) {
                freezeAudioCapture();
                return;
              }

              startedAtRef.current =
                Date.now();

              updatePhase(
                "recording",
                "Live — listening…"
              );
            } catch (err) {
              if (
                operationId !==
                  operationIdRef.current ||
                stopRequestedRef.current
              ) {
                return;
              }

              console.error(
                "Could not initialize browser audio processing:",
                err
              );

              intentionalCloseRef.current =
                true;

              releaseResources();

              activeRef.current =
                false;

              updatePhase(
                "error",
                `Could not process tab audio — ${err.message}`
              );
            }
          };

        socket.onerror = (event) => {
          console.error(
            "WebSocket error:",
            event
          );

          if (
            !intentionalCloseRef.current
          ) {
            setStatus(
              "Connection problem — waiting for the socket to close…"
            );
          }
        };

        socket.onclose = (event) => {
          clearConnectionTimers();

          if (
            socketRef.current === socket
          ) {
            socketRef.current =
              null;
          }

          resolveStopAck(false);

          if (
            !intentionalCloseRef.current
          ) {
            void handleUnexpectedDisconnect(
              event
            );
          }
        };

        return true;
      } catch (err) {
        [displayStream, microphoneStream].filter(Boolean).forEach((stream) => {
          stream.getTracks().forEach((track) => track.stop());
        });

        if (
          operationId !==
          operationIdRef.current
        ) {
          return false;
        }

        console.error(
          "Failed to start lecture capture:",
          err
        );

        intentionalCloseRef.current =
          true;

        releaseResources();

        lectureIdRef.current = null;
        startedAtRef.current = null;
        activeRef.current = false;
        stopRequestedRef.current =
          false;
        intentionalCloseRef.current =
          false;

        if (err?.name === "NotAllowedError" && microphoneRequested) {
          updatePhase(
            "error",
            "Microphone access was denied. Allow mic access or choose Browser tab audio."
          );
        } else if (err?.name === "NotAllowedError") {
          updatePhase(
            "idle",
            "Capture cancelled"
          );
        } else {
          updatePhase(
            "error",
            `Could not start capture — ${err.message}`
          );
        }

        return false;
      }
    },
    [
      beginRecording,
      clearConnectionTimers,
      freezeAudioCapture,
      handleUnexpectedDisconnect,
      loadLecture,
      releaseResources,
      resolveStopAck,
      stopLecture,
      updatePhase,
    ]
  );

  const resetTranscript = useCallback(
    () => {
      loadRequestIdRef.current += 1;
      operationIdRef.current += 1;

      stopRequestedRef.current =
        true;

      intentionalCloseRef.current =
        true;

      releaseResources();

      lectureIdRef.current = null;
      startedAtRef.current = null;

      activeRef.current = false;
      stopPromiseRef.current = null;

      stopRequestedRef.current =
        false;

      intentionalCloseRef.current =
        false;

      setTranscript([]);
      setTranscriptLectureId(null);
      setIsTranscriptLoading(false);

      updatePhase(
        "idle",
        "Idle"
      );
    },
    [releaseResources, updatePhase]
  );

  useEffect(() => {
    return () => {
      loadRequestIdRef.current += 1;
      operationIdRef.current += 1;

      intentionalCloseRef.current =
        true;

      releaseResources();
    };
  }, [releaseResources]);

  const isCaptureActive =
    ACTIVE_PHASES.has(phase);

  const isRecording =
    phase === "recording";

  const isStarting = [
    "selecting",
    "loading",
    "connecting",
    "authenticating",
  ].includes(phase);

  const isStopping =
    phase === "stopping";

  const canStart =
    !isCaptureActive;

  const canStop =
    isCaptureActive &&
    !isStopping;

  return {
    status,
    phase,
    transcript,
    transcriptLectureId,
    isTranscriptLoading,
    isCaptureActive,
    isRecording,
    isStarting,
    isStopping,
    canStart,
    canStop,
    startLecture,
    stopLecture,
    loadLecture,
    resetTranscript,
  };
}
