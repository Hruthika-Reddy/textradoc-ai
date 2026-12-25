import { useCallback, useEffect, useRef, useState } from "react";

const MAX_SECONDS = 170; // the server accepts up to 180 s

function pickMimeType(): string | undefined {
  const candidates = ["audio/webm;codecs=opus", "audio/webm", "audio/ogg;codecs=opus", "audio/mp4"];
  return candidates.find((t) => typeof MediaRecorder !== "undefined" && MediaRecorder.isTypeSupported(t));
}

export const recordingSupported = (): boolean =>
  typeof navigator !== "undefined" && !!navigator.mediaDevices?.getUserMedia && typeof MediaRecorder !== "undefined";

/**
 * Microphone recording with MediaRecorder. ``stop()`` resolves with the audio
 * (or null when nothing was recorded); recording stops itself after ~3 minutes.
 */
export function useRecorder(onAutoStop?: (audio: Blob) => void) {
  const [recording, setRecording] = useState(false);
  const [seconds, setSeconds] = useState(0);
  const recorder = useRef<MediaRecorder | null>(null);
  const chunks = useRef<Blob[]>([]);
  const timer = useRef<number | null>(null);
  const resolveStop = useRef<((blob: Blob | null) => void) | null>(null);
  const autoStop = useRef(onAutoStop);
  useEffect(() => {
    autoStop.current = onAutoStop;
  }, [onAutoStop]);

  const cleanup = useCallback(() => {
    if (timer.current !== null) window.clearInterval(timer.current);
    timer.current = null;
    recorder.current?.stream.getTracks().forEach((t) => t.stop());
    recorder.current = null;
    setRecording(false);
  }, []);

  useEffect(() => () => {
    if (recorder.current?.state === "recording") recorder.current.stop();
    cleanup();
  }, [cleanup]);

  const start = useCallback(async () => {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    const mimeType = pickMimeType();
    const rec = new MediaRecorder(stream, mimeType ? { mimeType } : undefined);
    chunks.current = [];
    rec.ondataavailable = (e) => e.data.size > 0 && chunks.current.push(e.data);
    rec.onstop = () => {
      const blob = chunks.current.length ? new Blob(chunks.current, { type: rec.mimeType || "audio/webm" }) : null;
      cleanup();
      if (resolveStop.current) {
        resolveStop.current(blob);
        resolveStop.current = null;
      } else if (blob) {
        autoStop.current?.(blob);
      }
    };
    recorder.current = rec;
    rec.start();
    setSeconds(0);
    setRecording(true);
    const started = Date.now();
    timer.current = window.setInterval(() => {
      const elapsed = Math.floor((Date.now() - started) / 1000);
      setSeconds(elapsed);
      if (elapsed >= MAX_SECONDS && rec.state === "recording") rec.stop();
    }, 250);
  }, [cleanup]);

  const stop = useCallback(
    () =>
      new Promise<Blob | null>((resolve) => {
        const rec = recorder.current;
        if (!rec || rec.state !== "recording") {
          resolve(null);
          return;
        }
        resolveStop.current = resolve;
        rec.stop();
      }),
    [],
  );

  const cancel = useCallback(() => {
    resolveStop.current = () => undefined;
    if (recorder.current?.state === "recording") recorder.current.stop();
    else cleanup();
  }, [cleanup]);

  return { recording, seconds, start, stop, cancel };
}
