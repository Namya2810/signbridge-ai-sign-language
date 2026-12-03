import { useState } from "react";
import { FaBackspace, FaCheck, FaMicrophone, FaMicrophoneSlash, FaTrash } from "react-icons/fa";

const MIC_LABEL = {
  off: "Microphone off",
  loading: "Starting…",
  listening: "Listening",
  hearing: "Hearing speech",
  transcribing: "Transcribing",
  paused: "Paused while speaking",
  error: "Microphone error",
  offline: "Speech offline",
};

export default function Controls({ draft, onComplete, onClear, onBackspace, listener }) {
  const [error, setError] = useState("");

  const run = async (action, failureMessage) => {
    setError("");
    try { await action(); } catch { setError(failureMessage); }
  };

  const micOn = listener.enabled;
  const shownError = error || listener.error;

  return (
    <div className="control-bar">
      <button className="complete-button" onClick={() => run(onComplete, "Could not complete this message.")} disabled={!draft}>
        <FaCheck /><span><strong>Complete & Speak</strong><small>Or lower your hand for 5 s</small></span>
      </button>
      <button className="bar-button" onClick={() => run(onBackspace, "Could not delete the last character.")} disabled={!draft}>
        <FaBackspace /><span>Delete</span>
      </button>
      <button className="bar-button" onClick={() => run(onClear, "Could not clear the live draft.")} disabled={!draft}>
        <FaTrash /><span>Clear</span>
      </button>
      <button
        className={`mic-toggle ${micOn ? "mic-on" : ""} mic-${listener.state}`}
        onClick={micOn ? listener.stop : listener.start}
        aria-pressed={micOn}
        aria-label={micOn ? "Turn microphone off" : "Turn microphone on"}
      >
        {micOn ? <FaMicrophone /> : <FaMicrophoneSlash />}
        <span>
          <strong>{micOn ? MIC_LABEL[listener.state] || "Listening" : "Turn mic on"}</strong>
          <i className="mic-level" aria-hidden="true"><b style={{ width: `${Math.round((micOn ? listener.level : 0) * 100)}%` }} /></i>
        </span>
      </button>
      {shownError && <p className="control-error" role="alert">{shownError}</p>}
    </div>
  );
}
