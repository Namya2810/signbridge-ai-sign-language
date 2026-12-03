import { useCallback, useEffect, useRef, useState } from "react";

const API = import.meta.env.VITE_API_URL || "http://127.0.0.1:8000";

/**
 * Continuous listening: the backend keeps the microphone open and transcribes
 * every sentence when the speaker pauses. This hook turns it on/off and polls
 * for new sentences.
 */
export default function useListener(onSentence) {
  const [enabled, setEnabled] = useState(false);
  const [state, setState] = useState("off");
  const [level, setLevel] = useState(0);
  const [error, setError] = useState("");
  const lastIdRef = useRef(0);
  const sentenceRef = useRef(onSentence);

  useEffect(() => {
    sentenceRef.current = onSentence;
  }, [onSentence]);

  useEffect(() => {
    if (!enabled) return undefined;
    let cancelled = false;
    const poll = async () => {
      try {
        const response = await fetch(`${API}/listen/events?after=${lastIdRef.current}`);
        if (!response.ok) throw new Error();
        const data = await response.json();
        if (cancelled) return;
        setState(data.state);
        setLevel(data.level || 0);
        if (data.state === "error") {
          setError(data.error || "The microphone could not be used.");
          setEnabled(false);
          return;
        }
        for (const event of data.events) {
          lastIdRef.current = Math.max(lastIdRef.current, event.id);
          sentenceRef.current?.(event.text);
        }
      } catch {
        if (!cancelled) setState("offline");
      }
    };
    poll();
    const timer = window.setInterval(poll, 400);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [enabled]);

  const start = useCallback(async () => {
    setError("");
    try {
      // Skip sentences heard before this start.
      const before = await fetch(`${API}/listen/events?after=${lastIdRef.current}`).then((r) => r.json());
      for (const event of before.events) lastIdRef.current = Math.max(lastIdRef.current, event.id);
      const response = await fetch(`${API}/listen/start`, { method: "POST" });
      if (!response.ok) throw new Error();
      setState("loading");
      setEnabled(true);
    } catch {
      setError("Cannot reach the speech service.");
    }
  }, []);

  const stop = useCallback(async () => {
    setEnabled(false);
    setState("off");
    setLevel(0);
    try {
      await fetch(`${API}/listen/stop`, { method: "POST" });
    } catch {
      /* the backend is gone; nothing left to stop */
    }
  }, []);

  return { enabled, state, level, error, start, stop };
}
