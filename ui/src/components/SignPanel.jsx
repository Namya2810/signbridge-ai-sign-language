import { FaHandsAslInterpreting } from "react-icons/fa6";
import SignDisplay from "./SignDisplay";

/**
 * Always-visible panel under the chat: the latest spoken sentence, shown as
 * signs for the person who cannot hear it. It glows when a new sentence arrives.
 */
export default function SignPanel({ message, listenerState }) {
  const hint = {
    off: "Turn on the microphone to translate speech into signs",
    loading: "Preparing speech recognition…",
    listening: "Listening — speak normally, pause when a sentence ends",
    hearing: "Hearing speech…",
    transcribing: "Turning speech into text…",
    paused: "Paused while SignBridge speaks",
    error: "Microphone unavailable",
    offline: "Speech service offline",
  }[listenerState] || "";

  return (
    <section key={message?.id || "empty"} className={`sign-panel ${message ? "sign-panel-new" : ""}`} aria-live="polite">
      <header className="sign-panel-header">
        <FaHandsAslInterpreting aria-hidden="true" />
        <div>
          <h2>Speech → Sign</h2>
          <p>{hint}</p>
        </div>
      </header>
      {message ? (
        <>
          <p className="sign-caption">“{message.text}”</p>
          <SignDisplay sentence={message.text} autoPlay interval={1000} compact />
        </>
      ) : (
        <div className="sign-panel-empty">
          <span aria-hidden="true">🗣️ → 🤟</span>
          <p>Spoken sentences appear here as signs.</p>
        </div>
      )}
    </section>
  );
}
